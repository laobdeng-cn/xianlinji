"""Database integration tests for live room security hardening and real-time analytics."""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.consumer_auth import create_consumer_token
from app.core.security import create_access_token, hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.category import Category
from app.models.consumer_membership import ConsumerMembership
from app.models.live import LiveSession
from app.models.merchant import Merchant
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.product import Product
from app.models.store import Store
from app.models.user import User
from app.services import live_room as live_room_service
from app.services.live_room import broadcast_live_order_tickers

pytestmark = pytest.mark.skipif(
    os.environ.get("XIANLINJI_RUN_DB_TESTS") != "1",
    reason="Set XIANLINJI_RUN_DB_TESTS=1 to run PostgreSQL integration tests",
)


def _setup_fixture():
    suffix = uuid.uuid4().hex[:8]
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        merchant_user = User(
            email=f"lhm_{suffix}@example.test",
            nickname="直播加固商家",
            password_hash=hash_password("TestPass-2026!"),
        )
        member = User(
            wechat_openid=f"wx-lh-mem-{suffix}",
            nickname="张邻里",
        )
        phone_number = f"138{uuid.uuid4().int % 100000000:08d}"
        phone_only_user = User(
            wechat_openid=f"wx-lh-ph-{suffix}",
            nickname="",
            phone=phone_number,
        )
        guest = User(
            wechat_openid=f"wx-lh-gst-{suffix}",
            nickname="非会员访客",
        )
        db.add_all([merchant_user, member, phone_only_user, guest])
        db.flush()

        merchant = Merchant(
            owner_user_id=merchant_user.id,
            business_name=f"自戎直供农场{suffix}",
            status="approved",
            qualification_status="approved",
        )
        db.add(merchant)
        db.flush()

        store = Store(
            merchant_id=merchant.id,
            name=f"自戎贡耕直播园{suffix}",
            slug=f"lh-store-{suffix}",
            status="active",
        )
        cat = Category(
            name=f"鲜采直播{suffix}",
            slug=f"lh-cat-{suffix}",
            sort_order=1,
        )
        db.add_all([store, cat])
        db.flush()

        product = Product(
            store_id=store.id,
            category_id=cat.id,
            sku=f"LH-SKU-{suffix}",
            name="嫩甜玉米",
            description="当季现摘甜玉米",
            unit="份",
            price=Decimal("29.90"),
            stock_quantity=50,
            status="on_sale",
            review_status="approved",
        )
        db.add(product)
        db.flush()

        db.add_all([
            ConsumerMembership(
                user_id=member.id,
                status="active",
                activated_at=now,
                expires_at=now + timedelta(days=365),
                invite_quota=5,
                invites_used=0,
            ),
            ConsumerMembership(
                user_id=phone_only_user.id,
                status="active",
                activated_at=now,
                expires_at=now + timedelta(days=365),
                invite_quota=5,
                invites_used=0,
            ),
        ])
        db.commit()

        merchant_token, _ = create_access_token(merchant_user.id, merchant.id)
        member_token, _ = create_consumer_token(member.id)
        phone_token, _ = create_consumer_token(phone_only_user.id)
        guest_token, _ = create_consumer_token(guest.id)
        return {
            "suffix": suffix,
            "merchant_headers": {"Authorization": f"Bearer {merchant_token}"},
            "member_id": member.id,
            "member_token": member_token,
            "member_headers": {"Authorization": f"Bearer {member_token}"},
            "phone_user_id": phone_only_user.id,
            "phone_last4": phone_number[-4:],
            "phone_headers": {"Authorization": f"Bearer {phone_token}"},
            "guest_id": guest.id,
            "guest_headers": {"Authorization": f"Bearer {guest_token}"},
            "store_id": store.id,
            "store_name": store.name,
            "product_id": product.id,
            "product_sku": product.sku,
        }


def _create_started_session(client: TestClient, fx: dict) -> tuple[str, str]:
    created = client.post(
        "/api/v1/merchant/live/sessions",
        headers=fx["merchant_headers"],
        json={
            "store_id": str(fx["store_id"]),
            "title": f"加固测试专场-{fx['suffix']}",
            "description": "自建流媒体与互动加固验证",
            "product_ids": [str(fx["product_id"])],
            "featured_product_id": str(fx["product_id"]),
            "stream_mode": "self_hosted",
        },
    )
    assert created.status_code == 201, created.text
    session_id = created.json()["id"]

    started = client.post(
        f"/api/v1/merchant/live/sessions/{session_id}/start",
        headers=fx["merchant_headers"],
    )
    assert started.status_code == 200, started.text

    cfg = client.get(
        f"/api/v1/merchant/live/sessions/{session_id}/stream-config",
        headers=fx["merchant_headers"],
    )
    assert cfg.status_code == 200, cfg.text
    return session_id, cfg.json()["stream_key"]


def _receive_until_type(ws, target_type: str, max_frames: int = 5) -> dict:
    for _ in range(max_frames):
        msg = ws.receive_json()
        if msg.get("type") == target_type:
            return msg
    raise AssertionError(f"Did not receive WebSocket message of type {target_type!r}")


def test_private_playback_token_and_ip_lease(monkeypatch):
    monkeypatch.setenv("PRIVATE_MEMBERSHIP_GATE_ENABLED", "true")
    monkeypatch.setenv("LIVE_MEDIA_WEBHOOK_SECRET", "")
    get_settings.cache_clear()
    live_room_service._LOCAL_PLAY_LEASES.clear()
    try:
        fx = _setup_fixture()
        client = TestClient(app)
        session_id, stream_key = _create_started_session(client, fx)

        # Non-member viewing public session detail sees member_locked=True and playback=None
        r_guest = client.get(
            f"/api/v1/live/sessions/{session_id}",
            headers=fx["guest_headers"],
        )
        assert r_guest.status_code == 200, r_guest.text
        guest_body = r_guest.json()
        assert guest_body["member_locked"] is True
        assert guest_body["playback"] is None

        # Missing pt token is rejected when private gate is enabled
        r_no_pt = client.post(
            "/api/v1/internal/live/media-auth",
            json={"action": "read", "path": f"live/{stream_key}", "ip": "10.0.0.8"},
        )
        assert r_no_pt.status_code == 401, r_no_pt.text

        # Forged pt token is rejected
        r_forged = client.post(
            "/api/v1/internal/live/media-auth",
            json={
                "action": "read",
                "path": f"live/{stream_key}",
                "query": "pt=9999999999.deadbeefdeadbeefdeadbeef",
                "ip": "10.0.0.8",
            },
        )
        assert r_forged.status_code == 401, r_forged.text

        # Active member obtains signed play_token from room-state
        r_room = client.get(
            f"/api/v1/live/sessions/{session_id}/room-state",
            headers=fx["member_headers"],
        )
        assert r_room.status_code == 200, r_room.text
        playback = r_room.json()["playback"]
        assert playback is not None
        play_token = playback["play_token"]
        assert isinstance(play_token, str) and "." in play_token
        assert f"pt={play_token}" in (playback["hls_url"] or "")

        # Valid pt token grants access and establishes IP lease for 10.0.0.8
        r_valid = client.post(
            "/api/v1/internal/live/media-auth",
            json={
                "action": "read",
                "path": f"live/{stream_key}",
                "query": f"pt={play_token}",
                "ip": "10.0.0.8",
            },
        )
        assert r_valid.status_code == 200, r_valid.text

        # Subsequent segment request from same IP without query hits lease -> 200
        r_lease_ok = client.post(
            "/api/v1/internal/live/media-auth",
            json={"action": "read", "path": f"live/{stream_key}", "ip": "10.0.0.8"},
        )
        assert r_lease_ok.status_code == 200, r_lease_ok.text

        # Request from a different IP without pt is still rejected -> 401
        r_other_ip = client.post(
            "/api/v1/internal/live/media-auth",
            json={"action": "read", "path": f"live/{stream_key}", "ip": "10.0.0.9"},
        )
        assert r_other_ip.status_code == 401, r_other_ip.text
    finally:
        get_settings.cache_clear()


def test_media_webhook_secret_header_and_query(monkeypatch):
    secret = "top-secret-media"
    monkeypatch.setenv("PRIVATE_MEMBERSHIP_GATE_ENABLED", "false")
    monkeypatch.setenv("LIVE_MEDIA_WEBHOOK_SECRET", secret)
    get_settings.cache_clear()
    try:
        fx = _setup_fixture()
        client = TestClient(app)
        _, stream_key = _create_started_session(client, fx)

        # Missing secret -> 401 on both media-auth and media-event
        r_auth_missing = client.post(
            "/api/v1/internal/live/media-auth",
            json={"action": "read", "path": f"live/{stream_key}"},
        )
        assert r_auth_missing.status_code == 401, r_auth_missing.text

        r_event_missing = client.post(
            "/api/v1/internal/live/media-event",
            json={"path": f"live/{stream_key}", "event": "ready"},
        )
        assert r_event_missing.status_code == 401, r_event_missing.text

        # Valid X-Live-Media-Secret header passes both endpoints
        r_auth_hdr = client.post(
            "/api/v1/internal/live/media-auth",
            headers={"X-Live-Media-Secret": secret},
            json={"action": "read", "path": f"live/{stream_key}"},
        )
        assert r_auth_hdr.status_code == 200, r_auth_hdr.text

        r_event_hdr = client.post(
            "/api/v1/internal/live/media-event",
            headers={"X-Live-Media-Secret": secret},
            json={"path": f"live/{stream_key}", "event": "ready"},
        )
        assert r_event_hdr.status_code == 200, r_event_hdr.text
        assert r_event_hdr.json()["stream_online"] is True

        # Valid ?secret= query parameter passes both endpoints
        r_auth_qs = client.post(
            f"/api/v1/internal/live/media-auth?secret={secret}",
            json={"action": "read", "path": f"live/{stream_key}"},
        )
        assert r_auth_qs.status_code == 200, r_auth_qs.text

        r_event_qs = client.post(
            f"/api/v1/internal/live/media-event?secret={secret}",
            json={"path": f"live/{stream_key}", "event": "not_ready"},
        )
        assert r_event_qs.status_code == 200, r_event_qs.text
        assert r_event_qs.json()["stream_online"] is False
    finally:
        get_settings.cache_clear()


def test_comment_blocked_words_rate_limit_and_default_nickname(monkeypatch):
    monkeypatch.setenv("PRIVATE_MEMBERSHIP_GATE_ENABLED", "true")
    get_settings.cache_clear()
    live_room_service._LOCAL_RATE_WINDOWS.clear()
    try:
        fx = _setup_fixture()
        client = TestClient(app)
        session_id, _ = _create_started_session(client, fx)
        comments_url = f"/api/v1/live/sessions/{session_id}/comments"

        # Blocked sensitive word returns 422
        r_blocked = client.post(
            comments_url,
            headers=fx["member_headers"],
            json={"content": "加微信转账优惠"},
        )
        assert r_blocked.status_code == 422, r_blocked.text

        # Same user sending 4 comments within 5s: first 3 succeed (201), 4th hits 429
        for idx in range(3):
            r_ok = client.post(
                comments_url,
                headers=fx["member_headers"],
                json={"content": f"玉米很新鲜 #{idx + 1}"},
            )
            assert r_ok.status_code == 201, r_ok.text

        r_limited = client.post(
            comments_url,
            headers=fx["member_headers"],
            json={"content": "第4条触发限流"},
        )
        assert r_limited.status_code == 429, r_limited.text

        # User with empty nickname and phone gets "自戎邻友XXXX" default sender_name
        r_phone = client.post(
            comments_url,
            headers=fx["phone_headers"],
            json={"content": "默认昵称检查"},
        )
        assert r_phone.status_code == 201, r_phone.text
        sender_name = r_phone.json()["sender_name"]
        assert sender_name.startswith("自戎邻友"), sender_name
        assert sender_name.endswith(fx["phone_last4"]), sender_name
        assert "鲜邻" not in sender_name
    finally:
        get_settings.cache_clear()


def test_viewer_analytics_and_merchant_room_metrics(monkeypatch):
    monkeypatch.setenv("PRIVATE_MEMBERSHIP_GATE_ENABLED", "true")
    get_settings.cache_clear()
    try:
        fx = _setup_fixture()
        client = TestClient(app)
        session_id, _ = _create_started_session(client, fx)

        with client.websocket_connect(
            f"/api/v1/live/sessions/{session_id}/ws?token={fx['member_token']}"
        ) as ws:
            init_msg = ws.receive_json()
            assert init_msg["type"] == "init"
            state = init_msg["state"]
            assert state["peak_viewer_count"] >= 1
            assert state["total_view_count"] >= 1

            r_merchant = client.get(
                f"/api/v1/merchant/live/sessions/{session_id}/room-state",
                headers=fx["merchant_headers"],
            )
            assert r_merchant.status_code == 200, r_merchant.text
            body = r_merchant.json()
            assert body["peak_viewer_count"] >= 1
            assert body["total_view_count"] >= 1
            assert isinstance(body["metrics"], dict)
            for key in ("orders", "paid_orders", "gross_amount", "refund_amount"):
                assert key in body["metrics"]

        with SessionLocal() as db:
            row = db.get(LiveSession, uuid.UUID(session_id))
            assert row is not None
            assert row.peak_viewer_count >= 1
            assert row.total_view_count >= 1
    finally:
        get_settings.cache_clear()


def test_broadcast_live_order_ticker_masks_buyer_name(monkeypatch):
    monkeypatch.setenv("PRIVATE_MEMBERSHIP_GATE_ENABLED", "true")
    get_settings.cache_clear()
    try:
        fx = _setup_fixture()
        client = TestClient(app)
        session_id, _ = _create_started_session(client, fx)
        now = datetime.now(timezone.utc)

        with client.websocket_connect(
            f"/api/v1/live/sessions/{session_id}/ws?token={fx['member_token']}"
        ) as ws:
            init_msg = ws.receive_json()
            assert init_msg["type"] == "init"

            with SessionLocal() as db:
                order = ConsumerOrder(
                    user_id=fx["member_id"],
                    client_request_id=uuid.uuid4(),
                    request_fingerprint=uuid.uuid4().hex,
                    status="paid",
                    total_amount=Decimal("59.80"),
                    expires_at=now + timedelta(minutes=30),
                    paid_at=now,
                    recipient_name="张邻里",
                    recipient_phone="13800138000",
                    province="四川省",
                    city="自贡市",
                    district="自流井区",
                    address_detail="丹桂大街 88 号",
                )
                db.add(order)
                db.flush()

                merchant_order = MerchantOrder(
                    consumer_order_id=order.id,
                    store_id=fx["store_id"],
                    store_name_snapshot=fx["store_name"],
                    status="awaiting_fulfillment",
                    subtotal_amount=Decimal("59.80"),
                )
                db.add(merchant_order)
                db.flush()

                db.add(
                    OrderItem(
                        merchant_order_id=merchant_order.id,
                        product_id=fx["product_id"],
                        live_session_id=uuid.UUID(session_id),
                        product_name_snapshot="嫩甜玉米",
                        product_sku_snapshot=fx["product_sku"],
                        unit_snapshot="份",
                        unit_price=Decimal("29.90"),
                        quantity=2,
                        line_total=Decimal("59.80"),
                    )
                )
                db.commit()
                broadcast_live_order_tickers(db, order)

            ticker = _receive_until_type(ws, "order_ticker")
            assert ticker["type"] == "order_ticker"
            assert ticker["session_id"] == session_id
            assert ticker["buyer_name"] == "张**"
            assert "张邻里" not in ticker["buyer_name"]
            assert ticker["product_name"] == "嫩甜玉米"
            assert ticker["quantity"] == 2
    finally:
        get_settings.cache_clear()

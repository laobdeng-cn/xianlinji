"""Round 4 regression tests (P2-02 concierge copy cleanup, P2-03 wxacode, P2-05/06 refund channel estimates)."""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.v1.routes import consumer_membership as cm_routes
from app.core.config import get_settings
from app.core.consumer_auth import create_consumer_token
from app.core.security import create_platform_access_token, hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.after_sales import AfterSaleRequest
from app.models.consumer_membership import ConsumerMembership
from app.models.merchant import Merchant
from app.models.order import ConsumerOrder, MerchantOrder
from app.models.store import Store
from app.models.user import User

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_p2_02_no_concierge_copy_in_active_source():
    targets = [
        REPO_ROOT / "backend/app/api/v1/routes/p1_retention.py",
        REPO_ROOT / "backend/app/services/private_membership.py",
        REPO_ROOT / "apps/merchant-admin/src/views/StoreView.vue",
    ]
    for path in targets:
        text = path.read_text(encoding="utf-8")
        assert "管家" not in text, f"Found legacy '管家' wording in {path}"


def test_p2_01_brand_placeholder_png_exists():
    placeholder = REPO_ROOT / "apps/miniapp/src/static/storefront/product-placeholder.png"
    assert placeholder.exists(), "Unified brand product-placeholder.png must exist"
    raw = placeholder.read_bytes()
    assert raw.startswith(b"\x89PNG"), "product-placeholder.png must be a valid PNG"


@pytest.mark.skipif(
    os.environ.get("XIANLINJI_RUN_DB_TESTS") != "1",
    reason="Requires PostgreSQL + Redis (XIANLINJI_RUN_DB_TESTS=1)",
)
def test_p2_03_invite_wxacode_access_and_official_png(monkeypatch):
    suffix = uuid.uuid4().hex[:8]
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        member = User(wechat_openid=f"wx-r4-mem-{suffix}", nickname="四轮会员", is_active=True)
        guest = User(wechat_openid=f"wx-r4-guest-{suffix}", nickname="四轮非会员", is_active=True)
        db.add_all([member, guest])
        db.flush()
        db.add(ConsumerMembership(
            user_id=member.id,
            status="active",
            activated_at=now,
            expires_at=now + timedelta(days=365),
            invite_quota=5,
            invites_used=0,
        ))
        db.commit()
        mem_tok, _ = create_consumer_token(member.id)
        guest_tok, _ = create_consumer_token(guest.id)

    client = TestClient(app)

    # 1. Non-member is rejected with 403
    r_guest = client.get(
        "/api/v1/consumer/membership/invites/wxacode",
        headers={"Authorization": f"Bearer {guest_tok}"},
    )
    assert r_guest.status_code == 403

    # 2. Unconfigured WeChat credentials return 503 (never faking a broken QR)
    monkeypatch.delenv("WECHAT_APPID", raising=False)
    monkeypatch.delenv("WECHAT_APPSECRET", raising=False)
    get_settings.cache_clear()
    try:
        r_unconf = client.get(
            "/api/v1/consumer/membership/invites/wxacode",
            headers={"Authorization": f"Bearer {mem_tok}"},
        )
        assert r_unconf.status_code == 503
    finally:
        get_settings.cache_clear()

    # 3. Configured credentials + mocked WeChat official API return image/png + scene header
    fake_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    monkeypatch.setenv("WECHAT_APPID", "wx_test_r4_appid")
    monkeypatch.setenv("WECHAT_APPSECRET", "wx_test_r4_secret")
    get_settings.cache_clear()
    monkeypatch.setattr(cm_routes, "_fetch_access_token", lambda appid, secret, force_refresh=False: "mock-token")

    def fake_post(url, *, params=None, json=None, timeout=None):
        assert "wxa/getwxacodeunlimit" in url
        assert json["page"] == "pages/mine/membership"
        assert json["scene"].startswith("i=")
        return httpx.Response(
            200,
            content=fake_png,
            headers={"Content-Type": "image/png"},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(cm_routes.httpx, "post", fake_post)
    try:
        r_ok = client.get(
            "/api/v1/consumer/membership/invites/wxacode",
            headers={"Authorization": f"Bearer {mem_tok}"},
        )
        assert r_ok.status_code == 200
        assert r_ok.headers["content-type"].startswith("image/png")
        assert r_ok.headers["x-wxacode-scene"].startswith("i=")
        assert r_ok.content == fake_png
    finally:
        get_settings.cache_clear()


@pytest.mark.skipif(
    os.environ.get("XIANLINJI_RUN_DB_TESTS") != "1",
    reason="Requires PostgreSQL + Redis (XIANLINJI_RUN_DB_TESTS=1)",
)
def test_p2_05_06_refund_queue_and_detail_channel_estimates():
    suffix = uuid.uuid4().hex[:8]
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        owner = User(email=f"r4-own-{suffix}@example.test", password_hash=hash_password("Pass1234!"), nickname="四轮店主", is_active=True)
        buyer = User(wechat_openid=f"wx-r4-buy-{suffix}", nickname="四轮买家", is_active=True)
        admin = User(email=f"r4-adm-{suffix}@example.test", password_hash=hash_password("Pass1234!"), nickname="四轮审核", is_active=True, is_platform_admin=True)
        db.add_all([owner, buyer, admin])
        db.flush()

        merchant = Merchant(owner_user_id=owner.id, business_name=f"四轮农场-{suffix}", qualification_status="approved")
        db.add(merchant)
        db.flush()
        store = Store(merchant_id=merchant.id, name=f"四轮鲜果店-{suffix}", slug=f"r4-store-{suffix}", status="active")
        db.add(store)
        db.flush()

        # Mixed-payment order: total ¥100.00 = ¥60.00 WeChat + ¥40.00 Wallet
        parent = ConsumerOrder(
            user_id=buyer.id,
            client_request_id=uuid.uuid4(),
            request_fingerprint=f"r4-{suffix}",
            status="paid",
            total_amount=Decimal("100.00"),
            wallet_applied_cents=4000,
            wallet_principal_cents=3000,
            wallet_bonus_cents=1000,
            wx_transaction_id=f"WX-R4-{suffix}",
            expires_at=now + timedelta(minutes=30),
            paid_at=now,
            recipient_name="李四轮",
            recipient_phone="13800138444",
            province="四川省",
            city="宜宾市",
            district="翠屏区",
            address_detail="岷江路 4 号",
        )
        db.add(parent)
        db.flush()

        child = MerchantOrder(
            consumer_order_id=parent.id,
            store_id=store.id,
            store_name_snapshot=store.name,
            status="awaiting_fulfillment",
            subtotal_amount=Decimal("100.00"),
            delivery_fee=Decimal("0.00"),
        )
        db.add(child)
        db.flush()

        ticket = AfterSaleRequest(
            merchant_order_id=child.id,
            consumer_user_id=buyer.id,
            kind="refund_only",
            status="approved_pending_refund",
            reason="生鲜运输破损",
            requested_amount=Decimal("100.00"),
            reviewer_user_id=owner.id,
            reviewed_at=now,
        )
        db.add(ticket)
        db.commit()
        ticket_id = str(ticket.id)
        admin_tok, _ = create_platform_access_token(admin.id)

    client = TestClient(app)
    headers = {"Authorization": f"Bearer {admin_tok}"}

    r_queue = client.get("/api/v1/platform/refunds?limit=50&offset=0", headers=headers)
    assert r_queue.status_code == 200
    row = next((x for x in r_queue.json()["items"] if x["request_id"] == ticket_id), None)
    assert row is not None
    assert row["payment_method"] == "wallet_wechat"
    assert row["estimated_wechat_refund_cents"] == 6000
    assert row["estimated_wallet_refund_cents"] == 4000

    r_detail = client.get(f"/api/v1/platform/refunds/{ticket_id}", headers=headers)
    assert r_detail.status_code == 200
    detail = r_detail.json()
    assert detail["payment_method"] == "wallet_wechat"
    assert detail["estimated_wechat_refund_cents"] == 6000
    assert detail["estimated_wallet_refund_cents"] == 4000

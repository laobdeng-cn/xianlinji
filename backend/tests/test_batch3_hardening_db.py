"""Batch 3 hardening regression tests: virtual-hosted S3, coupon gate, pickup reservation stock/verify, quick-update cap, mute 404."""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.consumer_auth import create_consumer_token
from app.core.object_storage import _object_url
from app.core.security import create_access_token, hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.category import Category
from app.models.consumer_membership import ConsumerMembership
from app.models.coupon import CouponCampaign
from app.models.live import LiveSession
from app.models.merchant import Merchant
from app.models.phase6_p2 import PickupPoint
from app.models.product import Product, ProductSpec
from app.models.store import Store
from app.models.user import User

pytestmark = pytest.mark.skipif(
    os.environ.get("XIANLINJI_RUN_DB_TESTS") != "1",
    reason="Requires PostgreSQL + Redis (XIANLINJI_RUN_DB_TESTS=1)",
)


def test_virtual_hosted_s3_url_and_path_fallback(monkeypatch):
    monkeypatch.setenv("MEDIA_STORAGE_BACKEND", "s3")
    monkeypatch.setenv("MEDIA_S3_ENDPOINT", "https://oss-cn-chengdu.aliyuncs.com")
    monkeypatch.setenv("MEDIA_S3_BUCKET", "zrgg-prod-media")
    monkeypatch.setenv("MEDIA_S3_ADDRESSING_STYLE", "virtual")
    get_settings.cache_clear()
    try:
        assert _object_url("media/abc.jpg") == "https://zrgg-prod-media.oss-cn-chengdu.aliyuncs.com/media/abc.jpg"
        monkeypatch.setenv("MEDIA_S3_ADDRESSING_STYLE", "path")
        get_settings.cache_clear()
        assert _object_url("media/abc.jpg") == "https://oss-cn-chengdu.aliyuncs.com/zrgg-prod-media/media/abc.jpg"
        # Local IP stays path-style even in virtual mode
        monkeypatch.setenv("MEDIA_S3_ENDPOINT", "http://127.0.0.1:9000")
        monkeypatch.setenv("MEDIA_S3_ADDRESSING_STYLE", "virtual")
        get_settings.cache_clear()
        assert _object_url("media/abc.jpg") == "http://127.0.0.1:9000/zrgg-prod-media/media/abc.jpg"
    finally:
        get_settings.cache_clear()


def test_batch3_coupon_gate_reservation_restore_merchant_scan_quick_cap_and_mute_404(monkeypatch):
    suffix = uuid.uuid4().hex[:8]
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        owner = User(email=f"b3-own-{suffix}@example.test", password_hash=hash_password("Pass1234!"), nickname="三批店主", is_active=True)
        member = User(wechat_openid=f"wx-b3-mem-{suffix}", nickname="三批会员", is_active=True)
        outsider = User(wechat_openid=f"wx-b3-out-{suffix}", nickname="未激活游客", is_active=True)
        db.add_all([owner, member, outsider])
        db.flush()

        db.add(
            ConsumerMembership(
                user_id=member.id, status="active", activated_at=now,
                expires_at=now + timedelta(days=365), invite_quota=5, invites_used=0,
            )
        )
        merchant = Merchant(owner_user_id=owner.id, business_name=f"三批农场-{suffix}", status="approved", qualification_status="approved")
        db.add(merchant)
        db.flush()
        store = Store(merchant_id=merchant.id, name=f"三批店-{suffix}", slug=f"b3-st-{suffix}", status="active")
        cat = Category(name=f"三批类-{suffix}", slug=f"b3-cat-{suffix}", sort_order=1)
        db.add_all([store, cat])
        db.flush()

        prod_single = Product(
            store_id=store.id, category_id=cat.id, sku=f"B3-S-{suffix}", name=f"单规茶-{suffix}",
            price=Decimal("100.00"), unit="罐", stock_quantity=10, status="on_sale", review_status="approved",
        )
        prod_spec = Product(
            store_id=store.id, category_id=cat.id, sku=f"B3-SP-{suffix}", name=f"单SKU规格茶-{suffix}",
            price=Decimal("50.00"), unit="盒", stock_quantity=8, status="on_sale", review_status="approved",
        )
        db.add_all([prod_single, prod_spec])
        db.flush()
        spec = ProductSpec(
            product_id=prod_spec.id, label="标准盒", sku=f"B3-SP1-{suffix}", unit="盒",
            price=Decimal("50.00"), stock_quantity=8, is_default=True, is_active=True,
        )
        point = PickupPoint(store_id=store.id, name="三批自提点", district="翠屏区", address="南街1号", is_active=True)
        camp = CouponCampaign(
            request_id=uuid.uuid4(),
            title="三批私域专享券", coupon_kind="reduction", scope_type="all",
            minimum_cents=5000, discount_cents=1000, quantity_limit=10,
            starts_at=now - timedelta(hours=1), ends_at=now + timedelta(days=7),
        )
        live = LiveSession(
            store_id=store.id, title="三批直播", status="live", stream_mode="self_hosted",
            stream_key=f"sk_b3_{suffix}", scheduled_at=now, started_at=now,
        )
        db.add_all([spec, point, camp, live])
        db.commit()

        owner_h = {"Authorization": f"Bearer {create_access_token(owner.id, merchant.id)[0]}"}
        member_h = {"Authorization": f"Bearer {create_consumer_token(member.id)[0]}"}
        outsider_h = {"Authorization": f"Bearer {create_consumer_token(outsider.id)[0]}"}
        prod_single_id, prod_spec_id, spec_id, point_id, camp_id, live_id = (
            prod_single.id, prod_spec.id, spec.id, point.id, camp.id, live.id,
        )

    client = TestClient(app)
    monkeypatch.setenv("PRIVATE_MEMBERSHIP_GATE_ENABLED", "true")
    get_settings.cache_clear()
    try:
        # 1. Outsider blocked from claiming coupons when private gate is on; active member succeeds
        assert client.post(f"/api/v1/coupon-campaigns/{camp_id}/claim", headers=outsider_h).status_code == 403
        assert client.post(f"/api/v1/coupon-campaigns/{camp_id}/claim", headers=member_h).status_code == 201

        # 2. Pickup reservation deducts ProductSpec stock, cancel restores BOTH Product & ProductSpec stock
        r_res = client.post(
            "/api/v1/consumer/pickup-reservations",
            headers=member_h,
            json={"pickup_point_id": str(point_id), "product_id": str(prod_spec_id), "quantity": 3, "contact_name": "张三", "contact_phone": "13800138000"},
        )
        assert r_res.status_code == 201, r_res.text
        res_id = r_res.json()["id"]
        with SessionLocal() as db:
            assert db.get(ProductSpec, spec_id).stock_quantity == 5
        assert client.post(f"/api/v1/consumer/pickup-reservations/{res_id}/cancel", headers=member_h).status_code == 200
        with SessionLocal() as db:
            assert db.get(ProductSpec, spec_id).stock_quantity == 8
            assert db.get(Product, prod_spec_id).stock_quantity == 8

        # 3. Merchant mobile scan requires two-step confirmation for PickupReservation (409 without confirm, 200 with confirm)
        r_res2 = client.post(
            "/api/v1/consumer/pickup-reservations",
            headers=member_h,
            json={"pickup_point_id": str(point_id), "product_id": str(prod_spec_id), "quantity": 1, "contact_name": "李四", "contact_phone": "13800138002"},
        )
        assert r_res2.status_code == 201
        code = r_res2.json()["pickup_code"]
        r_scan_unconfirmed = client.post("/api/v1/merchant/pickup/verify-code", headers=owner_h, json={"pickup_code": code})
        assert r_scan_unconfirmed.status_code == 409, r_scan_unconfirmed.text
        r_scan = client.post(
            "/api/v1/merchant/pickup/verify-code",
            headers=owner_h,
            json={"pickup_code": code, "confirm_offline_payment": True},
        )
        assert r_scan.status_code == 200, r_scan.text
        assert r_scan.json()["kind"] == "reservation"
        assert "未线上付款" in r_scan.json()["payment_notice"]

        # 4. Quick-update prevents compounded >20% price hikes within 24h (100 -> 115 ok, then 115 -> 125 blocked > 120)
        r_up1 = client.post(f"/api/v1/merchant/products/{prod_single_id}/quick-update", headers=owner_h, json={"price": "115.00"})
        assert r_up1.status_code == 200, r_up1.text
        r_up2 = client.post(f"/api/v1/merchant/products/{prod_single_id}/quick-update", headers=owner_h, json={"price": "125.00"})
        assert r_up2.status_code == 409, r_up2.text

        # 5. Mute nonexistent user returns 404 (not 500 IntegrityError)
        r_mute = client.post(f"/api/v1/merchant/live/sessions/{live_id}/mutes/{uuid.uuid4()}", headers=owner_h)
        assert r_mute.status_code == 404
    finally:
        get_settings.cache_clear()

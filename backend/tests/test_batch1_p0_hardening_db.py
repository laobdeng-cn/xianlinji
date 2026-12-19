"""Batch 1 P0 hardening regression tests (mixed-payment full refund, RBAC, WS host, pickup shipping report, gifts & dev-login)."""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.v1.routes.live_room import _is_authorized_studio_host
from app.core.config import get_settings
from app.core.consumer_auth import create_consumer_token
from app.core.security import create_access_token, create_platform_access_token, hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.after_sales import AfterSaleRequest
from app.models.category import Category
from app.models.live import LiveSession
from app.models.consumer_membership import ConsumerMembership
from app.models.merchant import Merchant, MerchantStaffBinding
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.phase5_p1 import ConsumerWalletAccount
from app.models.phase6_p2 import PickupPoint
from app.models.product import Product, ProductSpec
from app.models.refund import RefundRecord
from app.models.store import Store
from app.models.user import User
from app.models.wechat_shipping import WechatShippingReport
from app.services.after_sales import full_refund, shipment_blocked_by_after_sale
from app.services.refund_flow import apply_refund_evidence
from app.services.shipping_reports import report_payload
from app.services.wallet_checkout import verify_order_pickup

pytestmark = pytest.mark.skipif(
    os.environ.get("XIANLINJI_RUN_DB_TESTS") != "1",
    reason="Requires PostgreSQL + Redis (XIANLINJI_RUN_DB_TESTS=1)",
)


def _setup_batch1_fixture():
    suffix = uuid.uuid4().hex[:8]
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        owner = User(
            email=f"b1-owner-{suffix}@example.test",
            password_hash=hash_password("Pass1234!"),
            nickname="批次一店主",
            is_active=True,
        )
        host_user = User(
            wechat_openid=f"wx-b1-host-{suffix}",
            nickname="批次一主播",
            is_active=True,
        )
        verifier_user = User(
            wechat_openid=f"wx-b1-ver-{suffix}",
            nickname="批次一核销员",
            is_active=True,
        )
        buyer = User(
            wechat_openid=f"wx-b1-buyer-{suffix}",
            nickname="批次一会员",
            is_active=True,
        )
        admin = User(
            email=f"b1-admin-{suffix}@example.test",
            password_hash=hash_password("Pass1234!"),
            nickname="平台审核员",
            is_active=True,
            is_platform_admin=True,
        )
        db.add_all([owner, host_user, verifier_user, buyer, admin])
        db.flush()

        db.add(
            ConsumerMembership(
                user_id=buyer.id,
                status="active",
                activated_at=now,
                expires_at=now + timedelta(days=365),
                invite_quota=5,
                invites_used=0,
            )
        )
        merchant = Merchant(
            owner_user_id=owner.id,
            business_name=f"批次一生态农场-{suffix}",
            status="approved",
            qualification_status="approved",
        )
        db.add(merchant)
        db.flush()

        db.add_all(
            [
                MerchantStaffBinding(id=uuid.uuid4(), merchant_id=merchant.id, user_id=host_user.id, role="host", label="场控主播", is_active=True),
                MerchantStaffBinding(id=uuid.uuid4(), merchant_id=merchant.id, user_id=verifier_user.id, role="verifier", label="门店核销", is_active=True),
            ]
        )

        store = Store(
            merchant_id=merchant.id,
            name=f"批次一农场店-{suffix}",
            slug=f"b1-store-{suffix}",
            status="active",
        )
        cat = Category(name=f"测试分类-{suffix}", slug=f"b1-cat-{suffix}", sort_order=1)
        db.add_all([store, cat])
        db.flush()

        product = Product(
            store_id=store.id,
            category_id=cat.id,
            sku=f"B1-SKU-{suffix}",
            name=f"高山早茶-{suffix}",
            price=Decimal("100.00"),
            unit="盒",
            stock_quantity=20,
            status="on_sale",
            review_status="approved",
        )
        db.add(product)
        db.flush()

        spec = ProductSpec(
            product_id=product.id,
            label="礼盒装",
            sku=f"B1-SP-{suffix}",
            unit="盒",
            price=Decimal("100.00"),
            stock_quantity=20,
            is_default=True,
            is_active=True,
        )
        point = PickupPoint(
            store_id=store.id,
            name="翠屏区演示自提点",
            district="翠屏区",
            address="东街 9 号",
            pickup_hours="09:00-20:00",
            is_active=True,
        )
        live = LiveSession(
            store_id=store.id,
            title="批次一联调直播",
            status="live",
            stream_mode="self_hosted",
            stream_key=f"sk_{suffix}",
            scheduled_at=now,
            started_at=now,
        )
        db.add_all([spec, point, live])
        db.commit()

        owner_tok, _ = create_access_token(owner.id, merchant.id)
        host_tok, _ = create_access_token(host_user.id, merchant.id)
        ver_tok, _ = create_access_token(verifier_user.id, merchant.id)
        buyer_tok, _ = create_consumer_token(buyer.id)
        admin_tok, _ = create_platform_access_token(admin.id)
        return {
            "owner_id": owner.id,
            "host_id": host_user.id,
            "verifier_id": verifier_user.id,
            "buyer_id": buyer.id,
            "merchant_id": merchant.id,
            "store_id": store.id,
            "product_id": product.id,
            "spec_id": spec.id,
            "point_id": point.id,
            "live_id": live.id,
            "owner_h": {"Authorization": f"Bearer {owner_tok}"},
            "host_h": {"Authorization": f"Bearer {host_tok}"},
            "host_tok": host_tok,
            "ver_h": {"Authorization": f"Bearer {ver_tok}"},
            "ver_tok": ver_tok,
            "buyer_h": {"Authorization": f"Bearer {buyer_tok}"},
            "admin_h": {"Authorization": f"Bearer {admin_tok}"},
        }


def test_p0_mixed_payment_full_refund_blocks_shipment_and_sums_total():
    fx = _setup_batch1_fixture()
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        db.add(ConsumerWalletAccount(user_id=fx["buyer_id"], balance_cents=0, principal_cents=0, bonus_cents=0))
        order = ConsumerOrder(
            user_id=fx["buyer_id"],
            client_request_id=uuid.uuid4(),
            request_fingerprint=uuid.uuid4().hex,
            status="paid",
            fulfillment_mode="delivery",
            recipient_name="李四",
            recipient_phone="13800138001",
            province="四川省",
            city="宜宾市",
            district="翠屏区",
            address_detail="测试路 18 号",
            total_amount=Decimal("100.00"),
            wallet_applied_cents=6000,
            wallet_principal_cents=6000,
            wallet_bonus_cents=0,
            wallet_refunded_cents=0,
            wx_transaction_id=f"WX-MIX-{uuid.uuid4().hex[:10]}",
            expires_at=now + timedelta(minutes=15),
            payment_initiated_at=now - timedelta(minutes=5),
            paid_at=now - timedelta(minutes=4),
        )
        db.add(order)
        db.flush()
        child = MerchantOrder(
            consumer_order_id=order.id,
            store_id=fx["store_id"],
            store_name_snapshot="批次一农场店",
            status="awaiting_fulfillment",
            subtotal_amount=Decimal("100.00"),
            delivery_fee=Decimal("0.00"),
        )
        db.add(child)
        db.flush()
        db.add(
            OrderItem(
                merchant_order_id=child.id,
                product_id=fx["product_id"],
                product_name_snapshot="高山早茶",
                product_sku_snapshot="B1-SKU",
                unit_snapshot="盒",
                unit_price=Decimal("100.00"),
                quantity=1,
                line_total=Decimal("100.00"),
            )
        )
        claim = AfterSaleRequest(
            merchant_order_id=child.id,
            consumer_user_id=fx["buyer_id"],
            status="approved_pending_refund",
            kind="refund_only",
            reason="整单退全款测试",
            requested_amount=Decimal("100.00"),
            created_at=now,
        )
        db.add(claim)
        db.flush()
        rec = RefundRecord(
            after_sale_request_id=claim.id,
            consumer_order_id=order.id,
            out_refund_no="XLJ" + claim.id.hex,
            original_transaction_id=order.wx_transaction_id,
            refund_cents=4000,
            total_cents=4000,
            state="processing",
            requested_at=now,
        )
        db.add(rec)
        db.flush()

        ok = apply_refund_evidence(
            db,
            rec,
            order,
            {
                "status": "SUCCESS",
                "refund_id": f"50000{uuid.uuid4().hex[:12]}",
                "out_refund_no": rec.out_refund_no,
                "transaction_id": order.wx_transaction_id,
                "out_trade_no": order.id.hex,
                "amount": {"refund": 4000, "total": 4000, "currency": "CNY"},
            },
            source="query",
        )
        assert ok is True
        db.commit()

        # Verify full_refund() and shipment_blocked_by_after_sale() are BOTH True
        assert db.scalar(select(full_refund(child.id))) is True
        assert db.scalar(select(shipment_blocked_by_after_sale(child.id))) is True
        order_id_str = str(order.id)

    client = TestClient(app)
    order_res = client.get(f"/api/v1/consumer/orders/{order_id_str}", headers=fx["buyer_h"])
    assert order_res.status_code == 200, order_res.text
    matched = order_res.json()
    assert Decimal(str(matched["refund_amount"])) == Decimal("100.00")
    assert matched["stores"][0]["after_sale_options"]["whole_order_available"] is False
    assert matched["stores"][0]["after_sale_options"]["items_available"] is False


def test_p0_merchant_rbac_and_ws_host_and_spec_price_re_review():
    fx = _setup_batch1_fixture()
    client = TestClient(app)

    # 1. Verifier cannot read stream config / room-state, delete product, patch spec, change delivery or create coupons
    assert client.get(f"/api/v1/merchant/live/sessions/{fx['live_id']}/stream-config", headers=fx["ver_h"]).status_code == 403
    assert client.get(f"/api/v1/merchant/live/sessions/{fx['live_id']}/room-state", headers=fx["ver_h"]).status_code == 403
    assert client.delete(f"/api/v1/merchant/products/{fx['product_id']}", headers=fx["ver_h"]).status_code == 403
    assert client.patch(
        f"/api/v1/merchant/products/{fx['product_id']}/specs/{fx['spec_id']}",
        headers=fx["ver_h"],
        json={"price": "999.00"},
    ).status_code == 403
    assert client.put(
        f"/api/v1/merchant/stores/{fx['store_id']}/delivery",
        headers=fx["ver_h"],
        json={"enabled": True, "province": "四川省", "city": "宜宾市", "districts": ["翠屏区"], "fee": "0.00"},
    ).status_code == 403

    # 2. Host CAN connect to live studio WS and read stream-config, but verifier CANNOT
    with SessionLocal() as db:
        assert _is_authorized_studio_host(db, fx["live_id"], fx["host_tok"]) is True
        assert _is_authorized_studio_host(db, fx["live_id"], fx["ver_tok"]) is False
    assert client.get(f"/api/v1/merchant/live/sessions/{fx['live_id']}/stream-config", headers=fx["host_h"]).status_code == 200

    # 3. Owner changing approved spec price invalidates approval and takes product off_sale
    res = client.patch(
        f"/api/v1/merchant/products/{fx['product_id']}/specs/{fx['spec_id']}",
        headers=fx["owner_h"],
        json={"price": "188.00"},
    )
    assert res.status_code == 200, res.text
    with SessionLocal() as db:
        p = db.get(Product, fx["product_id"])
        assert p.review_status == "unsubmitted"
        assert p.status == "off_sale"


def test_p0_wechat_pickup_shipping_report_and_gift_and_dev_login_guards(monkeypatch):
    fx = _setup_batch1_fixture()
    client = TestClient(app)

    # 1. Default SOCIAL_GIFT_ENABLED=false blocks zero-payment gift creation with 503
    monkeypatch.setenv("SOCIAL_GIFT_ENABLED", "false")
    get_settings.cache_clear()
    try:
        r_gift = client.post(
            "/api/v1/consumer/gifts",
            headers=fx["buyer_h"],
            json={"product_id": str(fx["product_id"]), "product_spec_id": str(fx["spec_id"]), "quantity": 1},
        )
        assert r_gift.status_code == 503, r_gift.text
    finally:
        get_settings.cache_clear()

    # 2. Proxied dev-login with X-Forwarded-For MUST be rejected with 404 even when CONSUMER_DEV_AUTH_ENABLED=true
    monkeypatch.setenv("CONSUMER_DEV_AUTH_ENABLED", "true")
    get_settings.cache_clear()
    try:
        r_dev = client.post(
            "/api/v1/consumer/auth/dev-login",
            headers={"X-Forwarded-For": "203.0.113.10"},
            json={"email": "any@example.test", "password": "any"},
        )
        assert r_dev.status_code == 404
    finally:
        get_settings.cache_clear()

    # 3. WeChat-paid pickup order verification enqueues WechatShippingReport with logistics_type=4
    monkeypatch.setenv("WECHAT_SHIPPING_ENABLED", "true")
    get_settings.cache_clear()
    try:
        now = datetime.now(timezone.utc)
        with SessionLocal() as db:
            order = ConsumerOrder(
                user_id=fx["buyer_id"],
                client_request_id=uuid.uuid4(),
                request_fingerprint=uuid.uuid4().hex,
                status="paid",
                fulfillment_mode="pickup",
                pickup_point_id=fx["point_id"],
                pickup_point_name_snapshot="翠屏区演示自提点",
                pickup_code=f"ZT-{uuid.uuid4().hex[:6].upper()}",
                recipient_name="李四",
                recipient_phone="13800138001",
                province="四川省",
                city="宜宾市",
                district="翠屏区",
                address_detail="翠屏区演示自提点",
                total_amount=Decimal("200.00"),
                wallet_applied_cents=0,
                wx_transaction_id=f"WX-PK-{uuid.uuid4().hex[:10]}",
                expires_at=now + timedelta(minutes=15),
                payment_initiated_at=now - timedelta(minutes=2),
                paid_at=now - timedelta(minutes=1),
            )
            db.add(order)
            db.flush()
            child = MerchantOrder(
                consumer_order_id=order.id,
                store_id=fx["store_id"],
                store_name_snapshot="批次一农场店",
                status="awaiting_fulfillment",
                subtotal_amount=Decimal("200.00"),
                delivery_fee=Decimal("0.00"),
            )
            db.add(child)
            db.flush()
            line = OrderItem(
                merchant_order_id=child.id,
                product_id=fx["product_id"],
                product_name_snapshot="高山早茶",
                product_sku_snapshot="B1-SKU",
                unit_snapshot="盒",
                unit_price=Decimal("100.00"),
                quantity=2,
                line_total=Decimal("200.00"),
            )
            db.add(line)
            db.flush()

            verify_order_pickup(db, order, actor_user_id=fx["verifier_id"], restrict_store_ids={fx["store_id"]})
            db.commit()

            report = db.get(WechatShippingReport, order.id)
            assert report is not None
            payload = report_payload(db, order.id)
            assert payload["logistics_type"] == 4
            assert payload["delivery_mode"] == 1
            assert len(payload["shipping_list"]) == 1
            assert "高山早茶×2" in payload["shipping_list"][0]["item_desc"]
    finally:
        get_settings.cache_clear()

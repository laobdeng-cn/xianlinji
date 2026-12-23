"""Round 11 data & transaction closure behavioral regression suite.

Covers:
- R4-P1-03 / P1-08: Shipping worker retires ONLY zero-cash (pure-wallet) orders; paid orders with
  positive cash payable missing wx_transaction_id enter needs_review with last_code='missing_wx_transaction_id'
  and are never silently deleted.
- R4-P1-04 / P1-06: Platform pickup-reservations supports server-side stock_release_status/status/q
  filtering and limit/offset pagination, discovering earliest manual_review rows even past 100 newer records.
- P0-02 tail: Closing a legacy no-spec unpaid order on a product that later gained multiple specs never
  guesses an arbitrary SKU and writes an explicit InventoryMovement manual-review audit record.
- P1-09: Subscription creation strictly requires client_request_id (422 when omitted).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import os
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.consumer_auth import create_consumer_token
from app.core.security import create_platform_access_token, hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.category import Category
from app.models.consumer_membership import ConsumerMembership
from app.models.inventory_movement import InventoryMovement
from app.models.merchant import Merchant
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.phase5_p1 import SubscriptionPlan
from app.models.phase6_p2 import PickupPoint, PickupReservation
from app.models.product import Product, ProductSpec
from app.models.store import Store
from app.models.user import User
from app.models.wechat_shipping import WechatShippingReport
from app.scripts import report_wechat_shipping
from app.services.checkout import close_unpaid_order
from app.services.shipping_reports import sync_view

pytestmark = pytest.mark.skipif(
    os.environ.get("XIANLINJI_RUN_DB_TESTS") != "1",
    reason="Requires PostgreSQL + Redis (XIANLINJI_RUN_DB_TESTS=1)",
)


def _seed_r11_base():
    suffix = uuid.uuid4().hex[:8]
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        admin = User(
            email=f"r11-admin-{suffix}@example.test", password_hash=hash_password("Pass1234!"),
            nickname="十一轮管理员", is_active=True, is_platform_admin=True,
        )
        owner = User(
            email=f"r11-owner-{suffix}@example.test", password_hash=hash_password("Pass1234!"),
            nickname="十一轮店主", is_active=True,
        )
        buyer = User(wechat_openid=f"wx-r11-b-{suffix}", nickname="十一轮会员", is_active=True)
        db.add_all([admin, owner, buyer])
        db.flush()
        db.add(ConsumerMembership(
            user_id=buyer.id, status="active", activated_at=now,
            expires_at=now + timedelta(days=365), invite_quota=5, invites_used=0,
        ))
        merchant = Merchant(
            owner_user_id=owner.id, business_name=f"十一轮农场-{suffix}",
            status="approved", qualification_status="approved",
        )
        db.add(merchant)
        db.flush()
        store = Store(merchant_id=merchant.id, name=f"十一轮鲜果店-{suffix}", slug=f"r11-{suffix}", status="active")
        cat = Category(name=f"十一轮鲜果-{suffix}", slug=f"r11-cat-{suffix}")
        db.add_all([store, cat])
        db.flush()
        prod = Product(
            store_id=store.id, category_id=cat.id, sku=f"R11-P-{suffix}", name="十一轮测试果",
            unit="盒", price=Decimal("30.00"), stock_quantity=20, status="on_sale", review_status="approved",
        )
        point = PickupPoint(
            store_id=store.id, name="十一轮自提点", district="翠屏区", address="翠屏路11号",
            pickup_hours="09:00-19:00", contact_name="赵站长", contact_phone="13900001111", is_active=True,
        )
        db.add_all([prod, point])
        db.flush()
        plan = SubscriptionPlan(
            store_id=store.id, product_id=prod.id, title=f"十一轮菜篮-{suffix}", subtitle="周配",
            unit_desc="每周鲜配", cadence_days=7, total_cycles=4, price_cents=10000, is_active=True,
        )
        db.add(plan)
        db.commit()
        return {
            "suffix": suffix,
            "buyer_id": buyer.id,
            "store_id": store.id,
            "prod_id": prod.id,
            "point_id": point.id,
            "plan_id": plan.id,
            "admin_h": {"Authorization": f"Bearer {create_platform_access_token(admin.id)[0]}"},
            "buyer_h": {"Authorization": f"Bearer {create_consumer_token(buyer.id)[0]}"},
        }


def test_r4_p1_03_shipping_worker_protects_missing_tx_cash_order_and_retires_pure_wallet(monkeypatch):
    fx = _seed_r11_base()
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        pure_wallet = ConsumerOrder(
            user_id=fx["buyer_id"], client_request_id=uuid.uuid4(), request_fingerprint=f"r11-pw-{fx['suffix']}",
            status="paid", fulfillment_mode="delivery", total_amount=Decimal("50.00"),
            wallet_applied_cents=5000, wallet_principal_cents=5000, wallet_bonus_cents=0,
            wx_transaction_id=None, expires_at=now + timedelta(minutes=30), paid_at=now,
            recipient_name="纯储值", recipient_phone="13800138111",
            province="四川省", city="宜宾市", district="翠屏区", address_detail="翠屏路11号",
        )
        anomalous_mixed = ConsumerOrder(
            user_id=fx["buyer_id"], client_request_id=uuid.uuid4(), request_fingerprint=f"r11-am-{fx['suffix']}",
            status="paid", fulfillment_mode="delivery", total_amount=Decimal("50.00"),
            wallet_applied_cents=2000, wallet_principal_cents=2000, wallet_bonus_cents=0,
            wx_transaction_id=None, expires_at=now + timedelta(minutes=30), paid_at=now,
            recipient_name="缺交易号异常单", recipient_phone="13800138111",
            province="四川省", city="宜宾市", district="翠屏区", address_detail="翠屏路11号",
        )
        db.add_all([pure_wallet, anomalous_mixed])
        db.flush()
        db.add_all([
            WechatShippingReport(order_id=pure_wallet.id),
            WechatShippingReport(order_id=anomalous_mixed.id),
        ])
        db.commit()
        pw_id, am_id = pure_wallet.id, anomalous_mixed.id

    monkeypatch.setenv("WECHAT_SHIPPING_ENABLED", "true")
    get_settings.cache_clear()
    try:
        class _FailGateway:
            def get_order(self, *args, **kwargs):
                raise AssertionError("Gateway must not be called")
            def upload(self, *args, **kwargs):
                raise AssertionError("Gateway upload must not be called")

        assert report_wechat_shipping.run_once(limit=5, target_order_id=pw_id, gateway=_FailGateway()) == {"not_applicable": 1}
        assert report_wechat_shipping.run_once(limit=5, target_order_id=am_id, gateway=_FailGateway()) == {"needs_review": 1}
        with SessionLocal() as db:
            assert db.get(WechatShippingReport, pw_id) is None
            am_rep = db.get(WechatShippingReport, am_id)
            assert am_rep is not None
            assert am_rep.status == "needs_review"
            assert am_rep.last_code == "missing_wx_transaction_id"
            assert sync_view(db, db.get(ConsumerOrder, am_id))["status"] == "needs_review"
            assert sync_view(db, db.get(ConsumerOrder, pw_id))["status"] == "not_applicable"
    finally:
        get_settings.cache_clear()


def test_r4_p1_04_platform_reservations_server_side_filter_and_pagination_beyond_100():
    fx = _seed_r11_base()
    now = datetime.now(timezone.utc)
    earliest_code = f"ZT-MR{fx['suffix'][:5].upper()}"
    with SessionLocal() as db:
        earliest = PickupReservation(
            user_id=fx["buyer_id"], pickup_point_id=fx["point_id"], product_id=fx["prod_id"],
            product_spec_id=None, product_name_snapshot="十一轮最早异常预约",
            unit_price_cents=3000, quantity=1, presale_reserved_qty=0, total_cents=3000,
            pickup_code=earliest_code, pickup_date=date.today() - timedelta(days=5),
            expires_at=now - timedelta(days=4), contact_name="最早异常", contact_phone="13800138000",
            status="expired", stock_release_status="manual_review",
            created_at=now - timedelta(hours=200),
        )
        db.add(earliest)
        for idx in range(105):
            db.add(PickupReservation(
                user_id=fx["buyer_id"], pickup_point_id=fx["point_id"], product_id=fx["prod_id"],
                product_spec_id=None, product_name_snapshot=f"十一轮新预约-{idx}",
                unit_price_cents=3000, quantity=1, presale_reserved_qty=0, total_cents=3000,
                pickup_code=f"ZT-N{fx['suffix'][:3].upper()}{idx:03d}",
                pickup_date=date.today(), expires_at=now + timedelta(hours=40),
                contact_name="新预约人", contact_phone="13800138111",
                status="reserved", stock_release_status="not_needed",
                created_at=now - timedelta(minutes=105 - idx),
            ))
        db.commit()

    client = TestClient(app)

    # Server-side stock_release_status=manual_review + q finds earliest record despite 105 newer rows
    r_mr = client.get(
        f"/api/v1/platform/pickup-reservations?stock_release_status=manual_review&q={earliest_code}&limit=20&offset=0",
        headers=fx["admin_h"],
    )
    assert r_mr.status_code == 200, r_mr.text
    body = r_mr.json()
    assert body["manual_review_count"] >= 1
    assert body["total"] == 1
    assert any(it["pickup_code"] == earliest_code for it in body["items"])

    # Real server-side pagination reaches past the first 100 rows cleanly with non-zero offset=100
    r_p3 = client.get(
        f"/api/v1/platform/pickup-reservations?q=十一轮&limit=50&offset=100",
        headers=fx["admin_h"],
    )
    assert r_p3.status_code == 200
    assert r_p3.json()["total"] >= 106
    assert len(r_p3.json()["items"]) >= 6
    assert any(it["pickup_code"] == earliest_code for it in r_p3.json()["items"])


def test_p0_02_legacy_no_spec_order_close_on_multi_spec_product_emits_audit_movement():
    fx = _seed_r11_base()
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        spec_a = ProductSpec(
            product_id=fx["prod_id"], sku=f"R11-SA-{fx['suffix']}", label="500g", unit="盒",
            price=Decimal("30.00"), stock_quantity=10, sort_order=1, is_default=True, is_active=True,
        )
        spec_b = ProductSpec(
            product_id=fx["prod_id"], sku=f"R11-SB-{fx['suffix']}", label="1kg", unit="盒",
            price=Decimal("58.00"), stock_quantity=10, sort_order=2, is_default=False, is_active=True,
        )
        order = ConsumerOrder(
            user_id=fx["buyer_id"], client_request_id=uuid.uuid4(), request_fingerprint=f"r11-ns-{fx['suffix']}",
            status="pending_payment", total_amount=Decimal("90.00"), expires_at=now + timedelta(minutes=30),
            recipient_name="旧单买家", recipient_phone="13800138111",
            province="四川省", city="宜宾市", district="翠屏区", address_detail="翠屏路11号",
        )
        db.add_all([spec_a, spec_b, order])
        db.flush()
        child = MerchantOrder(
            consumer_order_id=order.id, store_id=fx["store_id"], store_name_snapshot="十一轮鲜果店",
            status="pending_payment", subtotal_amount=Decimal("90.00"), delivery_fee=Decimal("0.00"),
        )
        db.add(child)
        db.flush()
        db.add(OrderItem(
            merchant_order_id=child.id, product_id=fx["prod_id"], spec_id=None,
            product_name_snapshot="十一轮测试果", product_sku_snapshot=f"R11-P-{fx['suffix']}",
            unit_snapshot="盒", unit_price=Decimal("30.00"), quantity=3, line_total=Decimal("90.00"),
            presale_reserved_qty=0,
        ))
        db.commit()
        order_id, sa_id, sb_id = order.id, spec_a.id, spec_b.id

    with SessionLocal() as db:
        assert close_unpaid_order(db, db.get(ConsumerOrder, order_id), expired=True) is True
        db.commit()

    with SessionLocal() as db:
        assert db.get(ProductSpec, sa_id).stock_quantity == 10
        assert db.get(ProductSpec, sb_id).stock_quantity == 10
        assert db.get(Product, fx["prod_id"]).stock_quantity == 20
        audit_mov = db.scalar(
            select(InventoryMovement).where(
                InventoryMovement.product_id == fx["prod_id"],
                InventoryMovement.reason.contains("历史无规格行需人工核库"),
            )
        )
        assert audit_mov is not None
        assert audit_mov.delta == 0


def test_p1_09_subscription_requires_client_request_id(monkeypatch):
    fx = _seed_r11_base()
    monkeypatch.setenv("SUBSCRIPTION_BOX_ENABLED", "true")
    get_settings.cache_clear()
    try:
        client = TestClient(app)
        r = client.post(
            "/api/v1/consumer/subscriptions",
            headers=fx["buyer_h"],
            json={
                "plan_id": str(fx["plan_id"]),
                "recipient_name": "无幂等编号",
                "recipient_phone": "13800138111",
                "recipient_address": "宜宾市翠屏路11号",
                "use_wallet": True,
            },
        )
        assert r.status_code == 422
    finally:
        get_settings.cache_clear()

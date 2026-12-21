"""Round 6 P1 closure regression tests (NEW-P1-02/04/05/06/07/08/10 + P1-04/05/08/10)."""

from __future__ import annotations

import os
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.consumer_auth import create_consumer_token
from app.core.security import create_access_token, hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.after_sales import AfterSaleRequest
from app.models.category import Category
from app.models.consumer_membership import ConsumerMembership
from app.models.merchant import Merchant
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.phase5_p1 import ConsumerWalletAccount, SubscriptionPlan
from app.models.phase6_p2 import PickupPoint, PickupReservation
from app.models.product import Product, ProductSpec
from app.models.store import Store
from app.models.user import User
from app.models.wechat_shipping import WechatShippingReport
from app.schemas.consumer import CreateOrderIn, OrderLineIn
from app.services.checkout import fingerprint
from app.services.shipping_reports import sync_view

pytestmark = pytest.mark.skipif(
    os.environ.get("XIANLINJI_RUN_DB_TESTS") != "1",
    reason="Requires PostgreSQL + Redis (XIANLINJI_RUN_DB_TESTS=1)",
)


def _seed_r6_fixture():
    suffix = uuid.uuid4().hex[:8]
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        owner = User(email=f"r6-own-{suffix}@example.test", password_hash=hash_password("Pass1234!"), nickname="六轮店主", is_active=True)
        buyer1 = User(wechat_openid=f"wx-r6-b1-{suffix}", nickname="六轮买家甲", is_active=True)
        buyer2 = User(wechat_openid=f"wx-r6-b2-{suffix}", nickname="六轮买家乙", is_active=True)
        db.add_all([owner, buyer1, buyer2])
        db.flush()

        for buyer in (buyer1, buyer2):
            db.add(ConsumerMembership(
                user_id=buyer.id, status="active", activated_at=now,
                expires_at=now + timedelta(days=365), invite_quota=5, invites_used=0,
            ))
            db.add(ConsumerWalletAccount(
                user_id=buyer.id, balance_cents=50000, principal_cents=50000, bonus_cents=0,
            ))

        merchant = Merchant(
            owner_user_id=owner.id, business_name=f"六轮农场-{suffix}",
            status="approved", qualification_status="approved",
        )
        db.add(merchant)
        db.flush()

        store = Store(merchant_id=merchant.id, name=f"六轮鲜果店-{suffix}", slug=f"r6-store-{suffix}", status="active")
        cat = Category(name=f"六轮生鲜-{suffix}", slug=f"r6-cat-{suffix}", sort_order=1)
        db.add_all([store, cat])
        db.flush()

        prod = Product(
            store_id=store.id, category_id=cat.id, sku=f"R6-MULTI-{suffix}",
            name="六轮节气预售草莓", unit="盒", price=Decimal("30.00"), list_price=Decimal("40.00"),
            stock_quantity=20, status="on_sale", review_status="approved",
            is_presale=True, presale_limit=5, presale_sold_count=0,
        )
        db.add(prod)
        db.flush()

        spec_a = ProductSpec(
            product_id=prod.id, sku=f"R6-SPA-{suffix}", label="500g尝鲜装", unit="盒",
            price=Decimal("30.00"), stock_quantity=12, sort_order=1, is_default=True, is_active=True,
        )
        spec_b = ProductSpec(
            product_id=prod.id, sku=f"R6-SPB-{suffix}", label="1.5kg家庭装", unit="盒",
            price=Decimal("80.00"), stock_quantity=8, sort_order=2, is_default=False, is_active=True,
        )
        point = PickupPoint(
            store_id=store.id, name="六轮自提点", district="翠屏区", address="翠屏路6号",
            pickup_hours="09:00-19:00", contact_name="李站长", contact_phone="13900006666", is_active=True,
        )
        plan = SubscriptionPlan(
            store_id=store.id, product_id=prod.id,
            title=f"六轮每周菜篮-{suffix}", subtitle="周配", unit_desc="每周鲜配",
            cadence_days=7, total_cycles=4, price_cents=10000, is_active=True,
        )
        db.add_all([spec_a, spec_b, point, plan])
        db.commit()

        return {
            "suffix": suffix,
            "owner_id": owner.id,
            "buyer1_id": buyer1.id,
            "buyer2_id": buyer2.id,
            "store_id": store.id,
            "prod_id": prod.id,
            "spec_a_id": spec_a.id,
            "spec_b_id": spec_b.id,
            "point_id": point.id,
            "plan_id": plan.id,
            "owner_h": {"Authorization": f"Bearer {create_access_token(owner.id, merchant.id)[0]}"},
            "b1_h": {"Authorization": f"Bearer {create_consumer_token(buyer1.id)[0]}"},
            "b2_h": {"Authorization": f"Bearer {create_consumer_token(buyer2.id)[0]}"},
        }


def test_new_p1_02_mixed_none_and_uuid_spec_fingerprint():
    """Mixing legacy spec_id=None and spec_id=UUID for the same product must never raise TypeError."""
    pid = uuid.uuid4()
    sid = uuid.uuid4()
    payload = CreateOrderIn(
        client_request_id=uuid.uuid4(),
        address_id=uuid.uuid4(),
        items=[
            OrderLineIn(product_id=pid, spec_id=sid, quantity=1),
            OrderLineIn(product_id=pid, spec_id=None, quantity=2),
        ],
    )
    fp = fingerprint(payload)
    assert isinstance(fp, str) and len(fp) == 64


def test_new_p1_04_05_10_pickup_date_48h_presale_idempotency_and_readonly_list():
    fx = _seed_r6_fixture()
    client = TestClient(app)
    today_cn = (datetime.now(timezone.utc) + timedelta(hours=8)).date()

    # 1. Pickup date beyond 48h window (> today + 1) is rejected with 400
    r_far = client.post(
        "/api/v1/consumer/pickup-reservations",
        headers=fx["b1_h"],
        json={
            "pickup_point_id": str(fx["point_id"]),
            "product_id": str(fx["prod_id"]),
            "product_spec_id": str(fx["spec_a_id"]),
            "quantity": 1,
            "pickup_date": (today_cn + timedelta(days=3)).isoformat(),
            "contact_name": "六轮甲",
            "contact_phone": "13800138666",
        },
    )
    assert r_far.status_code == 400

    # 2. Valid reservation within 48h deducts SKU stock & presale quota; idempotent replay matches or rejects mismatch
    req_id = str(uuid.uuid4())
    r_ok = client.post(
        "/api/v1/consumer/pickup-reservations",
        headers=fx["b1_h"],
        json={
            "pickup_point_id": str(fx["point_id"]),
            "product_id": str(fx["prod_id"]),
            "product_spec_id": str(fx["spec_a_id"]),
            "client_request_id": req_id,
            "quantity": 3,
            "pickup_date": (today_cn + timedelta(days=1)).isoformat(),
            "contact_name": "六轮甲",
            "contact_phone": "13800138666",
        },
    )
    assert r_ok.status_code == 201, r_ok.text
    res_id = r_ok.json()["id"]

    # Identical retry returns same reservation id without double deducting
    r_dup = client.post(
        "/api/v1/consumer/pickup-reservations",
        headers=fx["b1_h"],
        json={
            "pickup_point_id": str(fx["point_id"]),
            "product_id": str(fx["prod_id"]),
            "product_spec_id": str(fx["spec_a_id"]),
            "client_request_id": req_id,
            "quantity": 3,
            "pickup_date": (today_cn + timedelta(days=1)).isoformat(),
            "contact_name": "六轮甲",
            "contact_phone": "13800138666",
        },
    )
    assert r_dup.status_code == 201 and r_dup.json()["id"] == res_id

    # Reusing same client_request_id with different quantity -> 409
    r_mismatch = client.post(
        "/api/v1/consumer/pickup-reservations",
        headers=fx["b1_h"],
        json={
            "pickup_point_id": str(fx["point_id"]),
            "product_id": str(fx["prod_id"]),
            "product_spec_id": str(fx["spec_a_id"]),
            "client_request_id": req_id,
            "quantity": 1,
            "pickup_date": (today_cn + timedelta(days=1)).isoformat(),
            "contact_name": "六轮甲",
            "contact_phone": "13800138666",
        },
    )
    assert r_mismatch.status_code == 409

    # Presale limit is 5, 3 already reserved -> reserving 3 more fails with 409
    r_over = client.post(
        "/api/v1/consumer/pickup-reservations",
        headers=fx["b2_h"],
        json={
            "pickup_point_id": str(fx["point_id"]),
            "product_id": str(fx["prod_id"]),
            "product_spec_id": str(fx["spec_b_id"]),
            "quantity": 3,
            "pickup_date": today_cn.isoformat(),
            "contact_name": "六轮乙",
            "contact_phone": "13800138777",
        },
    )
    assert r_over.status_code == 409

    # 3. Consumer GET list is strictly read-only: does NOT mutate buyer2's overdue row in DB,
    #    while returning display status "expired" for overdue rows
    with SessionLocal() as db:
        other_overdue = PickupReservation(
            user_id=fx["buyer2_id"],
            pickup_point_id=fx["point_id"],
            product_id=fx["prod_id"],
            product_spec_id=fx["spec_b_id"],
            product_name_snapshot="过期只读检查",
            unit_price_cents=8000,
            quantity=1,
            total_cents=8000,
            pickup_code=f"ZT-RO{fx['suffix'][:5].upper()}",
            pickup_date=date.today(),
            expires_at=datetime.now(timezone.utc) - timedelta(minutes=10),
            contact_name="六轮乙",
            contact_phone="13800138777",
            status="reserved",
        )
        db.add(other_overdue)
        db.commit()
        other_id = other_overdue.id

    r_list_b1 = client.get("/api/v1/consumer/pickup-reservations", headers=fx["b1_h"])
    assert r_list_b1.status_code == 200
    with SessionLocal() as db:
        assert db.get(PickupReservation, other_id).status == "reserved"

    r_list_b2 = client.get("/api/v1/consumer/pickup-reservations", headers=fx["b2_h"])
    assert r_list_b2.status_code == 200
    row_b2 = next(x for x in r_list_b2.json()["items"] if x["id"] == str(other_id))
    assert row_b2["status"] == "expired"

    # Cancel buyer1 reservation restores presale_sold_count back to 0
    assert client.post(f"/api/v1/consumer/pickup-reservations/{res_id}/cancel", headers=fx["b1_h"]).status_code == 200
    with SessionLocal() as db:
        assert db.get(Product, fx["prod_id"]).presale_sold_count == 0


def test_new_p1_06_subscription_idempotency_mismatch_rejected(monkeypatch):
    fx = _seed_r6_fixture()
    monkeypatch.setenv("SUBSCRIPTION_BOX_ENABLED", "true")
    get_settings.cache_clear()
    try:
        client = TestClient(app)
        req_id = str(uuid.uuid4())
        body = {
            "plan_id": str(fx["plan_id"]),
            "client_request_id": req_id,
            "recipient_name": "六轮甲",
            "recipient_phone": "13800138666",
            "recipient_address": "宜宾市翠屏区1号",
            "use_wallet": True,
        }
        r1 = client.post("/api/v1/consumer/subscriptions", headers=fx["b1_h"], json=body)
        assert r1.status_code == 201, r1.text
        r2 = client.post("/api/v1/consumer/subscriptions", headers=fx["b1_h"], json=body)
        assert r2.status_code == 201 and r2.json()["id"] == r1.json()["id"]

        r3 = client.post(
            "/api/v1/consumer/subscriptions",
            headers=fx["b1_h"],
            json={**body, "recipient_address": "另一地址99号"},
        )
        assert r3.status_code == 409
    finally:
        get_settings.cache_clear()


def test_new_p1_07_pc_spec_default_toggle_keeps_approval_and_mobile_active_toggle_invalidates():
    fx = _seed_r6_fixture()
    client = TestClient(app)

    # PC changing ONLY is_default / sort_order keeps approved + on_sale!
    r_def = client.patch(
        f"/api/v1/merchant/products/{fx['prod_id']}/specs/{fx['spec_b_id']}",
        headers=fx["owner_h"],
        json={"is_default": True, "sort_order": 0},
    )
    assert r_def.status_code == 200, r_def.text
    with SessionLocal() as db:
        p = db.get(Product, fx["prod_id"])
        assert p.review_status == "approved"
        assert p.status == "on_sale"

    # Mobile toggling spec is_active invalidates approval consistently with PC
    r_mob = client.post(
        f"/api/v1/merchant/products/{fx['prod_id']}/quick-update",
        headers=fx["owner_h"],
        json={"specs": [{"spec_id": str(fx["spec_b_id"]), "is_active": False}]},
    )
    assert r_mob.status_code == 200, r_mob.text
    with SessionLocal() as db:
        p = db.get(Product, fx["prod_id"])
        assert p.review_status == "unsubmitted"
        assert p.status == "off_sale"


def test_new_p1_08_and_p1_08_p1_10_sku_display_legacy_shipping_and_after_sale_count():
    fx = _seed_r6_fixture()
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        parent = ConsumerOrder(
            user_id=fx["buyer1_id"],
            client_request_id=uuid.uuid4(),
            request_fingerprint=f"r6-ord-{fx['suffix']}",
            status="paid",
            fulfillment_mode="pickup",
            pickup_code=f"ZT-SK{fx['suffix'][:5].upper()}",
            pickup_point_name_snapshot="六轮自提点",
            total_amount=Decimal("60.00"),
            wallet_applied_cents=6000,
            wallet_principal_cents=6000,
            wallet_bonus_cents=0,
            expires_at=now + timedelta(minutes=30),
            paid_at=now,
            recipient_name="六轮甲",
            recipient_phone="13800138666",
            province="四川省",
            city="宜宾市",
            district="翠屏区",
            address_detail="翠屏路6号",
        )
        db.add(parent)
        db.flush()
        # Legacy erroneous shipping report row for a pure wallet order
        db.add(WechatShippingReport(order_id=parent.id))
        child = MerchantOrder(
            consumer_order_id=parent.id,
            store_id=fx["store_id"],
            store_name_snapshot="六轮鲜果店",
            status="awaiting_fulfillment",
            subtotal_amount=Decimal("60.00"),
            delivery_fee=Decimal("0.00"),
        )
        db.add(child)
        db.flush()
        db.add(OrderItem(
            merchant_order_id=child.id,
            product_id=fx["prod_id"],
            spec_id=fx["spec_a_id"],
            spec_label_snapshot="500g尝鲜装",
            product_name_snapshot="六轮节气预售草莓",
            product_sku_snapshot=f"R6-SPA-{fx['suffix']}",
            unit_snapshot="盒",
            unit_price=Decimal("30.00"),
            quantity=2,
            line_total=Decimal("60.00"),
        ))
        db.commit()
        child_uuid = child.id
        child_id = str(child.id)
        parent_id = parent.id
        pickup_code = parent.pickup_code

    # P1-08: Legacy shipping report on pure wallet order still renders as not_applicable
    with SessionLocal() as db:
        assert sync_view(db, db.get(ConsumerOrder, parent_id))["status"] == "not_applicable"

    client = TestClient(app)

    # NEW-P1-08: Merchant order detail exposes spec_label & sku
    r_ord = client.get(f"/api/v1/merchant/orders/{child_id}", headers=fx["owner_h"])
    assert r_ord.status_code == 200, r_ord.text
    item0 = r_ord.json()["items"][0]
    assert item0["spec_label"] == "500g尝鲜装"
    assert item0["sku"] == f"R6-SPA-{fx['suffix']}"

    # NEW-P1-08: Pickup preview includes spec_label & sku in items_summary
    r_prev = client.post(
        "/api/v1/merchant/pickup/preview-code",
        headers=fx["owner_h"],
        json={"pickup_code": pickup_code},
    )
    assert r_prev.status_code == 200, r_prev.text
    assert "500g尝鲜装" in r_prev.json()["items_summary"]
    assert f"R6-SPA-{fx['suffix']}" in r_prev.json()["items_summary"]

    # Two open after-sale requests on the same MerchantOrder -> overview KPI must count 2 (matching /after-sales?status=open)
    # and pickup preview now blocks verification (409) while after-sales are open.
    with SessionLocal() as db:
        db.add_all([
            AfterSaleRequest(
                merchant_order_id=child_uuid, consumer_user_id=fx["buyer1_id"],
                kind="refund_only", status="requested", reason="售后1", requested_amount=Decimal("10.00"),
            ),
            AfterSaleRequest(
                merchant_order_id=child_uuid, consumer_user_id=fx["buyer1_id"],
                kind="refund_only", status="requested", reason="售后2", requested_amount=Decimal("10.00"),
            ),
        ])
        db.commit()

    assert client.post(
        "/api/v1/merchant/pickup/preview-code",
        headers=fx["owner_h"],
        json={"pickup_code": pickup_code},
    ).status_code == 409

    # P1-10: Overview pending_after_sales matches GET /merchant/after-sales?status=open total (2 == 2)
    r_ov = client.get("/api/v1/merchant/mobile/overview", headers=fx["owner_h"])
    r_as = client.get("/api/v1/merchant/after-sales?status=open", headers=fx["owner_h"])
    assert r_ov.status_code == 200 and r_as.status_code == 200
    assert r_ov.json()["kpis"]["after_sale_requested"] == r_as.json()["total"] == 2

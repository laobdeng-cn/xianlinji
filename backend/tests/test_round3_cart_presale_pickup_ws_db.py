"""Round 3 regression tests (P0-03, P1-01, P1-05, P1-06, P1-08, P1-09, P1-10, P1-13)."""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.api.v1.routes.live_room import _verify_live_ws_access
from app.api.v1.routes.p2_local import expire_overdue_pickup_reservations
from app.core.config import get_settings
from app.core.consumer_auth import create_consumer_token
from app.core.security import create_access_token, create_platform_access_token, hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.after_sales import AfterSaleRequest
from app.models.category import Category
from app.models.consumer_address import ConsumerAddress
from app.models.consumer_membership import ConsumerMembership
from app.models.live import LiveSession
from app.models.merchant import Merchant, MerchantStaffBinding
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.phase5_p1 import ConsumerWalletAccount, SubscriptionPlan
from app.models.phase6_p2 import PickupPoint, PickupReservation
from app.models.product import Product, ProductSpec
from app.models.store import Store
from app.models.user import User
from app.models.wechat_shipping import WechatShippingReport
from app.services.shipping_reports import enqueue_shipping_report, sync_view

pytestmark = pytest.mark.skipif(
    os.environ.get("XIANLINJI_RUN_DB_TESTS") != "1",
    reason="Requires PostgreSQL + Redis (XIANLINJI_RUN_DB_TESTS=1)",
)


def _seed_round3_fixture():
    suffix = uuid.uuid4().hex[:8]
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        owner = User(email=f"r3-own-{suffix}@example.test", password_hash=hash_password("Pass1234!"), nickname="三轮店主", is_active=True)
        host = User(wechat_openid=f"wx-r3-host-{suffix}", nickname="三轮主播", is_active=True)
        buyer = User(wechat_openid=f"wx-r3-buy-{suffix}", nickname="三轮会员", is_active=True)
        admin = User(email=f"r3-adm-{suffix}@example.test", password_hash=hash_password("Pass1234!"), nickname="三轮审核", is_active=True, is_platform_admin=True)
        db.add_all([owner, host, buyer, admin])
        db.flush()

        mem = ConsumerMembership(
            user_id=buyer.id, status="active", activated_at=now,
            expires_at=now + timedelta(days=365), invite_quota=5, invites_used=0,
        )
        wallet = ConsumerWalletAccount(user_id=buyer.id, balance_cents=50000, principal_cents=50000, bonus_cents=0)
        addr = ConsumerAddress(
            user_id=buyer.id, recipient_name="周三轮", recipient_phone="13800138333",
            province="四川省", city="宜宾市", district="翠屏区", detail="长江大道 3 号", is_default=True,
        )
        merchant = Merchant(owner_user_id=owner.id, business_name=f"三轮生态农场-{suffix}", status="approved", qualification_status="approved")
        db.add_all([mem, wallet, addr, merchant])
        db.flush()

        host_binding = MerchantStaffBinding(merchant_id=merchant.id, user_id=host.id, role="host", label="场控", is_active=True)
        store_a = Store(merchant_id=merchant.id, name=f"三轮A店-{suffix}", slug=f"r3-a-{suffix}", status="active")
        store_b = Store(merchant_id=merchant.id, name=f"三轮B店-{suffix}", slug=f"r3-b-{suffix}", status="active")
        cat = Category(name=f"三轮分类-{suffix}", slug=f"r3-cat-{suffix}", sort_order=1)
        db.add_all([host_binding, store_a, store_b, cat])
        db.flush()

        multi_prod = Product(
            store_id=store_a.id, category_id=cat.id, sku=f"R3-M-{suffix}", name=f"多规鲜玉米-{suffix}",
            price=Decimal("20.00"), unit="份", stock_quantity=30, status="on_sale", review_status="approved",
        )
        presale_prod = Product(
            store_id=store_a.id, category_id=cat.id, sku=f"R3-PS-{suffix}", name=f"限量早春茶-{suffix}",
            price=Decimal("88.00"), unit="罐", stock_quantity=20, status="on_sale", review_status="approved",
            is_presale=True, presale_limit=3, presale_sold_count=2,
        )
        db.add_all([multi_prod, presale_prod])
        db.flush()

        spec_small = ProductSpec(
            product_id=multi_prod.id, label="500g装", sku=f"R3-MS-{suffix}", unit="份",
            price=Decimal("20.00"), stock_quantity=15, is_default=True, is_active=True,
        )
        spec_big = ProductSpec(
            product_id=multi_prod.id, label="1.5kg装", sku=f"R3-MB-{suffix}", unit="箱",
            price=Decimal("52.00"), stock_quantity=15, is_default=False, is_active=True,
        )
        point_a = PickupPoint(store_id=store_a.id, name="三轮A自提点", district="翠屏区", address="东街1号", is_active=True)
        plan = SubscriptionPlan(
            store_id=store_a.id, title="节气鲜蔬周配", subtitle="每周鲜配",
            cadence_days=7, total_cycles=4, price_cents=12000, unit_desc="4期", is_active=True,
        )
        live = LiveSession(
            store_id=store_a.id, title="三轮直播", status="live", stream_mode="self_hosted",
            stream_key=f"sk_r3_{suffix}", scheduled_at=now, started_at=now,
        )
        db.add_all([spec_small, spec_big, point_a, plan, live])
        db.commit()

        buyer_tok, _ = create_consumer_token(buyer.id)
        host_tok, _ = create_access_token(host.id, merchant.id)
        return {
            "owner_id": owner.id,
            "host_id": host.id,
            "host_binding_id": host_binding.id,
            "buyer_id": buyer.id,
            "addr_id": addr.id,
            "merchant_id": merchant.id,
            "store_a_id": store_a.id,
            "store_b_id": store_b.id,
            "multi_id": multi_prod.id,
            "spec_small_id": spec_small.id,
            "spec_big_id": spec_big.id,
            "presale_id": presale_prod.id,
            "point_a_id": point_a.id,
            "plan_id": plan.id,
            "live_id": live.id,
            "owner_h": {"Authorization": f"Bearer {create_access_token(owner.id, merchant.id)[0]}"},
            "buyer_h": {"Authorization": f"Bearer {buyer_tok}"},
            "buyer_tok": buyer_tok,
            "host_tok": host_tok,
            "admin_h": {"Authorization": f"Bearer {create_platform_access_token(admin.id)[0]}"},
        }


def test_p0_03_and_p1_09_strategy_a_feature_flags_and_subscription_idempotency(monkeypatch):
    fx = _seed_round3_fixture()
    client = TestClient(app)

    monkeypatch.setenv("SUBSCRIPTION_BOX_ENABLED", "false")
    monkeypatch.setenv("WALLET_DEMO_TOPUP_ENABLED", "false")
    monkeypatch.setenv("SOCIAL_GIFT_ENABLED", "false")
    get_settings.cache_clear()
    try:
        r_feat = client.get("/api/v1/storefront/features")
        assert r_feat.status_code == 200
        assert r_feat.json()["subscription_box_enabled"] is False
        assert r_feat.json()["wallet_topup_enabled"] is False
        assert r_feat.json()["social_gift_enabled"] is False

        # Strategy A blocks new subscription creation by default with 503
        r_blocked = client.post(
            "/api/v1/consumer/subscriptions",
            headers=fx["buyer_h"],
            json={
                "plan_id": str(fx["plan_id"]),
                "client_request_id": str(uuid.uuid4()),
                "recipient_name": "周三轮",
                "recipient_phone": "13800138333",
                "recipient_address": "宜宾市翠屏区长江大道 3 号",
                "use_wallet": True,
            },
        )
        assert r_blocked.status_code == 503

        # When enabled, client_request_id guarantees idempotent single deduction
        monkeypatch.setenv("SUBSCRIPTION_BOX_ENABLED", "true")
        get_settings.cache_clear()
        req_id = str(uuid.uuid4())
        payload = {
            "plan_id": str(fx["plan_id"]),
            "client_request_id": req_id,
            "recipient_name": "周三轮",
            "recipient_phone": "13800138333",
            "recipient_address": "宜宾市翠屏区长江大道 3 号",
            "use_wallet": True,
        }
        r_s1 = client.post("/api/v1/consumer/subscriptions", headers=fx["buyer_h"], json=payload)
        assert r_s1.status_code == 201, r_s1.text
        r_s2 = client.post("/api/v1/consumer/subscriptions", headers=fx["buyer_h"], json=payload)
        assert r_s2.status_code == 201, r_s2.text
        assert r_s1.json()["id"] == r_s2.json()["id"]
        with SessionLocal() as db:
            acct = db.query(ConsumerWalletAccount).filter_by(user_id=fx["buyer_id"]).one()
            assert acct.balance_cents == 38000  # deducted ONCE (50000 - 12000)
    finally:
        get_settings.cache_clear()


def test_p1_01_multi_spec_same_product_cart_and_checkout():
    fx = _seed_round3_fixture()
    client = TestClient(app)

    # Add two different specs of the same product to account cart
    r_add1 = client.post(
        "/api/v1/consumer/cart/changes",
        headers=fx["buyer_h"],
        json={
            "operation": "add",
            "request_id": str(uuid.uuid4()),
            "lines": [{"product_id": str(fx["multi_id"]), "spec_id": str(fx["spec_small_id"]), "quantity": 2}],
        },
    )
    assert r_add1.status_code == 200, r_add1.text
    r_add2 = client.post(
        "/api/v1/consumer/cart/changes",
        headers=fx["buyer_h"],
        json={
            "operation": "add",
            "request_id": str(uuid.uuid4()),
            "lines": [{"product_id": str(fx["multi_id"]), "spec_id": str(fx["spec_big_id"]), "quantity": 1}],
        },
    )
    assert r_add2.status_code == 200, r_add2.text
    cart_items = r_add2.json()["items"]
    assert len(cart_items) == 2
    assert {row["spec_id"] for row in cart_items} == {str(fx["spec_small_id"]), str(fx["spec_big_id"])}

    # Quote and checkout BOTH specs of the same product in a single order
    order_items = [
        {"product_id": str(fx["multi_id"]), "spec_id": str(fx["spec_small_id"]), "quantity": 2},
        {"product_id": str(fx["multi_id"]), "spec_id": str(fx["spec_big_id"]), "quantity": 1},
    ]
    r_quote = client.post(
        "/api/v1/consumer/checkout/quote",
        headers=fx["buyer_h"],
        json={"address_id": str(fx["addr_id"]), "use_wallet": True, "items": order_items},
    )
    assert r_quote.status_code == 200, r_quote.text
    assert Decimal(r_quote.json()["total_amount"]) == Decimal("92.00")  # 2*20 + 1*52
    q_token = r_quote.json()["quote_token"]

    r_ord = client.post(
        "/api/v1/consumer/orders",
        headers=fx["buyer_h"],
        json={
            "client_request_id": str(uuid.uuid4()),
            "address_id": str(fx["addr_id"]),
            "use_wallet": True,
            "quote_token": q_token,
            "from_cart": True,
            "items": order_items,
        },
    )
    assert r_ord.status_code == 201, r_ord.text
    assert Decimal(str(r_ord.json()["total_amount"])) == Decimal("92.00")
    assert len(r_ord.json()["stores"][0]["items"]) == 2
    assert client.get("/api/v1/consumer/cart", headers=fx["buyer_h"]).json()["items"] == []
    with SessionLocal() as db:
        assert db.get(ProductSpec, fx["spec_small_id"]).stock_quantity == 13
        assert db.get(ProductSpec, fx["spec_big_id"]).stock_quantity == 14


def test_p1_05_and_p1_06_presale_quota_and_pickup_reservation_expiry():
    fx = _seed_round3_fixture()
    client = TestClient(app)

    # P1-05: presale_limit=3, presale_sold_count=2 -> qty=2 blocked (409), qty=1 succeeds & cancel restores quota
    r_over = client.post(
        "/api/v1/consumer/orders",
        headers=fx["buyer_h"],
        json={
            "client_request_id": str(uuid.uuid4()),
            "address_id": str(fx["addr_id"]),
            "items": [{"product_id": str(fx["presale_id"]), "quantity": 2}],
        },
    )
    assert r_over.status_code == 409, r_over.text

    r_ok = client.post(
        "/api/v1/consumer/orders",
        headers=fx["buyer_h"],
        json={
            "client_request_id": str(uuid.uuid4()),
            "address_id": str(fx["addr_id"]),
            "items": [{"product_id": str(fx["presale_id"]), "quantity": 1}],
        },
    )
    assert r_ok.status_code == 201, r_ok.text
    ord_id = r_ok.json()["id"]
    with SessionLocal() as db:
        assert db.get(Product, fx["presale_id"]).presale_sold_count == 3

    assert client.post(f"/api/v1/consumer/orders/{ord_id}/cancel", headers=fx["buyer_h"]).status_code == 200
    with SessionLocal() as db:
        assert db.get(Product, fx["presale_id"]).presale_sold_count == 2

    # P1-06: Pickup reservation binds exact SKU, is idempotent on client_request_id, and auto-expires restoring exact SKU
    req_id = str(uuid.uuid4())
    res_body = {
        "pickup_point_id": str(fx["point_a_id"]),
        "product_id": str(fx["multi_id"]),
        "product_spec_id": str(fx["spec_small_id"]),
        "client_request_id": req_id,
        "quantity": 3,
        "contact_name": "周三轮",
        "contact_phone": "13800138333",
    }
    r_p1 = client.post("/api/v1/consumer/pickup-reservations", headers=fx["buyer_h"], json=res_body)
    assert r_p1.status_code == 201, r_p1.text
    r_p2 = client.post("/api/v1/consumer/pickup-reservations", headers=fx["buyer_h"], json=res_body)
    assert r_p2.status_code == 201
    assert r_p1.json()["id"] == r_p2.json()["id"]
    res_id = uuid.UUID(r_p1.json()["id"])

    with SessionLocal() as db:
        assert db.get(ProductSpec, fx["spec_small_id"]).stock_quantity == 12
        row = db.get(PickupReservation, res_id)
        row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        db.commit()
        expired_count = expire_overdue_pickup_reservations(db)
        db.commit()
        assert expired_count >= 1
        assert db.get(PickupReservation, res_id).status == "expired"
        assert db.get(ProductSpec, fx["spec_small_id"]).stock_quantity == 15


def test_p1_08_p1_10_p1_13_shipping_sync_wallet_workbench_filters_and_live_ws_revocation(monkeypatch):
    fx = _seed_round3_fixture()
    now = datetime.now(timezone.utc)
    monkeypatch.setenv("WECHAT_SHIPPING_ENABLED", "true")
    monkeypatch.setenv("PRIVATE_MEMBERSHIP_GATE_ENABLED", "true")
    get_settings.cache_clear()
    try:
        with SessionLocal() as db:
            # 1. Pure wallet order (paid via wallet only, no wx_transaction_id)
            ord_wallet = ConsumerOrder(
                user_id=fx["buyer_id"], client_request_id=uuid.uuid4(), request_fingerprint=uuid.uuid4().hex,
                status="paid", fulfillment_mode="pickup", pickup_point_id=fx["point_a_id"],
                pickup_point_name_snapshot="三轮A自提点", pickup_code=f"ZT-W{uuid.uuid4().hex[:5].upper()}",
                recipient_name="周三轮", recipient_phone="13800138333",
                province="本地自提", city="翠屏区", district="三轮A自提点", address_detail="东街1号",
                total_amount=Decimal("20.00"), wallet_applied_cents=2000, wallet_principal_cents=2000,
                expires_at=now + timedelta(minutes=15), paid_at=now,
            )
            # 2. Express delivery order awaiting fulfillment
            ord_ship = ConsumerOrder(
                user_id=fx["buyer_id"], client_request_id=uuid.uuid4(), request_fingerprint=uuid.uuid4().hex,
                status="paid", fulfillment_mode="delivery",
                recipient_name="周三轮", recipient_phone="13800138333",
                province="四川省", city="宜宾市", district="翠屏区", address_detail="长江大道3号",
                total_amount=Decimal("52.00"), wx_transaction_id=f"WX-R3-{uuid.uuid4().hex[:10]}",
                expires_at=now + timedelta(minutes=15), payment_initiated_at=now, paid_at=now,
            )
            db.add_all([ord_wallet, ord_ship])
            db.flush()
            child_pickup = MerchantOrder(
                consumer_order_id=ord_wallet.id, store_id=fx["store_a_id"], store_name_snapshot="三轮A店",
                status="awaiting_fulfillment", subtotal_amount=Decimal("20.00"), delivery_fee=Decimal("0.00"),
            )
            child_ship = MerchantOrder(
                consumer_order_id=ord_ship.id, store_id=fx["store_a_id"], store_name_snapshot="三轮A店",
                status="awaiting_fulfillment", subtotal_amount=Decimal("52.00"), delivery_fee=Decimal("0.00"),
            )
            db.add_all([child_pickup, child_ship])
            db.flush()
            db.add_all([
                OrderItem(merchant_order_id=child_pickup.id, product_id=fx["multi_id"], spec_id=fx["spec_small_id"],
                          product_name_snapshot="多规鲜玉米", product_sku_snapshot="R3-MS", unit_snapshot="份",
                          unit_price=Decimal("20.00"), quantity=1, line_total=Decimal("20.00")),
                OrderItem(merchant_order_id=child_ship.id, product_id=fx["multi_id"], spec_id=fx["spec_big_id"],
                          product_name_snapshot="多规鲜玉米", product_sku_snapshot="R3-MB", unit_snapshot="箱",
                          unit_price=Decimal("52.00"), quantity=1, line_total=Decimal("52.00")),
                AfterSaleRequest(merchant_order_id=child_ship.id, consumer_user_id=fx["buyer_id"],
                                 status="rejected", kind="refund_only", reason="历史已驳回", requested_amount=Decimal("52.00"), created_at=now),
            ])
            # P1-08: pure wallet order MUST NOT enqueue WeChat shipping report
            enqueue_shipping_report(db, ord_wallet)
            assert db.get(WechatShippingReport, ord_wallet.id) is None
            assert sync_view(db, ord_wallet)["status"] == "not_applicable"
            db.commit()
            child_pickup_id, child_ship_id = str(child_pickup.id), str(child_ship.id)

        client = TestClient(app)
        # P1-10: pending_pickup ONLY contains pickup order; ready_to_ship excludes pickup order; open after-sales excludes rejected
        r_pp = client.get("/api/v1/merchant/orders?status=pending_pickup", headers=fx["owner_h"])
        assert r_pp.status_code == 200
        assert [row["id"] for row in r_pp.json()["items"]] == [child_pickup_id]

        r_rs = client.get("/api/v1/merchant/orders?status=ready_to_ship", headers=fx["owner_h"])
        assert r_rs.status_code == 200
        assert [row["id"] for row in r_rs.json()["items"]] == [child_ship_id]

        r_as_open = client.get("/api/v1/merchant/after-sales?status=open", headers=fx["owner_h"])
        assert r_as_open.status_code == 200
        assert r_as_open.json()["total"] == 0

        # P1-13: WS access re-verification detects suspended membership and revoked staff binding
        assert _verify_live_ws_access(fx["live_id"], fx["buyer_tok"], was_host=False) is None
        assert _verify_live_ws_access(fx["live_id"], fx["host_tok"], was_host=True) is None
        with SessionLocal() as db:
            db.get(ConsumerMembership, fx["buyer_id"]).status = "suspended"
            db.get(MerchantStaffBinding, fx["host_binding_id"]).is_active = False
            db.commit()
        assert _verify_live_ws_access(fx["live_id"], fx["buyer_tok"], was_host=False) is not None
        assert _verify_live_ws_access(fx["live_id"], fx["host_tok"], was_host=True) is not None
    finally:
        get_settings.cache_clear()

"""Database integration tests for Phase 8 (M1): Mobile Merchant Miniapp Workbench.

Covers:
1. Consumer -> Merchant portal bind, enter, unbind, and strict JWT audience isolation
2. Mobile workbench overview KPIs accuracy (paid pickup orders, low-stock, on-sale)
3. Tiered real-time product quick-update (price decrease, <= +20% increase, > +20% block, status toggle)
4. Multi-spec product quick-update syncing parent min price, total stock, and inventory movement
5. Merchant QR/code pickup verification and cross-merchant IDOR protection
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.consumer_auth import create_consumer_token
from app.core.security import (
    TOKEN_AUDIENCE,
    create_access_token,
    create_platform_access_token,
    hash_password,
)
from app.db.session import SessionLocal
from app.main import app
from app.models.category import Category
from app.models.consumer_address import ConsumerAddress
from app.models.consumer_membership import ConsumerMembership
from app.models.inventory_movement import InventoryMovement
from app.models.live import LiveComment
from app.models.merchant import Merchant
from app.models.order import ConsumerOrder, MerchantOrder
from app.models.product import Product, ProductSpec
from app.models.product_review_event import ProductReviewEvent
from app.models.store import Store
from app.models.user import User

pytestmark = pytest.mark.skipif(
    os.environ.get("XIANLINJI_RUN_DB_TESTS") != "1",
    reason="Set XIANLINJI_RUN_DB_TESTS=1 to run PostgreSQL integration tests",
)

_OWNER_PASSWORD = "MerchantPass-2026!"


def _as_decimal(val) -> Decimal:
    return Decimal(str(val))


def _setup_fixture(*, with_merchant_b: bool = False):
    suffix = uuid.uuid4().hex[:8]
    now = datetime.now(timezone.utc)
    owner_a_email = f"p8ma_{suffix}@example.test"
    with SessionLocal() as db:
        admin = User(
            email=f"p8admin_{suffix}@example.test",
            nickname="P8平台管理员",
            password_hash=hash_password("AdminPass-2026!"),
            is_active=True,
            is_platform_admin=True,
        )
        owner_a = User(
            email=owner_a_email,
            nickname="P8商家A店主",
            password_hash=hash_password(_OWNER_PASSWORD),
            is_active=True,
        )
        consumer = User(
            wechat_openid=f"wx-p8c-{suffix}",
            nickname="P8微信店主",
            is_active=True,
        )
        users = [admin, owner_a, consumer]
        owner_b = None
        if with_merchant_b:
            owner_b = User(
                email=f"p8mb_{suffix}@example.test",
                nickname="P8商家B店主",
                password_hash=hash_password(_OWNER_PASSWORD),
                is_active=True,
            )
            users.append(owner_b)
        db.add_all(users)
        db.flush()

        merchant_a = Merchant(
            owner_user_id=owner_a.id,
            business_name=f"自戎生态农场A-{suffix}",
            status="approved",
            qualification_status="approved",
        )
        merchants = [merchant_a]
        merchant_b = None
        if with_merchant_b and owner_b is not None:
            merchant_b = Merchant(
                owner_user_id=owner_b.id,
                business_name=f"自戎生态农场B-{suffix}",
                status="approved",
                qualification_status="approved",
            )
            merchants.append(merchant_b)
        db.add_all(merchants)
        db.flush()

        store_a = Store(
            merchant_id=merchant_a.id,
            name=f"自戎A门店-{suffix}",
            slug=f"p8-store-a-{suffix}",
            status="active",
        )
        cat = Category(
            name=f"生态鲜品{suffix}",
            slug=f"p8-cat-{suffix}",
            sort_order=1,
            is_active=True,
        )
        items_to_add = [store_a, cat]
        store_b = None
        if with_merchant_b and merchant_b is not None:
            store_b = Store(
                merchant_id=merchant_b.id,
                name=f"自戎B门店-{suffix}",
                slug=f"p8-store-b-{suffix}",
                status="active",
            )
            items_to_add.append(store_b)
        db.add_all(items_to_add)
        db.flush()

        membership = ConsumerMembership(
            user_id=consumer.id,
            status="active",
            activated_at=now,
            expires_at=now + timedelta(days=365),
            invite_quota=5,
            invites_used=0,
        )
        prod_single = Product(
            store_id=store_a.id,
            category_id=cat.id,
            sku=f"P8-SINGLE-{suffix}",
            name="生态单规格鲜果礼盒",
            unit="箱",
            price=Decimal("100.00"),
            list_price=Decimal("120.00"),
            stock_quantity=10,
            origin_place="自贡贡井生态果园",
            status="on_sale",
            review_status="approved",
        )
        db.add_all([membership, prod_single])
        db.commit()

        admin_token, _ = create_platform_access_token(admin.id)
        merchant_a_token, _ = create_access_token(owner_a.id, merchant_a.id)
        consumer_token, _ = create_consumer_token(consumer.id)

        fx = {
            "suffix": suffix,
            "admin_headers": {"Authorization": f"Bearer {admin_token}"},
            "owner_a_id": owner_a.id,
            "owner_a_email": owner_a_email,
            "merchant_a_id": merchant_a.id,
            "merchant_a_headers": {"Authorization": f"Bearer {merchant_a_token}"},
            "store_a_id": store_a.id,
            "category_id": cat.id,
            "consumer_id": consumer.id,
            "consumer_headers": {"Authorization": f"Bearer {consumer_token}"},
            "prod_single_id": prod_single.id,
        }
        if with_merchant_b and merchant_b is not None and store_b is not None and owner_b is not None:
            merchant_b_token, _ = create_access_token(owner_b.id, merchant_b.id)
            fx.update(
                {
                    "owner_b_id": owner_b.id,
                    "merchant_b_id": merchant_b.id,
                    "merchant_b_headers": {"Authorization": f"Bearer {merchant_b_token}"},
                    "store_b_id": store_b.id,
                }
            )
        return fx


def _topup_wallet(client: TestClient, fx: dict, *, pay_cents: int, bonus_cents: int = 0) -> dict:
    r_tier = client.post(
        "/api/v1/platform/wallet/tiers",
        headers=fx["admin_headers"],
        json={
            "title": f"P8储值档-{fx['suffix']}-{pay_cents}-{bonus_cents}",
            "pay_cents": pay_cents,
            "bonus_cents": bonus_cents,
            "perk_note": "小程序商家端集成测试储值档",
            "sort_order": 1,
            "is_active": True,
        },
    )
    assert r_tier.status_code == 201, r_tier.text
    prev_topup = os.environ.get("WALLET_DEMO_TOPUP_ENABLED")
    os.environ["WALLET_DEMO_TOPUP_ENABLED"] = "true"
    get_settings.cache_clear()
    try:
        r_topup = client.post(
            "/api/v1/consumer/wallet/topup",
            headers=fx["consumer_headers"],
            json={"tier_id": r_tier.json()["id"]},
        )
    finally:
        if prev_topup is None:
            os.environ.pop("WALLET_DEMO_TOPUP_ENABLED", None)
        else:
            os.environ["WALLET_DEMO_TOPUP_ENABLED"] = prev_topup
        get_settings.cache_clear()
    assert r_topup.status_code == 201, r_topup.text
    return r_topup.json()


def _create_pickup_point(client: TestClient, fx: dict) -> dict:
    r_point = client.post(
        "/api/v1/platform/pickup-points",
        headers=fx["admin_headers"],
        json={
            "store_id": str(fx["store_a_id"]),
            "name": f"汇东自提点-{fx['suffix']}",
            "district": "自流井区",
            "address": "汇东丹桂大街 100 号冷柜",
            "pickup_hours": "每日 15:00-20:00",
            "contact_name": "张站长",
            "contact_phone": "13800138888",
            "note": "免费自提免运费",
            "sort_order": 1,
            "is_active": True,
        },
    )
    assert r_point.status_code == 201, r_point.text
    return r_point.json()


def _place_wallet_pickup_order(client: TestClient, fx: dict, *, point_id: str, product_id: str) -> dict:
    r_quote = client.post(
        "/api/v1/consumer/checkout/quote",
        headers=fx["consumer_headers"],
        json={
            "fulfillment_mode": "pickup",
            "pickup_point_id": point_id,
            "use_wallet": True,
            "items": [{"product_id": product_id, "quantity": 1}],
        },
    )
    assert r_quote.status_code == 200, r_quote.text
    quote = r_quote.json()
    assert _as_decimal(quote["cash_payable_amount"]) == Decimal("0.00")

    r_order = client.post(
        "/api/v1/consumer/orders",
        headers=fx["consumer_headers"],
        json={
            "client_request_id": str(uuid.uuid4()),
            "fulfillment_mode": "pickup",
            "pickup_point_id": point_id,
            "pickup_contact_name": "P8微信买家",
            "pickup_contact_phone": "13800138666",
            "use_wallet": True,
            "quote_token": quote["quote_token"],
            "items": [{"product_id": product_id, "quantity": 1}],
        },
    )
    assert r_order.status_code == 201, r_order.text
    order = r_order.json()
    assert order["status"] == "paid"
    assert order["payment_method"] == "wallet"
    assert order["pickup_code"] and order["pickup_code"].startswith("ZT-")
    return order


def test_consumer_merchant_portal_bind_enter_unbind_and_audience_isolation():
    fx = _setup_fixture()
    client = TestClient(app)

    # 1. Before binding: status is unlinked and /enter returns 404
    r_status0 = client.get("/api/v1/consumer/merchant-portal/status", headers=fx["consumer_headers"])
    assert r_status0.status_code == 200, r_status0.text
    s0 = r_status0.json()
    assert s0["linked"] is False
    assert s0["can_enter"] is False

    r_enter0 = client.post("/api/v1/consumer/merchant-portal/enter", headers=fx["consumer_headers"])
    assert r_enter0.status_code == 404, r_enter0.text

    # 2. Wrong password is rejected with 401
    r_bind_bad = client.post(
        "/api/v1/consumer/merchant-portal/bind",
        headers=fx["consumer_headers"],
        json={
            "email": fx["owner_a_email"],
            "password": "WrongPassword-999!",
            "bind_current_wechat": True,
        },
    )
    assert r_bind_bad.status_code == 401, r_bind_bad.text

    # 3. Valid credentials bind current WeChat consumer and issue isolated merchant_access JWT
    r_bind = client.post(
        "/api/v1/consumer/merchant-portal/bind",
        headers=fx["consumer_headers"],
        json={
            "email": fx["owner_a_email"],
            "password": _OWNER_PASSWORD,
            "bind_current_wechat": True,
        },
    )
    assert r_bind.status_code == 200, r_bind.text
    bound = r_bind.json()
    assert bound["token_type"] == "bearer"
    assert bound["merchant_id"] == str(fx["merchant_a_id"])
    assert bound["role"] == "owner"
    assert bound["bound"] is True
    bound_token = bound["access_token"]
    bound_headers = {"Authorization": f"Bearer {bound_token}"}

    claims = jwt.decode(bound_token, options={"verify_signature": False})
    assert claims.get("type") == "merchant_access"
    assert claims.get("aud") == TOKEN_AUDIENCE

    # 4. Strict audience isolation in both directions
    assert client.get("/api/v1/merchant/mobile/overview", headers=fx["consumer_headers"]).status_code == 401
    assert client.get("/api/v1/consumer/me", headers=bound_headers).status_code == 401

    r_ov = client.get("/api/v1/merchant/mobile/overview", headers=bound_headers)
    assert r_ov.status_code == 200, r_ov.text
    assert r_ov.json()["role"] == "owner"
    assert r_ov.json()["merchant_id"] == str(fx["merchant_a_id"])

    # 5. Status reflects bound state, and /enter exchanges without password
    r_status1 = client.get("/api/v1/consumer/merchant-portal/status", headers=fx["consumer_headers"])
    assert r_status1.status_code == 200, r_status1.text
    s1 = r_status1.json()
    assert s1["linked"] is True
    assert s1["can_enter"] is True
    assert s1["merchant_id"] == str(fx["merchant_a_id"])
    assert s1["role"] == "owner"

    r_enter1 = client.post("/api/v1/consumer/merchant-portal/enter", headers=fx["consumer_headers"])
    assert r_enter1.status_code == 200, r_enter1.text
    entered_headers = {"Authorization": f"Bearer {r_enter1.json()['access_token']}"}
    r_ov_entered = client.get("/api/v1/merchant/mobile/overview", headers=entered_headers)
    assert r_ov_entered.status_code == 200, r_ov_entered.text
    assert r_ov_entered.json()["role"] == "owner"

    # 6. Unbind immediately revokes access for the previously bound merchant JWT
    r_unbind = client.delete("/api/v1/consumer/merchant-portal/bind", headers=fx["consumer_headers"])
    assert r_unbind.status_code == 204, r_unbind.text

    assert client.get("/api/v1/merchant/mobile/overview", headers=bound_headers).status_code == 403

    r_status2 = client.get("/api/v1/consumer/merchant-portal/status", headers=fx["consumer_headers"])
    assert r_status2.status_code == 200, r_status2.text
    assert r_status2.json()["linked"] is False
    assert r_status2.json()["can_enter"] is False


def test_mobile_overview_kpis_accurate(monkeypatch):
    monkeypatch.setenv("PRIVATE_MEMBERSHIP_GATE_ENABLED", "true")
    monkeypatch.setenv("WECHAT_PAY_ENABLED", "false")
    get_settings.cache_clear()
    try:
        fx = _setup_fixture()
        client = TestClient(app)

        # Create 1 low-stock (stock=3) on-sale approved product on the same store
        with SessionLocal() as db:
            low_stock_prod = Product(
                store_id=fx["store_a_id"],
                category_id=fx["category_id"],
                sku=f"P8-LOW-{fx['suffix']}",
                name="低库存有机蔬菜篮",
                unit="篮",
                price=Decimal("58.00"),
                stock_quantity=3,
                status="on_sale",
                review_status="approved",
            )
            db.add(low_stock_prod)
            db.commit()

        # Place 1 paid local pickup order today (not yet verified)
        _topup_wallet(client, fx, pay_cents=20000)
        point = _create_pickup_point(client, fx)
        _place_wallet_pickup_order(client, fx, point_id=point["id"], product_id=str(fx["prod_single_id"]))

        r_ov = client.get("/api/v1/merchant/mobile/overview", headers=fx["merchant_a_headers"])
        assert r_ov.status_code == 200, r_ov.text
        kpis = r_ov.json()["kpis"]
        assert kpis["today_paid_orders"] >= 1
        assert kpis["pending_pickup"] >= 1
        assert kpis["low_stock_products"] >= 1
        assert kpis["on_sale_products"] >= 1
        assert _as_decimal(kpis["today_gmv_yuan"]) >= Decimal("100.00")
    finally:
        get_settings.cache_clear()


def test_quick_update_product_tiered_pricing_stock_and_status():
    fx = _setup_fixture()
    client = TestClient(app)
    pid = fx["prod_single_id"]

    # 1. Price decrease 100.00 -> 85.00 + stock 10 -> 6 applies immediately with audit logs
    r_down = client.patch(
        f"/api/v1/merchant/products/{pid}/quick-update",
        headers=fx["merchant_a_headers"],
        json={"price": "85.00", "stock_quantity": 6, "expected_stock_quantity": 10},
    )
    assert r_down.status_code == 200, r_down.text
    d1 = r_down.json()
    assert _as_decimal(d1["price"]) == Decimal("85.00")
    assert d1["stock_quantity"] == 6
    assert d1["review_status"] == "approved"
    assert d1["status"] == "on_sale"

    with SessionLocal() as db:
        movements = db.scalars(
            select(InventoryMovement).where(InventoryMovement.product_id == pid)
        ).all()
        assert len(movements) == 1
        assert movements[0].delta == -4
        assert movements[0].quantity_before == 10
        assert movements[0].quantity_after == 6

        events = db.scalars(
            select(ProductReviewEvent).where(ProductReviewEvent.product_id == pid)
        ).all()
        assert len(events) >= 1
        assert any(ev.action == "revised" for ev in events)

    # 2. Price increase within +20% (85.00 -> 100.00, <= 102.00) applies immediately
    r_up_ok = client.patch(
        f"/api/v1/merchant/products/{pid}/quick-update",
        headers=fx["merchant_a_headers"],
        json={"price": "100.00"},
    )
    assert r_up_ok.status_code == 200, r_up_ok.text
    assert _as_decimal(r_up_ok.json()["price"]) == Decimal("100.00")

    # 3. Price increase above +20% (100.00 -> 125.00, > 120.00) is rejected with 409
    r_up_block = client.patch(
        f"/api/v1/merchant/products/{pid}/quick-update",
        headers=fx["merchant_a_headers"],
        json={"price": "125.00"},
    )
    assert r_up_block.status_code == 409, r_up_block.text
    with SessionLocal() as db:
        prod = db.get(Product, pid)
        assert prod is not None and prod.price == Decimal("100.00")

    # 4. Quick unpublish & quick republish apply immediately
    r_off = client.patch(
        f"/api/v1/merchant/products/{pid}/quick-update",
        headers=fx["merchant_a_headers"],
        json={"status": "off_sale"},
    )
    assert r_off.status_code == 200, r_off.text
    assert r_off.json()["status"] == "off_sale"

    r_on = client.patch(
        f"/api/v1/merchant/products/{pid}/quick-update",
        headers=fx["merchant_a_headers"],
        json={"status": "on_sale"},
    )
    assert r_on.status_code == 200, r_on.text
    assert r_on.json()["status"] == "on_sale"


def test_quick_update_multi_spec_syncs_parent_price_and_stock():
    fx = _setup_fixture()
    client = TestClient(app)
    suffix = fx["suffix"]

    with SessionLocal() as db:
        prod_multi = Product(
            store_id=fx["store_a_id"],
            category_id=fx["category_id"],
            sku=f"P8-MULTI-{suffix}",
            name="生态多规格柑橘",
            unit="5斤装",
            price=Decimal("50.00"),
            list_price=Decimal("60.00"),
            stock_quantity=15,
            status="on_sale",
            review_status="approved",
        )
        db.add(prod_multi)
        db.flush()

        spec_a = ProductSpec(
            product_id=prod_multi.id,
            sku=f"P8-MA-{suffix}",
            label="5斤装",
            unit="5斤装",
            price=Decimal("50.00"),
            list_price=Decimal("60.00"),
            stock_quantity=10,
            sort_order=1,
            is_default=True,
            is_active=True,
        )
        spec_b = ProductSpec(
            product_id=prod_multi.id,
            sku=f"P8-MB-{suffix}",
            label="10斤礼盒",
            unit="10斤礼盒",
            price=Decimal("80.00"),
            list_price=Decimal("100.00"),
            stock_quantity=5,
            sort_order=2,
            is_default=False,
            is_active=True,
        )
        db.add_all([spec_a, spec_b])
        db.commit()
        pid = prod_multi.id
        spec_a_id = spec_a.id
        spec_b_id = spec_b.id

    # Update both specs simultaneously -> parent min price = 48.00, parent total stock = 8 + 12 = 20
    r_upd = client.patch(
        f"/api/v1/merchant/products/{pid}/quick-update",
        headers=fx["merchant_a_headers"],
        json={
            "specs": [
                {"spec_id": str(spec_a_id), "price": "55.00", "stock_quantity": 8, "expected_stock_quantity": 10},
                {"spec_id": str(spec_b_id), "price": "48.00", "stock_quantity": 12, "expected_stock_quantity": 5},
            ]
        },
    )
    assert r_upd.status_code == 200, r_upd.text
    updated = r_upd.json()
    assert _as_decimal(updated["price"]) == Decimal("48.00")
    assert updated["stock_quantity"] == 20

    with SessionLocal() as db:
        p = db.get(Product, pid)
        assert p is not None
        assert p.price == Decimal("48.00")
        assert p.stock_quantity == 20

        movements = db.scalars(
            select(InventoryMovement).where(InventoryMovement.product_id == pid)
        ).all()
        assert len(movements) == 1
        assert movements[0].delta == 5
        assert movements[0].quantity_before == 15
        assert movements[0].quantity_after == 20

    # Single spec price increase > +20% (48.00 -> 60.00, > 57.60) is rejected with 409
    r_spec_block = client.patch(
        f"/api/v1/merchant/products/{pid}/quick-update",
        headers=fx["merchant_a_headers"],
        json={"specs": [{"spec_id": str(spec_b_id), "price": "60.00"}]},
    )
    assert r_spec_block.status_code == 409, r_spec_block.text

    with SessionLocal() as db:
        sb = db.get(ProductSpec, spec_b_id)
        p = db.get(Product, pid)
        assert sb is not None and sb.price == Decimal("48.00")
        assert p is not None and p.price == Decimal("48.00")


def test_merchant_qr_pickup_verify_code_and_cross_merchant_idor(monkeypatch):
    monkeypatch.setenv("PRIVATE_MEMBERSHIP_GATE_ENABLED", "true")
    monkeypatch.setenv("WECHAT_PAY_ENABLED", "false")
    get_settings.cache_clear()
    try:
        fx = _setup_fixture(with_merchant_b=True)
        client = TestClient(app)

        _topup_wallet(client, fx, pay_cents=20000)
        point = _create_pickup_point(client, fx)
        order = _place_wallet_pickup_order(client, fx, point_id=point["id"], product_id=str(fx["prod_single_id"]))
        pickup_code = order["pickup_code"]
        order_id = uuid.UUID(order["id"])
        child_id = uuid.UUID(order["stores"][0]["id"])

        # 1. Cross-merchant IDOR: Merchant B cannot verify Merchant A's pickup code -> 404
        r_idor = client.post(
            "/api/v1/merchant/pickup/verify-code",
            headers=fx["merchant_b_headers"],
            json={"pickup_code": pickup_code},
        )
        assert r_idor.status_code == 404, r_idor.text

        with SessionLocal() as db:
            db_order = db.get(ConsumerOrder, order_id)
            db_child = db.get(MerchantOrder, child_id)
            assert db_order is not None and db_order.pickup_verified_at is None
            assert db_child is not None and db_child.status == "awaiting_fulfillment"

        # 2. Merchant A verifies successfully -> kind="order", child order completed
        r_ok = client.post(
            "/api/v1/merchant/pickup/verify-code",
            headers=fx["merchant_a_headers"],
            json={"pickup_code": pickup_code},
        )
        assert r_ok.status_code == 200, r_ok.text
        verified = r_ok.json()
        assert verified["kind"] == "order"
        assert verified["order_id"] == order["id"]
        assert verified["pickup_code"] == pickup_code
        assert verified["verified_at"] is not None

        with SessionLocal() as db:
            db_order = db.get(ConsumerOrder, order_id)
            db_child = db.get(MerchantOrder, child_id)
            assert db_order is not None and db_order.pickup_verified_at is not None
            assert db_child is not None and db_child.status == "completed"

        # 3. Duplicate verification returns 409
        r_dup = client.post(
            "/api/v1/merchant/pickup/verify-code",
            headers=fx["merchant_a_headers"],
            json={"pickup_code": pickup_code},
        )
        assert r_dup.status_code == 409, r_dup.text
    finally:
        get_settings.cache_clear()


def test_mobile_live_studio_lifecycle_and_overview():
    fx = _setup_fixture()
    client = TestClient(app)

    # Obtain merchant JWT via consumer -> merchant portal bind & enter
    r_bind = client.post(
        "/api/v1/consumer/merchant-portal/bind",
        headers=fx["consumer_headers"],
        json={
            "email": fx["owner_a_email"],
            "password": _OWNER_PASSWORD,
            "bind_current_wechat": True,
        },
    )
    assert r_bind.status_code == 200, r_bind.text

    r_enter = client.post(
        "/api/v1/consumer/merchant-portal/enter",
        headers=fx["consumer_headers"],
    )
    assert r_enter.status_code == 200, r_enter.text
    merchant_headers = {"Authorization": f"Bearer {r_enter.json()['access_token']}"}

    # 1. Initially overview has no active live session
    r_ov0 = client.get("/api/v1/merchant/mobile/overview", headers=merchant_headers)
    assert r_ov0.status_code == 200, r_ov0.text
    assert r_ov0.json()["active_live_session"] is None

    # 2. Create draft self-hosted live session with 1 approved on-sale product
    r_create = client.post(
        "/api/v1/merchant/live/sessions",
        headers=merchant_headers,
        json={
            "store_id": str(fx["store_a_id"]),
            "title": f"手机端产地直发专场-{fx['suffix']}",
            "description": "Phase M2 移动端开播与中控联调测试",
            "stream_mode": "self_hosted",
            "product_ids": [str(fx["prod_single_id"])],
        },
    )
    assert r_create.status_code == 201, r_create.text
    session_data = r_create.json()
    session_id = session_data["id"]
    assert session_data["status"] == "draft"
    assert session_data["stream_mode"] == "self_hosted"

    # 3. Start the session and verify overview reflects active live session
    r_start = client.post(
        f"/api/v1/merchant/live/sessions/{session_id}/start",
        headers=merchant_headers,
    )
    assert r_start.status_code == 200, r_start.text
    assert r_start.json()["status"] == "live"

    r_ov1 = client.get("/api/v1/merchant/mobile/overview", headers=merchant_headers)
    assert r_ov1.status_code == 200, r_ov1.text
    active = r_ov1.json()["active_live_session"]
    assert active is not None
    assert active["id"] == session_id
    assert active["status"] == "live"

    # 4. Verify room-state includes RTMP ingest config
    r_state = client.get(
        f"/api/v1/merchant/live/sessions/{session_id}/room-state",
        headers=merchant_headers,
    )
    assert r_state.status_code == 200, r_state.text
    stream_cfg = r_state.json()["stream_config"]
    assert stream_cfg["rtmp_url"]
    assert stream_cfg["rtmp_stream_key"]

    # 5. Switch featured product
    r_feat = client.post(
        f"/api/v1/merchant/live/sessions/{session_id}/featured-product",
        headers=merchant_headers,
        json={"product_id": str(fx["prod_single_id"])},
    )
    assert r_feat.status_code == 200, r_feat.text
    assert r_feat.json()["featured_product_id"] == str(fx["prod_single_id"])

    # 6. Post a pinned host comment, verify it appears, then delete it
    r_comment = client.post(
        f"/api/v1/merchant/live/sessions/{session_id}/comments",
        headers=merchant_headers,
        json={"content": "欢迎来到产地直播间，本场鲜果顺丰直发", "is_pinned": True},
    )
    assert r_comment.status_code == 201, r_comment.text
    comment_data = r_comment.json()
    comment_id = comment_data["id"]
    assert comment_data["is_pinned"] is True

    r_state_pinned = client.get(
        f"/api/v1/merchant/live/sessions/{session_id}/room-state",
        headers=merchant_headers,
    )
    assert r_state_pinned.status_code == 200, r_state_pinned.text
    assert r_state_pinned.json()["pinned_comment"] is not None
    assert r_state_pinned.json()["pinned_comment"]["id"] == comment_id

    r_del = client.delete(
        f"/api/v1/merchant/live/sessions/{session_id}/comments/{comment_id}",
        headers=merchant_headers,
    )
    assert r_del.status_code == 204, r_del.text

    with SessionLocal() as db:
        db_comment = db.get(LiveComment, uuid.UUID(comment_id))
        assert db_comment is not None
        assert db_comment.is_deleted is True
        assert db_comment.is_pinned is False

    # 7. End the session and verify overview returns to None
    r_end = client.post(
        f"/api/v1/merchant/live/sessions/{session_id}/end",
        headers=merchant_headers,
    )
    assert r_end.status_code == 200, r_end.text
    assert r_end.json()["status"] == "ended"

    r_ov2 = client.get("/api/v1/merchant/mobile/overview", headers=merchant_headers)
    assert r_ov2.status_code == 200, r_ov2.text
    assert r_ov2.json()["active_live_session"] is None


def test_mobile_after_sale_review_and_idor_guard(monkeypatch):
    monkeypatch.setenv("PRIVATE_MEMBERSHIP_GATE_ENABLED", "true")
    monkeypatch.setenv("WECHAT_PAY_ENABLED", "false")
    get_settings.cache_clear()
    try:
        fx = _setup_fixture(with_merchant_b=True)
        client = TestClient(app)

        with SessionLocal() as db:
            addr = ConsumerAddress(
                user_id=fx["consumer_id"],
                recipient_name="P8配送买家",
                recipient_phone="13800138777",
                province="四川省",
                city="自贡市",
                district="自流井区",
                detail="汇东丹桂大街 88 号院 1 栋",
                is_default=True,
            )
            db.add(addr)
            db.commit()
            address_id = str(addr.id)

        _topup_wallet(client, fx, pay_cents=20000)

        # 1. Consumer places a paid delivery order for Merchant A
        r_quote = client.post(
            "/api/v1/consumer/checkout/quote",
            headers=fx["consumer_headers"],
            json={
                "address_id": address_id,
                "fulfillment_mode": "delivery",
                "use_wallet": True,
                "items": [{"product_id": str(fx["prod_single_id"]), "quantity": 1}],
            },
        )
        assert r_quote.status_code == 200, r_quote.text
        quote = r_quote.json()
        assert _as_decimal(quote["cash_payable_amount"]) == Decimal("0.00")

        r_order = client.post(
            "/api/v1/consumer/orders",
            headers=fx["consumer_headers"],
            json={
                "client_request_id": str(uuid.uuid4()),
                "address_id": address_id,
                "fulfillment_mode": "delivery",
                "use_wallet": True,
                "quote_token": quote["quote_token"],
                "items": [{"product_id": str(fx["prod_single_id"]), "quantity": 1}],
            },
        )
        assert r_order.status_code == 201, r_order.text
        order = r_order.json()
        assert order["status"] == "paid"
        child_id = order["stores"][0]["id"]

        # 2. Consumer submits a refund_only after-sale request
        r_as = client.post(
            f"/api/v1/consumer/merchant-orders/{child_id}/after-sale",
            headers=fx["consumer_headers"],
            json={
                "kind": "refund_only",
                "reason": "收到的鲜果外箱破损，申请仅退款处理",
            },
        )
        assert r_as.status_code == 201, r_as.text
        ticket = r_as.json()
        ticket_id = ticket["id"]
        assert ticket["status"] == "requested"

        # 3. Merchant A overview counts after_sale_requested >= 1 and list includes the ticket
        r_ov1 = client.get("/api/v1/merchant/mobile/overview", headers=fx["merchant_a_headers"])
        assert r_ov1.status_code == 200, r_ov1.text
        assert r_ov1.json()["kpis"]["after_sale_requested"] >= 1

        r_list = client.get("/api/v1/merchant/after-sales", headers=fx["merchant_a_headers"])
        assert r_list.status_code == 200, r_list.text
        assert any(item["id"] == ticket_id for item in r_list.json()["items"])

        # 4. Cross-merchant IDOR guard: Merchant B gets 404 reviewing Merchant A's ticket
        r_idor = client.post(
            f"/api/v1/merchant/after-sales/{ticket_id}/review",
            headers=fx["merchant_b_headers"],
            json={
                "decision": "approved",
                "note": "越权审核测试备注信息",
            },
        )
        assert r_idor.status_code == 404, r_idor.text

        # 5. Merchant A approves refund_only -> status approved_pending_refund, overview drops to 0
        r_review = client.post(
            f"/api/v1/merchant/after-sales/{ticket_id}/review",
            headers=fx["merchant_a_headers"],
            json={
                "decision": "approved",
                "note": "手机端确认商品破损，同意仅退款",
            },
        )
        assert r_review.status_code == 200, r_review.text
        reviewed = r_review.json()
        assert reviewed["status"] == "approved_pending_refund"

        r_ov2 = client.get("/api/v1/merchant/mobile/overview", headers=fx["merchant_a_headers"])
        assert r_ov2.status_code == 200, r_ov2.text
        assert r_ov2.json()["kpis"]["after_sale_requested"] == 0
    finally:
        get_settings.cache_clear()

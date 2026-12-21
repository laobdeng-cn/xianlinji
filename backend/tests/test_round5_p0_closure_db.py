"""Round 5 P0 closure regression tests (NEW-P0-01 through NEW-P0-06 + real concurrent DB stock competition)."""

from __future__ import annotations

import os
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import enforce_production_safety, get_settings
from app.core.consumer_auth import create_consumer_token
from app.core.security import create_access_token, create_platform_access_token, hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.after_sales import AfterSaleRequest
from app.models.category import Category
from app.models.consumer_address import ConsumerAddress
from app.models.consumer_membership import ConsumerMembership
from app.models.merchant import Merchant, MerchantStaffBinding
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.phase5_p1 import ConsumerWalletAccount
from app.models.phase6_p2 import PickupPoint, PickupReservation
from app.models.product import Product, ProductSpec
from app.models.refund import RefundRecord
from app.models.store import Store
from app.models.user import User
from app.schemas.consumer import CreateOrderIn, OrderLineIn
from app.services.checkout import close_unpaid_order, create_order
from app.services.order_reconciliation import reconcile_shop_order

pytestmark = pytest.mark.skipif(
    os.environ.get("XIANLINJI_RUN_DB_TESTS") != "1",
    reason="Requires PostgreSQL + Redis (XIANLINJI_RUN_DB_TESTS=1)",
)


def _seed_r5_fixture():
    suffix = uuid.uuid4().hex[:8]
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        owner = User(email=f"r5-own-{suffix}@example.test", password_hash=hash_password("Pass1234!"), nickname="五轮店主", is_active=True)
        verifier = User(wechat_openid=f"wx-r5-ver-{suffix}", nickname="五轮核销员", is_active=True)
        buyer1 = User(wechat_openid=f"wx-r5-b1-{suffix}", nickname="五轮买家甲", is_active=True)
        buyer2 = User(wechat_openid=f"wx-r5-b2-{suffix}", nickname="五轮买家乙", is_active=True)
        admin = User(email=f"r5-adm-{suffix}@example.test", password_hash=hash_password("Pass1234!"), nickname="五轮审核", is_active=True, is_platform_admin=True)
        db.add_all([owner, verifier, buyer1, buyer2, admin])
        db.flush()

        for buyer in (buyer1, buyer2):
            db.add(ConsumerMembership(
                user_id=buyer.id, status="active", activated_at=now,
                expires_at=now + timedelta(days=365), invite_quota=5, invites_used=0,
            ))
            db.add(ConsumerWalletAccount(
                user_id=buyer.id, balance_cents=50000, principal_cents=40000, bonus_cents=10000,
            ))
            db.add(ConsumerAddress(
                user_id=buyer.id, recipient_name="张五轮", recipient_phone="13800138555",
                province="四川省", city="宜宾市", district="翠屏区", detail="长江北路88号3栋502", is_default=True,
            ))

        merchant = Merchant(
            owner_user_id=owner.id,
            business_name=f"五轮农场-{suffix}",
            status="approved",
            qualification_status="approved",
        )
        db.add(merchant)
        db.flush()
        db.add(MerchantStaffBinding(merchant_id=merchant.id, user_id=verifier.id, role="verifier", label="门店核销", is_active=True))

        store = Store(merchant_id=merchant.id, name=f"五轮直供店-{suffix}", slug=f"r5-store-{suffix}", status="active")
        cat = Category(name=f"五轮鲜果-{suffix}", slug=f"r5-cat-{suffix}", sort_order=1)
        db.add_all([store, cat])
        db.flush()

        prod = Product(
            store_id=store.id, category_id=cat.id, sku=f"R5-MULTI-{suffix}",
            name="五轮多规格草莓", unit="500g", price=Decimal("30.00"), list_price=Decimal("40.00"),
            stock_quantity=15, status="on_sale", review_status="approved",
        )
        single = Product(
            store_id=store.id, category_id=cat.id, sku=f"R5-SINGLE-{suffix}",
            name="五轮单规格脐橙", unit="5斤", price=Decimal("25.00"), list_price=Decimal("30.00"),
            stock_quantity=10, status="on_sale", review_status="approved",
        )
        db.add_all([prod, single])
        db.flush()

        spec_a = ProductSpec(
            product_id=prod.id, sku=f"R5-SPA-{suffix}", label="500g尝鲜装", unit="盒",
            price=Decimal("30.00"), stock_quantity=10, sort_order=1, is_default=True, is_active=True,
        )
        spec_b = ProductSpec(
            product_id=prod.id, sku=f"R5-SPB-{suffix}", label="1.5kg家庭装", unit="盒",
            price=Decimal("80.00"), stock_quantity=5, sort_order=2, is_default=False, is_active=True,
        )
        point = PickupPoint(
            store_id=store.id, name="翠屏自提中心", district="翠屏区", address="翠屏路10号",
            pickup_hours="09:00-19:00", contact_name="王站长", contact_phone="13900001111", is_active=True,
        )
        db.add_all([spec_a, spec_b, point])
        db.commit()

        b1_addr = db.scalar(select(ConsumerAddress.id).where(ConsumerAddress.user_id == buyer1.id))
        b2_addr = db.scalar(select(ConsumerAddress.id).where(ConsumerAddress.user_id == buyer2.id))
        return {
            "suffix": suffix,
            "owner_id": owner.id,
            "verifier_id": verifier.id,
            "buyer1_id": buyer1.id,
            "buyer2_id": buyer2.id,
            "b1_addr": b1_addr,
            "b2_addr": b2_addr,
            "admin_id": admin.id,
            "store_id": store.id,
            "prod_id": prod.id,
            "single_id": single.id,
            "spec_a_id": spec_a.id,
            "spec_b_id": spec_b.id,
            "point_id": point.id,
            "owner_h": {"Authorization": f"Bearer {create_access_token(owner.id, merchant.id)[0]}"},
            "ver_h": {"Authorization": f"Bearer {create_access_token(verifier.id, merchant.id)[0]}"},
            "b1_h": {"Authorization": f"Bearer {create_consumer_token(buyer1.id)[0]}"},
            "admin_h": {"Authorization": f"Bearer {create_platform_access_token(admin.id)[0]}"},
        }


def test_new_p0_01_mixed_payment_multi_partial_refund_reconciliation():
    """Mixed ¥100 order (¥60 WeChat + ¥40 Wallet): Refund #1 ¥60 WeChat, Refund #2 ¥40 Wallet -> reconciles cleanly to ¥100 refunded, ¥0 net."""
    fx = _seed_r5_fixture()
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        parent = ConsumerOrder(
            user_id=fx["buyer1_id"],
            client_request_id=uuid.uuid4(),
            request_fingerprint=f"r5-mix-{fx['suffix']}",
            status="paid",
            total_amount=Decimal("100.00"),
            wallet_applied_cents=4000,
            wallet_principal_cents=3000,
            wallet_bonus_cents=1000,
            wx_transaction_id=f"WX-R5-MIX-{fx['suffix']}",
            expires_at=now + timedelta(minutes=30),
            paid_at=now,
            recipient_name="张五轮",
            recipient_phone="13800138555",
            province="四川省",
            city="宜宾市",
            district="翠屏区",
            address_detail="长江北路88号3栋502",
        )
        db.add(parent)
        db.flush()
        child = MerchantOrder(
            consumer_order_id=parent.id,
            store_id=fx["store_id"],
            store_name_snapshot="五轮直供店",
            status="awaiting_fulfillment",
            subtotal_amount=Decimal("100.00"),
            delivery_fee=Decimal("0.00"),
        )
        db.add(child)
        db.flush()
        line = OrderItem(
            merchant_order_id=child.id,
            product_id=fx["single_id"],
            product_name_snapshot="五轮单规格脐橙",
            product_sku_snapshot=f"R5-SINGLE-{fx['suffix']}",
            unit_snapshot="5斤",
            unit_price=Decimal("25.00"),
            quantity=4,
            line_total=Decimal("100.00"),
        )
        db.add(line)
        db.flush()

        # Refund #1: ¥60 via WeChat (already succeeded)
        case1 = AfterSaleRequest(
            merchant_order_id=child.id,
            consumer_user_id=fx["buyer1_id"],
            kind="refund_only",
            status="approved_pending_refund",
            reason="部分破损1",
            requested_amount=Decimal("60.00"),
            reviewer_user_id=fx["owner_id"],
            reviewed_at=now,
        )
        # Refund #2: ¥40 remaining via Wallet (approved pending platform submit)
        case2 = AfterSaleRequest(
            merchant_order_id=child.id,
            consumer_user_id=fx["buyer1_id"],
            kind="refund_only",
            status="approved_pending_refund",
            reason="部分破损2",
            requested_amount=Decimal("40.00"),
            reviewer_user_id=fx["owner_id"],
            reviewed_at=now,
        )
        db.add_all([case1, case2])
        db.flush()

        rec1 = RefundRecord(
            after_sale_request_id=case1.id,
            consumer_order_id=parent.id,
            out_refund_no="XLJ" + case1.id.hex,
            original_transaction_id=parent.wx_transaction_id,
            wx_refund_id=f"WXRF-{case1.id.hex[:16]}",
            refund_cents=6000,
            total_cents=6000,
            wechat_refund_cents=6000,
            wallet_refund_cents=0,
            state="succeeded",
            requested_at=now,
            wx_accepted_at=now,
            verified_at=now,
        )
        db.add(rec1)
        db.commit()
        case2_id = str(case2.id)
        child_id = child.id
        parent_id = parent.id

    client = TestClient(app)
    # Submit Refund #2 through platform endpoint -> automatically settles remaining ¥40 to wallet
    r_sub = client.post(f"/api/v1/platform/refunds/{case2_id}/submit", headers=fx["admin_h"])
    assert r_sub.status_code == 200, r_sub.text

    with SessionLocal() as db:
        parent = db.get(ConsumerOrder, parent_id)
        child = db.get(MerchantOrder, child_id)
        lines = db.scalars(select(OrderItem).where(OrderItem.merchant_order_id == child_id)).all()
        rec = reconcile_shop_order(db, parent, child, lines)
        assert rec["needs_review"] is False, rec
        assert rec["refunded_cents"] == 10000
        assert rec["wechat_refunded_cents"] == 6000
        assert rec["wallet_refunded_cents"] == 4000
        assert rec["wallet_principal_refunded_cents"] == 3000
        assert rec["wallet_bonus_refunded_cents"] == 1000
        assert rec["net_cents"] == 0


def test_new_p0_02_platform_two_step_pickup_verification_and_expiry():
    """Platform pickup verification requires preview + explicit confirm_offline_payment=True and rejects expired reservations."""
    fx = _seed_r5_fixture()
    client = TestClient(app)

    r_create = client.post(
        "/api/v1/consumer/pickup-reservations",
        headers=fx["b1_h"],
        json={
            "pickup_point_id": str(fx["point_id"]),
            "product_id": str(fx["prod_id"]),
            "product_spec_id": str(fx["spec_a_id"]),
            "quantity": 2,
            "contact_name": "张五轮",
            "contact_phone": "13800138555",
        },
    )
    assert r_create.status_code == 201, r_create.text
    res_id = r_create.json()["id"]
    pickup_code = r_create.json()["pickup_code"]

    # Step 1: Preview does not mutate status and clearly flags offline payment collection
    r_prev = client.post(
        "/api/v1/platform/pickup-preview-code",
        headers=fx["admin_h"],
        json={"pickup_code": pickup_code},
    )
    assert r_prev.status_code == 200, r_prev.text
    prev = r_prev.json()
    assert prev["kind"] == "reservation"
    assert prev["is_paid_online"] is False
    assert prev["requires_offline_payment_confirm"] is True
    assert prev["total_amount"] == "60.00"

    # Step 2a: Direct verify without confirm_offline_payment=True MUST fail with 409 on both endpoints
    assert client.post(
        f"/api/v1/platform/pickup-reservations/{res_id}/verify",
        headers=fx["admin_h"],
    ).status_code == 409
    assert client.post(
        "/api/v1/platform/pickup-verify-code",
        headers=fx["admin_h"],
        json={"pickup_code": pickup_code},
    ).status_code == 409

    # Step 2b: Explicit confirmation succeeds
    r_ok = client.post(
        "/api/v1/platform/pickup-verify-code",
        headers=fx["admin_h"],
        json={"pickup_code": pickup_code, "confirm_offline_payment": True},
    )
    assert r_ok.status_code == 200, r_ok.text
    assert r_ok.json()["offline_payment_confirmed"] is True

    # Expired reservation cannot be previewed or verified even with confirm_offline_payment=True
    with SessionLocal() as db:
        expired_res = PickupReservation(
            user_id=fx["buyer1_id"],
            pickup_point_id=fx["point_id"],
            product_id=fx["single_id"],
            product_name_snapshot="过期预约测试",
            unit_price_cents=2500,
            quantity=1,
            total_cents=2500,
            pickup_code=f"ZT-EXP{fx['suffix'][:4].upper()}",
            pickup_date=date.today(),
            expires_at=datetime.now(timezone.utc) - timedelta(minutes=5),
            contact_name="张五轮",
            contact_phone="13800138555",
            status="reserved",
        )
        db.add(expired_res)
        db.commit()
        exp_code = expired_res.pickup_code
        exp_id = str(expired_res.id)

    assert client.post(
        "/api/v1/platform/pickup-preview-code",
        headers=fx["admin_h"],
        json={"pickup_code": exp_code},
    ).status_code == 409
    assert client.post(
        f"/api/v1/platform/pickup-reservations/{exp_id}/verify",
        headers=fx["admin_h"],
        json={"confirm_offline_payment": True},
    ).status_code == 409


def test_new_p0_03_disabled_sku_close_order_delete_guard_and_version_check():
    """Disabled SKU restores its own ledger stock on close_unpaid_order without inflating active parent stock; referenced SKU cannot be physically deleted; absolute stock writes require expected_stock_quantity."""
    fx = _seed_r5_fixture()
    client = TestClient(app)

    # 1. Absolute stock write without expected_stock_quantity is rejected (422)
    r_no_ver = client.post(
        f"/api/v1/merchant/products/{fx['single_id']}/quick-update",
        headers=fx["owner_h"],
        json={"stock_quantity": 20},
    )
    assert r_no_ver.status_code == 422

    # 2. Buyer creates unpaid order for 3 units of spec_a (spec_a: 10->7, spec_b: 5, parent: 15->12)
    with SessionLocal() as db:
        order = create_order(
            db,
            fx["buyer1_id"],
            CreateOrderIn(
                client_request_id=uuid.uuid4(),
                address_id=fx["b1_addr"],
                items=[OrderLineIn(product_id=fx["prod_id"], spec_id=fx["spec_a_id"], quantity=3)],
            ),
        )
        db.commit()
        order_id = order.id

    # 3. Referenced SKU spec_a cannot be physically deleted (409)
    r_del = client.delete(
        f"/api/v1/merchant/products/{fx['prod_id']}/specs/{fx['spec_a_id']}",
        headers=fx["owner_h"],
    )
    assert r_del.status_code == 409

    # 4. Owner disables spec_a -> parent sellable stock becomes 5 (spec_b only)
    r_dis = client.patch(
        f"/api/v1/merchant/products/{fx['prod_id']}/specs/{fx['spec_a_id']}",
        headers=fx["owner_h"],
        json={"is_active": False},
    )
    assert r_dis.status_code == 200, r_dis.text

    with SessionLocal() as db:
        p_mid = db.get(Product, fx["prod_id"])
        assert p_mid.stock_quantity == 5

        # 5. Unpaid order is cancelled -> spec_a ledger restores 7->10, but parent sellable stock MUST remain 5!
        ord_row = db.scalar(select(ConsumerOrder).where(ConsumerOrder.id == order_id).with_for_update())
        assert close_unpaid_order(db, ord_row, expired=False) is True
        db.commit()

    with SessionLocal() as db:
        p_after = db.get(Product, fx["prod_id"])
        sa_after = db.get(ProductSpec, fx["spec_a_id"])
        sb_after = db.get(ProductSpec, fx["spec_b_id"])
        assert sa_after.stock_quantity == 10
        assert sb_after.stock_quantity == 5
        assert p_after.stock_quantity == 5


def test_new_p0_03_real_concurrent_dual_transaction_last_sku_stock():
    """Two real concurrent PostgreSQL transactions compete for the last 1 unit of a SKU: exactly 1 succeeds, 1 fails, stock ends at 0."""
    fx = _seed_r5_fixture()
    with SessionLocal() as db:
        sb = db.get(ProductSpec, fx["spec_b_id"])
        sb.stock_quantity = 1
        sa = db.get(ProductSpec, fx["spec_a_id"])
        sa.stock_quantity = 0
        p = db.get(Product, fx["prod_id"])
        p.stock_quantity = 1
        db.commit()

    barrier = threading.Barrier(2)

    def attempt_buy(buyer_id: uuid.UUID, addr_id: uuid.UUID) -> str:
        with SessionLocal() as db:
            barrier.wait(timeout=5)
            try:
                create_order(
                    db,
                    buyer_id,
                    CreateOrderIn(
                        client_request_id=uuid.uuid4(),
                        address_id=addr_id,
                        items=[OrderLineIn(product_id=fx["prod_id"], spec_id=fx["spec_b_id"], quantity=1)],
                    ),
                )
                db.commit()
                return "ok"
            except Exception:
                db.rollback()
                return "rejected"

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(attempt_buy, fx["buyer1_id"], fx["b1_addr"])
        f2 = pool.submit(attempt_buy, fx["buyer2_id"], fx["b2_addr"])
        outcomes = sorted([f1.result(), f2.result()])

    assert outcomes == ["ok", "rejected"]
    with SessionLocal() as db:
        sb = db.get(ProductSpec, fx["spec_b_id"])
        p = db.get(Product, fx["prod_id"])
        assert sb.stock_quantity == 0
        assert p.stock_quantity == 0


def test_new_p0_04_production_startup_safety_guard(monkeypatch):
    """Production startup guard rejects misconfigured gate/demo/subscription flags and passes when hardened."""
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("PRIVATE_MEMBERSHIP_GATE_ENABLED", "false")
    monkeypatch.setenv("WALLET_DEMO_TOPUP_ENABLED", "false")
    monkeypatch.setenv("SOCIAL_GIFT_ENABLED", "false")
    monkeypatch.setenv("SUBSCRIPTION_BOX_ENABLED", "false")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="PRIVATE_MEMBERSHIP_GATE_ENABLED"):
            enforce_production_safety()

        monkeypatch.setenv("PRIVATE_MEMBERSHIP_GATE_ENABLED", "true")
        monkeypatch.setenv("SUBSCRIPTION_BOX_ENABLED", "true")
        get_settings.cache_clear()
        with pytest.raises(RuntimeError, match="SUBSCRIPTION_BOX_ENABLED"):
            enforce_production_safety()

        monkeypatch.setenv("SUBSCRIPTION_BOX_ENABLED", "false")
        monkeypatch.setenv("CONSUMER_DEV_AUTH_ENABLED", "false")
        monkeypatch.setenv("AFFILIATE_MANUAL_PAYOUT_ENABLED", "false")
        monkeypatch.setenv("AFFILIATE_SANDBOX_PAYOUT_ENABLED", "false")
        monkeypatch.setenv("XIANLINJI_PREPROD_SIMULATED", "0")
        get_settings.cache_clear()
        enforce_production_safety()  # passes cleanly

        client = TestClient(app)
        feat = client.get("/api/v1/storefront/features").json()
        assert feat["wallet_topup_enabled"] is False
        assert feat["subscription_box_enabled"] is False
    finally:
        get_settings.cache_clear()


def test_new_p0_05_verifier_least_privilege_pii_masking():
    """Verifier role cannot view full delivery street address/phone and cannot ship delivery orders; owner sees full details."""
    fx = _seed_r5_fixture()
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        parent = ConsumerOrder(
            user_id=fx["buyer1_id"],
            client_request_id=uuid.uuid4(),
            request_fingerprint=f"r5-pii-{fx['suffix']}",
            status="paid",
            fulfillment_mode="delivery",
            total_amount=Decimal("25.00"),
            wx_transaction_id=f"WX-R5-PII-{fx['suffix']}",
            expires_at=now + timedelta(minutes=30),
            paid_at=now,
            recipient_name="张五轮",
            recipient_phone="13800138555",
            province="四川省",
            city="宜宾市",
            district="翠屏区",
            address_detail="长江北路88号3栋502",
            buyer_note="放门卫处",
        )
        db.add(parent)
        db.flush()
        child = MerchantOrder(
            consumer_order_id=parent.id,
            store_id=fx["store_id"],
            store_name_snapshot="五轮直供店",
            status="awaiting_fulfillment",
            subtotal_amount=Decimal("25.00"),
            delivery_fee=Decimal("0.00"),
        )
        db.add(child)
        db.commit()
        child_id = str(child.id)

    client = TestClient(app)

    # Overview capabilities reflect least privilege
    r_ov = client.get("/api/v1/merchant/mobile/overview", headers=fx["ver_h"])
    assert r_ov.status_code == 200
    caps = r_ov.json()["capabilities"]
    assert caps["verify_pickup"] is True
    assert caps["view_buyer_pii"] is False
    assert caps["ship_orders"] is False

    # Verifier order detail masks phone & hides full street address and buyer_note
    r_ver = client.get(f"/api/v1/merchant/orders/{child_id}", headers=fx["ver_h"])
    assert r_ver.status_code == 200, r_ver.text
    ver_rec = r_ver.json()["recipient"]
    assert ver_rec["phone"] == "138****8555"
    assert "长江北路88号3栋502" not in (ver_rec["address"] or "")
    assert ver_rec["buyer_note"] is None

    # Verifier cannot ship delivery orders (403)
    r_ship_ver = client.post(
        f"/api/v1/merchant/orders/{child_id}/ship",
        headers=fx["ver_h"],
        json={"carrier": "顺丰速运", "tracking_number": "SF1234567890"},
    )
    assert r_ship_ver.status_code == 403

    # Owner still sees full unmasked address & phone
    r_own = client.get(f"/api/v1/merchant/orders/{child_id}", headers=fx["owner_h"])
    assert r_own.status_code == 200
    own_rec = r_own.json()["recipient"]
    assert own_rec["phone"] == "13800138555"
    assert "长江北路88号3栋502" in own_rec["address"]
    assert own_rec["buyer_note"] == "放门卫处"

"""Database integration tests for Phase 7: Stored-value wallet checkout, refunds, and direct local free pickup point checkout & unified verification."""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.consumer_auth import create_consumer_token
from app.core.security import create_access_token, create_platform_access_token, hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.category import Category
from app.models.consumer_address import ConsumerAddress
from app.models.consumer_membership import ConsumerMembership
from app.models.delivery import DeliveryRule
from app.models.merchant import Merchant
from app.models.order import ConsumerOrder, MerchantOrder
from app.models.phase5_p1 import ConsumerWalletAccount, ConsumerWalletLedger
from app.models.product import Product
from app.models.refund import RefundRecord
from app.models.store import Store
from app.models.user import User

pytestmark = pytest.mark.skipif(
    os.environ.get("XIANLINJI_RUN_DB_TESTS") != "1",
    reason="Set XIANLINJI_RUN_DB_TESTS=1 to run PostgreSQL integration tests",
)


def _setup_fixture(*, product_price: Decimal = Decimal("100.00"), stock_quantity: int = 20, with_delivery_fee: Decimal | None = None):
    suffix = uuid.uuid4().hex[:8]
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        admin = User(
            email=f"p7a_{suffix}@example.test",
            nickname="P7平台管理员",
            password_hash=hash_password("TestPass-2026!"),
            is_active=True,
            is_platform_admin=True,
        )
        merchant_user = User(
            email=f"p7m_{suffix}@example.test",
            nickname="P7商家",
            password_hash=hash_password("TestPass-2026!"),
            is_active=True,
        )
        member = User(
            wechat_openid=f"wx-p7m-{suffix}",
            nickname="周储值",
            is_active=True,
        )
        db.add_all([admin, merchant_user, member])
        db.flush()

        merchant = Merchant(
            owner_user_id=merchant_user.id,
            business_name=f"自戎生态庄园{suffix}",
            status="approved",
            qualification_status="approved",
        )
        db.add(merchant)
        db.flush()

        store = Store(
            merchant_id=merchant.id,
            name=f"自戎贡耕旗舰店{suffix}",
            slug=f"p7-store-{suffix}",
            status="active",
        )
        cat = Category(
            name=f"生态鲜品{suffix}",
            slug=f"p7-cat-{suffix}",
            sort_order=1,
            is_active=True,
        )
        db.add_all([store, cat])
        db.flush()

        if with_delivery_fee is not None:
            db.add(
                DeliveryRule(
                    store_id=store.id,
                    enabled=True,
                    province="四川省",
                    city="自贡市",
                    districts=["自流井区"],
                    fee=with_delivery_fee,
                    free_shipping_threshold=None,
                    express_enabled=False,
                    express_fee=Decimal("0.00"),
                )
            )

        product = Product(
            store_id=store.id,
            category_id=cat.id,
            sku=f"P7-SKU-{suffix}",
            name="生态土鸡蛋鲜采礼盒",
            unit="盒",
            price=product_price,
            list_price=product_price + Decimal("20.00"),
            stock_quantity=stock_quantity,
            origin_place="自贡生态散养基地",
            status="on_sale",
            review_status="approved",
        )
        address = ConsumerAddress(
            user_id=member.id,
            recipient_name="周储值",
            recipient_phone="13800138666",
            province="四川省",
            city="自贡市",
            district="自流井区",
            detail="汇东丹桂大街 66 号院 2 栋 1 单元",
            is_default=True,
        )
        membership = ConsumerMembership(
            user_id=member.id,
            status="active",
            activated_at=now,
            expires_at=now + timedelta(days=365),
            invite_quota=5,
            invites_used=0,
        )
        db.add_all([product, address, membership])
        db.commit()

        admin_token, _ = create_platform_access_token(admin.id)
        merchant_token, _ = create_access_token(merchant_user.id, merchant.id)
        member_token, _ = create_consumer_token(member.id)
        return {
            "suffix": suffix,
            "admin_headers": {"Authorization": f"Bearer {admin_token}"},
            "merchant_headers": {"Authorization": f"Bearer {merchant_token}"},
            "member_id": member.id,
            "member_headers": {"Authorization": f"Bearer {member_token}"},
            "merchant_id": merchant.id,
            "store_id": store.id,
            "product_id": product.id,
            "address_id": address.id,
        }


def _topup_wallet(client: TestClient, fx: dict, *, pay_cents: int, bonus_cents: int) -> dict:
    r_tier = client.post(
        "/api/v1/platform/wallet/tiers",
        headers=fx["admin_headers"],
        json={
            "title": f"测试储值档-{fx['suffix']}-{pay_cents}-{bonus_cents}",
            "pay_cents": pay_cents,
            "bonus_cents": bonus_cents,
            "perk_note": "储值支付联调测试档位",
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
            headers=fx["member_headers"],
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


def _create_pickup_point(client: TestClient, fx: dict, *, name: str = "汇东丹桂自提站") -> dict:
    r_point = client.post(
        "/api/v1/platform/pickup-points",
        headers=fx["admin_headers"],
        json={
            "store_id": str(fx["store_id"]),
            "name": f"{name}-{fx['suffix']}",
            "district": "自流井区",
            "address": "汇东丹桂大街 88 号院内 1 号冷柜",
            "pickup_hours": "每日 16:00-20:00",
            "contact_name": "林站长",
            "contact_phone": "13800138999",
            "note": "免费自提免运费",
            "sort_order": 1,
            "is_active": True,
        },
    )
    assert r_point.status_code == 201, r_point.text
    return r_point.json()


def _as_decimal(val) -> Decimal:
    return Decimal(str(val))


def test_full_wallet_checkout_and_reconciliation(monkeypatch):
    monkeypatch.setenv("PRIVATE_MEMBERSHIP_GATE_ENABLED", "true")
    monkeypatch.setenv("WECHAT_PAY_ENABLED", "false")
    get_settings.cache_clear()
    try:
        fx = _setup_fixture(product_price=Decimal("100.00"), stock_quantity=10)
        client = TestClient(app)

        # Top up with principal (¥200) + bonus (¥20) = ¥220 (22000 cents)
        _topup_wallet(client, fx, pay_cents=20000, bonus_cents=2000)

        # 1. Quote with use_wallet=True
        r_quote = client.post(
            "/api/v1/consumer/checkout/quote",
            headers=fx["member_headers"],
            json={
                "address_id": str(fx["address_id"]),
                "fulfillment_mode": "delivery",
                "use_wallet": True,
                "items": [{"product_id": str(fx["product_id"]), "quantity": 1}],
            },
        )
        assert r_quote.status_code == 200, r_quote.text
        quote = r_quote.json()
        assert quote["wallet_balance_cents"] == 22000
        assert quote["wallet_applied_cents"] == 10000
        assert _as_decimal(quote["cash_payable_amount"]) == Decimal("0.00")
        assert quote["quote_token"]

        # 2. Place order with quote_token -> paid immediately via wallet
        r_order = client.post(
            "/api/v1/consumer/orders",
            headers=fx["member_headers"],
            json={
                "client_request_id": str(uuid.uuid4()),
                "address_id": str(fx["address_id"]),
                "fulfillment_mode": "delivery",
                "use_wallet": True,
                "quote_token": quote["quote_token"],
                "items": [{"product_id": str(fx["product_id"]), "quantity": 1}],
            },
        )
        assert r_order.status_code == 201, r_order.text
        order = r_order.json()
        assert order["status"] == "paid"
        assert order["payment_method"] == "wallet"
        assert order["wallet_applied_cents"] == 10000
        assert _as_decimal(order["cash_payable_amount"]) == Decimal("0.00")
        assert order["paid_at"] is not None
        assert len(order["stores"]) == 1
        child = order["stores"][0]
        assert child["status"] == "awaiting_fulfillment"

        # 3. Wallet balance deducted accurately & kind='consume' ledger created
        with SessionLocal() as db:
            acct = db.get(ConsumerWalletAccount, fx["member_id"])
            assert acct is not None
            assert acct.principal_cents == 10000
            assert acct.bonus_cents == 2000
            assert acct.balance_cents == 12000

            consume_rows = db.scalars(
                select(ConsumerWalletLedger).where(
                    ConsumerWalletLedger.user_id == fx["member_id"],
                    ConsumerWalletLedger.kind == "consume",
                    ConsumerWalletLedger.reference_id == order["id"],
                )
            ).all()
            assert len(consume_rows) == 1
            assert consume_rows[0].delta_cents == -10000
            assert consume_rows[0].balance_after_cents == 12000

        # 4. Merchant order detail reconciliation.needs_review == False
        r_detail = client.get(
            f"/api/v1/merchant/orders/{child['id']}",
            headers=fx["merchant_headers"],
        )
        assert r_detail.status_code == 200, r_detail.text
        detail = r_detail.json()
        assert detail["status"] == "awaiting_fulfillment"
        assert detail["payment_method"] == "wallet"
        assert detail["wallet_applied_cents"] == 10000
        rec = detail["reconciliation"]
        assert rec["needs_review"] is False
        assert rec["charged_cents"] == 10000
        assert rec["paid_cents"] == 10000
        assert rec["net_cents"] == 10000
    finally:
        get_settings.cache_clear()


def test_partial_wallet_cancel_restores_exact_principal_and_bonus(monkeypatch):
    monkeypatch.setenv("PRIVATE_MEMBERSHIP_GATE_ENABLED", "true")
    monkeypatch.setenv("WECHAT_PAY_ENABLED", "false")
    get_settings.cache_clear()
    try:
        fx = _setup_fixture(product_price=Decimal("100.00"), stock_quantity=10)
        client = TestClient(app)

        # Wallet total ¥70 (principal ¥50 + bonus ¥20) < order total ¥100
        _topup_wallet(client, fx, pay_cents=5000, bonus_cents=2000)

        r_quote = client.post(
            "/api/v1/consumer/checkout/quote",
            headers=fx["member_headers"],
            json={
                "address_id": str(fx["address_id"]),
                "fulfillment_mode": "delivery",
                "use_wallet": True,
                "items": [{"product_id": str(fx["product_id"]), "quantity": 1}],
            },
        )
        assert r_quote.status_code == 200, r_quote.text
        quote = r_quote.json()
        assert quote["wallet_balance_cents"] == 7000
        assert quote["wallet_applied_cents"] == 7000
        assert _as_decimal(quote["cash_payable_amount"]) == Decimal("30.00")

        r_order = client.post(
            "/api/v1/consumer/orders",
            headers=fx["member_headers"],
            json={
                "client_request_id": str(uuid.uuid4()),
                "address_id": str(fx["address_id"]),
                "fulfillment_mode": "delivery",
                "use_wallet": True,
                "quote_token": quote["quote_token"],
                "items": [{"product_id": str(fx["product_id"]), "quantity": 1}],
            },
        )
        assert r_order.status_code == 201, r_order.text
        order = r_order.json()
        assert order["status"] == "pending_payment"
        assert order["wallet_applied_cents"] == 7000
        assert _as_decimal(order["cash_payable_amount"]) > Decimal("0.00")
        assert _as_decimal(order["cash_payable_amount"]) == Decimal("30.00")

        with SessionLocal() as db:
            acct = db.get(ConsumerWalletAccount, fx["member_id"])
            assert acct is not None
            assert acct.principal_cents == 0
            assert acct.bonus_cents == 0
            assert acct.balance_cents == 0

            ord_row = db.get(ConsumerOrder, uuid.UUID(order["id"]))
            assert ord_row is not None
            assert ord_row.wallet_principal_cents == 5000
            assert ord_row.wallet_bonus_cents == 2000

        # Cancel order -> exact principal & bonus restored + kind='refund' ledger
        r_cancel = client.post(
            f"/api/v1/consumer/orders/{order['id']}/cancel",
            headers=fx["member_headers"],
        )
        assert r_cancel.status_code == 200, r_cancel.text
        assert r_cancel.json()["status"] == "cancelled"

        with SessionLocal() as db:
            acct = db.get(ConsumerWalletAccount, fx["member_id"])
            assert acct is not None
            assert acct.principal_cents == 5000
            assert acct.bonus_cents == 2000
            assert acct.balance_cents == 7000

            refund_rows = db.scalars(
                select(ConsumerWalletLedger).where(
                    ConsumerWalletLedger.user_id == fx["member_id"],
                    ConsumerWalletLedger.kind == "refund",
                    ConsumerWalletLedger.reference_id == order["id"],
                )
            ).all()
            assert len(refund_rows) == 1
            assert refund_rows[0].delta_cents == 7000
            assert refund_rows[0].balance_after_cents == 7000

        # Repeat cancel is idempotent and does not refund twice
        r_cancel_dup = client.post(
            f"/api/v1/consumer/orders/{order['id']}/cancel",
            headers=fx["member_headers"],
        )
        assert r_cancel_dup.status_code == 200, r_cancel_dup.text
        assert r_cancel_dup.json()["status"] == "cancelled"

        with SessionLocal() as db:
            acct = db.get(ConsumerWalletAccount, fx["member_id"])
            assert acct is not None
            assert acct.principal_cents == 5000
            assert acct.bonus_cents == 2000
            assert acct.balance_cents == 7000

            refund_rows = db.scalars(
                select(ConsumerWalletLedger).where(
                    ConsumerWalletLedger.user_id == fx["member_id"],
                    ConsumerWalletLedger.kind == "refund",
                    ConsumerWalletLedger.reference_id == order["id"],
                )
            ).all()
            assert len(refund_rows) == 1
    finally:
        get_settings.cache_clear()


def test_wallet_paid_order_after_sale_refund_settles_to_wallet(monkeypatch):
    monkeypatch.setenv("PRIVATE_MEMBERSHIP_GATE_ENABLED", "true")
    monkeypatch.setenv("WECHAT_PAY_ENABLED", "false")
    monkeypatch.delenv("WECHAT_PAY_REFUND_NOTIFY_URL", raising=False)
    get_settings.cache_clear()
    try:
        fx = _setup_fixture(product_price=Decimal("88.00"), stock_quantity=10)
        client = TestClient(app)

        # Principal ¥100 + bonus ¥10 = ¥110
        _topup_wallet(client, fx, pay_cents=10000, bonus_cents=1000)

        r_quote = client.post(
            "/api/v1/consumer/checkout/quote",
            headers=fx["member_headers"],
            json={
                "address_id": str(fx["address_id"]),
                "fulfillment_mode": "delivery",
                "use_wallet": True,
                "items": [{"product_id": str(fx["product_id"]), "quantity": 1}],
            },
        )
        assert r_quote.status_code == 200, r_quote.text
        r_order = client.post(
            "/api/v1/consumer/orders",
            headers=fx["member_headers"],
            json={
                "client_request_id": str(uuid.uuid4()),
                "address_id": str(fx["address_id"]),
                "fulfillment_mode": "delivery",
                "use_wallet": True,
                "quote_token": r_quote.json()["quote_token"],
                "items": [{"product_id": str(fx["product_id"]), "quantity": 1}],
            },
        )
        assert r_order.status_code == 201, r_order.text
        order = r_order.json()
        assert order["status"] == "paid"
        assert order["payment_method"] == "wallet"
        child_id = order["stores"][0]["id"]

        # 1. Consumer creates whole-order refund-only after-sale request
        r_as = client.post(
            f"/api/v1/consumer/merchant-orders/{child_id}/after-sale",
            headers=fx["member_headers"],
            json={
                "reason": "临时计划有变未发货，申请全额原路退回储值余额",
                "kind": "refund_only",
            },
        )
        assert r_as.status_code == 201, r_as.text
        req_id = r_as.json()["id"]
        assert r_as.json()["status"] == "requested"

        # 2. Merchant approves after-sale
        r_review = client.post(
            f"/api/v1/merchant/after-sales/{req_id}/review",
            headers=fx["merchant_headers"],
            json={
                "decision": "approved",
                "note": "尚未发货，同意全额原路退款",
            },
        )
        assert r_review.status_code == 200, r_review.text
        assert r_review.json()["status"] == "approved_pending_refund"

        # 3. Platform submits refund without any WeChat Pay credentials
        r_submit = client.post(
            f"/api/v1/platform/refunds/{req_id}/submit",
            headers=fx["admin_headers"],
        )
        assert r_submit.status_code == 200, r_submit.text
        refund = r_submit.json()["refund"]
        assert refund["status"] == "succeeded"
        assert refund["funds_settled"] is True
        assert refund["amount"] == "88.00"
        assert refund["verified_at"] is not None

        with SessionLocal() as db:
            rec = db.get(RefundRecord, uuid.UUID(refund["id"]))
            assert rec is not None
            assert rec.state == "succeeded"
            assert rec.verified_at is not None

            acct = db.get(ConsumerWalletAccount, fx["member_id"])
            assert acct is not None
            assert acct.principal_cents == 10000
            assert acct.bonus_cents == 1000
            assert acct.balance_cents == 11000

            refund_rows = db.scalars(
                select(ConsumerWalletLedger).where(
                    ConsumerWalletLedger.user_id == fx["member_id"],
                    ConsumerWalletLedger.kind == "refund",
                    ConsumerWalletLedger.reference_id == req_id,
                )
            ).all()
            assert len(refund_rows) == 1
            assert refund_rows[0].delta_cents == 8800
            assert refund_rows[0].balance_after_cents == 11000

        # 4. Repeat submit is idempotent and returns original refund record
        r_submit_dup = client.post(
            f"/api/v1/platform/refunds/{req_id}/submit",
            headers=fx["admin_headers"],
        )
        assert r_submit_dup.status_code == 200, r_submit_dup.text
        dup_refund = r_submit_dup.json()["refund"]
        assert dup_refund["id"] == refund["id"]
        assert dup_refund["status"] == "succeeded"
        assert dup_refund["funds_settled"] is True

        with SessionLocal() as db:
            acct = db.get(ConsumerWalletAccount, fx["member_id"])
            assert acct is not None
            assert acct.balance_cents == 11000
            refund_rows = db.scalars(
                select(ConsumerWalletLedger).where(
                    ConsumerWalletLedger.user_id == fx["member_id"],
                    ConsumerWalletLedger.kind == "refund",
                    ConsumerWalletLedger.reference_id == req_id,
                )
            ).all()
            assert len(refund_rows) == 1
    finally:
        get_settings.cache_clear()


def test_pickup_checkout_zero_delivery_fee_and_unified_verify(monkeypatch):
    monkeypatch.setenv("PRIVATE_MEMBERSHIP_GATE_ENABLED", "true")
    monkeypatch.setenv("WECHAT_PAY_ENABLED", "false")
    get_settings.cache_clear()
    try:
        # Store has local delivery fee = ¥8.00
        fx = _setup_fixture(
            product_price=Decimal("60.00"),
            stock_quantity=10,
            with_delivery_fee=Decimal("8.00"),
        )
        client = TestClient(app)

        _topup_wallet(client, fx, pay_cents=20000, bonus_cents=0)
        point = _create_pickup_point(client, fx)

        # Confirm the ¥8.00 delivery fee rule is active for regular delivery quote
        r_deliv_quote = client.post(
            "/api/v1/consumer/checkout/quote?include_delivery_issues=true",
            headers=fx["member_headers"],
            json={
                "address_id": str(fx["address_id"]),
                "fulfillment_mode": "delivery",
                "items": [{"product_id": str(fx["product_id"]), "quantity": 1}],
            },
        )
        assert r_deliv_quote.status_code == 200, r_deliv_quote.text
        assert _as_decimal(r_deliv_quote.json()["stores"][0]["delivery_fee"]) == Decimal("8.00")

        # 1. Pickup checkout quote WITHOUT address_id -> delivery_fee == 0.00, mode == 'pickup'
        r_quote1 = client.post(
            "/api/v1/consumer/checkout/quote",
            headers=fx["member_headers"],
            json={
                "fulfillment_mode": "pickup",
                "pickup_point_id": point["id"],
                "use_wallet": True,
                "items": [{"product_id": str(fx["product_id"]), "quantity": 1}],
            },
        )
        assert r_quote1.status_code == 200, r_quote1.text
        q1 = r_quote1.json()
        assert q1["fulfillment_mode"] == "pickup"
        assert _as_decimal(q1["delivery_amount"]) == Decimal("0.00")
        assert q1["stores"][0]["mode"] == "pickup"
        assert _as_decimal(q1["stores"][0]["delivery_fee"]) == Decimal("0.00")
        assert q1["wallet_applied_cents"] == 6000
        assert _as_decimal(q1["cash_payable_amount"]) == Decimal("0.00")
        assert q1["pickup_point"]["id"] == point["id"]

        # Place order 1 (no address_id) -> paid immediately with ZT- code
        r_ord1 = client.post(
            "/api/v1/consumer/orders",
            headers=fx["member_headers"],
            json={
                "client_request_id": str(uuid.uuid4()),
                "fulfillment_mode": "pickup",
                "pickup_point_id": point["id"],
                "pickup_contact_name": "周储值",
                "pickup_contact_phone": "13800138666",
                "use_wallet": True,
                "quote_token": q1["quote_token"],
                "items": [{"product_id": str(fx["product_id"]), "quantity": 1}],
            },
        )
        assert r_ord1.status_code == 201, r_ord1.text
        ord1 = r_ord1.json()
        assert ord1["status"] == "paid"
        assert ord1["payment_method"] == "wallet"
        assert ord1["fulfillment_mode"] == "pickup"
        assert ord1["pickup_code"] and ord1["pickup_code"].startswith("ZT-")
        assert _as_decimal(ord1["stores"][0]["delivery_fee"]) == Decimal("0.00")
        child1_id = ord1["stores"][0]["id"]

        # 2. Platform pickup-orders list includes order 1
        r_list = client.get("/api/v1/platform/pickup-orders", headers=fx["admin_headers"])
        assert r_list.status_code == 200, r_list.text
        matched = [row for row in r_list.json()["items"] if row["id"] == ord1["id"]]
        assert len(matched) == 1
        assert matched[0]["pickup_code"] == ord1["pickup_code"]

        # 3. Platform unified verify-code succeeds -> child completed, pickup_verified_at set
        r_verify = client.post(
            "/api/v1/platform/pickup-verify-code",
            headers=fx["admin_headers"],
            json={"pickup_code": ord1["pickup_code"]},
        )
        assert r_verify.status_code == 200, r_verify.text
        verified = r_verify.json()
        assert verified["kind"] == "order"
        assert verified["order_id"] == ord1["id"]
        assert verified["pickup_code"] == ord1["pickup_code"]
        assert verified["verified_at"] is not None

        with SessionLocal() as db:
            db_ord1 = db.get(ConsumerOrder, uuid.UUID(ord1["id"]))
            db_child1 = db.get(MerchantOrder, uuid.UUID(child1_id))
            assert db_ord1 is not None and db_ord1.pickup_verified_at is not None
            assert db_child1 is not None and db_child1.status == "completed"

        # Repeat verify returns 409
        r_verify_dup = client.post(
            "/api/v1/platform/pickup-verify-code",
            headers=fx["admin_headers"],
            json={"pickup_code": ord1["pickup_code"]},
        )
        assert r_verify_dup.status_code == 409, r_verify_dup.text

        # 4. Second pickup order for merchant-side verify-pickup (wrong code -> 409, right code -> completed)
        r_quote2 = client.post(
            "/api/v1/consumer/checkout/quote",
            headers=fx["member_headers"],
            json={
                "fulfillment_mode": "pickup",
                "pickup_point_id": point["id"],
                "use_wallet": True,
                "items": [{"product_id": str(fx["product_id"]), "quantity": 1}],
            },
        )
        assert r_quote2.status_code == 200, r_quote2.text
        r_ord2 = client.post(
            "/api/v1/consumer/orders",
            headers=fx["member_headers"],
            json={
                "client_request_id": str(uuid.uuid4()),
                "fulfillment_mode": "pickup",
                "pickup_point_id": point["id"],
                "use_wallet": True,
                "quote_token": r_quote2.json()["quote_token"],
                "items": [{"product_id": str(fx["product_id"]), "quantity": 1}],
            },
        )
        assert r_ord2.status_code == 201, r_ord2.text
        ord2 = r_ord2.json()
        assert ord2["status"] == "paid"
        assert ord2["pickup_code"] and ord2["pickup_code"].startswith("ZT-")
        child2_id = ord2["stores"][0]["id"]

        r_wrong = client.post(
            f"/api/v1/merchant/orders/{child2_id}/verify-pickup",
            headers=fx["merchant_headers"],
            json={"pickup_code": "ZT-WRONG1"},
        )
        assert r_wrong.status_code == 409, r_wrong.text

        r_m_verify = client.post(
            f"/api/v1/merchant/orders/{child2_id}/verify-pickup",
            headers=fx["merchant_headers"],
            json={"pickup_code": ord2["pickup_code"]},
        )
        assert r_m_verify.status_code == 200, r_m_verify.text
        m_verified = r_m_verify.json()
        assert m_verified["status"] == "completed"
        assert m_verified["pickup_verified_at"] is not None
    finally:
        get_settings.cache_clear()


def test_wallet_checkout_idempotency_and_no_overdraft(monkeypatch):
    monkeypatch.setenv("PRIVATE_MEMBERSHIP_GATE_ENABLED", "true")
    monkeypatch.setenv("WECHAT_PAY_ENABLED", "false")
    get_settings.cache_clear()
    try:
        fx = _setup_fixture(product_price=Decimal("100.00"), stock_quantity=10)
        client = TestClient(app)

        # Balance is exactly enough for 1 order (principal ¥80 + bonus ¥20 = ¥100)
        _topup_wallet(client, fx, pay_cents=8000, bonus_cents=2000)

        r_q1 = client.post(
            "/api/v1/consumer/checkout/quote",
            headers=fx["member_headers"],
            json={
                "address_id": str(fx["address_id"]),
                "fulfillment_mode": "delivery",
                "use_wallet": True,
                "items": [{"product_id": str(fx["product_id"]), "quantity": 1}],
            },
        )
        assert r_q1.status_code == 200, r_q1.text
        q1 = r_q1.json()
        assert q1["wallet_applied_cents"] == 10000
        assert _as_decimal(q1["cash_payable_amount"]) == Decimal("0.00")

        req_id_1 = str(uuid.uuid4())
        payload_1 = {
            "client_request_id": req_id_1,
            "address_id": str(fx["address_id"]),
            "fulfillment_mode": "delivery",
            "use_wallet": True,
            "quote_token": q1["quote_token"],
            "items": [{"product_id": str(fx["product_id"]), "quantity": 1}],
        }

        # 1. First order succeeds and consumes full balance
        r_ord1 = client.post("/api/v1/consumer/orders", headers=fx["member_headers"], json=payload_1)
        assert r_ord1.status_code == 201, r_ord1.text
        ord1 = r_ord1.json()
        assert ord1["status"] == "paid"
        assert ord1["wallet_applied_cents"] == 10000
        assert ord1["payment_method"] == "wallet"

        # 2. Replay same client_request_id -> returns same order, no duplicate deduction
        r_replay = client.post("/api/v1/consumer/orders", headers=fx["member_headers"], json=payload_1)
        assert r_replay.status_code == 201, r_replay.text
        replayed = r_replay.json()
        assert replayed["id"] == ord1["id"]
        assert replayed["status"] == "paid"
        assert replayed["wallet_applied_cents"] == 10000

        # 3. Second distinct client_request_id with use_wallet=True -> wallet_applied_cents == 0, pending_payment
        r_q2 = client.post(
            "/api/v1/consumer/checkout/quote",
            headers=fx["member_headers"],
            json={
                "address_id": str(fx["address_id"]),
                "fulfillment_mode": "delivery",
                "use_wallet": True,
                "items": [{"product_id": str(fx["product_id"]), "quantity": 1}],
            },
        )
        assert r_q2.status_code == 200, r_q2.text
        q2 = r_q2.json()
        assert q2["wallet_balance_cents"] == 0
        assert q2["wallet_applied_cents"] == 0
        assert _as_decimal(q2["cash_payable_amount"]) == Decimal("100.00")

        req_id_2 = str(uuid.uuid4())
        r_ord2 = client.post(
            "/api/v1/consumer/orders",
            headers=fx["member_headers"],
            json={
                "client_request_id": req_id_2,
                "address_id": str(fx["address_id"]),
                "fulfillment_mode": "delivery",
                "use_wallet": True,
                "quote_token": q2["quote_token"],
                "items": [{"product_id": str(fx["product_id"]), "quantity": 1}],
            },
        )
        assert r_ord2.status_code == 201, r_ord2.text
        ord2 = r_ord2.json()
        assert ord2["id"] != ord1["id"]
        assert ord2["status"] == "pending_payment"
        assert ord2["wallet_applied_cents"] == 0
        assert _as_decimal(ord2["cash_payable_amount"]) == Decimal("100.00")
        assert ord2["payment_method"] is None

        # 4. Verify wallet balance is never negative and only 1 consume ledger row exists
        with SessionLocal() as db:
            acct = db.get(ConsumerWalletAccount, fx["member_id"])
            assert acct is not None
            assert acct.balance_cents == 0
            assert acct.principal_cents == 0
            assert acct.bonus_cents == 0

            consume_rows = db.scalars(
                select(ConsumerWalletLedger).where(
                    ConsumerWalletLedger.user_id == fx["member_id"],
                    ConsumerWalletLedger.kind == "consume",
                )
            ).all()
            assert len(consume_rows) == 1
            assert consume_rows[0].reference_id == ord1["id"]
            assert consume_rows[0].delta_cents == -10000
    finally:
        get_settings.cache_clear()

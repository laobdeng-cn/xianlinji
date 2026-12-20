"""Round 1 P0 redline regression tests (P0-01, P0-02, P0-04, P0-05)."""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.consumer_auth import create_consumer_token
from app.core.security import create_access_token, create_platform_access_token, hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.after_sales import AfterSaleRequest
from app.models.category import Category
from app.models.consumer_address import ConsumerAddress
from app.models.consumer_membership import ConsumerMembership
from app.models.merchant import Merchant
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.phase5_p1 import ConsumerWalletAccount
from app.models.product import Product, ProductSpec
from app.models.refund import RefundRecord
from app.models.store import Store
from app.models.user import User
from app.services.order_reconciliation import reconcile_shop_order
from app.services.refund_flow import apply_refund_evidence

pytestmark = pytest.mark.skipif(
    os.environ.get("XIANLINJI_RUN_DB_TESTS") != "1",
    reason="Requires PostgreSQL + Redis (XIANLINJI_RUN_DB_TESTS=1)",
)


def _seed_round1_fixture():
    suffix = uuid.uuid4().hex[:8]
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        owner = User(
            email=f"r1-own-{suffix}@example.test",
            password_hash=hash_password("Pass1234!"),
            nickname="一轮店主",
            is_active=True,
        )
        buyer = User(
            wechat_openid=f"wx-r1-buyer-{suffix}",
            nickname="一轮会员",
            is_active=True,
        )
        admin = User(
            email=f"r1-adm-{suffix}@example.test",
            password_hash=hash_password("Pass1234!"),
            nickname="一轮审核员",
            is_active=True,
            is_platform_admin=True,
        )
        db.add_all([owner, buyer, admin])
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
        db.add(
            ConsumerWalletAccount(
                user_id=buyer.id,
                balance_cents=20000,
                principal_cents=15000,
                bonus_cents=5000,
            )
        )
        addr = ConsumerAddress(
            user_id=buyer.id,
            recipient_name="赵一轮",
            recipient_phone="13800138900",
            province="四川省",
            city="宜宾市",
            district="翠屏区",
            detail="人民路 18 号",
            is_default=True,
        )
        merchant = Merchant(
            owner_user_id=owner.id,
            business_name=f"一轮农场-{suffix}",
            status="approved",
            qualification_status="approved",
        )
        db.add_all([addr, merchant])
        db.flush()

        store = Store(
            merchant_id=merchant.id,
            name=f"一轮门店-{suffix}",
            slug=f"r1-st-{suffix}",
            status="active",
        )
        cat = Category(name=f"一轮分类-{suffix}", slug=f"r1-cat-{suffix}", sort_order=1)
        db.add_all([store, cat])
        db.flush()

        single_prod = Product(
            store_id=store.id,
            category_id=cat.id,
            sku=f"R1-S-{suffix}",
            name=f"单规竹笋-{suffix}",
            price=Decimal("50.00"),
            unit="斤",
            stock_quantity=100,
            status="on_sale",
            review_status="approved",
        )
        multi_prod = Product(
            store_id=store.id,
            category_id=cat.id,
            sku=f"R1-M-{suffix}",
            name=f"多规礼茶-{suffix}",
            price=Decimal("80.00"),
            unit="罐",
            stock_quantity=100,
            status="on_sale",
            review_status="approved",
        )
        db.add_all([single_prod, multi_prod])
        db.flush()

        spec_a = ProductSpec(
            product_id=multi_prod.id,
            label="500g装",
            sku=f"R1-MA-{suffix}",
            unit="罐",
            price=Decimal("80.00"),
            stock_quantity=50,
            is_default=True,
            is_active=True,
        )
        spec_b = ProductSpec(
            product_id=multi_prod.id,
            label="1kg装",
            sku=f"R1-MB-{suffix}",
            unit="盒",
            price=Decimal("150.00"),
            stock_quantity=50,
            is_default=False,
            is_active=True,
        )
        db.add_all([spec_a, spec_b])
        db.commit()

        return {
            "owner_id": owner.id,
            "buyer_id": buyer.id,
            "admin_id": admin.id,
            "addr_id": addr.id,
            "merchant_id": merchant.id,
            "store_id": store.id,
            "single_id": single_prod.id,
            "multi_id": multi_prod.id,
            "spec_a_id": spec_a.id,
            "spec_b_id": spec_b.id,
            "owner_h": {"Authorization": f"Bearer {create_access_token(owner.id, merchant.id)[0]}"},
            "buyer_h": {"Authorization": f"Bearer {create_consumer_token(buyer.id)[0]}"},
            "admin_h": {"Authorization": f"Bearer {create_platform_access_token(admin.id)[0]}"},
        }


def test_p0_01_quick_update_price_only_and_concurrent_stock_guard():
    fx = _seed_round1_fixture()
    client = TestClient(app)

    # Simulate concurrent consumer purchase dropping single_prod stock 100 -> 80
    with SessionLocal() as db:
        p = db.get(Product, fx["single_id"])
        p.stock_quantity = 80
        sa = db.get(ProductSpec, fx["spec_a_id"])
        sa.stock_quantity = 40
        mp = db.get(Product, fx["multi_id"])
        mp.stock_quantity = 90
        db.commit()

    # 1. Price-only quick update MUST NOT overwrite concurrent stock (remains 80)
    r1 = client.post(
        f"/api/v1/merchant/products/{fx['single_id']}/quick-update",
        headers=fx["owner_h"],
        json={"price": "48.00", "reason": "仅改价"},
    )
    assert r1.status_code == 200, r1.text
    assert r1.json()["stock_quantity"] == 80
    assert Decimal(str(r1.json()["price"])) == Decimal("48.00")

    # 2. Stale absolute stock write with expected_stock_quantity=100 MUST fail with 409
    r2 = client.post(
        f"/api/v1/merchant/products/{fx['single_id']}/quick-update",
        headers=fx["owner_h"],
        json={"stock_quantity": 95, "expected_stock_quantity": 100, "reason": "旧快照覆盖"},
    )
    assert r2.status_code == 409, r2.text
    with SessionLocal() as db:
        assert db.get(Product, fx["single_id"]).stock_quantity == 80

    # 3. Incremental delta adjusts relative to live stock (80 - 5 = 75)
    r3 = client.post(
        f"/api/v1/merchant/products/{fx['single_id']}/quick-update",
        headers=fx["owner_h"],
        json={"stock_delta": -5, "reason": "线下挑拣损耗"},
    )
    assert r3.status_code == 200, r3.text
    assert r3.json()["stock_quantity"] == 75

    # 4. Multi-spec: stale expected_stock_quantity=50 rejected; price-only keeps live stock 40; delta works
    r4 = client.post(
        f"/api/v1/merchant/products/{fx['multi_id']}/quick-update",
        headers=fx["owner_h"],
        json={"specs": [{"spec_id": str(fx["spec_a_id"]), "stock_quantity": 45, "expected_stock_quantity": 50}]},
    )
    assert r4.status_code == 409, r4.text

    r5 = client.post(
        f"/api/v1/merchant/products/{fx['multi_id']}/quick-update",
        headers=fx["owner_h"],
        json={"specs": [{"spec_id": str(fx["spec_a_id"]), "price": "78.00"}]},
    )
    assert r5.status_code == 200, r5.text
    assert r5.json()["stock_quantity"] == 90

    r6 = client.post(
        f"/api/v1/merchant/products/{fx['multi_id']}/quick-update",
        headers=fx["owner_h"],
        json={"specs": [{"spec_id": str(fx["spec_a_id"]), "stock_delta": 5}]},
    )
    assert r6.status_code == 200, r6.text
    assert r6.json()["stock_quantity"] == 95
    with SessionLocal() as db:
        assert db.get(ProductSpec, fx["spec_a_id"]).stock_quantity == 45


def test_p0_02_multi_spec_single_source_of_truth_inventory_and_cards():
    fx = _seed_round1_fixture()
    client = TestClient(app)

    # 1. PC inventory adjustment without spec_id on multi-spec product MUST fail with 409
    r_no_spec = client.post(
        f"/api/v1/merchant/products/{fx['multi_id']}/inventory",
        headers=fx["owner_h"],
        json={"request_id": str(uuid.uuid4()), "delta": -10, "reason": "尝试改父库存"},
    )
    assert r_no_spec.status_code == 409, r_no_spec.text

    # 2. PC inventory adjustment WITH spec_id updates spec AND syncs parent stock (50->40, total 100->90)
    r_with_spec = client.post(
        f"/api/v1/merchant/products/{fx['multi_id']}/inventory",
        headers=fx["owner_h"],
        json={"request_id": str(uuid.uuid4()), "spec_id": str(fx["spec_a_id"]), "delta": -10, "reason": "规格出库测试"},
    )
    assert r_with_spec.status_code == 201, r_with_spec.text
    assert r_with_spec.json()["quantity_after"] == 90
    with SessionLocal() as db:
        assert db.get(ProductSpec, fx["spec_a_id"]).stock_quantity == 40
        assert db.get(ProductSpec, fx["spec_b_id"]).stock_quantity == 50
        assert db.get(Product, fx["multi_id"]).stock_quantity == 90

    # 3. Corporate redemption card batch on multi-spec product without product_spec_id MUST fail with 409
    r_card_bad = client.post(
        "/api/v1/platform/redemption-cards/batch",
        headers=fx["admin_h"],
        json={"batch_name": "多规未选批次", "product_id": str(fx["multi_id"]), "quantity": 1, "count": 1, "expires_days": 30},
    )
    assert r_card_bad.status_code == 409, r_card_bad.text

    # 4. Corporate card batch WITH product_spec_id deducts that spec and keeps parent synced (40->39, total 90->89)
    r_card_ok = client.post(
        "/api/v1/platform/redemption-cards/batch",
        headers=fx["admin_h"],
        json={
            "batch_name": "多规合规批次",
            "product_id": str(fx["multi_id"]),
            "product_spec_id": str(fx["spec_a_id"]),
            "quantity": 1,
            "count": 1,
            "expires_days": 30,
        },
    )
    assert r_card_ok.status_code == 201, r_card_ok.text
    code = r_card_ok.json()["items"][0]["card_code"]

    r_redeem = client.post(
        f"/api/v1/consumer/redemption-cards/{code}/redeem",
        headers=fx["buyer_h"],
        json={"recipient_name": "收礼人", "recipient_phone": "13800138111", "recipient_address": "宜宾翠屏区示范路 1 号"},
    )
    assert r_redeem.status_code == 200, r_redeem.text
    with SessionLocal() as db:
        assert db.get(ProductSpec, fx["spec_a_id"]).stock_quantity == 39
        assert db.get(Product, fx["multi_id"]).stock_quantity == 89


def test_p0_04_mixed_payment_refund_breakdown_and_reconciliation_analytics():
    fx = _seed_round1_fixture()
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        # Order total ¥100 = ¥60 WeChat + ¥40 Wallet (¥30 principal + ¥10 bonus)
        order = ConsumerOrder(
            user_id=fx["buyer_id"],
            client_request_id=uuid.uuid4(),
            request_fingerprint=uuid.uuid4().hex,
            status="paid",
            fulfillment_mode="delivery",
            recipient_name="赵一轮",
            recipient_phone="13800138900",
            province="四川省",
            city="宜宾市",
            district="翠屏区",
            address_detail="人民路 18 号",
            total_amount=Decimal("100.00"),
            wallet_applied_cents=4000,
            wallet_principal_cents=3000,
            wallet_bonus_cents=1000,
            wallet_refunded_cents=0,
            wx_transaction_id=f"WX-R1-{uuid.uuid4().hex[:10]}",
            expires_at=now + timedelta(minutes=15),
            payment_initiated_at=now - timedelta(minutes=5),
            paid_at=now - timedelta(minutes=4),
        )
        db.add(order)
        db.flush()
        child = MerchantOrder(
            consumer_order_id=order.id,
            store_id=fx["store_id"],
            store_name_snapshot="一轮门店",
            status="awaiting_fulfillment",
            subtotal_amount=Decimal("100.00"),
            delivery_fee=Decimal("0.00"),
        )
        db.add(child)
        db.flush()
        item = OrderItem(
            merchant_order_id=child.id,
            product_id=fx["single_id"],
            product_name_snapshot="单规竹笋",
            product_sku_snapshot="R1-S",
            unit_snapshot="斤",
            unit_price=Decimal("50.00"),
            quantity=2,
            line_total=Decimal("100.00"),
        )
        db.add(item)
        claim = AfterSaleRequest(
            merchant_order_id=child.id,
            consumer_user_id=fx["buyer_id"],
            status="approved_pending_refund",
            kind="refund_only",
            reason="混合支付整单退款对账验证",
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
            refund_cents=6000,
            total_cents=6000,
            wechat_refund_cents=6000,
            wallet_refund_cents=4000,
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
                "refund_id": f"50001{uuid.uuid4().hex[:12]}",
                "out_refund_no": rec.out_refund_no,
                "transaction_id": order.wx_transaction_id,
                "out_trade_no": order.id.hex,
                "amount": {"refund": 6000, "total": 6000, "currency": "CNY"},
            },
            source="query",
        )
        assert ok is True
        db.commit()
        db.refresh(rec)

        assert rec.wechat_refund_cents == 6000
        assert rec.wallet_refund_cents == 4000
        assert rec.wallet_principal_refund_cents == 3000
        assert rec.wallet_bonus_refund_cents == 1000

        recon = reconcile_shop_order(db, order, child, [item])
        assert recon["paid_cents"] == 10000
        assert recon["refunded_cents"] == 10000
        assert recon["wechat_refunded_cents"] == 6000
        assert recon["wallet_refunded_cents"] == 4000
        assert recon["wallet_principal_refunded_cents"] == 3000
        assert recon["wallet_bonus_refunded_cents"] == 1000
        assert recon["net_cents"] == 0
        assert recon["needs_review"] is False
        order_id = str(order.id)

    client = TestClient(app)
    r_con = client.get(f"/api/v1/consumer/orders/{order_id}", headers=fx["buyer_h"])
    assert r_con.status_code == 200
    con_data = r_con.json()
    assert Decimal(str(con_data["refund_amount"])) == Decimal("100.00")
    ref_dto = con_data["stores"][0]["after_sales"][0]["refund"]
    assert ref_dto["amount"] == "100.00"
    assert ref_dto["wechat_refund_amount"] == "60.00"
    assert ref_dto["wallet_refund_amount"] == "40.00"

    r_ins = client.get(
        f"/api/v1/platform/analytics/insights?store_id={fx['store_id']}",
        headers=fx["admin_h"],
    )
    assert r_ins.status_code == 200, r_ins.text
    ins = r_ins.json()
    assert Decimal(ins["cash_flow"]["verified_gmv"]) == Decimal("100.00")
    assert Decimal(ins["cash_flow"]["verified_refunds"]) == Decimal("100.00")
    assert Decimal(ins["cash_flow"]["net_verified_flow"]) == Decimal("0.00")
    assert Decimal(ins["stores"]["items"][0]["verified_refunds"]) == Decimal("100.00")
    assert Decimal(ins["stores"]["items"][0]["net_flow"]) == Decimal("0.00")


def test_p0_05_wallet_checkout_requires_valid_quote_and_blocks_stale_price(monkeypatch):
    fx = _seed_round1_fixture()
    monkeypatch.setenv("PRIVATE_MEMBERSHIP_GATE_ENABLED", "true")
    get_settings.cache_clear()
    client = TestClient(app)
    try:
        # 1. Wallet checkout WITHOUT quote_token MUST be rejected with 409 (no deduction, no stock hold)
        r_no_quote = client.post(
            "/api/v1/consumer/orders",
            headers=fx["buyer_h"],
            json={
                "client_request_id": str(uuid.uuid4()),
                "address_id": str(fx["addr_id"]),
                "use_wallet": True,
                "items": [{"product_id": str(fx["single_id"]), "quantity": 1}],
            },
        )
        assert r_no_quote.status_code == 409, r_no_quote.text
        with SessionLocal() as db:
            assert db.get(Product, fx["single_id"]).stock_quantity == 100
            acct = db.query(ConsumerWalletAccount).filter_by(user_id=fx["buyer_id"]).one()
            assert acct.balance_cents == 20000

        # 2. Obtain quote, mutate product price, then submit with stale quote -> MUST be rejected with 409
        r_q1 = client.post(
            "/api/v1/consumer/checkout/quote",
            headers=fx["buyer_h"],
            json={
                "address_id": str(fx["addr_id"]),
                "use_wallet": True,
                "items": [{"product_id": str(fx["single_id"]), "quantity": 1}],
            },
        )
        assert r_q1.status_code == 200, r_q1.text
        stale_token = r_q1.json()["quote_token"]
        assert stale_token

        with SessionLocal() as db:
            p = db.get(Product, fx["single_id"])
            p.price = Decimal("60.00")
            db.commit()

        r_stale = client.post(
            "/api/v1/consumer/orders",
            headers=fx["buyer_h"],
            json={
                "client_request_id": str(uuid.uuid4()),
                "address_id": str(fx["addr_id"]),
                "use_wallet": True,
                "quote_token": stale_token,
                "items": [{"product_id": str(fx["single_id"]), "quantity": 1}],
            },
        )
        assert r_stale.status_code == 409, r_stale.text
        with SessionLocal() as db:
            assert db.get(Product, fx["single_id"]).stock_quantity == 100
            acct = db.query(ConsumerWalletAccount).filter_by(user_id=fx["buyer_id"]).one()
            assert acct.balance_cents == 20000

        # 3. Fresh quote succeeds and settles atomically by wallet
        r_q2 = client.post(
            "/api/v1/consumer/checkout/quote",
            headers=fx["buyer_h"],
            json={
                "address_id": str(fx["addr_id"]),
                "use_wallet": True,
                "items": [{"product_id": str(fx["single_id"]), "quantity": 1}],
            },
        )
        assert r_q2.status_code == 200, r_q2.text
        fresh_token = r_q2.json()["quote_token"]

        r_ok = client.post(
            "/api/v1/consumer/orders",
            headers=fx["buyer_h"],
            json={
                "client_request_id": str(uuid.uuid4()),
                "address_id": str(fx["addr_id"]),
                "use_wallet": True,
                "quote_token": fresh_token,
                "items": [{"product_id": str(fx["single_id"]), "quantity": 1}],
            },
        )
        assert r_ok.status_code == 201, r_ok.text
        assert r_ok.json()["status"] == "paid"
        with SessionLocal() as db:
            assert db.get(Product, fx["single_id"]).stock_quantity == 99
            acct = db.query(ConsumerWalletAccount).filter_by(user_id=fx["buyer_id"]).one()
            assert acct.balance_cents == 14000
    finally:
        get_settings.cache_clear()

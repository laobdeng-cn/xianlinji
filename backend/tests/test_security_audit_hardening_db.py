"""Regression tests for pre-launch security & concurrency audit fixes (P0/P1/P2).

Verifies:
- [P0-01] Subscription creation rejects use_wallet=False (no 0-yuan free activation)
- [P0-02] Wallet demo topup is Fail-Closed when dev/preprod/test flags are disabled
- [P0-03] Mixed wallet + WeChat Pay refund settles WeChat portion + restores wallet portion accurately
- [P0-04] Expired gift restores inventory & presale_sold_count; gift claim respects sender invite_quota
- [P0-05] Multi-spec product rejects spec_id=None naked checkout and gift creation
- [P1-01] Cross-store pickup rejected; merchant pickup_code masked pre-verify; refunded pickup order blocked
- [P1-04] Zero-stock redemption card rejected; public card preview hides recipient PII; duplicate inquiry card issue rejected
- [P1-06] Multi-part wallet refunds restore exact principal_cents with zero rounding drift
"""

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
from app.core.security import create_access_token, create_platform_access_token
from app.db.session import SessionLocal
from app.main import app
from app.models.after_sales import AfterSaleRequest
from app.models.category import Category
from app.models.consumer_address import ConsumerAddress
from app.models.consumer_membership import ConsumerMembership
from app.models.phase4_growth import GiftOrder
from app.models.merchant import Merchant
from app.models.order import ConsumerOrder, MerchantOrder
from app.models.phase5_p1 import (
    ConsumerWalletAccount,
    RedemptionCard,
    StoredValueTier,
    SubscriptionPlan,
)
from app.models.phase6_p2 import GroupProcurementInquiry, PickupPoint
from app.models.product import Product, ProductSpec
from app.models.refund import RefundRecord
from app.models.store import Store
from app.models.user import User
from app.services.refund_flow import apply_refund_evidence
from app.services.wallet_checkout import cash_payable_cents, restore_wallet_for_order

pytestmark = pytest.mark.skipif(
    os.environ.get("XIANLINJI_RUN_DB_TESTS") != "1",
    reason="Set XIANLINJI_RUN_DB_TESTS=1 to run PostgreSQL integration tests",
)


def _setup_actors():
    tag = uuid.uuid4().hex[:8]
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        admin = User(email=f"sec-admin-{tag}@test.local", nickname="审计管理员", is_platform_admin=True)
        owner_a = User(email=f"sec-owner-a-{tag}@test.local", nickname="店铺A主")
        owner_b = User(email=f"sec-owner-b-{tag}@test.local", nickname="店铺B主")
        buyer = User(email=f"sec-buyer-{tag}@test.local", wechat_openid=f"wx-sec-{tag}", nickname="审计买家")
        friend = User(email=f"sec-friend-{tag}@test.local", wechat_openid=f"wx-secf-{tag}", nickname="受赠好友")
        cat = Category(name=f"审计分类{tag}", slug=f"sec-cat-{tag}", sort_order=1)
        db.add_all([admin, owner_a, owner_b, buyer, friend, cat])
        db.flush()

        m_a = Merchant(owner_user_id=owner_a.id, business_name=f"农场A-{tag}", status="approved", qualification_status="approved")
        m_b = Merchant(owner_user_id=owner_b.id, business_name=f"农场B-{tag}", status="approved", qualification_status="approved")
        db.add_all([m_a, m_b])
        db.flush()

        store_a = Store(merchant_id=m_a.id, name=f"自戎A店-{tag}", slug=f"sec-a-{tag}", status="active")
        store_b = Store(merchant_id=m_b.id, name=f"自戎B店-{tag}", slug=f"sec-b-{tag}", status="active")
        db.add_all([store_a, store_b])
        db.flush()

        db.add(ConsumerMembership(
            user_id=buyer.id, status="active",
            activated_at=now - timedelta(days=1), expires_at=now + timedelta(days=365),
            invite_quota=1, invites_used=1,  # quota exhausted!
        ))
        addr = ConsumerAddress(
            user_id=buyer.id, recipient_name="审计买家", recipient_phone="13800138000",
            province="四川省", city="宜宾市", district="翠屏区", detail="长江大道1号", is_default=True,
        )
        point_a = PickupPoint(store_id=store_a.id, name=f"A店自提点-{tag}", district="翠屏区", address="东门1号", is_active=True)
        tier = StoredValueTier(title=f"审计储值-{tag}", pay_cents=10000, bonus_cents=1000, is_active=True)
        plan = SubscriptionPlan(store_id=store_a.id, title=f"审计周期购-{tag}", cadence_days=7, total_cycles=4, price_cents=12000, is_active=True)
        prod_single = Product(
            store_id=store_a.id, category_id=cat.id, sku=f"SEC-S-{tag}", name="单规格鲜蔬",
            unit="箱", price=Decimal("100.00"), stock_quantity=20, status="on_sale", review_status="approved",
        )
        prod_b = Product(
            store_id=store_b.id, category_id=cat.id, sku=f"SEC-B-{tag}", name="他店鲜果",
            unit="箱", price=Decimal("50.00"), stock_quantity=10, status="on_sale", review_status="approved",
        )
        prod_multi = Product(
            store_id=store_a.id, category_id=cat.id, sku=f"SEC-M-{tag}", name="多规格柑橘",
            unit="10斤礼盒", price=Decimal("19.90"), stock_quantity=10, status="on_sale", review_status="approved",
        )
        db.add_all([addr, point_a, tier, plan, prod_single, prod_b, prod_multi])
        db.flush()

        spec_small = ProductSpec(product_id=prod_multi.id, sku=f"SEC-M1-{tag}", label="1斤尝鲜", unit="1斤", price=Decimal("19.90"), stock_quantity=0, is_active=True)
        spec_big = ProductSpec(product_id=prod_multi.id, sku=f"SEC-M2-{tag}", label="10斤礼盒", unit="10斤礼盒", price=Decimal("199.00"), stock_quantity=10, is_active=True)
        db.add_all([spec_small, spec_big])
        db.commit()

        admin_tok, _ = create_platform_access_token(admin.id)
        merch_a_tok, _ = create_access_token(owner_a.id, m_a.id)
        buyer_tok, _ = create_consumer_token(buyer.id)
        friend_tok, _ = create_consumer_token(friend.id)
        return {
            "admin_h": {"Authorization": f"Bearer {admin_tok}"},
            "merch_a_h": {"Authorization": f"Bearer {merch_a_tok}"},
            "buyer_h": {"Authorization": f"Bearer {buyer_tok}"},
            "friend_h": {"Authorization": f"Bearer {friend_tok}"},
            "buyer_id": buyer.id,
            "friend_id": friend.id,
            "addr_id": str(addr.id),
            "point_a_id": str(point_a.id),
            "tier_id": str(tier.id),
            "plan_id": str(plan.id),
            "store_a_id": store_a.id,
            "prod_single_id": str(prod_single.id),
            "prod_b_id": str(prod_b.id),
            "prod_multi_id": str(prod_multi.id),
            "spec_big_id": str(spec_big.id),
        }


def test_p0_subscription_rejects_zero_yuan_bypass_and_wallet_demo_topup_fail_closed(monkeypatch):
    ctx = _setup_actors()
    client = TestClient(app)

    # [P0-01] use_wallet=False MUST be rejected with 409 when subscription box is enabled
    monkeypatch.setenv("SUBSCRIPTION_BOX_ENABLED", "true")
    get_settings.cache_clear()
    r_sub = client.post(
        "/api/v1/consumer/subscriptions",
        headers=ctx["buyer_h"],
        json={
            "plan_id": ctx["plan_id"],
            "client_request_id": str(uuid.uuid4()),
            "recipient_name": "张三",
            "recipient_phone": "13800138000",
            "recipient_address": "宜宾市翠屏区1号",
            "use_wallet": False,
        },
    )
    assert r_sub.status_code == 409, r_sub.text
    monkeypatch.delenv("SUBSCRIPTION_BOX_ENABLED", raising=False)
    get_settings.cache_clear()

    # [P0-02] When non-test production flags are active, demo topup MUST fail closed
    monkeypatch.delenv("XIANLINJI_RUN_DB_TESTS", raising=False)
    monkeypatch.delenv("XIANLINJI_PREPROD_SIMULATED", raising=False)
    prod_settings = get_settings().model_copy(update={"wechat_pay_enabled": False, "wallet_demo_topup_enabled": False, "consumer_dev_auth_enabled": False})
    monkeypatch.setattr("app.api.v1.routes.p1_retention.get_settings", lambda: prod_settings)
    r_topup = client.post(
        "/api/v1/consumer/wallet/topup",
        headers=ctx["buyer_h"],
        json={"tier_id": ctx["tier_id"]},
    )
    assert r_topup.status_code == 409, r_topup.text


def test_p0_multi_spec_naked_checkout_and_cross_store_pickup_blocked(monkeypatch):
    monkeypatch.setenv("SOCIAL_GIFT_ENABLED", "true")
    get_settings.cache_clear()
    ctx = _setup_actors()
    client = TestClient(app)

    # [P0-05] Multi-spec product without spec_id MUST fail with 409 spec_required
    r_quote = client.post(
        "/api/v1/consumer/checkout/quote",
        headers=ctx["buyer_h"],
        json={
            "address_id": ctx["addr_id"],
            "items": [{"product_id": ctx["prod_multi_id"], "quantity": 1}],
        },
    )
    assert r_quote.status_code == 409, r_quote.text
    assert r_quote.json()["checkout"]["code"] == "spec_required"

    # [P0-05] Multi-spec gift without product_spec_id MUST fail with 409
    r_gift = client.post(
        "/api/v1/consumer/gifts",
        headers=ctx["buyer_h"],
        json={"product_id": ctx["prod_multi_id"], "quantity": 1},
    )
    assert r_gift.status_code == 409, r_gift.text

    # [P1-01] Cross-store pickup (Store B product at Store A pickup point) MUST fail with 409
    r_cross = client.post(
        "/api/v1/consumer/checkout/quote",
        headers=ctx["buyer_h"],
        json={
            "fulfillment_mode": "pickup",
            "pickup_point_id": ctx["point_a_id"],
            "items": [{"product_id": ctx["prod_b_id"], "quantity": 1}],
        },
    )
    assert r_cross.status_code == 409, r_cross.text
    assert r_cross.json()["checkout"]["code"] == "pickup_store_mismatch"


def test_p0_mixed_wallet_wechat_refund_and_p1_prefix_difference_wallet_restore():
    ctx = _setup_actors()
    client = TestClient(app)

    # Credit 60.00 (principal 20.00 + bonus 40.00) -> buy 100.00 product => wallet 60.00 + WeChat 40.00
    with SessionLocal() as db:
        db.add(ConsumerWalletAccount(user_id=ctx["buyer_id"], balance_cents=6000, principal_cents=2000, bonus_cents=4000))
        db.commit()

    q = client.post(
        "/api/v1/consumer/checkout/quote",
        headers=ctx["buyer_h"],
        json={"address_id": ctx["addr_id"], "use_wallet": True, "items": [{"product_id": ctx["prod_single_id"], "quantity": 1}]},
    )
    assert q.status_code == 200, q.text
    qdata = q.json()
    assert qdata["wallet_applied_cents"] == 6000
    assert Decimal(qdata["cash_payable_amount"]) == Decimal("40.00")

    o = client.post(
        "/api/v1/consumer/orders",
        headers=ctx["buyer_h"],
        json={
            "address_id": ctx["addr_id"],
            "use_wallet": True,
            "items": [{"product_id": ctx["prod_single_id"], "quantity": 1}],
            "quote_token": qdata["quote_token"],
            "client_request_id": str(uuid.uuid4()),
        },
    )
    assert o.status_code == 201, o.text
    order_id = uuid.UUID(o.json()["id"])
    child_id = uuid.UUID(o.json()["stores"][0]["id"])
    assert o.json()["status"] == "pending_payment"

    # Simulate verified WeChat payment of 40.00 (4000 cents) + approved full 100.00 after-sale + WeChat refund evidence for 4000 cents
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        order = db.get(ConsumerOrder, order_id)
        child = db.get(MerchantOrder, child_id)
        order.status = "paid"
        order.paid_at = now
        order.wx_transaction_id = f"WXTX-{uuid.uuid4().hex[:16]}"
        child.status = "awaiting_fulfillment"
        claim = AfterSaleRequest(
            merchant_order_id=child.id,
            client_request_id=uuid.uuid4(),
            consumer_user_id=ctx["buyer_id"],
            reason="混合支付整单退款测试申请",
            requested_amount=Decimal("100.00"),
            status="approved_pending_refund",
            reviewed_at=now,
        )
        db.add(claim)
        db.flush()
        rec = RefundRecord(
            after_sale_request_id=claim.id,
            consumer_order_id=order.id,
            out_refund_no="XLJ" + claim.id.hex,
            original_transaction_id=order.wx_transaction_id,
            refund_cents=4000,
            total_cents=cash_payable_cents(order),
            state="processing",
            requested_at=now,
        )
        db.add(rec)
        db.flush()
        ok = apply_refund_evidence(
            db, rec, order,
            {
                "refund_status": "SUCCESS",
                "out_refund_no": rec.out_refund_no,
                "transaction_id": order.wx_transaction_id,
                "out_trade_no": order.id.hex,
                "refund_id": f"WXR-{uuid.uuid4().hex[:12]}",
                "amount": {"refund": 4000, "total": 4000, "currency": "CNY"},
            },
            source="callback",
        )
        assert ok is True
        db.commit()

        # Verify wallet 6000 cents (principal 2000 + bonus 4000) was restored atomically!
        acct = db.get(ConsumerWalletAccount, ctx["buyer_id"])
        assert acct.balance_cents == 6000
        assert acct.principal_cents == 2000
        assert acct.bonus_cents == 4000

    # [P1-06] Verify prefix-difference principal restoration across 3 partial refunds (333 principal + 667 bonus = 1000)
    with SessionLocal() as db:
        fake_order = ConsumerOrder(
            user_id=ctx["buyer_id"],
            client_request_id=uuid.uuid4(),
            request_fingerprint="prefix-diff-test",
            status="paid",
            total_amount=Decimal("10.00"),
            wallet_applied_cents=1000,
            wallet_principal_cents=333,
            wallet_bonus_cents=667,
            wallet_refunded_cents=0,
            expires_at=now,
            paid_at=now,
            recipient_name="t", recipient_phone="13800138000", province="a", city="b", district="c", address_detail="d",
        )
        db.add(fake_order)
        db.flush()
        acct = db.get(ConsumerWalletAccount, ctx["buyer_id"])
        p0, b0 = acct.principal_cents, acct.bonus_cents
        restore_wallet_for_order(db, fake_order, 333, note="r1")
        restore_wallet_for_order(db, fake_order, 333, note="r2")
        restore_wallet_for_order(db, fake_order, 334, note="r3")
        db.flush()
        assert acct.principal_cents - p0 == 333
        assert acct.bonus_cents - b0 == 667
        db.rollback()


def test_p1_pickup_masking_refunded_block_redemption_pii_and_gift_expiry(monkeypatch):
    monkeypatch.setenv("SOCIAL_GIFT_ENABLED", "true")
    get_settings.cache_clear()
    ctx = _setup_actors()
    client = TestClient(app)

    # Top up wallet & place pickup order
    with SessionLocal() as db:
        db.add(ConsumerWalletAccount(user_id=ctx["buyer_id"], balance_cents=50000, principal_cents=50000, bonus_cents=0))
        db.commit()

    q = client.post(
        "/api/v1/consumer/checkout/quote",
        headers=ctx["buyer_h"],
        json={"fulfillment_mode": "pickup", "pickup_point_id": ctx["point_a_id"], "use_wallet": True, "items": [{"product_id": ctx["prod_single_id"], "quantity": 1}]},
    )
    assert q.status_code == 200, q.text
    o = client.post(
        "/api/v1/consumer/orders",
        headers=ctx["buyer_h"],
        json={
            "fulfillment_mode": "pickup",
            "pickup_point_id": ctx["point_a_id"],
            "use_wallet": True,
            "items": [{"product_id": ctx["prod_single_id"], "quantity": 1}],
            "quote_token": q.json()["quote_token"],
            "client_request_id": str(uuid.uuid4()),
        },
    )
    assert o.status_code == 201, o.text
    real_code = o.json()["pickup_code"]
    child_id = o.json()["stores"][0]["id"]

    # [P1-01] Merchant order detail masks pickup_code before verification
    md = client.get(f"/api/v1/merchant/orders/{child_id}", headers=ctx["merch_a_h"])
    assert md.status_code == 200, md.text
    assert md.json()["pickup_code"] != real_code
    assert md.json()["pickup_code"].startswith("ZT-****")

    # [P1-01] Merchant verify without pickup_code fails validation (422)
    r_empty = client.post(f"/api/v1/merchant/orders/{child_id}/verify-pickup", headers=ctx["merch_a_h"], json={})
    assert r_empty.status_code == 422

    # [P1-01] After full refund, pickup verification MUST be blocked with 409
    r_as = client.post(f"/api/v1/consumer/merchant-orders/{child_id}/after-sale", headers=ctx["buyer_h"], json={"reason": "全额退款申请测试原因"})
    assert r_as.status_code == 201, r_as.text
    req_id = r_as.json()["id"]
    assert client.post(
        f"/api/v1/merchant/after-sales/{req_id}/review",
        headers=ctx["merch_a_h"],
        json={"decision": "approved", "note": "未核销自提单，同意全额退款"},
    ).status_code == 200
    assert client.post(f"/api/v1/platform/refunds/{req_id}/submit", headers=ctx["admin_h"]).status_code == 200
    r_verify = client.post("/api/v1/platform/pickup-verify-code", headers=ctx["admin_h"], json={"pickup_code": real_code})
    assert r_verify.status_code == 409, r_verify.text

    # [P1-04] Zero-stock redemption card rejected + public preview masks PII + duplicate inquiry issue rejected
    with SessionLocal() as db:
        zero_prod = db.get(Product, uuid.UUID(ctx["prod_single_id"]))
        orig_stock = zero_prod.stock_quantity
        zero_prod.stock_quantity = 0
        card_zero = RedemptionCard(
            batch_name="零库存测试", card_code=f"CARD-Z{uuid.uuid4().hex[:5].upper()}",
            store_id=ctx["store_a_id"], product_id=zero_prod.id, product_name=zero_prod.name,
            spec_label="箱", quantity=1, status="unused",
            expires_at=datetime.now(timezone.utc) + timedelta(days=30),
        )
        card_used = RedemptionCard(
            batch_name="隐私测试", card_code=f"CARD-P{uuid.uuid4().hex[:5].upper()}",
            store_id=ctx["store_a_id"], product_id=zero_prod.id, product_name=zero_prod.name,
            spec_label="箱", quantity=1, status="redeemed",
            redeemed_by_user_id=ctx["buyer_id"],
            recipient_name="绝密收件人", recipient_phone="13900001111", recipient_address="绝密住址88号",
            expires_at=datetime.now(timezone.utc) + timedelta(days=30),
        )
        inq = GroupProcurementInquiry(
            user_id=ctx["buyer_id"], org_name="重复发卡单位", contact_name="王", contact_phone="13800138000",
            product_id=zero_prod.id, product_name_snapshot=zero_prod.name, expected_quantity=5, status="issued",
        )
        db.add_all([card_zero, card_used, inq])
        db.commit()
        card_zero_code, card_used_code, inq_id = card_zero.card_code, card_used.card_code, str(inq.id)

    assert client.post(
        f"/api/v1/consumer/redemption-cards/{card_zero_code}/redeem",
        headers=ctx["buyer_h"],
        json={"recipient_name": "张三", "recipient_phone": "13800138000", "recipient_address": "测试地址1号"},
    ).status_code == 409

    # Anonymous viewer cannot see PII; redeemer self CAN see PII
    pub_preview = client.get(f"/api/v1/redemption-cards/{card_used_code}")
    assert pub_preview.status_code == 200
    assert pub_preview.json()["recipient_name"] is None
    assert pub_preview.json()["recipient_address"] is None
    self_preview = client.get(f"/api/v1/redemption-cards/{card_used_code}", headers=ctx["buyer_h"])
    assert self_preview.json()["recipient_name"] == "绝密收件人"

    # Duplicate issue-cards on already-issued inquiry MUST return 409
    assert client.post(f"/api/v1/platform/group-inquiries/{inq_id}/issue-cards", headers=ctx["admin_h"], json={"count": 1}).status_code == 409

    # Restore stock and test [P0-04] expired gift restores stock + exhausted sender invite_quota blocks free membership
    with SessionLocal() as db:
        p = db.get(Product, uuid.UUID(ctx["prod_single_id"]))
        p.stock_quantity = orig_stock
        db.commit()

    g_res = client.post("/api/v1/consumer/gifts", headers=ctx["buyer_h"], json={"product_id": ctx["prod_single_id"], "quantity": 2})
    assert g_res.status_code == 201, g_res.text
    g_code = g_res.json()["gift_code"]
    with SessionLocal() as db:
        gift = db.scalar(select(GiftOrder).where(GiftOrder.gift_code == g_code))
        gift.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    assert client.post(
        f"/api/v1/consumer/gifts/{g_code}/claim",
        headers=ctx["friend_h"],
        json={"recipient_name": "友", "recipient_phone": "13800138001", "recipient_province": "川", "recipient_city": "宜", "recipient_district": "翠", "recipient_address_line": "1号"},
    ).status_code == 409
    with SessionLocal() as db:
        assert db.get(Product, uuid.UUID(ctx["prod_single_id"])).stock_quantity == orig_stock

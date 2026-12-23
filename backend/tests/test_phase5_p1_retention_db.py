"""Database integration tests for Phase 5 P1: Stored-value Wallet, Seasonal Subscriptions (周期购), and Corporate Redemption Cards (提货卡)."""

from __future__ import annotations

import os
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.consumer_auth import create_consumer_token
from app.core.security import create_platform_access_token, hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.category import Category
from app.models.consumer_membership import ConsumerMembership, MemberInviteCode
from app.models.consumer_points import PointGrant
from app.models.merchant import Merchant
from app.models.phase5_p1 import (
    ConsumerWalletAccount,
    ConsumerWalletLedger,
    RedemptionCard,
)
from app.models.product import Product, ProductSpec
from app.models.store import Store
from app.models.user import User
from app.services.private_membership import membership_status

pytestmark = pytest.mark.skipif(
    os.environ.get("XIANLINJI_RUN_DB_TESTS") != "1",
    reason="Set XIANLINJI_RUN_DB_TESTS=1 to run PostgreSQL integration tests",
)


def _setup_fixture():
    suffix = uuid.uuid4().hex[:8]
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        admin = User(
            email=f"p5a_{suffix}@example.test",
            nickname="P5平台管理员",
            password_hash=hash_password("TestPass-2026!"),
            is_active=True,
            is_platform_admin=True,
        )
        merchant_user = User(
            email=f"p5m_{suffix}@example.test",
            nickname="P5商家",
            password_hash=hash_password("TestPass-2026!"),
        )
        member = User(
            wechat_openid=f"wx-p5m-{suffix}",
            nickname="有效私域会员",
        )
        guest = User(
            wechat_openid=f"wx-p5g-{suffix}",
            nickname="非会员体验官",
        )
        db.add_all([admin, merchant_user, member, guest])
        db.flush()

        merchant = Merchant(
            owner_user_id=merchant_user.id,
            business_name=f"自戎生态农场{suffix}",
            status="approved",
            qualification_status="approved",
        )
        db.add(merchant)
        db.flush()

        store = Store(
            merchant_id=merchant.id,
            name=f"自戎贡耕核心园{suffix}",
            slug=f"p5-store-{suffix}",
            status="active",
        )
        cat = Category(
            name=f"周期礼盒{suffix}",
            slug=f"p5-cat-{suffix}",
            sort_order=1,
        )
        db.add_all([store, cat])
        db.flush()

        product = Product(
            store_id=store.id,
            category_id=cat.id,
            sku=f"P5-GIFT-{suffix}",
            name="节气有机蔬果礼盒",
            unit="礼盒",
            price=Decimal("198.00"),
            list_price=Decimal("238.00"),
            stock_quantity=10,
            origin_place="川南核心产区",
            status="on_sale",
            review_status="approved",
        )
        db.add(product)
        db.flush()

        spec = ProductSpec(
            product_id=product.id,
            label="5斤 家庭周配礼盒",
            sku=f"P5-SPEC-{suffix}",
            unit="礼盒",
            price=Decimal("198.00"),
            list_price=Decimal("238.00"),
            stock_quantity=10,
            sort_order=0,
            is_default=True,
            is_active=True,
        )
        db.add(spec)

        db.add(
            ConsumerMembership(
                user_id=member.id,
                status="active",
                activated_at=now,
                expires_at=now + timedelta(days=365),
                invite_quota=5,
                invites_used=0,
            )
        )
        db.commit()

        admin_token, _ = create_platform_access_token(admin.id)
        member_token, _ = create_consumer_token(member.id)
        guest_token, _ = create_consumer_token(guest.id)
        return {
            "admin_headers": {"Authorization": f"Bearer {admin_token}"},
            "member_id": member.id,
            "member_headers": {"Authorization": f"Bearer {member_token}"},
            "guest_id": guest.id,
            "guest_headers": {"Authorization": f"Bearer {guest_token}"},
            "store_id": store.id,
            "product_id": product.id,
            "spec_id": spec.id,
        }


def test_p1_wallet_tier_topup_and_non_member_gate(monkeypatch):
    monkeypatch.setenv("PRIVATE_MEMBERSHIP_GATE_ENABLED", "true")
    monkeypatch.setenv("WECHAT_PAY_ENABLED", "false")
    monkeypatch.setenv("WALLET_DEMO_TOPUP_ENABLED", "true")
    get_settings.cache_clear()
    try:
        fx = _setup_fixture()
        client = TestClient(app)

        # 1. Platform creates stored-value tier (pay ¥500, bonus ¥40)
        r_tier = client.post(
            "/api/v1/platform/wallet/tiers",
            headers=fx["admin_headers"],
            json={
                "title": "¥500 尊享储值卡",
                "pay_cents": 50000,
                "bonus_cents": 4000,
                "perk_note": "赠 ¥40 储值金，周期购可直接抵扣",
                "sort_order": 1,
                "is_active": True,
            },
        )
        assert r_tier.status_code == 201, r_tier.text
        tier = r_tier.json()
        assert tier["pay_yuan"] == "500.00"
        assert tier["bonus_yuan"] == "40.00"
        assert tier["total_yuan"] == "540.00"

        # 2. Non-member cannot top up (private membership gate)
        r_denied = client.post(
            "/api/v1/consumer/wallet/topup",
            headers=fx["guest_headers"],
            json={"tier_id": tier["id"]},
        )
        assert r_denied.status_code == 403, r_denied.text

        # 3. Active member tops up -> principal 50000 + bonus 4000 = balance 54000
        r_topup = client.post(
            "/api/v1/consumer/wallet/topup",
            headers=fx["member_headers"],
            json={"tier_id": tier["id"]},
        )
        assert r_topup.status_code == 201, r_topup.text
        topup_body = r_topup.json()
        assert topup_body["balance_cents"] == 54000
        assert topup_body["credited_yuan"] == "540.00"
        assert topup_body["bonus_yuan"] == "40.00"

        # 4. Verify wallet API response (principal_cents / bonus_cents / balance_cents) & 2 ledger entries
        r_wallet = client.get("/api/v1/consumer/wallet", headers=fx["member_headers"])
        assert r_wallet.status_code == 200, r_wallet.text
        wallet = r_wallet.json()
        assert wallet["principal_cents"] == 50000
        assert wallet["bonus_cents"] == 4000
        assert wallet["balance_cents"] == 54000
        ledger_kinds = {row["kind"] for row in wallet["ledger"]}
        assert ledger_kinds == {"topup", "topup_bonus"}

        # 5. Verify DB persistence for account and ledger rows
        with SessionLocal() as db:
            acct = db.get(ConsumerWalletAccount, fx["member_id"])
            assert acct is not None
            assert acct.principal_cents == 50000
            assert acct.bonus_cents == 4000
            assert acct.balance_cents == 54000
            rows = db.scalars(
                select(ConsumerWalletLedger).where(ConsumerWalletLedger.user_id == fx["member_id"])
            ).all()
            assert len(rows) == 2
            by_kind = {row.kind: row for row in rows}
            assert by_kind["topup"].delta_cents == 50000
            assert by_kind["topup_bonus"].delta_cents == 4000
    finally:
        get_settings.cache_clear()


def test_p1_subscription_wallet_deduct_skip_and_toggle_pause(monkeypatch):
    monkeypatch.setenv("PRIVATE_MEMBERSHIP_GATE_ENABLED", "true")
    monkeypatch.setenv("WECHAT_PAY_ENABLED", "false")
    monkeypatch.setenv("WALLET_DEMO_TOPUP_ENABLED", "true")
    get_settings.cache_clear()
    try:
        fx = _setup_fixture()
        client = TestClient(app)

        # 1. Seed wallet tier & top up member wallet (¥500 + ¥40 = ¥540)
        r_tier = client.post(
            "/api/v1/platform/wallet/tiers",
            headers=fx["admin_headers"],
            json={"title": "周期购储值包", "pay_cents": 50000, "bonus_cents": 4000, "is_active": True},
        )
        assert r_tier.status_code == 201, r_tier.text
        r_topup = client.post(
            "/api/v1/consumer/wallet/topup",
            headers=fx["member_headers"],
            json={"tier_id": r_tier.json()["id"]},
        )
        assert r_topup.status_code == 201, r_topup.text

        # 2. Platform creates weekly subscription plan (¥198, 4 cycles, 7-day cadence)
        r_plan = client.post(
            "/api/v1/platform/subscriptions/plans",
            headers=fx["admin_headers"],
            json={
                "store_id": str(fx["store_id"]),
                "product_id": str(fx["product_id"]),
                "title": "每周高山鲜蔬包",
                "subtitle": "清晨采摘冷链直达",
                "cadence_days": 7,
                "total_cycles": 4,
                "price_cents": 19800,
                "unit_desc": "约5斤/期",
                "sort_order": 1,
                "is_active": True,
            },
        )
        assert r_plan.status_code == 201, r_plan.text
        plan = r_plan.json()
        assert plan["price_yuan"] == "198.00"
        assert plan["cadence_days"] == 7
        assert plan["total_cycles"] == 4

        # 3. Member subscribes using stored-value wallet balance (when subscription box feature enabled)
        monkeypatch.setenv("SUBSCRIPTION_BOX_ENABLED", "true")
        get_settings.cache_clear()
        r_sub = client.post(
            "/api/v1/consumer/subscriptions",
            headers=fx["member_headers"],
            json={
                "plan_id": plan["id"],
                "client_request_id": str(uuid.uuid4()),
                "recipient_name": "林先生",
                "recipient_phone": "13800138001",
                "recipient_address": "四川省成都市高新区天府大道 100 号",
                "use_wallet": True,
            },
        )
        assert r_sub.status_code == 201, r_sub.text
        sub = r_sub.json()
        assert sub["status"] == "active"
        assert sub["paid_yuan"] == "198.00"
        assert sub["skipped_cycles"] == 0
        initial_delivery_date = date.fromisoformat(sub["next_delivery_date"])

        # 4. Verify wallet deducted by 19800 cents & consume ledger written
        r_wallet = client.get("/api/v1/consumer/wallet", headers=fx["member_headers"])
        assert r_wallet.status_code == 200, r_wallet.text
        wallet = r_wallet.json()
        assert wallet["balance_cents"] == 54000 - 19800
        assert wallet["principal_cents"] == 50000 - 19800
        assert wallet["bonus_cents"] == 4000
        consume_rows = [row for row in wallet["ledger"] if row["kind"] == "consume"]
        assert len(consume_rows) == 1
        assert consume_rows[0]["delta_cents"] == -19800

        # 5. Skip one cycle -> next_delivery_date + 7 days, skipped_cycles == 1
        r_skip = client.post(
            f"/api/v1/consumer/subscriptions/{sub['id']}/skip",
            headers=fx["member_headers"],
        )
        assert r_skip.status_code == 200, r_skip.text
        skipped = r_skip.json()
        assert skipped["skipped_cycles"] == 1
        assert date.fromisoformat(skipped["next_delivery_date"]) == initial_delivery_date + timedelta(days=7)

        # 6. Toggle pause -> paused, then resume -> active
        r_pause = client.post(
            f"/api/v1/consumer/subscriptions/{sub['id']}/toggle-pause",
            headers=fx["member_headers"],
        )
        assert r_pause.status_code == 200, r_pause.text
        assert r_pause.json()["status"] == "paused"

        r_resume = client.post(
            f"/api/v1/consumer/subscriptions/{sub['id']}/toggle-pause",
            headers=fx["member_headers"],
        )
        assert r_resume.status_code == 200, r_resume.text
        assert r_resume.json()["status"] == "active"
    finally:
        get_settings.cache_clear()


def test_p1_redemption_cards_batch_void_redeem_and_auto_membership(monkeypatch):
    monkeypatch.setenv("PRIVATE_MEMBERSHIP_GATE_ENABLED", "true")
    monkeypatch.setenv("CONSUMER_POINTS_ENABLED", "true")
    monkeypatch.setenv("PRIVATE_INVITE_WELCOME_POINTS", "200")
    get_settings.cache_clear()
    try:
        fx = _setup_fixture()
        client = TestClient(app)

        # 1. Platform batch generates 2 corporate redemption cards
        r_batch = client.post(
            "/api/v1/platform/redemption-cards/batch",
            headers=fx["admin_headers"],
            json={
                "batch_name": "2026冬至企业客户答谢",
                "product_id": str(fx["product_id"]),
                "product_spec_id": str(fx["spec_id"]),
                "quantity": 1,
                "count": 2,
                "expires_days": 180,
            },
        )
        assert r_batch.status_code == 201, r_batch.text
        cards = r_batch.json()["items"]
        assert len(cards) == 2
        card_void, card_live = cards[0], cards[1]
        assert card_void["status"] == "unused" and card_void["card_code"].startswith("CARD-")
        assert card_live["status"] == "unused" and card_live["card_code"].startswith("CARD-")

        # 2. Platform voids card 1
        r_void = client.post(
            f"/api/v1/platform/redemption-cards/{card_void['id']}/void",
            headers=fx["admin_headers"],
        )
        assert r_void.status_code == 200, r_void.text
        assert r_void.json()["status"] == "voided"

        # Voided card cannot be redeemed
        r_void_redeem = client.post(
            f"/api/v1/consumer/redemption-cards/{card_void['card_code']}/redeem",
            headers=fx["guest_headers"],
            json={
                "recipient_name": "测试收件",
                "recipient_phone": "13900139000",
                "recipient_address": "四川省成都市武侯区演示路 88 号",
            },
        )
        assert r_void_redeem.status_code == 409, r_void_redeem.text

        # 3. Non-member redeems valid card for 0 yuan -> auto private membership + welcome points + invite code
        r_redeem = client.post(
            f"/api/v1/consumer/redemption-cards/{card_live['card_code']}/redeem",
            headers=fx["guest_headers"],
            json={
                "recipient_name": "周小姐",
                "recipient_phone": "13800138888",
                "recipient_address": "四川省成都市高新区软件园 C 区 9 栋",
            },
        )
        assert r_redeem.status_code == 200, r_redeem.text
        redeemed = r_redeem.json()
        assert redeemed["status"] == "redeemed"
        assert redeemed["membership_auto_granted"] is True

        # 4. Verify stock deducted by 1, card redeemed, membership active, welcome points & personal invite code created
        with SessionLocal() as db:
            spec = db.get(ProductSpec, fx["spec_id"])
            prod = db.get(Product, fx["product_id"])
            assert spec is not None and spec.stock_quantity == 9
            assert prod is not None and prod.stock_quantity == 9

            card_row = db.get(RedemptionCard, uuid.UUID(card_live["id"]))
            assert card_row is not None
            assert card_row.status == "redeemed"
            assert card_row.redeemed_by_user_id == fx["guest_id"]
            assert card_row.membership_auto_granted is True

            mem = db.get(ConsumerMembership, fx["guest_id"])
            assert mem is not None
            assert membership_status(mem) == "active"

            personal_code = db.scalar(
                select(MemberInviteCode).where(MemberInviteCode.owner_user_id == fx["guest_id"])
            )
            assert personal_code is not None

            grant = db.scalar(
                select(PointGrant).where(
                    PointGrant.user_id == fx["guest_id"],
                    PointGrant.source_kind == "invite_welcome",
                    PointGrant.source_ref_id == card_row.id,
                )
            )
            assert grant is not None
            assert grant.issued == 200
            assert grant.remaining == 200

        # 5. Duplicate redemption returns 409
        r_dup = client.post(
            f"/api/v1/consumer/redemption-cards/{card_live['card_code']}/redeem",
            headers=fx["member_headers"],
            json={
                "recipient_name": "重复兑换",
                "recipient_phone": "13700137777",
                "recipient_address": "重庆市渝北区重复路 1 号",
            },
        )
        assert r_dup.status_code == 409, r_dup.text
    finally:
        get_settings.cache_clear()

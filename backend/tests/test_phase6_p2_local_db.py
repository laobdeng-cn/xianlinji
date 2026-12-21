"""Database integration tests for Phase 6 P2: Local pickup points & reservations, group procurement + card issuance, and simple internal referral leaderboard."""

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
from app.core.security import create_platform_access_token, hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.category import Category
from app.models.consumer_membership import (
    ConsumerMembership,
    MemberInviteCode,
    MemberInviteRedemption,
)
from app.models.merchant import Merchant
from app.models.phase5_p1 import RedemptionCard
from app.models.phase6_p2 import GroupProcurementInquiry, PickupReservation
from app.models.product import Product, ProductSpec
from app.models.store import Store
from app.models.user import User

pytestmark = pytest.mark.skipif(
    os.environ.get("XIANLINJI_RUN_DB_TESTS") != "1",
    reason="Set XIANLINJI_RUN_DB_TESTS=1 to run PostgreSQL integration tests",
)


def _setup_fixture():
    suffix = uuid.uuid4().hex[:8]
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        admin = User(
            email=f"p6a_{suffix}@example.test",
            nickname="P6平台管理员",
            password_hash=hash_password("TestPass-2026!"),
            is_active=True,
            is_platform_admin=True,
        )
        merchant_user = User(
            email=f"p6m_{suffix}@example.test",
            nickname="P6商家",
            password_hash=hash_password("TestPass-2026!"),
        )
        member = User(
            wechat_openid=f"wx-p6m-{suffix}",
            nickname="张邻里",
        )
        invitee1 = User(
            wechat_openid=f"wx-p6i1-{suffix}",
            nickname="李邻居",
        )
        invitee2 = User(
            wechat_openid=f"wx-p6i2-{suffix}",
            nickname="王朋友",
        )
        guest = User(
            wechat_openid=f"wx-p6g-{suffix}",
            nickname="非会员体验官",
        )
        db.add_all([admin, merchant_user, member, invitee1, invitee2, guest])
        db.flush()

        merchant = Merchant(
            owner_user_id=merchant_user.id,
            business_name=f"自戎合作农场{suffix}",
            status="approved",
            qualification_status="approved",
        )
        db.add(merchant)
        db.flush()

        store = Store(
            merchant_id=merchant.id,
            name=f"自戎贡耕自提源园{suffix}",
            slug=f"p6-store-{suffix}",
            status="active",
        )
        cat = Category(
            name=f"本地鲜采{suffix}",
            slug=f"p6-cat-{suffix}",
            sort_order=1,
        )
        db.add_all([store, cat])
        db.flush()

        product = Product(
            store_id=store.id,
            category_id=cat.id,
            sku=f"P6-BOX-{suffix}",
            name="当季现采生态鲜果礼盒",
            unit="盒",
            price=Decimal("128.00"),
            list_price=Decimal("158.00"),
            stock_quantity=10,
            origin_place="自贡核心生态基地",
            status="on_sale",
            review_status="approved",
        )
        db.add(product)
        db.flush()

        spec = ProductSpec(
            product_id=product.id,
            label="5斤 家庭装",
            sku=f"P6-SPEC-{suffix}",
            unit="盒",
            price=Decimal("128.00"),
            list_price=Decimal("158.00"),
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
            "suffix": suffix,
            "admin_headers": {"Authorization": f"Bearer {admin_token}"},
            "member_id": member.id,
            "member_headers": {"Authorization": f"Bearer {member_token}"},
            "invitee1_id": invitee1.id,
            "invitee2_id": invitee2.id,
            "guest_id": guest.id,
            "guest_headers": {"Authorization": f"Bearer {guest_token}"},
            "store_id": store.id,
            "product_id": product.id,
            "spec_id": spec.id,
        }


def test_p2_local_pickup_reserve_cancel_verify_and_gate(monkeypatch):
    monkeypatch.setenv("PRIVATE_MEMBERSHIP_GATE_ENABLED", "true")
    get_settings.cache_clear()
    try:
        fx = _setup_fixture()
        client = TestClient(app)

        # 1. Platform creates a local pickup point
        r_point = client.post(
            "/api/v1/platform/pickup-points",
            headers=fx["admin_headers"],
            json={
                "store_id": str(fx["store_id"]),
                "name": "汇东邻里驿站自提点",
                "district": "自流井区",
                "address": "汇东丹桂大街 88 号院内 1 号柜",
                "pickup_hours": "每周三、周六 17:30-19:30",
                "contact_name": "陈站长",
                "contact_phone": "13800138111",
                "note": "冷藏鲜果请于当天内取走",
                "sort_order": 1,
                "is_active": True,
            },
        )
        assert r_point.status_code == 201, r_point.text
        point = r_point.json()
        assert point["name"] == "汇东邻里驿站自提点"
        assert point["is_active"] is True

        # Public storefront list exposes active pickup point
        r_public = client.get("/api/v1/storefront/pickup-points")
        assert r_public.status_code == 200, r_public.text
        assert any(row["id"] == point["id"] for row in r_public.json()["items"])

        # 2. Non-member cannot reserve pickup (private membership gate)
        pickup_day = (datetime.now(timezone.utc) + timedelta(hours=8) + timedelta(days=1)).date()
        r_denied = client.post(
            "/api/v1/consumer/pickup-reservations",
            headers=fx["guest_headers"],
            json={
                "pickup_point_id": point["id"],
                "product_id": str(fx["product_id"]),
                "quantity": 1,
                "pickup_date": pickup_day.isoformat(),
                "contact_name": "访客",
                "contact_phone": "13900139001",
            },
        )
        assert r_denied.status_code == 403, r_denied.text

        # 3. Active member reserves 2 units -> ZT- code generated & stock deducted by 2
        r_res1 = client.post(
            "/api/v1/consumer/pickup-reservations",
            headers=fx["member_headers"],
            json={
                "pickup_point_id": point["id"],
                "product_id": str(fx["product_id"]),
                "quantity": 2,
                "pickup_date": pickup_day.isoformat(),
                "contact_name": "张邻里",
                "contact_phone": "13800138222",
                "note": "下班顺路自提",
            },
        )
        assert r_res1.status_code == 201, r_res1.text
        res1 = r_res1.json()
        assert res1["pickup_code"].startswith("ZT-")
        assert res1["quantity"] == 2
        assert res1["total_yuan"] == "256.00"
        assert res1["status"] == "reserved"

        with SessionLocal() as db:
            prod = db.get(Product, fx["product_id"])
            assert prod is not None and prod.stock_quantity == 8

        # Active member makes a second reservation (1 unit) for verification flow
        r_res2 = client.post(
            "/api/v1/consumer/pickup-reservations",
            headers=fx["member_headers"],
            json={
                "pickup_point_id": point["id"],
                "product_id": str(fx["product_id"]),
                "quantity": 1,
                "pickup_date": pickup_day.isoformat(),
                "contact_name": "张邻里",
                "contact_phone": "13800138222",
            },
        )
        assert r_res2.status_code == 201, r_res2.text
        res2 = r_res2.json()
        assert res2["pickup_code"].startswith("ZT-")
        assert res2["status"] == "reserved"

        with SessionLocal() as db:
            prod = db.get(Product, fx["product_id"])
            assert prod is not None and prod.stock_quantity == 7

        # 4. Member cancels first reservation -> stock atomically restored by 2
        r_cancel = client.post(
            f"/api/v1/consumer/pickup-reservations/{res1['id']}/cancel",
            headers=fx["member_headers"],
        )
        assert r_cancel.status_code == 200, r_cancel.text
        assert r_cancel.json()["status"] == "cancelled"

        with SessionLocal() as db:
            prod = db.get(Product, fx["product_id"])
            assert prod is not None and prod.stock_quantity == 9
            row1 = db.get(PickupReservation, uuid.UUID(res1["id"]))
            assert row1 is not None and row1.status == "cancelled"

        # 5. Platform verifies second reservation -> requires confirm_offline_payment=True; repeat verify -> 409
        assert client.post(
            f"/api/v1/platform/pickup-reservations/{res2['id']}/verify",
            headers=fx["admin_headers"],
        ).status_code == 409
        r_verify = client.post(
            f"/api/v1/platform/pickup-reservations/{res2['id']}/verify",
            headers=fx["admin_headers"],
            json={"confirm_offline_payment": True},
        )
        assert r_verify.status_code == 200, r_verify.text
        verified = r_verify.json()
        assert verified["status"] == "picked_up"
        assert verified["picked_up_at"] is not None

        r_verify_dup = client.post(
            f"/api/v1/platform/pickup-reservations/{res2['id']}/verify",
            headers=fx["admin_headers"],
            json={"confirm_offline_payment": True},
        )
        assert r_verify_dup.status_code == 409, r_verify_dup.text
    finally:
        get_settings.cache_clear()


def test_p2_group_inquiry_quote_and_issue_cards(monkeypatch):
    monkeypatch.setenv("PRIVATE_MEMBERSHIP_GATE_ENABLED", "true")
    get_settings.cache_clear()
    try:
        fx = _setup_fixture()
        client = TestClient(app)

        # 1. Consumer submits a corporate welfare group procurement inquiry
        r_create = client.post(
            "/api/v1/consumer/group-inquiries",
            headers=fx["member_headers"],
            json={
                "org_name": f"自贡星光工会{fx['suffix']}",
                "contact_name": "赵主管",
                "contact_phone": "13800138999",
                "product_id": str(fx["product_id"]),
                "expected_quantity": 20,
                "budget_note": "约130元/份",
                "delivery_mode": "cards",
                "note": "年底员工福利，希望先发电子提货卡由员工自行填址",
            },
        )
        assert r_create.status_code == 201, r_create.text
        inquiry = r_create.json()
        assert inquiry["status"] == "pending"
        assert inquiry["issued_card_count"] == 0
        assert inquiry["product_name"] == "当季现采生态鲜果礼盒"

        # 2. Platform replies with quote and moves status to quoted
        r_patch = client.patch(
            f"/api/v1/platform/group-inquiries/{inquiry['id']}",
            headers=fx["admin_headers"],
            json={
                "status": "quoted",
                "admin_reply": "团购协议价 118 元/份，含冷链直达，确认后可立即生成电子提货卡",
            },
        )
        assert r_patch.status_code == 200, r_patch.text
        quoted = r_patch.json()
        assert quoted["status"] == "quoted"
        assert "118 元/份" in quoted["admin_reply"]

        # 3. Platform issues 2 electronic redemption cards directly from the inquiry
        batch_name = f"星光工会福利批次-{fx['suffix']}"
        r_issue = client.post(
            f"/api/v1/platform/group-inquiries/{inquiry['id']}/issue-cards",
            headers=fx["admin_headers"],
            json={
                "product_id": str(fx["product_id"]),
                "product_spec_id": str(fx["spec_id"]),
                "batch_name": batch_name,
                "count": 2,
                "quantity": 1,
                "expires_days": 180,
            },
        )
        assert r_issue.status_code == 201, r_issue.text
        issued_payload = r_issue.json()
        updated_inq = issued_payload["inquiry"]
        cards = issued_payload["cards"]
        assert updated_inq["status"] == "issued"
        assert updated_inq["issued_card_count"] == 2
        assert updated_inq["issued_batch_name"] == batch_name
        assert len(cards) == 2

        card_codes = [c["card_code"] for c in cards]
        assert all(code.startswith("CARD-") for code in card_codes)

        # 4. Verify persistence in redemption_cards & group_procurement_inquiries
        with SessionLocal() as db:
            inq_row = db.get(GroupProcurementInquiry, uuid.UUID(inquiry["id"]))
            assert inq_row is not None
            assert inq_row.status == "issued"
            assert inq_row.issued_card_count == 2

            db_cards = db.scalars(
                select(RedemptionCard).where(RedemptionCard.card_code.in_(card_codes))
            ).all()
            assert len(db_cards) == 2
            for db_card in db_cards:
                assert db_card.status == "unused"
                assert db_card.batch_name == batch_name
                assert db_card.product_id == fx["product_id"]
                assert db_card.product_spec_id == fx["spec_id"]

        # 5. Each generated CARD-... code is publicly queryable
        for code in card_codes:
            r_lookup = client.get(f"/api/v1/redemption-cards/{code}")
            assert r_lookup.status_code == 200, r_lookup.text
            body = r_lookup.json()
            assert body["card_code"] == code
            assert body["batch_name"] == batch_name
            assert body["status"] == "unused"
    finally:
        get_settings.cache_clear()


def test_p2_referral_summary_and_platform_overview(monkeypatch):
    monkeypatch.setenv("PRIVATE_MEMBERSHIP_GATE_ENABLED", "true")
    get_settings.cache_clear()
    try:
        fx = _setup_fixture()
        now = datetime.now(timezone.utc)
        personal_code_str = f"ZR{fx['suffix'][:6].upper()}"

        with SessionLocal() as db:
            code = MemberInviteCode(
                code=personal_code_str,
                kind="member",
                owner_user_id=fx["member_id"],
                label="个人推荐码",
                max_uses=5,
                used_count=2,
                reward_points=200,
                inviter_reward_points=300,
                is_active=True,
            )
            db.add(code)
            db.flush()

            db.add_all([
                MemberInviteRedemption(
                    invite_code_id=code.id,
                    inviter_user_id=fx["member_id"],
                    invitee_user_id=fx["invitee1_id"],
                    invitee_points_granted=200,
                    inviter_points_granted=300,
                    created_at=now - timedelta(hours=2),
                ),
                MemberInviteRedemption(
                    invite_code_id=code.id,
                    inviter_user_id=fx["member_id"],
                    invitee_user_id=fx["invitee2_id"],
                    invitee_points_granted=200,
                    inviter_points_granted=300,
                    created_at=now - timedelta(hours=1),
                ),
            ])
            db.commit()

        client = TestClient(app)

        # 1. Consumer referral summary returns personal code, count, masked leaderboard & free-invite note
        r_sum = client.get("/api/v1/consumer/referrals/summary", headers=fx["member_headers"])
        assert r_sum.status_code == 200, r_sum.text
        summary = r_sum.json()
        assert summary["my_invite_code"] == personal_code_str
        assert summary["invited_total"] == 2
        assert summary["earned_points"] == 600
        assert summary["ordered_friends_count"] == 0

        note = summary["free_membership_note"]
        assert "免费" in note
        for forbidden in ("青铜", "黄金", "黑金", "VIP", "收费会员"):
            assert forbidden not in note

        recent_names = [row["invitee_name"] for row in summary["recent_invitees"]]
        assert len(recent_names) == 2
        assert "李邻居" not in recent_names and "王朋友" not in recent_names
        assert all("*" in name for name in recent_names)

        assert all("user_id" not in row for row in summary["leaderboard"])
        masked_entry = next(
            (
                row
                for row in summary["leaderboard"]
                if row["display_name"] == "张**"
                and row["invited_count"] == 2
                and row["points_earned"] == 600
            ),
            None,
        )
        assert masked_entry is not None
        assert masked_entry["display_name"] == "张**"
        assert masked_entry["invited_count"] == 2
        assert masked_entry["points_earned"] == 600

        # 2. Platform overview returns unmasked real-name leaderboard & summary counters
        r_ov = client.get("/api/v1/platform/referrals/overview", headers=fx["admin_headers"])
        assert r_ov.status_code == 200, r_ov.text
        overview = r_ov.json()
        assert overview["total_active_members"] >= 1
        assert overview["total_redemptions"] >= 2
        assert overview["member_referred_count"] >= 2
        assert overview["total_inviter_points"] >= 600

        real_entry = next(
            (row for row in overview["leaderboard"] if row["user_id"] == str(fx["member_id"])),
            None,
        )
        assert real_entry is not None
        assert real_entry["display_name"] == "张邻里"
        assert real_entry["invited_count"] == 2
        assert real_entry["points_earned"] == 600
    finally:
        get_settings.cache_clear()

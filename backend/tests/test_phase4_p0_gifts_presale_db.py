"""Database integration tests for Phase 4 P0: Social Gifting (送给好友) & Seasonal Pre-Sale Calendar."""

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
from app.models.category import Category
from app.models.consumer_membership import ConsumerMembership, MemberInviteCode
from app.models.merchant import Merchant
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
        merchant_user = User(
            email=f"p4m_{suffix}@example.test",
            nickname="P4商家",
            password_hash=hash_password("TestPass-2026!"),
        )
        sender = User(
            wechat_openid=f"wx-p4s-{suffix}",
            nickname="老会员老林",
        )
        recipient = User(
            wechat_openid=f"wx-p4r-{suffix}",
            nickname="新好友小周",
        )
        db.add_all([merchant_user, sender, recipient])
        db.flush()

        merchant = Merchant(
            owner_user_id=merchant_user.id,
            business_name=f"自戎农场{suffix}",
            status="approved",
            qualification_status="approved",
        )
        db.add(merchant)
        db.flush()

        store = Store(
            merchant_id=merchant.id,
            name=f"自戎核心产区{suffix}",
            slug=f"p4-store-{suffix}",
            status="active",
        )
        cat = Category(name=f"节气鲜果{suffix}", slug=f"p4-cat-{suffix}", sort_order=1)
        db.add_all([store, cat])
        db.flush()

        product = Product(
            store_id=store.id,
            category_id=cat.id,
            sku=f"P4-CORN-{suffix}",
            name="冬至高山嫩甜玉米礼盒",
            unit="礼盒",
            price=Decimal("98.00"),
            list_price=Decimal("128.00"),
            stock_quantity=10,
            origin_place="川南核心产区",
            status="on_sale",
            review_status="approved",
            is_presale=True,
            solar_term="冬至",
            presale_ship_date=date.today() + timedelta(days=7),
            presale_limit=50,
            presale_sold_count=12,
        )
        db.add(product)
        db.flush()

        spec = ProductSpec(
            product_id=product.id,
            label="5斤 贡耕礼盒装",
            sku=f"P4-GIFT-{suffix}",
            unit="礼盒",
            price=Decimal("98.00"),
            list_price=Decimal("128.00"),
            stock_quantity=10,
            sort_order=0,
            is_default=True,
            is_active=True,
        )
        db.add(spec)

        # Sender is an active private member; recipient is a guest (non-member).
        db.add(
            ConsumerMembership(
                user_id=sender.id,
                status="active",
                activated_at=now,
                expires_at=now + timedelta(days=365),
                invite_quota=5,
                invites_used=0,
            )
        )
        db.commit()
        merchant_token = create_access_token(merchant_user.id, merchant.id)
        if isinstance(merchant_token, tuple):
            merchant_token = merchant_token[0]
        sender_token, _ = create_consumer_token(sender.id)
        recipient_token, _ = create_consumer_token(recipient.id)
        return {
            "merchant_token": merchant_token,
            "sender_id": sender.id,
            "sender_token": sender_token,
            "recipient_id": recipient.id,
            "recipient_token": recipient_token,
            "product_id": product.id,
            "spec_id": spec.id,
        }


def test_gift_send_claim_auto_membership_and_cancel_rollback(monkeypatch):
    monkeypatch.setenv("PRIVATE_MEMBERSHIP_GATE_ENABLED", "true")
    monkeypatch.setenv("CONSUMER_POINTS_ENABLED", "true")
    monkeypatch.setenv("SOCIAL_GIFT_ENABLED", "true")
    get_settings.cache_clear()
    try:
        _run_gift_test()
    finally:
        get_settings.cache_clear()


def _run_gift_test():
    fx = _setup_fixture()
    client = TestClient(app)

    # 1. Non-member recipient cannot initiate a gift (private gate enforced)
    r_denied = client.post(
        "/api/v1/consumer/gifts",
        headers={"Authorization": f"Bearer {fx['recipient_token']}"},
        json={"product_id": str(fx["product_id"]), "product_spec_id": str(fx["spec_id"]), "quantity": 1},
    )
    assert r_denied.status_code == 403

    # 2. Active member sends 2 gift orders: one to claim, one to cancel
    r_g1 = client.post(
        "/api/v1/consumer/gifts",
        headers={"Authorization": f"Bearer {fx['sender_token']}"},
        json={
            "product_id": str(fx["product_id"]),
            "product_spec_id": str(fx["spec_id"]),
            "quantity": 2,
            "blessing_text": "冬至安康，尝尝刚采的高山鲜玉米！",
        },
    )
    assert r_g1.status_code == 201, r_g1.text
    g1 = r_g1.json()
    assert g1["status"] == "pending_claim"
    assert g1["total_amount"] == "196.00"
    assert g1["gift_code"].startswith("GIFT-")

    r_g2 = client.post(
        "/api/v1/consumer/gifts",
        headers={"Authorization": f"Bearer {fx['sender_token']}"},
        json={"product_id": str(fx["product_id"]), "product_spec_id": str(fx["spec_id"]), "quantity": 1},
    )
    assert r_g2.status_code == 201
    g2 = r_g2.json()

    # Verify stock deducted (10 - 2 - 1 = 7) and presale_sold_count incremented (12 + 3 = 15)
    with SessionLocal() as db:
        spec = db.get(ProductSpec, fx["spec_id"])
        prod = db.get(Product, fx["product_id"])
        assert spec is not None and spec.stock_quantity == 7
        assert prod is not None and prod.stock_quantity == 7 and prod.presale_sold_count == 15

    # 3. Sender cancels g2 -> stock & presale_sold_count atomically rolled back
    r_cancel = client.post(
        f"/api/v1/consumer/gifts/{g2['gift_code']}/cancel",
        headers={"Authorization": f"Bearer {fx['sender_token']}"},
    )
    assert r_cancel.status_code == 200
    assert r_cancel.json()["status"] == "cancelled"
    with SessionLocal() as db:
        spec = db.get(ProductSpec, fx["spec_id"])
        prod = db.get(Product, fx["product_id"])
        assert spec is not None and spec.stock_quantity == 8
        assert prod is not None and prod.stock_quantity == 8 and prod.presale_sold_count == 14

    # 4. Guest views public gift card without auth
    r_pub = client.get(f"/api/v1/gifts/{g1['gift_code']}")
    assert r_pub.status_code == 200
    assert r_pub.json()["blessing_text"] == "冬至安康，尝尝刚采的高山鲜玉米！"
    assert r_pub.json()["grants_membership_on_claim"] is True

    # 5. Non-member recipient claims gift -> succeeds & auto-activates private membership + welcome points!
    r_claim = client.post(
        f"/api/v1/consumer/gifts/{g1['gift_code']}/claim",
        headers={"Authorization": f"Bearer {fx['recipient_token']}"},
        json={
            "recipient_name": "周小姐",
            "recipient_phone": "13800138000",
            "recipient_province": "四川省",
            "recipient_city": "成都市",
            "recipient_district": "高新区",
            "recipient_address_line": "天府大道中段 888 号",
        },
    )
    assert r_claim.status_code == 200, r_claim.text
    claimed = r_claim.json()
    assert claimed["status"] == "claimed"
    assert claimed["membership_auto_granted"] is True

    # Verify recipient is now an active private member with personal invite code
    with SessionLocal() as db:
        mem = db.get(ConsumerMembership, fx["recipient_id"])
        assert mem is not None and mem.status == "active" and mem.invited_by_user_id == fx["sender_id"]
        personal_code = db.query(MemberInviteCode).filter(MemberInviteCode.owner_user_id == fx["recipient_id"]).first()
        assert personal_code is not None

    # Double claim rejected with 409
    r_dup = client.post(
        f"/api/v1/consumer/gifts/{g1['gift_code']}/claim",
        headers={"Authorization": f"Bearer {fx['sender_token']}"},
        json={
            "recipient_name": "重复领",
            "recipient_phone": "13900139000",
            "recipient_province": "重庆市",
            "recipient_city": "重庆市",
            "recipient_district": "渝北区",
            "recipient_address_line": "演示路 1 号",
        },
    )
    assert r_dup.status_code == 409


def test_presale_calendar_reminders_and_merchant_update_keeps_approval():
    fx = _setup_fixture()
    client = TestClient(app)

    # 1. Public presale calendar lists our seeded presale product
    r_cal = client.get("/api/v1/storefront/presale-calendar")
    assert r_cal.status_code == 200
    found = next((item for item in r_cal.json()["items"] if item["id"] == str(fx["product_id"])), None)
    assert found is not None
    assert found["solar_term"] == "冬至"
    assert found["presale_limit"] == 50
    assert found["reminded"] is False

    # 2. Consumer subscribes to harvest reminder (idempotent)
    r_rem = client.post(
        f"/api/v1/consumer/presale/{fx['product_id']}/remind",
        headers={"Authorization": f"Bearer {fx['sender_token']}"},
    )
    assert r_rem.status_code == 200
    assert r_rem.json()["reminded"] is True
    assert r_rem.json()["reminder_count"] == 1

    r_cal_auth = client.get(
        "/api/v1/storefront/presale-calendar",
        headers={"Authorization": f"Bearer {fx['sender_token']}"},
    )
    found_auth = next(item for item in r_cal_auth.json()["items"] if item["id"] == str(fx["product_id"]))
    assert found_auth["reminded"] is True
    assert found_auth["reminder_count"] == 1

    # 3. Cancel reminder
    r_unrem = client.delete(
        f"/api/v1/consumer/presale/{fx['product_id']}/remind",
        headers={"Authorization": f"Bearer {fx['sender_token']}"},
    )
    assert r_unrem.status_code == 200
    assert r_unrem.json()["reminded"] is False
    assert r_unrem.json()["reminder_count"] == 0

    # 4. Merchant updating ONLY presale schedule does NOT revoke approved review_status
    r_patch = client.patch(
        f"/api/v1/merchant/products/{fx['product_id']}",
        headers={"Authorization": f"Bearer {fx['merchant_token']}"},
        json={"solar_term": "小寒", "presale_limit": 80},
    )
    assert r_patch.status_code == 200, r_patch.text
    body = r_patch.json()
    assert body["review_status"] == "approved"
    assert body["solar_term"] == "小寒"
    assert body["presale_limit"] == 80

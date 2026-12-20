"""Round 2 P0/P1 hardening regression tests (P0-06, P0-07, P0-08, P1-03, P1-04, P1-11, P1-12)."""

from __future__ import annotations

import os
import subprocess
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.consumer_auth import create_consumer_token
from app.core.security import create_access_token, create_platform_access_token, hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.category import Category
from app.models.consumer_membership import ConsumerMembership
from app.models.consumer_message import ConsumerMessage
from app.models.merchant import Merchant, MerchantStaffBinding
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.phase6_p2 import PickupPoint
from app.models.product import Product, ProductSpec
from app.models.product_review_event import ProductQuickPriceLog
from app.models.qualification import QualificationApplication
from app.models.store import Store
from app.models.user import User

pytestmark = pytest.mark.skipif(
    os.environ.get("XIANLINJI_RUN_DB_TESTS") != "1",
    reason="Requires PostgreSQL + Redis (XIANLINJI_RUN_DB_TESTS=1)",
)


def _seed_round2_fixture():
    suffix = uuid.uuid4().hex[:8]
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        owner = User(email=f"r2-own-{suffix}@example.test", password_hash=hash_password("Pass1234!"), nickname="二轮店主", is_active=True)
        host = User(wechat_openid=f"wx-r2-host-{suffix}", nickname="二轮主播", is_active=True)
        verifier = User(wechat_openid=f"wx-r2-ver-{suffix}", nickname="二轮核销员", is_active=True)
        buyer = User(wechat_openid=f"wx-r2-buy-{suffix}", nickname="二轮会员", is_active=True)
        applicant = User(wechat_openid=f"wx-r2-app-{suffix}", nickname="待审商家", is_active=True)
        admin = User(email=f"r2-adm-{suffix}@example.test", password_hash=hash_password("Pass1234!"), nickname="二轮审核员", is_active=True, is_platform_admin=True)
        db.add_all([owner, host, verifier, buyer, applicant, admin])
        db.flush()

        db.add(ConsumerMembership(user_id=buyer.id, status="active", activated_at=now, expires_at=now + timedelta(days=365), invite_quota=5, invites_used=0))
        merchant = Merchant(owner_user_id=owner.id, business_name=f"二轮农场-{suffix}", status="approved", qualification_status="approved")
        app_merchant = Merchant(owner_user_id=applicant.id, business_name=f"申请农场-{suffix}", status="pending", qualification_status="pending", consumer_onboarding=True)
        db.add_all([merchant, app_merchant])
        db.flush()

        db.add_all([
            MerchantStaffBinding(merchant_id=merchant.id, user_id=host.id, role="host", label="场控主播", is_active=True),
            MerchantStaffBinding(merchant_id=merchant.id, user_id=verifier.id, role="verifier", label="门店核销", is_active=True),
        ])
        qual_app = QualificationApplication(
            merchant_id=app_merchant.id,
            entity_type="farmer",
            status="submitted",
            legal_name=f"申请农场-{suffix}",
            registration_number=f"91511500{suffix.upper()}",
            contact_name="申请人",
            contact_phone="13800138666",
            business_address="翠屏区南街 88 号",
            submitted_at=now,
        )
        store = Store(merchant_id=merchant.id, name=f"二轮门店-{suffix}", slug=f"r2-st-{suffix}", status="active")
        cat = Category(name=f"二轮分类-{suffix}", slug=f"r2-cat-{suffix}", sort_order=1)
        db.add_all([qual_app, store, cat])
        db.flush()

        prod = Product(
            store_id=store.id, category_id=cat.id, sku=f"R2-P-{suffix}", name=f"二轮茶-{suffix}",
            price=Decimal("100.00"), unit="盒", stock_quantity=30, status="on_sale", review_status="approved",
        )
        point = PickupPoint(store_id=store.id, name="二轮自提点", district="翠屏区", address="东街 22 号", is_active=True)
        db.add_all([prod, point])
        db.flush()

        order = ConsumerOrder(
            user_id=buyer.id, client_request_id=uuid.uuid4(), request_fingerprint=uuid.uuid4().hex,
            status="paid", fulfillment_mode="pickup", pickup_point_id=point.id,
            pickup_point_name_snapshot="二轮自提点", pickup_point_address_snapshot="东街 22 号",
            pickup_code=f"ZT-R2{suffix[:4].upper()}",
            recipient_name="收货会员", recipient_phone="13800138999",
            province="本地自提", city="翠屏区", district="二轮自提点", address_detail="东街 22 号",
            total_amount=Decimal("100.00"), wallet_applied_cents=10000, wallet_principal_cents=10000,
            expires_at=now + timedelta(minutes=15), paid_at=now,
        )
        db.add(order)
        db.flush()
        child = MerchantOrder(
            consumer_order_id=order.id, store_id=store.id, store_name_snapshot=store.name,
            status="awaiting_fulfillment", subtotal_amount=Decimal("100.00"), delivery_fee=Decimal("0.00"),
        )
        db.add(child)
        db.flush()
        db.add(OrderItem(
            merchant_order_id=child.id, product_id=prod.id, product_name_snapshot=prod.name,
            product_sku_snapshot=prod.sku, unit_snapshot="盒", unit_price=Decimal("100.00"),
            quantity=1, line_total=Decimal("100.00"),
        ))
        db.commit()

        return {
            "suffix": suffix,
            "prod_id": prod.id,
            "point_id": point.id,
            "order_id": order.id,
            "child_id": child.id,
            "order_pickup_code": order.pickup_code,
            "app_merchant_id": app_merchant.id,
            "qual_app_id": qual_app.id,
            "applicant_id": applicant.id,
            "owner_h": {"Authorization": f"Bearer {create_access_token(owner.id, merchant.id)[0]}"},
            "host_h": {"Authorization": f"Bearer {create_access_token(host.id, merchant.id)[0]}"},
            "ver_h": {"Authorization": f"Bearer {create_access_token(verifier.id, merchant.id)[0]}"},
            "buyer_h": {"Authorization": f"Bearer {create_consumer_token(buyer.id)[0]}"},
            "admin_h": {"Authorization": f"Bearer {create_platform_access_token(admin.id)[0]}"},
        }


def test_p0_06_two_step_pickup_preview_and_offline_payment_confirm_guard():
    fx = _seed_round2_fixture()
    client = TestClient(app)

    # 1. Create offline pickup reservation
    r_res = client.post(
        "/api/v1/consumer/pickup-reservations",
        headers=fx["buyer_h"],
        json={"pickup_point_id": str(fx["point_id"]), "product_id": str(fx["prod_id"]), "quantity": 2, "contact_name": "线下预约人", "contact_phone": "13800138777"},
    )
    assert r_res.status_code == 201, r_res.text
    res_code = r_res.json()["pickup_code"]

    # 2. Preview offline reservation returns unpaid warning WITHOUT modifying status
    r_prev = client.post("/api/v1/merchant/pickup/preview-code", headers=fx["ver_h"], json={"pickup_code": res_code})
    assert r_prev.status_code == 200, r_prev.text
    prev = r_prev.json()
    assert prev["kind"] == "reservation"
    assert prev["is_paid_online"] is False
    assert prev["requires_offline_payment_confirm"] is True
    assert "未线上付款" in prev["payment_notice"]

    # 3. Direct verify without confirm_offline_payment=True MUST be rejected (409)
    r_bad = client.post("/api/v1/merchant/pickup/verify-code", headers=fx["ver_h"], json={"pickup_code": res_code})
    assert r_bad.status_code == 409, r_bad.text

    # 4. Confirmed offline verification succeeds
    r_ok = client.post(
        "/api/v1/merchant/pickup/verify-code",
        headers=fx["ver_h"],
        json={"pickup_code": res_code, "confirm_offline_payment": True},
    )
    assert r_ok.status_code == 200, r_ok.text
    assert r_ok.json()["offline_payment_confirmed"] is True

    # 5. Paid online pickup order preview marks is_paid_online=True and verifies cleanly
    r_oprev = client.post("/api/v1/merchant/pickup/preview-code", headers=fx["ver_h"], json={"pickup_code": fx["order_pickup_code"]})
    assert r_oprev.status_code == 200, r_oprev.text
    assert r_oprev.json()["is_paid_online"] is True
    assert r_oprev.json()["requires_offline_payment_confirm"] is False


def test_p0_07_prod_preflight_blocks_missing_or_false_private_membership_gate():
    script = Path(__file__).resolve().parents[2] / "infra" / "scripts" / "prod-preflight.sh"
    assert script.exists()
    base_env = (
        "DOMAIN=shop.example.com\n"
        "POSTGRES_PASSWORD=StrongPassWord_2026_Prod_987654\n"
        "JWT_SECRET=abcdefghijklmnopqrstuvwxyz0123456789ABCDEF\n"
        "LIVE_MEDIA_WEBHOOK_SECRET=webhook_secret_very_strong_123456\n"
        "CONSUMER_DEV_AUTH_ENABLED=false\n"
        "WALLET_DEMO_TOPUP_ENABLED=false\n"
        "SOCIAL_GIFT_ENABLED=false\n"
        "AFFILIATE_MANUAL_PAYOUT_ENABLED=false\n"
        "AFFILIATE_SANDBOX_PAYOUT_ENABLED=false\n"
    )
    with tempfile.TemporaryDirectory() as tmpdir:
        missing_file = Path(tmpdir) / "missing.env"
        missing_file.write_text(base_env, encoding="utf-8")
        res_missing = subprocess.run(["bash", str(script), str(missing_file)], capture_output=True, text=True, timeout=15)
        assert res_missing.returncode != 0
        assert "PRIVATE_MEMBERSHIP_GATE_ENABLED" in res_missing.stdout

        false_file = Path(tmpdir) / "false.env"
        false_file.write_text(base_env + "PRIVATE_MEMBERSHIP_GATE_ENABLED=false\n", encoding="utf-8")
        res_false = subprocess.run(["bash", str(script), str(false_file)], capture_output=True, text=True, timeout=15)
        assert res_false.returncode != 0
        assert "PRIVATE_MEMBERSHIP_GATE_ENABLED" in res_false.stdout


def test_p0_08_and_p1_11_merchant_role_least_privilege_and_capabilities():
    fx = _seed_round2_fixture()
    client = TestClient(app)

    # 1. Host CANNOT read orders, order detail, buyer PII, or after-sales (403)
    assert client.get("/api/v1/merchant/orders", headers=fx["host_h"]).status_code == 403
    assert client.get(f"/api/v1/merchant/orders/{fx['child_id']}", headers=fx["host_h"]).status_code == 403
    assert client.get("/api/v1/merchant/after-sales", headers=fx["host_h"]).status_code == 403

    # 2. Verifier CAN read orders for fulfillment, but gets NO financial reconciliation summary & capabilities.review_after_sales=False
    r_ver_ov = client.get("/api/v1/merchant/mobile/overview", headers=fx["ver_h"])
    assert r_ver_ov.status_code == 200
    assert r_ver_ov.json()["capabilities"]["review_after_sales"] is False
    assert r_ver_ov.json()["capabilities"]["verify_pickup"] is True
    assert r_ver_ov.json()["kpis"]["today_gmv_yuan"] == "0.00"

    r_ver_det = client.get(f"/api/v1/merchant/orders/{fx['child_id']}", headers=fx["ver_h"])
    assert r_ver_det.status_code == 200
    assert "reconciliation" not in r_ver_det.json()

    # 3. Owner gets full reconciliation and review_after_sales=True
    r_own_ov = client.get("/api/v1/merchant/mobile/overview", headers=fx["owner_h"])
    assert r_own_ov.status_code == 200
    assert r_own_ov.json()["capabilities"]["review_after_sales"] is True

    r_own_det = client.get(f"/api/v1/merchant/orders/{fx['child_id']}", headers=fx["owner_h"])
    assert r_own_det.status_code == 200
    assert "reconciliation" in r_own_det.json()


def test_p1_03_p1_04_p1_12_persistent_price_cap_spec_rereview_and_onboarding_target():
    fx = _seed_round2_fixture()
    client = TestClient(app)

    # 1. P1-03: Persistent 24h rolling cap blocks compounded >20% raise using DB logs (no Redis dependency)
    r1 = client.post(f"/api/v1/merchant/products/{fx['prod_id']}/quick-update", headers=fx["owner_h"], json={"price": "115.00"})
    assert r1.status_code == 200, r1.text
    with SessionLocal() as db:
        logs = db.query(ProductQuickPriceLog).filter_by(product_id=fx["prod_id"]).all()
        assert len(logs) == 1
        assert logs[0].price_before == Decimal("100.00")
        assert logs[0].price_after == Decimal("115.00")
    # Second hike 115 -> 125 exceeds 100 * 1.20 = 120 -> 409
    r2 = client.post(f"/api/v1/merchant/products/{fx['prod_id']}/quick-update", headers=fx["owner_h"], json={"price": "125.00"})
    assert r2.status_code == 409, r2.text
    # Price decrease 115 -> 95 always allowed
    r3 = client.post(f"/api/v1/merchant/products/{fx['prod_id']}/quick-update", headers=fx["owner_h"], json={"price": "95.00"})
    assert r3.status_code == 200, r3.text

    # 2. P1-04: Adding OR deleting a spec on an approved product invalidates approval and takes it off_sale
    r_add = client.post(
        f"/api/v1/merchant/products/{fx['prod_id']}/specs",
        headers=fx["owner_h"],
        json={"label": "礼盒装", "sku": f"R2-SP-{fx['suffix']}", "unit": "盒", "price": "95.00", "stock_quantity": 10},
    )
    assert r_add.status_code == 201, r_add.text
    spec_id = r_add.json()["id"]
    with SessionLocal() as db:
        p = db.get(Product, fx["prod_id"])
        assert p.review_status == "unsubmitted"
        assert p.status == "off_sale"
        # Re-approve to test delete invalidation
        p.review_status = "approved"
        p.status = "on_sale"
        db.commit()

    r_del = client.delete(f"/api/v1/merchant/products/{fx['prod_id']}/specs/{spec_id}", headers=fx["owner_h"])
    assert r_del.status_code == 204
    with SessionLocal() as db:
        p = db.get(Product, fx["prod_id"])
        assert p.review_status == "unsubmitted"
        assert p.status == "off_sale"

    # 3. P1-12: Qualification review & merchant activation notifications target /pages/merchant/onboarding
    r_rev = client.post(
        f"/api/v1/platform/verifications/{fx['qual_app_id']}/review",
        headers=fx["admin_h"],
        json={"decision": "approved", "note": "资质齐全"},
    )
    assert r_rev.status_code == 200, r_rev.text
    r_act = client.post(f"/api/v1/platform/merchants/{fx['app_merchant_id']}/activate", headers=fx["admin_h"])
    assert r_act.status_code == 200, r_act.text
    with SessionLocal() as db:
        msgs = db.query(ConsumerMessage).filter_by(user_id=fx["applicant_id"]).all()
        assert len(msgs) >= 2
        assert all(m.target == "/pages/merchant/onboarding" for m in msgs)

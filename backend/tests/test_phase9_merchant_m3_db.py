"""Database integration tests for Phase 9 (M3): Mobile Merchant Staff RBAC, Directed Onboarding & Alerts.

Covers:
1. Staff invite creation (STF-XXXXXX), one-time redemption, verifier/host RBAC isolation, role switch, and immediate revocation
2. Directed platform onboarding invites (MCH-XXXXXX) unlocking private onboarding while global switch is disabled
3. Merchant mobile alert preferences defaults, toggle updates, and WeChat subscribe quota persistence
"""

from __future__ import annotations

import os
import uuid
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.v1.routes import qualification
from app.core.consumer_auth import create_consumer_token
from app.core.security import (
    create_access_token,
    create_platform_access_token,
    hash_password,
)
from app.db.session import SessionLocal
from app.main import app
from app.models.category import Category
from app.models.merchant import (
    Merchant,
    MerchantAlertPreference,
    MerchantOnboardingInvite,
    MerchantStaffBinding,
)
from app.models.product import Product
from app.models.store import Store
from app.models.user import User

pytestmark = pytest.mark.skipif(
    os.environ.get("XIANLINJI_RUN_DB_TESTS") != "1",
    reason="Set XIANLINJI_RUN_DB_TESTS=1 to run PostgreSQL integration tests",
)

_OWNER_PASSWORD = "MerchantPass-2026!"


def _setup_fixture() -> dict:
    suffix = uuid.uuid4().hex[:8]
    owner_email = f"p9ma_{suffix}@example.test"
    with SessionLocal() as db:
        admin = User(
            email=f"p9admin_{suffix}@example.test",
            nickname="P9平台管理员",
            password_hash=hash_password("AdminPass-2026!"),
            is_active=True,
            is_platform_admin=True,
        )
        owner = User(
            email=owner_email,
            nickname="P9商家店主",
            password_hash=hash_password(_OWNER_PASSWORD),
            is_active=True,
        )
        consumer1 = User(
            wechat_openid=f"wx-p9c1-{suffix}",
            nickname="P9微信用户1",
            is_active=True,
        )
        consumer2 = User(
            wechat_openid=f"wx-p9c2-{suffix}",
            nickname="P9微信用户2",
            is_active=True,
        )
        db.add_all([admin, owner, consumer1, consumer2])
        db.flush()

        merchant = Merchant(
            owner_user_id=owner.id,
            business_name=f"自戎生态农场-{suffix}",
            status="approved",
            qualification_status="approved",
        )
        db.add(merchant)
        db.flush()

        store = Store(
            merchant_id=merchant.id,
            name=f"自戎生态门店-{suffix}",
            slug=f"p9-store-{suffix}",
            status="active",
        )
        category = Category(
            name=f"生态鲜品-{suffix}",
            slug=f"p9-cat-{suffix}",
            sort_order=1,
            is_active=True,
        )
        db.add_all([store, category])
        db.flush()

        product = Product(
            store_id=store.id,
            category_id=category.id,
            sku=f"P9-PROD-{suffix}",
            name="生态直供鲜果礼盒",
            unit="箱",
            price=Decimal("88.00"),
            list_price=Decimal("108.00"),
            stock_quantity=20,
            origin_place="自贡贡井生态果园",
            status="on_sale",
            review_status="approved",
        )
        db.add(product)
        db.commit()

        admin_token, _ = create_platform_access_token(admin.id)
        owner_token, _ = create_access_token(owner.id, merchant.id)
        consumer1_token, _ = create_consumer_token(consumer1.id)
        consumer2_token, _ = create_consumer_token(consumer2.id)

        return {
            "suffix": suffix,
            "admin_headers": {"Authorization": f"Bearer {admin_token}"},
            "owner_id": owner.id,
            "owner_email": owner_email,
            "merchant_id": merchant.id,
            "owner_headers": {"Authorization": f"Bearer {owner_token}"},
            "store_id": store.id,
            "product_id": product.id,
            "consumer1_id": consumer1.id,
            "consumer1_headers": {"Authorization": f"Bearer {consumer1_token}"},
            "consumer2_id": consumer2.id,
            "consumer2_headers": {"Authorization": f"Bearer {consumer2_token}"},
        }


def test_staff_invite_rbac_isolation_and_revocation():
    fx = _setup_fixture()
    client = TestClient(app)
    pid = str(fx["product_id"])

    # 1. Owner creates two 24h one-time invites: verifier & host
    r_inv_verifier = client.post(
        "/api/v1/merchant/mobile/staff/invites",
        headers=fx["owner_headers"],
        json={"role": "verifier", "note": "门店自提核销员", "expires_hours": 24},
    )
    assert r_inv_verifier.status_code == 201, r_inv_verifier.text
    verifier_invite = r_inv_verifier.json()
    assert verifier_invite["code"].startswith("STF-")
    assert verifier_invite["role"] == "verifier"

    r_inv_host = client.post(
        "/api/v1/merchant/mobile/staff/invites",
        headers=fx["owner_headers"],
        json={"role": "host", "note": "产地直播主播", "expires_hours": 24},
    )
    assert r_inv_host.status_code == 201, r_inv_host.text
    host_invite = r_inv_host.json()
    assert host_invite["code"].startswith("STF-")
    assert host_invite["role"] == "host"

    # 2. Consumer 1 redeems the verifier invite; reusing it fails with 409
    r_accept_1 = client.post(
        "/api/v1/consumer/merchant-portal/accept-staff-invite",
        headers=fx["consumer1_headers"],
        json={"code": verifier_invite["code"]},
    )
    assert r_accept_1.status_code == 200, r_accept_1.text
    accepted_1 = r_accept_1.json()
    assert accepted_1["role"] == "verifier"
    assert accepted_1["bound"] is True
    assert accepted_1["merchant_id"] == str(fx["merchant_id"])
    verifier_headers = {"Authorization": f"Bearer {accepted_1['access_token']}"}

    r_reuse = client.post(
        "/api/v1/consumer/merchant-portal/accept-staff-invite",
        headers=fx["consumer2_headers"],
        json={"code": verifier_invite["code"]},
    )
    assert r_reuse.status_code == 409, r_reuse.text

    # 3. Verify verifier RBAC permissions
    r_v_ov = client.get("/api/v1/merchant/mobile/overview", headers=verifier_headers)
    assert r_v_ov.status_code == 200, r_v_ov.text
    assert r_v_ov.json()["role"] == "verifier"

    assert (
        client.post(
            f"/api/v1/merchant/products/{pid}/quick-update",
            headers=verifier_headers,
            json={"stock_quantity": 18},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/merchant/live/sessions",
            headers=verifier_headers,
            json={
                "store_id": str(fx["store_id"]),
                "title": f"越权开播测试-{fx['suffix']}",
                "stream_mode": "self_hosted",
                "product_ids": [pid],
            },
        ).status_code
        == 403
    )
    assert (
        client.get("/api/v1/merchant/mobile/staff", headers=verifier_headers).status_code == 403
    )

    # 4. Consumer 2 redeems the host invite and verify host RBAC permissions
    r_accept_2 = client.post(
        "/api/v1/consumer/merchant-portal/accept-staff-invite",
        headers=fx["consumer2_headers"],
        json={"code": host_invite["code"]},
    )
    assert r_accept_2.status_code == 200, r_accept_2.text
    accepted_2 = r_accept_2.json()
    assert accepted_2["role"] == "host"
    assert accepted_2["bound"] is True
    host_headers = {"Authorization": f"Bearer {accepted_2['access_token']}"}

    r_h_upd = client.post(
        f"/api/v1/merchant/products/{pid}/quick-update",
        headers=host_headers,
        json={"stock_quantity": 15, "expected_stock_quantity": 20},
    )
    assert r_h_upd.status_code == 200, r_h_upd.text
    assert r_h_upd.json()["stock_quantity"] == 15

    r_h_live = client.post(
        "/api/v1/merchant/live/sessions",
        headers=host_headers,
        json={
            "store_id": str(fx["store_id"]),
            "title": f"主播场控开播测试-{fx['suffix']}",
            "description": "M3 员工角色 RBAC 联调",
            "stream_mode": "self_hosted",
            "product_ids": [pid],
        },
    )
    assert r_h_live.status_code == 201, r_h_live.text
    assert r_h_live.json()["status"] == "draft"

    assert (
        client.post(
            "/api/v1/merchant/pickup/verify-code",
            headers=host_headers,
            json={"pickup_code": "ZT-123456"},
        ).status_code
        == 403
    )
    assert client.get("/api/v1/merchant/mobile/staff", headers=host_headers).status_code == 403

    # 5. Owner lists staff, switches Consumer 1 to host, then revokes Consumer 1
    r_staff = client.get("/api/v1/merchant/mobile/staff", headers=fx["owner_headers"])
    assert r_staff.status_code == 200, r_staff.text
    staff_rows = r_staff.json()["staff"]
    binding_c1 = next((s for s in staff_rows if s["user_id"] == str(fx["consumer1_id"])), None)
    assert binding_c1 is not None
    assert binding_c1["role"] == "verifier"
    binding_id = binding_c1["id"]

    r_switch = client.post(
        f"/api/v1/merchant/mobile/staff/{binding_id}/role",
        headers=fx["owner_headers"],
        json={"role": "host", "label": "转岗主播场控"},
    )
    assert r_switch.status_code == 200, r_switch.text
    assert r_switch.json()["role"] == "host"
    assert r_switch.json()["label"] == "转岗主播场控"

    r_v_after_switch = client.get("/api/v1/merchant/mobile/overview", headers=verifier_headers)
    assert r_v_after_switch.status_code == 200, r_v_after_switch.text
    assert r_v_after_switch.json()["role"] == "host"

    r_revoke = client.delete(
        f"/api/v1/merchant/mobile/staff/{binding_id}",
        headers=fx["owner_headers"],
    )
    assert r_revoke.status_code == 204, r_revoke.text

    # Existing JWT for Consumer 1 is immediately rejected
    assert (
        client.get("/api/v1/merchant/mobile/overview", headers=verifier_headers).status_code
        == 403
    )
    with SessionLocal() as db:
        row = db.get(MerchantStaffBinding, uuid.UUID(binding_id))
        assert row is not None and row.is_active is False


def test_directed_merchant_onboarding_invite_flow(monkeypatch, tmp_path):
    settings = qualification.get_settings().model_copy(update={"consumer_onboarding_enabled": False})
    monkeypatch.setattr(qualification, "get_settings", lambda: settings)
    monkeypatch.setattr(qualification, "EVIDENCE_DIR", tmp_path / "evidence")

    fx = _setup_fixture()
    client = TestClient(app)
    base = "/api/v1/consumer/merchant-onboarding"
    app_payload = {
        "entity_type": "farmer",
        "legal_name": f"定向受邀生态农场-{fx['suffix']}",
        "contact_name": "李农户",
        "contact_phone": "13800138999",
        "business_address": "自贡市贡井区生态农业示范园 6 号",
    }

    # 1. Uninvited consumer is blocked while global consumer onboarding is disabled
    r_blocked = client.post(base, headers=fx["consumer1_headers"], json=app_payload)
    assert r_blocked.status_code == 503, r_blocked.text

    # 2. Platform admin issues a directed max_uses=1 invite code (MCH-XXXXXX)
    r_issue = client.post(
        "/api/v1/platform/merchant-invites",
        headers=fx["admin_headers"],
        json={"label": f"受邀示范农户-{fx['suffix']}", "max_uses": 1, "expires_days": 30},
    )
    assert r_issue.status_code == 201, r_issue.text
    invite = r_issue.json()
    invite_code = invite["code"]
    assert invite_code.startswith("MCH-")
    assert invite["max_uses"] == 1
    assert invite["used_count"] == 0

    # 3. Consumer 1 redeems the invite; Consumer 2 gets 409 because max_uses=1 is exhausted
    r_unlock_1 = client.post(
        f"{base}/unlock-invite",
        headers=fx["consumer1_headers"],
        json={"code": invite_code},
    )
    assert r_unlock_1.status_code == 200, r_unlock_1.text
    unlocked = r_unlock_1.json()
    assert unlocked["unlocked"] is True
    unlocked_merchant_id = unlocked["merchant_id"]

    r_unlock_2 = client.post(
        f"{base}/unlock-invite",
        headers=fx["consumer2_headers"],
        json={"code": invite_code},
    )
    assert r_unlock_2.status_code == 409, r_unlock_2.text

    with SessionLocal() as db:
        db_invite = db.get(MerchantOnboardingInvite, uuid.UUID(invite["id"]))
        assert db_invite is not None and db_invite.used_count == 1

    # 4. Invited consumer creates draft, uploads proofs, and submits even while global switch is False
    r_draft = client.post(base, headers=fx["consumer1_headers"], json=app_payload)
    assert r_draft.status_code == 201, r_draft.text
    draft = r_draft.json()
    assert draft["merchant_id"] == unlocked_merchant_id
    app_id = draft["id"]

    evidence = b"%PDF-1.4\n" + b"synthetic m3 directed onboarding proof\n" * 2
    for doc_type in ("identity_proof", "agriculture_proof"):
        r_upload = client.post(
            f"{base}/{app_id}/documents",
            headers=fx["consumer1_headers"],
            data={"document_type": doc_type},
            files={"file": (f"{doc_type}.pdf", evidence, "application/pdf")},
        )
        assert r_upload.status_code == 201, r_upload.text

    r_submit = client.post(f"{base}/{app_id}/submit", headers=fx["consumer1_headers"])
    assert r_submit.status_code == 200, r_submit.text
    assert r_submit.json()["status"] == "submitted"


def test_merchant_mobile_alert_preferences_and_subscribe_quota():
    fx = _setup_fixture()
    client = TestClient(app)

    # Bind consumer 1 as the merchant owner's WeChat mobile session
    r_bind = client.post(
        "/api/v1/consumer/merchant-portal/bind",
        headers=fx["consumer1_headers"],
        json={
            "email": fx["owner_email"],
            "password": _OWNER_PASSWORD,
            "bind_current_wechat": True,
        },
    )
    assert r_bind.status_code == 200, r_bind.text
    merchant_headers = {"Authorization": f"Bearer {r_bind.json()['access_token']}"}

    # 1. Default alert preferences before any write
    r_default = client.get("/api/v1/merchant/mobile/alerts", headers=merchant_headers)
    assert r_default.status_code == 200, r_default.text
    defaults = r_default.json()
    assert defaults["notify_new_order"] is True
    assert defaults["notify_pickup_order"] is True
    assert defaults["notify_after_sale"] is True
    assert defaults["notify_low_stock"] is False
    assert defaults["subscribe_quota"] == 0

    # 2. Update toggles and add subscribe quota
    r_update = client.post(
        "/api/v1/merchant/mobile/alerts",
        headers=merchant_headers,
        json={
            "notify_low_stock": True,
            "notify_new_order": False,
            "subscribe_granted_count": 2,
        },
    )
    assert r_update.status_code == 200, r_update.text
    updated = r_update.json()
    assert updated["notify_new_order"] is False
    assert updated["notify_low_stock"] is True
    assert updated["notify_pickup_order"] is True
    assert updated["notify_after_sale"] is True
    assert updated["subscribe_quota"] == 2

    # 3. Refetch and verify database persistence
    r_refetch = client.get("/api/v1/merchant/mobile/alerts", headers=merchant_headers)
    assert r_refetch.status_code == 200, r_refetch.text
    refetched = r_refetch.json()
    assert refetched["notify_new_order"] is False
    assert refetched["notify_low_stock"] is True
    assert refetched["notify_pickup_order"] is True
    assert refetched["notify_after_sale"] is True
    assert refetched["subscribe_quota"] == 2

    with SessionLocal() as db:
        pref = db.scalar(
            select(MerchantAlertPreference).where(
                MerchantAlertPreference.merchant_id == fx["merchant_id"],
                MerchantAlertPreference.user_id == fx["consumer1_id"],
            )
        )
        assert pref is not None
        assert pref.notify_new_order is False
        assert pref.notify_low_stock is True
        assert pref.subscribe_quota == 2

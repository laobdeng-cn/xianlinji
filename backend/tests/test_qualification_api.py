"""End-to-end qualification review, including private evidence access and public gating."""

import os
import uuid
from decimal import Decimal

os.environ.setdefault("POSTGRES_PASSWORD", "local-test-only-not-a-real-password")
os.environ.setdefault("JWT_SECRET", "local-test-only-jwt-secret-do-not-use-in-production")

import fakeredis
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.v1.routes import merchant as merchant_routes, qualification as routes
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models import Category, Merchant, Product, Store, User


@pytest.fixture
def context(tmp_path, monkeypatch):
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)

    @event.listens_for(engine, "connect")
    def register_uuid(dbapi_connection, _connection_record):
        dbapi_connection.create_function("gen_random_uuid", 0, lambda: uuid.uuid4().hex)

    Base.metadata.create_all(engine)
    mock_redis = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(merchant_routes, "redis_client", mock_redis)
    monkeypatch.setattr(routes, "redis_client", mock_redis)
    monkeypatch.setattr(routes, "EVIDENCE_DIR", tmp_path / "qualification-docs")
    owner_id, admin_id, other_id = (uuid.uuid4() for _ in range(3))
    merchant_id, store_id, category_id, product_id, other_merchant_id = (uuid.uuid4() for _ in range(5))
    with Session(engine) as db:
        db.add_all([
            User(id=owner_id, email="merchant@demo.invalid", password_hash=hash_password("merchant-pass-1234"), nickname="农场商家"),
            User(id=admin_id, email="reviewer@demo.invalid", password_hash=hash_password("reviewer-pass-1234"), nickname="平台管理员", is_platform_admin=True),
            User(id=other_id, email="other@demo.invalid", password_hash=hash_password("other-password-123"), nickname="其他用户"),
            Merchant(id=merchant_id, owner_user_id=owner_id, business_name="第一农场", status="approved"),
            Merchant(id=other_merchant_id, owner_user_id=other_id, business_name="第二农场", status="approved"),
            Category(id=category_id, name="蔬菜", slug="vegetable-test"),
            Store(id=store_id, merchant_id=merchant_id, name="第一农场商铺", slug="farm-test", status="active"),
            Product(id=product_id, store_id=store_id, category_id=category_id, sku="F-001", name="青菜", unit="500g", price=Decimal("12.80"), stock_quantity=10, status="on_sale", review_status="approved"),
        ])
        db.commit()

    def override_db():
        with Session(engine, expire_on_commit=False) as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as client:
        yield client, {"owner_id": owner_id, "admin_id": admin_id, "merchant_id": merchant_id,
                       "store_id": store_id, "product_id": product_id, "category_id": category_id}, tmp_path, engine
    app.dependency_overrides.clear()
    engine.dispose()


def login(client, email, password, platform=False):
    prefix = "platform" if platform else "merchant"
    response = client.post(f"/api/v1/{prefix}/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def start(client, auth):
    response = client.post("/api/v1/merchant/qualification", headers=auth, json={
        "entity_type": "farmer", "legal_name": "种菜人张三", "contact_name": "张三",
        "contact_phone": "13800138000", "business_address": "重庆市渝北区某农场测试地址",
    })
    assert response.status_code == 201, response.text
    return response.json()["id"]


PDF_CONTENT = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"


def upload(client, auth, application_id, document_type):
    return client.post(
        f"/api/v1/merchant/qualification/{application_id}/documents", headers=auth,
        data={"document_type": document_type}, files={"file": ("evidence.pdf", PDF_CONTENT, "application/pdf")},
    )


def test_human_review_gates_public_store_and_product(context):
    client, ids, tmp_path, _engine = context
    merchant_auth = login(client, "merchant@demo.invalid", "merchant-pass-1234")
    reviewer_auth = login(client, "reviewer@demo.invalid", "reviewer-pass-1234", platform=True)
    assert client.get("/api/v1/stores").json()["total"] == 0
    assert client.get("/api/v1/products").json()["total"] == 0
    assert client.post("/api/v1/merchant/products", headers=merchant_auth, json={
        "store_id": str(ids["store_id"]), "category_id": str(ids["category_id"]),
        "sku": "F-002", "name": "新菜", "unit": "500g", "price": "2.00", "status": "on_sale",
    }).status_code == 422
    application_id = start(client, merchant_auth)
    assert client.post("/api/v1/merchant/qualification", headers=merchant_auth, json={
        "entity_type": "farmer", "legal_name": "张三", "contact_name": "张三", "contact_phone": "13800138000", "business_address": "重庆某农场123号",
    }).status_code == 409
    assert client.post(f"/api/v1/merchant/qualification/{application_id}/submit", headers=merchant_auth).status_code == 422
    invalid = client.post(f"/api/v1/merchant/qualification/{application_id}/documents", headers=merchant_auth,
                          data={"document_type": "identity_proof"}, files={"file": ("evil.html", b"<html>...</html>", "text/html")})
    assert invalid.status_code == 422
    id_upload = upload(client, merchant_auth, application_id, "identity_proof")
    assert id_upload.status_code == 201, id_upload.text
    assert upload(client, merchant_auth, application_id, "agriculture_proof").status_code == 201
    url = f"/api/v1/merchant/qualification/{application_id}/documents/{id_upload.json()['id']}"
    assert client.get(url).status_code == 401
    assert client.get(url, headers=merchant_auth).content == PDF_CONTENT
    other_auth = login(client, "other@demo.invalid", "other-password-123")
    assert client.get(url, headers=other_auth).status_code == 404
    assert client.get(f"/api/v1/platform/verifications/{application_id}", headers=merchant_auth).status_code == 401
    submission = client.post(f"/api/v1/merchant/qualification/{application_id}/submit", headers=merchant_auth)
    assert submission.status_code == 200 and submission.json()["status"] == "submitted", submission.text
    assert upload(client, merchant_auth, application_id, "business_license").status_code == 409
    assert client.get("/api/v1/platform/verifications", headers=reviewer_auth).json()["total"] == 1
    assert client.get(f"/api/v1/platform/verifications/{application_id}/documents/{id_upload.json()['id']}", headers=reviewer_auth).content == PDF_CONTENT
    decision = client.post(f"/api/v1/platform/verifications/{application_id}/review", headers=reviewer_auth,
                           json={"decision": "approved", "note": "人工核验主体信息与证明材料一致"})
    assert decision.status_code == 200 and decision.json()["status"] == "approved", decision.text
    assert client.get("/api/v1/stores").json()["total"] == 1
    assert client.get("/api/v1/products").json()["total"] == 1
    assert client.get("/api/v1/merchant/me", headers=merchant_auth).json()["qualification_status"] == "approved"
    assert client.post(f"/api/v1/platform/verifications/{application_id}/review", headers=reviewer_auth,
                       json={"decision": "rejected", "note": "不能重复审核申请"}).status_code == 409
    assert len(list((tmp_path / "qualification-docs").iterdir())) == 2


def test_rejection_allows_new_application_but_keeps_audit_history(context):
    client, ids, _, _engine = context
    merchant_auth = login(client, "merchant@demo.invalid", "merchant-pass-1234")
    reviewer_auth = login(client, "reviewer@demo.invalid", "reviewer-pass-1234", platform=True)
    application_id = start(client, merchant_auth)
    assert upload(client, merchant_auth, application_id, "identity_proof").status_code == 201
    assert upload(client, merchant_auth, application_id, "agriculture_proof").status_code == 201
    assert client.post(f"/api/v1/merchant/qualification/{application_id}/submit", headers=merchant_auth).status_code == 200
    assert client.post(f"/api/v1/platform/verifications/{application_id}/review", headers=reviewer_auth,
                       json={"decision": "rejected", "note": "证明文件需要更新"}).status_code == 200
    assert client.get("/api/v1/products").json()["total"] == 0
    status = client.get("/api/v1/merchant/qualification", headers=merchant_auth).json()
    assert status["qualification_status"] == "rejected"
    assert status["applications"][0]["review_note"] == "证明文件需要更新"
    assert start(client, merchant_auth) != application_id
    assert client.get("/api/v1/merchant/qualification", headers=merchant_auth).json()["applications"][1]["status"] == "rejected"


def test_platform_role_cannot_be_self_granted(context):
    client, ids, _, _engine = context
    merchant_auth = login(client, "merchant@demo.invalid", "merchant-pass-1234")
    assert client.post("/api/v1/platform/auth/login", json={"email": "merchant@demo.invalid", "password": "merchant-pass-1234"}).status_code == 401
    assert client.get("/api/v1/platform/verifications").status_code == 401
    assert client.post("/api/v1/merchant/auth/login", json={"email": "reviewer@demo.invalid", "password": "reviewer-pass-1234"}).status_code == 401


def test_reviewer_cannot_approve_own_merchant(context):
    client, ids, _, engine = context
    merchant_auth = login(client, "merchant@demo.invalid", "merchant-pass-1234")
    reviewer_auth = login(client, "reviewer@demo.invalid", "reviewer-pass-1234", platform=True)
    application_id = start(client, merchant_auth)
    assert upload(client, merchant_auth, application_id, "identity_proof").status_code == 201
    assert upload(client, merchant_auth, application_id, "agriculture_proof").status_code == 201
    assert client.post(f"/api/v1/merchant/qualification/{application_id}/submit", headers=merchant_auth).status_code == 200
    with Session(engine) as db:
        merchant = db.get(Merchant, ids["merchant_id"])
        merchant.owner_user_id = ids["admin_id"]
        db.commit()
    assert client.post(f"/api/v1/platform/verifications/{application_id}/review", headers=reviewer_auth,
                       json={"decision": "approved", "note": "自我审核应被拒绝"}).status_code == 403

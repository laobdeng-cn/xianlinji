"""Isolated product moderation and photo tests with no developer database writes."""

import io
import os
import uuid

os.environ.setdefault("POSTGRES_PASSWORD", "local-test-only-not-a-real-password")
os.environ.setdefault("JWT_SECRET", "local-test-only-jwt-secret-do-not-use-in-production")

import fakeredis
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.v1.routes import merchant as merchant_routes, qualification as qualification_routes
from app.core import product_images
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models import Category, Merchant, Store, User


@pytest.fixture
def context(tmp_path, monkeypatch):
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)

    @event.listens_for(engine, "connect")
    def register_uuid(conn, _record):
        conn.create_function("gen_random_uuid", 0, lambda: uuid.uuid4().hex)

    Base.metadata.create_all(engine)
    fake_redis = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(merchant_routes, "redis_client", fake_redis)
    monkeypatch.setattr(qualification_routes, "redis_client", fake_redis)
    monkeypatch.setattr(product_images, "IMAGE_DIR", tmp_path / "product-images")
    ids = {name: uuid.uuid4() for name in ("owner", "admin", "other", "merchant", "other_merchant", "store", "other_store", "category")}
    with Session(engine) as db:
        db.add_all([
            User(id=ids["owner"], email="grower@demo.invalid", nickname="农户", password_hash=hash_password("grower-pass-1234")),
            User(id=ids["admin"], email="moderator@demo.invalid", nickname="审核员", password_hash=hash_password("moderator-pass-1234"), is_platform_admin=True),
            User(id=ids["other"], email="neighbor@demo.invalid", nickname="别家商户", password_hash=hash_password("neighbor-pass-1234")),
            Merchant(id=ids["merchant"], owner_user_id=ids["owner"], business_name="本地农场", status="approved", qualification_status="approved"),
            Merchant(id=ids["other_merchant"], owner_user_id=ids["other"], business_name="另一农场", status="approved", qualification_status="approved"),
            Category(id=ids["category"], name="果蔬", slug="farm-vegetables"),
            Store(id=ids["store"], merchant_id=ids["merchant"], name="农户商店", slug="my-farm", status="active"),
            Store(id=ids["other_store"], merchant_id=ids["other_merchant"], name="其他商店", slug="other-farm", status="active"),
        ])
        db.commit()

    def db_override():
        with Session(engine, expire_on_commit=False) as db:
            yield db

    app.dependency_overrides[get_db] = db_override
    with TestClient(app) as client:
        yield client, ids, engine
    app.dependency_overrides.clear()
    engine.dispose()


def login(client, email, password, *, platform=False):
    scope = "platform" if platform else "merchant"
    response = client.post(f"/api/v1/{scope}/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def create(client, ids, auth):
    response = client.post("/api/v1/merchant/products", headers=auth, json={
        "store_id": str(ids["store"]), "category_id": str(ids["category"]), "sku": "ORANGE-1",
        "name": "有机柑橘", "price": "18.90", "unit": "1kg", "stock_quantity": 10,
    })
    assert response.status_code == 201, response.text
    return response.json()["id"]


def photo_bytes() -> bytes:
    buffer = io.BytesIO()
    image = Image.new("RGB", (128, 96), (220, 140, 30))
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def upload(client, product_id, auth, photo=None):
    data = photo if photo is not None else photo_bytes()
    return client.post(f"/api/v1/merchant/products/{product_id}/image", headers=auth,
                       files={"file": ("orange.png", data, "image/png")})


def test_review_required_and_full_publish_cycle(context):
    client, ids, _ = context
    merchant = login(client, "grower@demo.invalid", "grower-pass-1234")
    reviewer = login(client, "moderator@demo.invalid", "moderator-pass-1234", platform=True)
    outsider = login(client, "neighbor@demo.invalid", "neighbor-pass-1234")
    product_id = create(client, ids, merchant)
    base = f"/api/v1/merchant/products/{product_id}"

    assert client.get("/api/v1/products").json()["total"] == 0
    assert client.post(f"{base}/submit-review", headers=merchant).status_code == 422
    assert client.post(f"{base}/publish", headers=merchant).status_code == 403
    assert client.patch(base, headers=merchant, json={"status": "on_sale"}).status_code == 422
    assert upload(client, product_id, merchant, b"not a real picture").status_code == 422
    assert upload(client, product_id, merchant).status_code == 200
    assert client.get(f"{base}/image").status_code == 401
    assert client.get(f"{base}/image", headers=outsider).status_code == 404
    private_image = client.get(f"{base}/image", headers=merchant)
    assert private_image.status_code == 200 and private_image.headers["content-type"].startswith("image/webp")
    assert client.get(f"/api/v1/products/{product_id}/image").status_code == 404
    assert client.get(f"/api/v1/platform/products/{product_id}/image", headers=reviewer).status_code == 200

    submission = client.post(f"{base}/submit-review", headers=merchant)
    assert submission.status_code == 200 and submission.json()["review_status"] == "pending"
    assert client.patch(base, headers=merchant, json={"name": "审核中的名称变更"}).status_code == 409
    assert upload(client, product_id, merchant).status_code == 409
    assert client.delete(base, headers=merchant).status_code == 409
    assert client.post(f"{base}/submit-review", headers=merchant).status_code == 409
    queue = client.get("/api/v1/platform/products", headers=reviewer).json()
    assert queue["total"] == 1 and queue["items"][0]["id"] == product_id
    review_url = f"/api/v1/platform/products/{product_id}/review"
    assert client.get(f"/api/v1/platform/products/{product_id}", headers=merchant).status_code == 401
    assert client.post(review_url, headers=merchant, json={"decision": "approved"}).status_code == 401
    assert client.post(review_url, headers=reviewer, json={"decision": "rejected", "note": "x"}).status_code == 422

    approved = client.post(review_url, headers=reviewer, json={"decision": "approved", "note": "照片及产地资料已核验"})
    assert approved.status_code == 200 and approved.json()["review_status"] == "approved", approved.text
    assert approved.json()["status"] == "off_sale"
    assert client.post(review_url, headers=reviewer, json={"decision": "approved"}).status_code == 409
    assert client.get("/api/v1/products").json()["total"] == 0
    published = client.post(f"{base}/publish", headers=merchant)
    assert published.status_code == 200 and published.json()["status"] == "on_sale"
    assert client.get("/api/v1/products").json()["total"] == 1
    assert client.get(f"/api/v1/products/{product_id}/image").status_code == 200

    assert client.post(f"{base}/unpublish", headers=merchant).status_code == 200
    assert client.get("/api/v1/products").json()["total"] == 0
    assert client.post(f"{base}/publish", headers=merchant).status_code == 200
    edited = client.patch(base, headers=merchant, json={"price": "17.80"})
    assert edited.status_code == 200 and edited.json()["review_status"] == "unsubmitted"
    assert edited.json()["status"] == "off_sale"
    assert client.get(f"/api/v1/products/{product_id}/image").status_code == 404
    actions = [item["action"] for item in client.get(f"{base}/review-events", headers=merchant).json()]
    assert {"submitted", "approved", "published", "unpublished", "revised"} <= set(actions)
    assert client.post(f"{base}/submit-review", headers=merchant).status_code == 200


def test_rejection_and_image_replacement_invalidate_approval(context):
    client, ids, _ = context
    merchant = login(client, "grower@demo.invalid", "grower-pass-1234")
    reviewer = login(client, "moderator@demo.invalid", "moderator-pass-1234", platform=True)
    product_id = create(client, ids, merchant)
    base = f"/api/v1/merchant/products/{product_id}"
    assert upload(client, product_id, merchant).status_code == 200
    assert client.post(f"{base}/submit-review", headers=merchant).status_code == 200
    review_url = f"/api/v1/platform/products/{product_id}/review"
    rejected = client.post(review_url, headers=reviewer, json={"decision": "rejected", "note": "商品图需要展示真实包装"})
    assert rejected.status_code == 200
    assert rejected.json()["review_status"] == "rejected"
    assert rejected.json()["review_note"] == "商品图需要展示真实包装"
    assert client.patch(base, headers=merchant, json={"name": "农家柑橘"}).status_code == 200
    assert client.post(f"{base}/submit-review", headers=merchant).status_code == 200
    assert client.post(review_url, headers=reviewer, json={"decision": "approved"}).status_code == 200
    assert client.post(f"{base}/publish", headers=merchant).status_code == 200
    assert upload(client, product_id, merchant).json()["review_status"] == "unsubmitted"
    assert client.get("/api/v1/products").json()["total"] == 0


def test_review_permissions_qualification_and_file_limits(context):
    client, ids, engine = context
    merchant = login(client, "grower@demo.invalid", "grower-pass-1234")
    reviewer = login(client, "moderator@demo.invalid", "moderator-pass-1234", platform=True)
    product_id = create(client, ids, merchant)
    base = f"/api/v1/merchant/products/{product_id}"
    assert upload(client, product_id, merchant, b"x" * (8 * 1024 * 1024 + 1)).status_code == 413
    assert upload(client, product_id, merchant).status_code == 200
    assert client.post(f"{base}/submit-review", headers=merchant).status_code == 200
    with Session(engine) as db:
        store_merchant = db.get(Merchant, ids["merchant"])
        store_merchant.qualification_status = "rejected"
        db.commit()
    review_url = f"/api/v1/platform/products/{product_id}/review"
    assert client.post(review_url, headers=reviewer, json={"decision": "approved"}).status_code == 409
    assert client.post(review_url, headers=reviewer, json={"decision": "rejected", "note": "经营资质未通过"}).status_code == 200
    assert client.post(f"{base}/submit-review", headers=merchant).status_code == 403


def test_platform_admin_cannot_review_own_product(context):
    client, ids, engine = context
    merchant = login(client, "grower@demo.invalid", "grower-pass-1234")
    product_id = create(client, ids, merchant)
    assert upload(client, product_id, merchant).status_code == 200
    assert client.post(f"/api/v1/merchant/products/{product_id}/submit-review", headers=merchant).status_code == 200
    with Session(engine) as db:
        db.get(User, ids["owner"]).is_platform_admin = True
        db.commit()
    self_reviewer = login(client, "grower@demo.invalid", "grower-pass-1234", platform=True)
    assert client.post(f"/api/v1/platform/products/{product_id}/review", headers=self_reviewer,
                       json={"decision": "approved"}).status_code == 403

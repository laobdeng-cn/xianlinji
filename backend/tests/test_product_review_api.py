"""Isolated product moderation and photo tests with no developer database writes."""

import io
import json
import os
from pathlib import Path
import uuid

if not (Path(__file__).resolve().parents[1] / ".env").exists():
    os.environ.setdefault("POSTGRES_PASSWORD", "local-test-only-not-a-real-password")
    os.environ.setdefault("JWT_SECRET", "local-test-only-jwt-secret-do-not-use-in-production")

import fakeredis
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import Session

from app.api.v1.routes import merchant as merchant_routes, qualification as qualification_routes
from app.core import product_images
from app.core.security import hash_password
from app.db.session import get_db
from app.main import app
from app.models import Category, Merchant, Store, User


@pytest.fixture
def context(tmp_path, monkeypatch, sqlite_engine):
    engine = sqlite_engine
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


def test_gallery_order_is_audited_and_upload_is_atomic(context):
    client, ids, _ = context
    merchant = login(client, "grower@demo.invalid", "grower-pass-1234")
    reviewer = login(client, "moderator@demo.invalid", "moderator-pass-1234", platform=True)
    outsider = login(client, "neighbor@demo.invalid", "neighbor-pass-1234")
    product = create(client, ids, merchant)
    base = f"/api/v1/merchant/products/{product}"
    public = f"/api/v1/products/{product}"
    platform = f"/api/v1/platform/products/{product}"

    def gallery(expected, order, photos=()):
        return client.put(base + "/gallery", headers=merchant,
                          data={"layout": json.dumps({"expected": expected, "order": order})},
                          files=[("files", ("produce.png", photo, "image/png")) for photo in photos])

    legacy = upload(client, product, merchant).json()["image_ids"]
    initial_files = set(product_images.IMAGE_DIR.iterdir())
    invalid = gallery(legacy, [*legacy, "new", "new"], [photo_bytes(), b"invalid"])
    assert invalid.status_code == 422
    assert set(product_images.IMAGE_DIR.iterdir()) == initial_files
    assert client.get(base, headers=merchant).json()["image_ids"] == legacy

    result = gallery(legacy, ["new", *legacy, "new"], [photo_bytes(), photo_bytes()])
    assert result.status_code == 200, result.text
    order = result.json()["image_ids"]
    assert len(order) == 3 and order[1] == legacy[0]
    assert client.get(base + "/gallery/" + order[0], headers=outsider).status_code == 404
    assert gallery(legacy, legacy).status_code == 409
    assert client.get(public + "/gallery/" + order[0]).status_code == 404
    assert client.post(base + "/submit-review", headers=merchant).status_code == 200
    assert gallery(order, order[::-1]).status_code == 409
    assert all(client.get(platform + "/gallery/" + photo, headers=reviewer).status_code == 200 for photo in order)
    assert client.post(platform + "/review", headers=reviewer, json={"decision": "approved"}).status_code == 200
    assert client.get(public).status_code == 404
    assert client.post(base + "/publish", headers=merchant).status_code == 200

    published = client.get(public).json()
    assert published["image_urls"] == [public + "/gallery/" + photo for photo in order]
    assert all(client.get(url).headers["content-type"] == "image/jpeg" for url in published["image_urls"])
    assert client.get(public + "/image").content == client.get(published["image_urls"][0]).content
    assert gallery(order, order).json()["status"] == "on_sale"
    revised = gallery(order, [order[2], order[0]])
    assert revised.status_code == 200 and revised.json()["review_status"] == "unsubmitted"
    assert client.get(published["image_urls"][0]).status_code == 404
    assert not (product_images.IMAGE_DIR / (legacy[0] + ".webp")).exists()


def test_store_profile_images_are_owner_scoped_and_public_when_active(context):
    client, ids, engine = context
    merchant = login(client, "grower@demo.invalid", "grower-pass-1234")
    outsider = login(client, "neighbor@demo.invalid", "neighbor-pass-1234")
    base = f"/api/v1/merchant/stores/{ids['store']}"
    public = f"/api/v1/stores/{ids['store']}"
    fields = {"description": "  农场故事  ", "city": " 重庆市 ", "district": " 渝北区 "}
    assert client.patch(base + "/profile", headers=outsider, json=fields).status_code == 404
    assert client.patch(base + "/profile", headers=merchant, json={"status": "inactive"}).status_code == 422
    result = client.patch(base + "/profile", headers=merchant, json=fields)
    assert result.status_code == 200 and result.json()["description"] == "农场故事"

    file = {"file": ("farm.png", photo_bytes(), "image/png")}
    assert client.put(base + "/images/cover", headers=outsider, files=file).status_code == 404
    first = client.put(base + "/images/cover", headers=merchant, files=file).json()["cover_url"]
    second = client.put(base + "/images/cover", headers=merchant, files=file).json()["cover_url"]
    logo = client.put(base + "/images/logo", headers=merchant, files=file).json()["logo_url"]
    assert first != second and client.get(first).status_code == 404
    assert client.get(second).headers["content-type"] == "image/jpeg"
    assert client.get(logo).headers["content-type"] == "image/jpeg"
    assert client.get(public).json()["district"] == "渝北区"
    with Session(engine) as db:
        db.get(Store, ids["store"]).status = "inactive"
        db.commit()
    assert client.get(second).status_code == 404
    assert client.get(base + "/images/cover", headers=merchant).status_code == 200
    assert client.get(base + "/images/cover", headers=outsider).status_code == 404

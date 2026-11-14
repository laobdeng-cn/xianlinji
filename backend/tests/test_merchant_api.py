"""Isolated merchant API tests; never connect to the developer's PostgreSQL."""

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

from app.api.v1.routes import merchant as merchant_routes
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models import Category, Merchant, Product, Store, User


@pytest.fixture
def fixture_client(monkeypatch):
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)

    @event.listens_for(engine, "connect")
    def register_uuid(dbapi_connection, _connection_record):
        dbapi_connection.create_function("gen_random_uuid", 0, lambda: uuid.uuid4().hex)

    Base.metadata.create_all(engine)
    mock_redis = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(merchant_routes, "redis_client", mock_redis)

    owner_id, alien_id = uuid.uuid4(), uuid.uuid4()
    merchant_id, alien_merchant_id = uuid.uuid4(), uuid.uuid4()
    store_id, alien_store_id = uuid.uuid4(), uuid.uuid4()
    category_id = uuid.uuid4()
    product_id, alien_product_id = uuid.uuid4(), uuid.uuid4()
    with Session(engine) as db:
        db.add_all([
            User(id=owner_id, email="owner@demo.invalid", nickname="测试商家", password_hash=hash_password("StrongPassword123!")),
            User(id=alien_id, email="other@demo.invalid", nickname="另一个商家"),
            Merchant(id=merchant_id, owner_user_id=owner_id, business_name="商家A", status="approved", qualification_status="approved"),
            Merchant(id=alien_merchant_id, owner_user_id=alien_id, business_name="商家B", status="approved", qualification_status="approved"),
            Category(id=category_id, name="蔬菜", slug="vegetables-test", sort_order=1),
            Store(id=store_id, merchant_id=merchant_id, name="商家A门店", slug="store-a", status="active"),
            Store(id=alien_store_id, merchant_id=alien_merchant_id, name="商家B门店", slug="store-b", status="active"),
            Product(id=product_id, store_id=store_id, category_id=category_id, sku="A-001", name="小白菜", unit="500g", price=Decimal("12.80"), stock_quantity=10, status="on_sale", review_status="approved"),
            Product(id=alien_product_id, store_id=alien_store_id, category_id=category_id, sku="B-001", name="外商水果", unit="1kg", price=Decimal("30.00"), stock_quantity=99, status="on_sale", review_status="approved"),
        ])
        db.commit()

    def database_override():
        with Session(engine, expire_on_commit=False) as session:
            yield session

    app.dependency_overrides[get_db] = database_override
    with TestClient(app) as client:
        yield client, {
            "store_id": str(store_id), "alien_store_id": str(alien_store_id),
            "category_id": str(category_id), "product_id": str(product_id),
            "alien_product_id": str(alien_product_id),
        }
    app.dependency_overrides.clear()
    engine.dispose()


def login(client: TestClient):
    response = client.post("/api/v1/merchant/auth/login", json={"email": "owner@demo.invalid", "password": "StrongPassword123!"})
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def test_requires_auth_and_scopes_to_owner(fixture_client):
    client, ids = fixture_client
    assert client.get("/api/v1/merchant/products").status_code == 401
    assert client.get("/api/v1/merchant/me", headers={"Authorization": "Bearer invalid"}).status_code == 401
    auth = login(client)
    profile = client.get("/api/v1/merchant/me", headers=auth)
    assert profile.status_code == 200
    assert profile.json()["business_name"] == "商家A"
    products = client.get("/api/v1/merchant/products", headers=auth)
    assert products.status_code == 200 and products.json()["total"] == 1
    assert products.json()["items"][0]["name"] == "小白菜"
    assert client.patch(f"/api/v1/merchant/products/{ids['alien_product_id']}", headers=auth, json={"price": "1.00"}).status_code == 404
    assert client.get(f"/api/v1/merchant/products/{ids['alien_product_id']}/inventory", headers=auth).status_code == 404


def test_crud_with_soft_delete_and_store_isolation(fixture_client):
    client, ids = fixture_client
    auth = login(client)
    payload = {
        "store_id": ids["store_id"], "category_id": ids["category_id"],
        "sku": "A-002", "name": "新鲜萝卜", "unit": "500g", "price": "5.60",
        "stock_quantity": 5,
    }
    unauthorized = client.post("/api/v1/merchant/products", json={**payload, "store_id": ids["alien_store_id"]}, headers=auth)
    assert unauthorized.status_code == 404
    created = client.post("/api/v1/merchant/products", json=payload, headers=auth)
    assert created.status_code == 201, created.text
    product_id = created.json()["id"]
    assert created.json()["stock_quantity"] == 5
    assert client.post("/api/v1/merchant/products", json=payload, headers=auth).status_code == 409
    assert client.patch(f"/api/v1/merchant/products/{product_id}", json={"price": "-1.00"}, headers=auth).status_code == 422
    changed = client.patch(f"/api/v1/merchant/products/{product_id}", json={"name": "优选萝卜"}, headers=auth)
    assert changed.status_code == 200 and changed.json()["name"] == "优选萝卜"
    assert client.patch(f"/api/v1/merchant/products/{product_id}", json={"status": "on_sale"}, headers=auth).status_code == 422
    assert client.delete(f"/api/v1/merchant/products/{product_id}", headers=auth).status_code == 204
    assert client.get(f"/api/v1/merchant/products/{product_id}", headers=auth).status_code == 404
    assert client.get(f"/api/v1/products/{product_id}").status_code == 404
    assert client.delete(f"/api/v1/merchant/products/{ids['product_id']}", headers=auth).status_code == 409
    assert client.post(f"/api/v1/merchant/products/{ids['product_id']}/unpublish", headers=auth).status_code == 200


def test_inventory_idempotency_and_no_negative_stock(fixture_client):
    client, ids = fixture_client
    auth = login(client)
    url = f"/api/v1/merchant/products/{ids['product_id']}/inventory"
    request_id = str(uuid.uuid4())
    request = {"request_id": request_id, "delta": -3, "reason": "订单预留出库"}
    first = client.post(url, json=request, headers=auth)
    assert first.status_code == 201, first.text
    assert first.json()["quantity_before"] == 10
    assert first.json()["quantity_after"] == 7
    duplicate = client.post(url, json=request, headers=auth)
    assert duplicate.status_code == 201
    assert duplicate.json()["id"] == first.json()["id"]
    assert client.post(url, json={**request, "delta": -4}, headers=auth).status_code == 409
    assert client.post(url, json={"request_id": str(uuid.uuid4()), "delta": -8, "reason": "库存扣减"}, headers=auth).status_code == 409
    assert client.get(f"/api/v1/merchant/products/{ids['product_id']}", headers=auth).json()["stock_quantity"] == 7
    history = client.get(url, headers=auth).json()
    assert history["total"] == 1 and history["items"][0]["delta"] == -3


def test_failed_login_is_rate_limited(fixture_client):
    client, _ids = fixture_client
    for _ in range(5):
        assert client.post("/api/v1/merchant/auth/login", json={"email": "owner@demo.invalid", "password": "wrong"}).status_code == 401
    assert client.post("/api/v1/merchant/auth/login", json={"email": "owner@demo.invalid", "password": "StrongPassword123!"}).status_code == 429

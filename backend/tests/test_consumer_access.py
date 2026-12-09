"""Regression coverage for consumer-only revocation and agreement updates."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.routes import consumer as routes
from app.core.consumer_auth import create_consumer_token
from app.core.security import create_platform_access_token, jwt_key
from app.db.session import get_db
from app.models.consumer_access import ConsumerSessionRevocation, ConsumerPolicyDocument
from app.models.user import User


@pytest.fixture
def access(sqlite_engine, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "isolated-test-key-for-consumer-session-verification")
    from app.core.config import get_settings
    get_settings.cache_clear()
    app = FastAPI()
    app.include_router(routes.router)

    def database():
        with Session(sqlite_engine) as db:
            yield db

    app.dependency_overrides[get_db] = database
    with Session(sqlite_engine) as db:
        users = [User(nickname=name, wechat_openid=f"dev:fixture:{name}") for name in ("buyer", "other")]
        db.add_all(users)
        db.flush()
        buyer, other = [user.id for user in users]
        db.commit()
    with TestClient(app) as client:
        yield client, sqlite_engine, buyer, other
    get_settings.cache_clear()


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def consumer(user):
    return bearer(create_consumer_token(user)[0])


def publish(engine, kind, version, effective_at):
    with Session(engine) as db:
        db.add(ConsumerPolicyDocument(kind=kind, version=version, title=f"演练 {kind}", body=f"演练正文 {version}",
                                      effective_at=effective_at))
        db.commit()


def test_logout_revokes_only_current_token_and_is_idempotent(access):
    client, engine, buyer, other = access
    current, second_device, outsider = consumer(buyer), consumer(buyer), consumer(other)
    assert client.get("/consumer/me", headers=current).status_code == 200
    assert client.post("/consumer/auth/logout", headers=bearer(create_platform_access_token(buyer)[0])).status_code == 401
    assert client.post("/consumer/auth/logout", headers=current).status_code == 204
    assert client.post("/consumer/auth/logout", headers=current).status_code == 204
    assert client.get("/consumer/me", headers=current).status_code == 401
    assert client.get("/consumer/policies/consent", headers=current).status_code == 401
    assert client.get("/consumer/me", headers=second_device).status_code == 200
    assert client.get("/consumer/me", headers=outsider).status_code == 200
    with Session(engine) as db:
        assert db.scalars(select(ConsumerSessionRevocation)).one().user_id == buyer
        db.get(User, buyer).is_active = False
        db.commit()
    assert client.get("/consumer/me", headers=second_device).status_code == 401
    assert client.get("/consumer/policies/consent", headers=second_device).status_code == 401


def test_expired_consumer_credential_cannot_be_used_for_consent_or_business_access(access):
    client, _, buyer, _ = access
    claims = jwt.decode(create_consumer_token(buyer)[0], jwt_key(), algorithms=["HS256"], audience="xianlinji-consumer")
    now = datetime.now(timezone.utc)
    claims.update(iat=now - timedelta(minutes=2), exp=now - timedelta(minutes=1))
    headers = bearer(jwt.encode(claims, jwt_key(), algorithm="HS256"))
    assert client.get("/consumer/me", headers=headers).status_code == 401
    assert client.get("/consumer/policies/consent", headers=headers).status_code == 401


def test_consent_is_versioned_scoped_and_blocks_until_current(access):
    client, engine, buyer, other = access
    headers = consumer(buyer)
    versions = {"terms": "terms-v1", "privacy": "privacy-v1"}
    effective = datetime.now(timezone.utc) - timedelta(days=3)
    for kind, version in versions.items():
        publish(engine, kind, version, effective)
    publish(engine, "terms", "future", effective + timedelta(days=6))

    documents = client.get("/consumer/policies")
    assert {item["kind"]: item["version"] for item in documents.json()} == versions
    assert client.get("/consumer/policies/terms/future").status_code == 404
    assert client.get("/consumer/me", headers=headers).json()["detail"]["code"] == "consumer_policy_required"
    assert client.get("/consumer/policies/consent", headers=headers).json()["required"]
    assert client.post("/consumer/policies/consent", json={"versions": {"terms": "terms-v1"}},
                       headers=headers).status_code == 409

    first = client.post("/consumer/policies/consent", json={"versions": versions}, headers=headers)
    assert first.status_code == 200 and not first.json()["required"]
    receipts = first.json()["records"]
    assert len(receipts) == 2
    assert client.post("/consumer/policies/consent", json={"versions": versions}, headers=headers).json()["records"] == receipts
    assert client.get("/consumer/me", headers=headers).status_code == 200
    assert client.get("/consumer/policies/consent", headers=consumer(other)).json()["records"] == []

    publish(engine, "terms", "terms-v2", effective + timedelta(days=1))
    assert client.get("/consumer/policies/terms/terms-v1").json()["version"] == "terms-v1"
    assert client.get("/consumer/me", headers=headers).status_code == 403
    stale = client.post("/consumer/policies/consent", json={"versions": versions}, headers=headers)
    assert stale.status_code == 409 and stale.json()["detail"]["code"] == "consumer_policy_changed"
    update = client.post("/consumer/policies/consent",
                         json={"versions": {**versions, "terms": "terms-v2"}}, headers=headers)
    assert update.status_code == 200 and not update.json()["required"]
    assert len(update.json()["records"]) == 3
    assert all(receipt in update.json()["records"] for receipt in receipts)
    assert client.get("/consumer/me", headers=headers).status_code == 200


def test_wechat_sign_in_requires_published_documents_and_starts_with_limited_access(access, monkeypatch):
    client, engine, _, _ = access
    monkeypatch.setattr(routes, "get_settings", lambda: SimpleNamespace(
        wechat_appid="fixture-app", wechat_appsecret=SimpleNamespace(get_secret_value=lambda: "fixture-secret"),
    ))
    calls = []

    def code_exchange(url, **kwargs):
        calls.append(kwargs["params"]["js_code"])
        return httpx.Response(200, request=httpx.Request("GET", url), json={"openid": "fixture-wechat-consumer"})

    monkeypatch.setattr(routes.httpx, "get", code_exchange)
    payload = {"code": "synthetic-wechat-code"}
    assert client.post("/consumer/auth/wechat", json=payload).status_code == 503
    assert not calls
    effective = datetime.now(timezone.utc) - timedelta(days=1)
    publish(engine, "terms", "v1", effective)
    publish(engine, "privacy", "v1", effective)
    login = client.post("/consumer/auth/wechat", json=payload)
    assert login.status_code == 200 and calls == [payload["code"]]
    headers = bearer(login.json()["access_token"])
    assert client.get("/consumer/me", headers=headers).status_code == 403
    assert client.get("/consumer/policies/consent", headers=headers).json()["required"]

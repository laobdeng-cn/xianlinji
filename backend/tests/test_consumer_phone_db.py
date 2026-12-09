"""Phone verification flow backed by disposable PostgreSQL and Redis."""

import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.v1.routes import consumer_phone
from app.core.consumer_auth import create_consumer_token
from app.db.session import SessionLocal
from app.main import app
from app.models.consumer_phone import ConsumerPhoneChallenge
from app.models.user import User

pytestmark = pytest.mark.skipif(os.environ.get("XIANLINJI_RUN_DB_TESTS") != "1", reason="Disposable PostgreSQL and Redis required")
AUTH = "/api/v1/consumer/auth/phone"
PHONE = "/api/v1/consumer/me/phone"


@pytest.fixture
def phone_flow(monkeypatch):
    outgoing = {}
    settings = consumer_phone.get_settings().model_copy(update={
        "consumer_sms_gateway_url": "https://sms-gateway.invalid/messages",
        "consumer_sms_gateway_token": consumer_phone.get_settings().jwt_secret,
    })
    monkeypatch.setattr(consumer_phone, "get_settings", lambda: settings)
    monkeypatch.setattr(consumer_phone, "current_versions", lambda db: {"terms": "v1", "privacy": "v1"})

    def gateway(url, *, headers, json, timeout, follow_redirects):
        assert url == "https://sms-gateway.invalid/messages"
        assert headers["Authorization"].startswith("Bearer ")
        assert json["expires_in"] == 300 and not follow_redirects
        outgoing[json["reference"]] = json
        return httpx.Response(202, request=httpx.Request("POST", url))

    monkeypatch.setattr(consumer_phone.httpx, "post", gateway)
    accounts = []
    with SessionLocal() as db:
        for _ in range(2):
            row = User(wechat_openid="wx-test-" + uuid.uuid4().hex, nickname="短信测试用户")
            db.add(row)
            db.flush()
            access, _ = create_consumer_token(row.id)
            accounts.append((row.id, {"Authorization": f"Bearer {access}"}))
        db.commit()
    with TestClient(app, client=("127.1.%d.%d" % (secrets.randbelow(250), secrets.randbelow(250)), 12345)) as client:
        yield client, outgoing, accounts


def number() -> str:
    return f"19{secrets.randbelow(10**9):09d}"


def answer(client, outgoing, url, *, headers=None, data=None):
    response = client.post(url, headers=headers, json=data)
    assert response.status_code == 200, response.text
    challenge = response.json()["challenge_id"]
    assert "code" not in response.json()
    return {"challenge_id": challenge, "code": outgoing[challenge]["code"]}


def test_first_binding_login_change_and_old_sessions_are_revoked(phone_flow):
    client, outgoing, ((user_id, one), (_, other)) = phone_flow
    old, new = number(), number()
    assert client.get(AUTH).json() == {"enabled": True}
    assert client.get(PHONE, headers=one).json()["phone"] is None
    bind = answer(client, outgoing, PHONE + "/new/code", headers=one, data={"phone": old})
    assert client.post(PHONE, json={**bind, "phone": old}, headers=other).status_code == 400
    result = client.post(PHONE, json={**bind, "phone": old}, headers=one)
    assert result.status_code == 200, result.text
    assert client.get(PHONE, headers=one).status_code == 401
    new_session = {"Authorization": "Bearer " + result.json()["access_token"]}
    assert client.get(PHONE, headers=new_session).json()["phone"] == old[:3] + "****" + old[-4:]
    assert client.post(PHONE + "/new/code", headers=other, json={"phone": old}).status_code == 409
    assert client.post(PHONE + "/new/code", headers=new_session, json={"phone": new}).status_code == 409

    consumer_phone.redis_client.delete("xianlinji:consumer:sms:wait:" + consumer_phone._phone_digest(old))
    otp = answer(client, outgoing, AUTH + "/code", data={"phone": old})
    assert client.post(AUTH + "/code", json={"phone": old}).status_code == 429
    login = client.post(AUTH, json={"phone": old, **otp})
    assert login.status_code == 200, login.text
    remote_session = {"Authorization": "Bearer " + login.json()["access_token"]}
    assert client.get("/api/v1/consumer/me", headers=remote_session).json()["id"] == str(user_id)
    assert client.post(AUTH, json={"phone": old, **otp}).status_code == 400

    consumer_phone.redis_client.delete("xianlinji:consumer:sms:wait:" + consumer_phone._phone_digest(old))
    proof = answer(client, outgoing, PHONE + "/current/code", headers=new_session)
    assert client.post(PHONE + "/current/verify", json=proof, headers=remote_session).status_code == 400
    assert client.post(PHONE + "/current/verify", json=proof, headers=new_session).status_code == 204
    change = {"phone": new, "current_challenge_id": proof["challenge_id"]}
    new_otp = answer(client, outgoing, PHONE + "/new/code", headers=new_session, data=change)
    changed = client.post(PHONE, json={**change, **new_otp}, headers=new_session)
    assert changed.status_code == 200, changed.text
    assert changed.json()["phone"] == new[:3] + "****" + new[-4:]
    assert client.get(PHONE, headers=remote_session).status_code == 401
    assert client.get(PHONE, headers=new_session).status_code == 401
    assert client.post(AUTH, json={"phone": old, **otp}).status_code == 400


def test_legacy_phone_is_not_a_login_and_codes_expire_or_lock(phone_flow):
    client, outgoing, ((user_id, first), (_, second)) = phone_flow
    legacy = number()
    with SessionLocal() as db:
        db.get(User, user_id).phone = legacy
        db.commit()
    legacy_challenge = client.post(AUTH + "/code", json={"phone": legacy})
    assert legacy_challenge.status_code == 200
    assert legacy_challenge.json()["challenge_id"] not in outgoing
    assert client.post(AUTH, json={"phone": legacy, "challenge_id": legacy_challenge.json()["challenge_id"], "code": "000000"}).status_code == 400
    assert client.get(PHONE, headers=first).json()["phone"] is None
    assert client.post(PHONE + "/new/code", headers=second, json={"phone": legacy}).status_code == 409

    target = number()
    challenge = answer(client, outgoing, PHONE + "/new/code", headers=first, data={"phone": target})
    with SessionLocal() as db:
        db.get(ConsumerPhoneChallenge, uuid.UUID(challenge["challenge_id"])).expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    assert client.post(PHONE, headers=first, json={"phone": target, **challenge}).status_code == 400
    target = number()
    challenge = answer(client, outgoing, PHONE + "/new/code", headers=first, data={"phone": target})
    wrong = "000000" if challenge["code"] != "000000" else "000001"
    for _ in range(5):
        assert client.post(PHONE, headers=first, json={"phone": target, **challenge, "code": wrong}).status_code == 400
    assert client.post(PHONE, headers=first, json={"phone": target, **challenge}).status_code == 400
    assert client.get(PHONE, headers=first).json()["phone"] is None


def test_unbound_numbers_do_not_send_and_source_burst_is_limited(phone_flow):
    client, outgoing, _ = phone_flow
    for _ in range(25):
        assert client.post(AUTH + "/code", json={"phone": number()}).status_code == 200
    assert client.post(AUTH + "/code", json={"phone": number()}).status_code == 429
    assert outgoing == {}

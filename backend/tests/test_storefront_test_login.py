from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import app as production_app
from app.scripts import storefront_test_login as login


PATH = "/api/v1/consumer/auth/storefront-test"
TOOL_HEADER = {"X-Xianlinji-Storefront-Preview": "1"}


@pytest.fixture
def preview(monkeypatch):
    monkeypatch.setenv("XIANLINJI_PREPROD_SIMULATED", "1")
    monkeypatch.setenv("XIANLINJI_STOREFRONT_TEST_LOGIN_PORT", "18083")
    settings = SimpleNamespace(wechat_pay_enabled=False, wechat_shipping_enabled=False, affiliate_manual_payout_enabled=False)
    monkeypatch.setattr(login, "get_settings", lambda: settings)
    buyer = SimpleNamespace(id=login.DEMO_BUYER_ID, wechat_openid=login.DEMO_BUYER_OPENID,
                            is_active=True, is_platform_admin=False)
    allowed = []
    monkeypatch.setattr(login, "create_consumer_token", lambda user_id: (allowed.append(user_id) or "test-token", 300))
    app = FastAPI()
    app.include_router(login.router)
    app.dependency_overrides[login.get_db] = lambda: SimpleNamespace(
        get=lambda _model, user_id: buyer if user_id == buyer.id else None,
    )
    return TestClient(app, base_url="http://127.0.0.1:18083"), buyer, settings, allowed


def test_only_preview_app_has_test_login():
    with TestClient(production_app) as client:
        assert client.post(PATH, headers=TOOL_HEADER).status_code == 404


def test_signs_in_fixed_synthetic_consumer(preview):
    client, buyer, _, signed_ids = preview
    response = client.post(PATH, headers=TOOL_HEADER | {"Content-Type": "application/json"},
                           json={"user_id": "cannot-select-a-different-account"})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert signed_ids == [buyer.id]


def test_rejects_disabled_or_nonloopback_requests(preview, monkeypatch):
    client, _, settings, signed_ids = preview
    assert client.post(PATH).status_code == 404
    assert client.post(PATH, headers=TOOL_HEADER | {"Host": "outside.example:18083"}).status_code == 404
    settings.wechat_pay_enabled = True
    assert client.post(PATH, headers=TOOL_HEADER).status_code == 404
    settings.wechat_pay_enabled = False
    monkeypatch.delenv("XIANLINJI_PREPROD_SIMULATED")
    assert client.post(PATH, headers=TOOL_HEADER).status_code == 404
    assert signed_ids == []


def test_never_authenticates_an_admin_or_nonfixture_user(preview):
    client, buyer, _, signed_ids = preview
    buyer.is_platform_admin = True
    assert client.post(PATH, headers=TOOL_HEADER).status_code == 503
    buyer.is_platform_admin = False
    buyer.wechat_openid = "unrelated-user"
    assert client.post(PATH, headers=TOOL_HEADER).status_code == 503
    assert signed_ids == []

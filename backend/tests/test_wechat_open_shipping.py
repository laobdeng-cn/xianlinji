"""Exercise the official request and error contracts via an in-memory transport."""

import json
from unittest.mock import patch

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import get_settings
from app.services.wechat_open_shipping import WechatOpenShipping, WechatShippingError


def test_mini_program_token_provider_lookup_and_upload():
    requests = []

    def respond(request):
        requests.append(request)
        if request.url.path == "/cgi-bin/stable_token":
            number = sum(row.url.path == request.url.path for row in requests)
            assert json.loads(request.content) == {
                "grant_type": "client_credential", "appid": "test-mini-program", "secret": "test-secret",
                "force_refresh": False,
            }
            return httpx.Response(200, json={"access_token": f"ephemeral-{number}", "expires_in": 7200})
        if request.url.path == "/cgi-bin/express/business/delivery/getall":
            assert request.method == "GET"
            if request.url.params["access_token"] == "ephemeral-1":
                return httpx.Response(200, json={"errcode": 42001})
            return httpx.Response(200, json={"count": 1, "data": [{"delivery_id": "SF", "delivery_name": "顺丰速运"}]})
        if request.url.path == "/wxa/sec/order/get_order":
            assert json.loads(request.content) == {"transaction_id": "transaction"}
            return httpx.Response(200, json={"errcode": 0, "order": {"order_state": 1}})
        assert request.url.path == "/wxa/sec/order/upload_shipping_info"
        assert request.url.params["access_token"] == "ephemeral-2"
        return httpx.Response(200, json={"errcode": 0})

    settings = get_settings().model_copy(update={
        "wechat_appid": "test-mini-program", "wechat_appsecret": SecretStr("test-secret"),
    })
    with patch("app.services.wechat_open_shipping.get_settings", return_value=settings):
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            gateway = WechatOpenShipping(client)
            assert gateway.providers() == {"SF": "顺丰速运"}
            assert gateway.providers() == {"SF": "顺丰速运"}
            assert gateway.get_order("transaction") == {"order_state": 1}
            gateway.upload({"shipping_list": []})
    assert len(requests) == 6


def test_http_success_without_wechat_success_code_is_unconfirmed():
    def respond(request):
        if request.url.path == "/cgi-bin/stable_token":
            return httpx.Response(200, json={"access_token": "temp", "expires_in": 7200})
        return httpx.Response(200, json={"errmsg": "unrecognized shape"})

    settings = get_settings().model_copy(update={
        "wechat_appid": "test-mini-program", "wechat_appsecret": SecretStr("test-secret"),
    })
    with patch("app.services.wechat_open_shipping.get_settings", return_value=settings):
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            with pytest.raises(WechatShippingError) as failure:
                WechatOpenShipping(client).upload({"shipping_list": []})
    assert failure.value.code == "invalid_wechat_response"
    assert failure.value.transient

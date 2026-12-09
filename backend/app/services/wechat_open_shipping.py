"""Minimal server-side client for the WeChat Mini Program shipping APIs."""

import re
from functools import lru_cache
from threading import RLock
from time import monotonic

import httpx

from app.core.config import get_settings
from app.core.wechat_http import wechat_http_client

BASE_URL = "https://api.weixin.qq.com"
TOKEN_ERRORS = {40001, 40014, 42001}
TRANSIENT_ERRORS = {-1, 45009, 10060012, 10060019}
UPLOAD_RESULT_RECHECK = {"wx_10060002", "wx_10060003", "wx_10060023"}
PROVIDER_CODE = re.compile(r"[A-Za-z0-9_-]{1,128}")


class WechatShippingError(Exception):
    def __init__(self, code: str, *, transient: bool = False):
        super().__init__(code)
        self.code = code
        self.transient = transient


class WechatOpenShipping:
    def __init__(self, client: httpx.Client):
        self.client = client
        self._lock = RLock()
        self._token = ""
        self._token_until = 0.0
        self._providers: dict[str, str] = {}
        self._providers_until = 0.0

    def _json(self, method: str, path: str, **kwargs) -> dict:
        try:
            response = self.client.request(method, BASE_URL + path, **kwargs)
        except httpx.HTTPError:
            raise WechatShippingError("transport_error", transient=True) from None
        if not response.is_success:
            status = response.status_code
            raise WechatShippingError(f"http_{status}", transient=status == 429 or status >= 500)
        try:
            result = response.json()
        except ValueError:
            raise WechatShippingError("invalid_wechat_response", transient=True) from None
        if not isinstance(result, dict):
            raise WechatShippingError("invalid_wechat_response", transient=True)
        return result

    def _token_for_request(self, rejected: str | None = None) -> str:
        with self._lock:
            if self._token_until > monotonic() and self._token != rejected:
                return self._token
            settings = get_settings()
            if not settings.wechat_appid or not settings.wechat_appsecret:
                raise WechatShippingError("missing_app_credentials")
            result = self._json("POST", "/cgi-bin/stable_token", json={
                "grant_type": "client_credential", "appid": settings.wechat_appid,
                "secret": settings.wechat_appsecret.get_secret_value(), "force_refresh": False,
            })
            self._check_error(result.get("errcode", 0))
            token, expires = result.get("access_token"), result.get("expires_in")
            if not isinstance(token, str) or not token or type(expires) is not int or expires <= 0:
                raise WechatShippingError("invalid_token_response", transient=True)
            self._token = token
            self._token_until = monotonic() + max(0, expires - 90)
            return token

    @staticmethod
    def _check_error(code) -> None:
        if type(code) is not int:
            raise WechatShippingError("invalid_wechat_response", transient=True)
        if code:
            raise WechatShippingError(f"wx_{code}", transient=code in TRANSIENT_ERRORS or code in TOKEN_ERRORS)

    def _request(self, method: str, path: str, data: dict | None = None, *, require_code: bool = True) -> dict:
        token = self._token_for_request()
        kwargs = {"json": data} if data is not None else {}
        result = self._json(method, path, params={"access_token": token}, **kwargs)
        if type(result.get("errcode")) is int and result["errcode"] in TOKEN_ERRORS:
            token = self._token_for_request(rejected=token)
            result = self._json(method, path, params={"access_token": token}, **kwargs)
        self._check_error(result.get("errcode", None if require_code else 0))
        return result

    def providers(self) -> dict[str, str]:
        with self._lock:
            if self._providers_until > monotonic():
                return self._providers.copy()
            data = self._request("GET", "/cgi-bin/express/business/delivery/getall", require_code=False).get("data")
            if not isinstance(data, list):
                raise WechatShippingError("invalid_provider_response", transient=True)
            providers = {}
            for row in data:
                if not isinstance(row, dict):
                    continue
                code, label = row.get("delivery_id"), row.get("delivery_name")
                if isinstance(code, str) and PROVIDER_CODE.fullmatch(code) and isinstance(label, str) and label.strip():
                    providers[code] = label.strip()[:80]
            if not providers:
                raise WechatShippingError("invalid_provider_response", transient=True)
            self._providers, self._providers_until = providers, monotonic() + 3600
            return providers.copy()

    def get_order(self, transaction_id: str) -> dict:
        data = self._request("POST", "/wxa/sec/order/get_order", {"transaction_id": transaction_id})
        order = data.get("order")
        if not isinstance(order, dict):
            raise WechatShippingError("invalid_order_response", transient=True)
        return order

    def upload(self, payload: dict) -> None:
        try:
            self._request("POST", "/wxa/sec/order/upload_shipping_info", payload)
        except WechatShippingError as exc:
            if exc.code in UPLOAD_RESULT_RECHECK:
                raise WechatShippingError(exc.code, transient=True) from None
            raise



@lru_cache(maxsize=1)
def wechat_shipping_client() -> WechatOpenShipping:
    return WechatOpenShipping(wechat_http_client())

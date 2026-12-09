"""Read-only client for a self-operated WeChat Shop account."""

import logging
import re
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from hashlib import sha256
from threading import Lock
from time import monotonic
from typing import Annotated
from uuid import UUID

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr, TypeAdapter, ValidationError

from app.core.config import get_settings
from app.core.wechat_http import wechat_http_client

APPID_PATTERN = r"^wx[0-9a-f]{16}$"
ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$"
FINDER_PATTERN = r"^sph[A-Za-z0-9_-]{1,61}$"
LIVE_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_@.+/=-]{0,511}$"
ShopID = Annotated[str, Field(pattern=ID_PATTERN)]
API_ORIGIN = "https://api.weixin.qq.com"
TOKEN_ERRORS = {40001, 40014, 42001}
AUTH_ERRORS = TOKEN_ERRORS | {40013, 40125, 41004, 61007, 10080000, 10080001}
PERMISSION_ERRORS = {48001, 48004, 50001, 50002, 10020050}
IP_ERRORS = {40164, 45035, 61004}
PRODUCT_ERRORS = {10020052: "product_missing", 10020065: "product_off_sale"}
PAGE_SIZE = 8

ISSUE_LABELS = {
    "authorization_failed": "微信小店凭证无效或授权已失效，请重新验证连接",
    "permission_denied": "微信小店未开放商品读取权限，请检查接口权限",
    "ip_denied": "微信小店拒绝了服务器 IP，请检查小店的 IP 白名单",
    "provider_unavailable": "暂时无法读取微信小店，请稍后重试",
    "product_missing": "该微信小店内找不到此商品",
    "product_off_sale": "微信小店商品未上架",
    "sku_missing": "该规格不属于此微信小店商品",
    "sku_off_sale": "微信小店商品规格已下架",
}
CONNECTION_FAILURES = {"authorization_failed", "permission_denied", "ip_denied"}


class ShopAPIError(Exception):
    def __init__(self, reason: str, code: int | None = None):
        super().__init__(reason)
        self.reason = reason
        self.code = code


class ShopCredentials(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    appid: str = Field(pattern=APPID_PATTERN)
    appsecret: SecretStr = Field(min_length=16, max_length=256)

    @property
    def version(self) -> str:
        return sha256(f"{self.appid}:{self.appsecret.get_secret_value()}".encode()).hexdigest()


CREDENTIALS = TypeAdapter(dict[UUID, ShopCredentials])
logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def configured_shops() -> dict[UUID, ShopCredentials]:
    raw = get_settings().wechat_shop_credentials
    if not raw:
        return {}
    try:
        configured = CREDENTIALS.validate_json(raw.get_secret_value())
    except ValidationError:
        logger.error("Invalid server-side WECHAT_SHOP_CREDENTIALS configuration")
        return {}
    if len({item.appid for item in configured.values()}) != len(configured):
        logger.error("Each configured WeChat Shop AppID must belong to one local store")
        return {}
    return configured


def _identifier(value) -> str:
    try:
        return _ID.validate_python(str(value) if type(value) is int else value)
    except ValidationError:
        raise ShopAPIError("provider_unavailable") from None


_ID = TypeAdapter(ShopID)


def _check_error(code) -> None:
    if type(code) is not int:
        raise ShopAPIError("provider_unavailable")
    if code == 0:
        return
    if code in AUTH_ERRORS:
        raise ShopAPIError("authorization_failed")
    if code in PERMISSION_ERRORS:
        raise ShopAPIError("permission_denied")
    if code in IP_ERRORS:
        raise ShopAPIError("ip_denied")
    raise ShopAPIError(PRODUCT_ERRORS.get(code, "provider_unavailable"), code)


class WechatShop:
    def __init__(self, client: httpx.Client):
        self.client = client
        self._token_lock = Lock()
        self._tokens: dict[str, tuple[str, str, float]] = {}

    def _json(self, method: str, path: str, **kwargs) -> dict:
        try:
            response = self.client.request(method, API_ORIGIN + path, **kwargs)
            result = response.json() if response.is_success else None
        except (httpx.HTTPError, ValueError):
            raise ShopAPIError("provider_unavailable") from None
        if response.status_code == 403:
            raise ShopAPIError("ip_denied")
        if response.status_code == 429:
            raise ShopAPIError("provider_unavailable", 429)
        if not isinstance(result, dict):
            raise ShopAPIError("provider_unavailable")
        return result

    def _token(self, credentials: ShopCredentials, rejected: str | None = None) -> str:
        with self._token_lock:
            saved = self._tokens.get(credentials.appid)
            if saved and saved[0] == credentials.version and saved[1] != rejected and saved[2] > monotonic():
                return saved[1]
            result = self._json("POST", "/cgi-bin/stable_token", json={
                "grant_type": "client_credential",
                "appid": credentials.appid,
                "secret": credentials.appsecret.get_secret_value(),
                "force_refresh": False,
            })
            _check_error(result.get("errcode", 0))
            token, expires = result.get("access_token"), result.get("expires_in")
            if not isinstance(token, str) or not token or type(expires) is not int or expires <= 0:
                raise ShopAPIError("provider_unavailable")
            self._tokens[credentials.appid] = (credentials.version, token, monotonic() + max(0, expires - 90))
            return token

    def _get(self, credentials: ShopCredentials, path: str, data: dict | None = None, *, require_code: bool = True) -> dict:
        token = self._token(credentials)
        method = "GET" if data is None else "POST"
        kwargs = {"json": data} if data is not None else {}
        result = self._json(method, path, params={"access_token": token}, **kwargs)
        code = result.get("errcode")
        if type(code) is int and code in TOKEN_ERRORS:
            token = self._token(credentials, rejected=token)
            result = self._json(method, path, params={"access_token": token}, **kwargs)
        _check_error(result.get("errcode", None if require_code else 0))
        return result

    def order_flow_page(self, credentials: ShopCredentials, order_id: str, cursor: str) -> dict:
        return self._get(credentials, "/channels/ec/funds/listorderflow", {
            "order_id": order_id, "order_settle_state": 0,
            "pagination_info": {"limit": 20, "use_page_ctx": True, "page_ctx": cursor},
        }, require_code=False)

    def fund_flow_page(self, credentials: ShopCredentials, transaction: str | None, start: int, end: int,
                       page: int, cursor: str) -> dict:
        body = {"start_time": start, "end_time": end, "page": page, "page_size": 20}
        if transaction:
            body["transaction_id"] = transaction
        if cursor:
            body["next_key"] = cursor
        return self._get(credentials, "/channels/ec/funds/getfundsflowlist", body)

    def fund_flow(self, credentials: ShopCredentials, flow_id: str) -> dict | None:
        try:
            result = self._get(credentials, "/channels/ec/funds/getfundsflowdetail", {"flow_id": flow_id})
        except ShopAPIError as error:
            if error.code == 10021302:
                return None
            raise
        flow = result.get("funds_flow")
        if not isinstance(flow, dict) or _identifier(flow.get("flow_id")) != flow_id:
            raise ShopAPIError("invalid_response")
        return flow

    def verify(self, credentials: ShopCredentials) -> str:
        info = self._get(credentials, "/channels/ec/basics/info/get").get("info")
        name = info.get("nickname") if isinstance(info, dict) else None
        if not isinstance(name, str):
            raise ShopAPIError("provider_unavailable")
        # A valid token can still lack product permissions.
        self._product_ids(credentials, None)
        return name.strip()[:160]

    def _product_ids(self, credentials: ShopCredentials, cursor: str | None) -> tuple[list[str], str | None]:
        data = {"page_size": PAGE_SIZE, "status": 5}
        if cursor:
            data["next_key"] = cursor
        result = self._get(credentials, "/channels/ec/product/list/get", data)
        identifiers, next_key = result.get("product_ids", []), result.get("next_key") or None
        if not isinstance(identifiers, list) or len(identifiers) > PAGE_SIZE or (
            next_key is not None and (not isinstance(next_key, str) or len(next_key) > 2048)
        ):
            raise ShopAPIError("provider_unavailable")
        if next_key == cursor:
            next_key = None
        return list(dict.fromkeys(_identifier(item) for item in identifiers)), next_key

    def product(self, credentials: ShopCredentials, product_id: str) -> dict:
        product = self._get(credentials, "/channels/ec/product/get", {"product_id": product_id, "data_type": 1}).get("product")
        if not isinstance(product, dict) or _identifier(product.get("product_id")) != product_id:
            raise ShopAPIError("provider_unavailable")
        status, title, skus = product.get("status"), product.get("title"), product.get("skus")
        if type(status) is not int:
            raise ShopAPIError("provider_unavailable")
        if status != 5:
            raise ShopAPIError("product_off_sale")
        if not isinstance(title, str) or not isinstance(skus, list):
            raise ShopAPIError("provider_unavailable")
        return {"id": product_id, "title": title[:160], "skus": [_sku(sku) for sku in skus]}

    def products(self, credentials: ShopCredentials, cursor: str | None) -> dict:
        identifiers, next_key = self._product_ids(credentials, cursor)

        def on_sale(product_id: str) -> dict | None:
            try:
                return self.product(credentials, product_id)
            except ShopAPIError as error:
                if error.reason in PRODUCT_ERRORS.values():
                    # A product may be taken down between the list and detail requests.
                    return None
                raise

        with ThreadPoolExecutor(max_workers=4) as pool:
            items = [product for product in pool.map(on_sale, identifiers) if product is not None]
        return {"items": items, "next_key": next_key}

    def trade_ids(self, credentials: ShopCredentials, kind: str, start: int, end: int,
                  cursor: str | None) -> tuple[list[str], str | None]:
        if kind == "orders":
            endpoint, field = "/channels/ec/order/list/get", "order_id_list"
            data = {"update_time_range": {"start_time": start, "end_time": end}, "page_size": 25}
        else:
            endpoint, field = "/channels/ec/aftersale/getaftersalelist", "after_sale_order_id_list"
            data = {"begin_update_time": start, "end_update_time": end}
        if cursor:
            data["next_key"] = cursor
        payload = self._get(credentials, endpoint, data)
        items = payload.get(field, [])
        has_more = payload.get("has_more", False)
        next_key = payload.get("next_key") if has_more else None
        if not isinstance(items, list) or type(has_more) is not bool or (
            has_more and (not isinstance(next_key, str) or not next_key or len(next_key) > 4096 or next_key == cursor)
        ):
            raise ShopAPIError("invalid_response")
        return list(dict.fromkeys(_identifier(value) for value in items)), next_key

    def trade_detail(self, credentials: ShopCredentials, kind: str, external_id: str) -> dict:
        if kind == "orders":
            endpoint, field, id_field = "/channels/ec/order/get", "order", "order_id"
        else:
            endpoint, field, id_field = "/channels/ec/aftersale/getaftersaleorder", "after_sale_order", "after_sale_order_id"
        detail = self._get(credentials, endpoint, {id_field: external_id}).get(field)
        if not isinstance(detail, dict) or _identifier(detail.get(id_field)) != external_id:
            raise ShopAPIError("invalid_response")
        return detail

    def shop_lives(self, credentials: ShopCredentials, finder_id: str, day: str) -> list[dict]:
        payload = self._get(credentials, "/channels/ec/compass/shop/live/list/get", {
            "ds": day, "finder_id": finder_id,
        })
        rows = payload.get("live_list", [])
        if not isinstance(rows, list):
            raise ShopAPIError("provider_unavailable")
        sessions = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            live_id, title, started = row.get("live_id"), row.get("live_title"), row.get("live_time")
            if not isinstance(live_id, str) or not re.fullmatch(LIVE_ID_PATTERN, live_id):
                continue
            seconds = int(started) if re.fullmatch(r"[0-9]{1,12}", str(started)) else None
            safe_title = title.strip()[:160] if isinstance(title, str) else ""
            sessions[live_id] = {
                "live_id": live_id, "title": safe_title or None,
                "started": seconds if seconds and seconds <= 253402300799 else None,
            }
        return list(sessions.values())


def _sku(row) -> dict:
    if not isinstance(row, dict) or type(row.get("status")) is not int:
        raise ShopAPIError("provider_unavailable")
    attributes = row.get("sku_attrs")
    labels = [
        attr["attr_value"] for attr in attributes
        if isinstance(attr, dict) and isinstance(attr.get("attr_value"), str) and attr["attr_value"].strip()
    ] if isinstance(attributes, list) else []
    sku_id = _identifier(row.get("sku_id"))
    return {"id": sku_id, "label": " / ".join(labels)[:160] or sku_id, "on_sale": row["status"] in {0, 5}}


def verify_mapping(client: WechatShop, credentials: ShopCredentials, product_id: str, sku_id: str | None) -> None:
    product = client.product(credentials, product_id)
    if sku_id:
        sku = next((item for item in product["skus"] if item["id"] == sku_id), None)
        if sku is None:
            raise ShopAPIError("sku_missing")
        if not sku["on_sale"]:
            raise ShopAPIError("sku_off_sale")


@lru_cache(maxsize=1)
def wechat_shop_client() -> WechatShop:
    return WechatShop(wechat_http_client())

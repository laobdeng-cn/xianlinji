"""Resolve a local store's verified WeChat Shop connection and mapping state."""

from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.live import WechatShopConnection, WechatShopProductBinding
from app.services.live import utc_now
from app.services.wechat_shop import CONNECTION_FAILURES, ISSUE_LABELS, ShopAPIError, ShopCredentials, configured_shops


def connection_status(connection: WechatShopConnection | None, configured: ShopCredentials | None) -> str:
    if configured is None:
        return "not_configured"
    if not connection or connection.credential_version != configured.version:
        return "not_connected"
    return connection.status


def connection_view(store_id: UUID, connection: WechatShopConnection | None) -> dict:
    configured = configured_shops().get(store_id)
    return {
        "status": connection_status(connection, configured),
        "shop_appid": configured.appid if configured else None,
        "shop_name": connection.shop_name if connection and configured and connection.appid == configured.appid else None,
        "checked_at": connection.checked_at if connection else None,
    }


def save_connection(db: Session, store_id: UUID, credentials: ShopCredentials, status: str,
                    name: str | None = None) -> WechatShopConnection:
    row = db.get(WechatShopConnection, store_id, populate_existing=True)
    if row is None:
        row = WechatShopConnection(store_id=store_id)
        db.add(row)
    if row.status != status or row.credential_version != credentials.version:
        row.generation = uuid4()
    if row.appid != credentials.appid:
        row.shop_name = None
    if name is not None:
        row.shop_name = name
    row.appid = credentials.appid
    row.credential_version = credentials.version
    row.status = status
    row.checked_at = utc_now()
    return row


def mapping_status(binding: WechatShopProductBinding, connection: WechatShopConnection | None, status: str) -> str:
    if status in CONNECTION_FAILURES:
        return status
    if status != "connected":
        return "authorization_required"
    if binding.shop_appid != connection.appid:
        return "shop_mismatch"
    if binding.verification_generation != connection.generation:
        return "unchecked"
    return binding.verification_status


def mapping_view(binding: WechatShopProductBinding | None, connection: WechatShopConnection | None,
                 status: str, *, public: bool = False) -> dict | None:
    if binding is None:
        return None
    verification = mapping_status(binding, connection, status)
    result = {"shop_appid": binding.shop_appid, "shop_product_id": binding.shop_product_id}
    if public:
        return result if verification == "verified" else None
    return {**result, "shop_sku_id": binding.shop_sku_id, "verification_status": verification,
            "checked_at": binding.checked_at}


def active_connection(db: Session, store_id: UUID) -> tuple[WechatShopConnection, ShopCredentials]:
    credentials = configured_shops().get(store_id)
    connection = db.get(WechatShopConnection, store_id)
    status = connection_status(connection, credentials)
    if status != "connected":
        raise HTTPException(409, ISSUE_LABELS.get(status, "请先验证本店的微信小店连接"))
    return connection, credentials


def remote_error(error: ShopAPIError) -> HTTPException:
    if error.reason == "provider_unavailable":
        code = 503
    elif error.reason in CONNECTION_FAILURES:
        code = 409
    else:
        code = 422
    return HTTPException(code, ISSUE_LABELS[error.reason])


def assert_connection_generation(db: Session, store_id: UUID, generation: UUID) -> WechatShopConnection:
    row = db.get(WechatShopConnection, store_id, populate_existing=True)
    if row is None or row.generation != generation:
        raise HTTPException(409, "微信小店连接已更新，请刷新后重试")
    return row

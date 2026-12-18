"""Merchant show management, public merchandise lists and scoped live reporting."""

from datetime import date
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import FileResponse
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import case, delete, func, or_, select, text
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from app.core.config import get_settings
from app.core.consumer_auth import get_current_consumer, get_optional_consumer
from app.core.security import MerchantIdentity, get_current_merchant, get_current_platform_admin
from app.db.session import get_db
from app.models.live import LiveSession, LiveSessionProduct, WechatShopConnection, WechatShopProductBinding
from app.models.merchant import Merchant
from app.models.product import Product
from app.models.store import Store
from app.models.user import User
from app.models.wechat_shop_trade import WechatShopLiveBinding
from app.schemas.catalog import ProductOut
from app.services.catalog import product_catalog, public_product_conditions, public_store_conditions
from app.services.consumer_inbox import live_start_message
from app.services.live import (
    LIVE_VISIT_TTL, PUBLIC_STATUSES, active_live_coupon, live_visit_token, public_session_products, session_metrics, utc_now,
)
from app.services.live_room import (
    ensure_stream_key,
    live_room_broker,
    playback_descriptor,
    serialize_coupon,
)
from app.services.market_region import RegionQuery, available_in_region
from app.services.private_membership import is_active_member
from app.services.wechat_shop import (
    APPID_PATTERN, CONNECTION_FAILURES, FINDER_PATTERN, ID_PATTERN, ShopAPIError, ShopCredentials, ShopID, configured_shops,
    verify_mapping, wechat_shop_client,
)
from app.services.wechat_shop_connection import (
    active_connection, assert_connection_generation, connection_view, mapping_view, remote_error, save_connection,
)
from app.services.wechat_shop_live import EMPTY_SHOP_METRICS, binding_view, shop_session_metrics
from app.services.wechat_shop_live_compare import CompareScope, comparison_page
from app.services.wechat_shop_live_export import ExportTooLarge, write_comparison_workbook, write_product_workbook
from app.services.wechat_shop_live_products import ProductLevel, ProductSelection, ProductView, product_datasets, product_page, product_sessions
from app.services.wechat_shop_live_report import OrderTriage, ReportTab, live_shop_report
from app.services.wechat_shop_pilot import preview_scene, public_gate
from app.services.wechat_time import SHANGHAI

router = APIRouter(tags=["直播选品与订单归因"])
Db = Annotated[Session, Depends(get_db)]
MerchantAuth = Annotated[MerchantIdentity, Depends(get_current_merchant)]
Admin = Annotated[User, Depends(get_current_platform_admin)]
Consumer = Annotated[User, Depends(get_current_consumer)]
OptionalConsumer = Annotated[User | None, Depends(get_optional_consumer)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]
Status = Literal["draft", "scheduled", "live", "ended"]
Action = Literal["publish", "unpublish", "start", "end"]
PUBLIC = "/live/sessions"
MERCHANT = "/merchant/live"
SHOP = MERCHANT + "/stores/{store_id}/wechat-shop"
BINDING = MERCHANT + "/products/{product_id}/wechat-shop"
PLATFORM = "/platform/live/sessions"
PLATFORM_SHOP_COMPARE = "/platform/live/shop-comparison"
MERCHANT_SHOP_PRODUCTS = MERCHANT + "/shop-products"
PLATFORM_SHOP_PRODUCTS = "/platform/live/shop-products"
EMPTY_METRICS = {"orders": 0, "paid_orders": 0, "gross_amount": "0.00", "refund_amount": "0.00"}
EDITABLE = ("draft", "scheduled", "live")


class WechatChannelsIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    finder_id: str = Field(pattern=FINDER_PATTERN)
    feed_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_@.+/=-]{1,256}$")
    nonce_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_@.+/=-]{1,256}$")

    @model_validator(mode="after")
    def require_context_pair(self):
        if (self.feed_id is None) != (self.nonce_id is None):
            raise ValueError("直播 Feed ID 和 Nonce ID 需要同时填写")
        return self


class WechatShopBindingIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    shop_appid: str = Field(pattern=APPID_PATTERN)
    shop_product_id: ShopID
    shop_sku_id: ShopID | None = None


class SessionIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    store_id: UUID
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=1200)
    scheduled_at: AwareDatetime | None = None
    product_ids: list[UUID] = Field(default_factory=list, max_length=50)
    featured_product_id: UUID | None = None
    wechat_channels: WechatChannelsIn | None = None
    stream_mode: Literal["self_hosted", "cloud_cdn", "wechat_channels"] | None = None
    playback_hls_url: str | None = Field(default=None, max_length=512)
    playback_flv_url: str | None = Field(default=None, max_length=512)

    @model_validator(mode="after")
    def validate_products(self):
        if len(set(self.product_ids)) != len(self.product_ids):
            raise ValueError("同一商品只能挂载一次")
        if self.featured_product_id is not None and self.featured_product_id not in self.product_ids:
            raise ValueError("主推商品必须已挂载")
        for url in (self.playback_hls_url, self.playback_flv_url):
            if not url:
                continue
            parsed = urlsplit(url)
            local = url.startswith("/") and not url.startswith("//") and parsed.path != "/"
            remote = parsed.scheme in ("http", "https") and parsed.hostname
            if not (local or remote) or "\\" in url or any(c.isspace() for c in url):
                raise ValueError("拉流地址须为 http(s) 或站内相对路径")
        return self


class VisitIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: UUID
    product_id: UUID


class ShopReportQuery:
    def __init__(self, tab: ReportTab = "orders", order_filter: OrderTriage = "all", kind: int | None = None,
                 direction: Annotated[int | None, Query(ge=1, le=2)] = None, limit: Limit = 20, offset: Offset = 0):
        self.tab = tab
        self.order_filter = order_filter
        self.kind = kind
        self.direction = direction
        self.limit = limit
        self.offset = offset


ShopReportFilters = Annotated[ShopReportQuery, Depends()]


def shop_compare_scope(store_id: UUID | None = None, start_day: date | None = None, end_day: date | None = None) -> CompareScope:
    if end_day == date.max or (start_day and end_day and end_day < start_day):
        raise HTTPException(422, "结束日期须等于或晚于开始日期")
    return CompareScope(store_id, start_day, end_day)


ShopCompareFilters = Annotated[CompareScope, Depends(shop_compare_scope)]


class ShopProductQuery:
    def __init__(self, view: ProductView = "summary", level: ProductLevel = "product",
                 product_id: Annotated[str | None, Query(pattern=ID_PATTERN)] = None,
                 sku_id: Annotated[str | None, Query(pattern=r"^([A-Za-z0-9][A-Za-z0-9_-]{0,63})?$")] = None,
                 product_store_id: UUID | None = None,
                 shop_appid: Annotated[str | None, Query(pattern=APPID_PATTERN)] = None,
                 limit: Limit = 20, offset: Offset = 0):
        self.view, self.level, self.limit, self.offset = view, level, limit, offset
        self.selection = None
        if view in ("sessions", "orders", "refunds"):
            if product_id is None or product_store_id is None or shop_appid is None or (level == "sku" and sku_id is None):
                raise HTTPException(422, "请先选择要查看的商品或规格")
            self.selection = ProductSelection(product_store_id, shop_appid, product_id, sku_id or None)


ShopProductFilters = Annotated[ShopProductQuery, Depends()]


def owned_store(db: Session, merchant_id: UUID, store_id: UUID, *, lock: bool = False) -> Store:
    query = select(Store).where(Store.id == store_id, Store.merchant_id == merchant_id)
    store = db.scalar(query.with_for_update(of=Store) if lock else query)
    if store is None:
        raise HTTPException(404, "店铺不存在")
    return store


def managed_rows():
    return select(LiveSession, Store.name).join(Store, LiveSession.store_id == Store.id)


def owned_session(db: Session, merchant_id: UUID, session_id: UUID, *, lock: bool = False):
    query = managed_rows().where(LiveSession.id == session_id, Store.merchant_id == merchant_id)
    row = db.execute(query.with_for_update(of=LiveSession) if lock else query).one_or_none()
    if row is None:
        raise HTTPException(404, "直播场次不存在")
    return row


def summary(row: LiveSession, store_name: str, viewers: dict[UUID, int] | None = None) -> dict:
    return {
        "id": row.id, "store_id": row.store_id, "store_name": store_name, "title": row.title,
        "description": row.description, "status": row.status, "scheduled_at": row.scheduled_at,
        "started_at": row.started_at, "ended_at": row.ended_at, "featured_product_id": row.featured_product_id,
        "stream_mode": row.stream_mode, "stream_online": bool(row.stream_online),
        "like_count": int(row.like_count or 0),
        "viewer_count": viewers[row.id] if viewers is not None else live_room_broker.viewer_count(row.id),
        "playback": playback_descriptor(row),
    }


def channels_view(row: LiveSession) -> dict | None:
    if not row.wechat_finder_id:
        return None
    return {"finder_id": row.wechat_finder_id, "feed_id": row.wechat_feed_id, "nonce_id": row.wechat_nonce_id}


def bindings_for_products(db: Session, product_ids: list[UUID]) -> dict[UUID, WechatShopProductBinding]:
    if not product_ids:
        return {}
    return {row.product_id: row for row in db.scalars(select(WechatShopProductBinding).where(
        WechatShopProductBinding.product_id.in_(product_ids),
    ))}


def product_row(product: Product, binding: dict | None) -> dict:
    return {"id": product.id, "name": product.name, "price": product.price, "stock_quantity": product.stock_quantity,
            "wechat_shop": binding}


def managed_detail(db: Session, row: LiveSession, store_name: str) -> dict:
    selected = db.scalars(select(Product).join(LiveSessionProduct, LiveSessionProduct.product_id == Product.id)
                          .where(LiveSessionProduct.session_id == row.id)
                          .order_by(LiveSessionProduct.position)).all()
    allowed = set(db.scalars(public_session_products(select(Product.id), row.id)).all())
    bindings = bindings_for_products(db, [item.id for item in selected])
    connection = db.get(WechatShopConnection, row.store_id)
    shop = connection_view(row.store_id, connection)
    active_coupon = active_live_coupon(db, row)
    return {**summary(row, store_name), "wechat_channels": channels_view(row),
            "playback_hls_url": row.playback_hls_url, "playback_flv_url": row.playback_flv_url,
            "active_coupon": serialize_coupon(active_coupon),
            "wechat_shop_connection": shop,
            "wechat_shop_attribution": binding_view(db.get(WechatShopLiveBinding, row.id)),
            "shop_metrics": shop_session_metrics(db, [row.id]).get(row.id, EMPTY_SHOP_METRICS),
            "products": [{**product_row(item, mapping_view(bindings.get(item.id), connection, shop["status"])),
                          "available": item.id in allowed} for item in selected],
            "metrics": session_metrics(db, [row.id]).get(row.id, EMPTY_METRICS)}


def managed_page(db: Session, query, status: Status | None, limit: int, offset: int):
    if status:
        query = query.where(LiveSession.status == status)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.execute(query.order_by(LiveSession.created_at.desc(), LiveSession.id).offset(offset).limit(limit)).all()
    ids = [row.id for row, _ in rows]
    metrics = session_metrics(db, ids)
    shop_metrics = shop_session_metrics(db, ids)
    viewers = live_room_broker.viewer_counts(ids)
    return {"items": [{**summary(row, name, viewers), "metrics": metrics.get(row.id, EMPTY_METRICS),
                       "shop_metrics": shop_metrics.get(row.id, EMPTY_SHOP_METRICS)} for row, name in rows],
            "total": total}


def public_rows():
    return managed_rows().join(Merchant, Merchant.id == Store.merchant_id).where(*public_store_conditions())


def _apply_live_member_gate(item: dict, *, locked: bool) -> dict:
    item["member_locked"] = locked
    if locked:
        item["playback"] = None
    return item


@router.get(PUBLIC)
def list_public(
    db: Db,
    response: Response,
    region: Annotated[RegionQuery, Depends()],
    viewer: OptionalConsumer = None,
    limit: Limit = 20,
    offset: Offset = 0,
):
    gate_enabled = get_settings().private_membership_gate_enabled
    locked = gate_enabled and (viewer is None or not is_active_member(db, viewer.id))
    db.rollback()
    db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
    response.headers["Cache-Control"] = "no-store"
    gate, _ = public_gate(db)
    query = public_rows().where(LiveSession.status.in_(("scheduled", "live")), gate, available_in_region(db,region))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    active_first = case((LiveSession.status == "live", 0), else_=1)
    start = case((LiveSession.status == "live", LiveSession.started_at), else_=LiveSession.scheduled_at)
    rows = db.execute(query.order_by(active_first, start, LiveSession.id).offset(offset).limit(limit))
    rows = rows.all()
    viewers = live_room_broker.viewer_counts([row.id for row, _ in rows])
    items = [_apply_live_member_gate(summary(row, name, viewers), locked=locked) for row, name in rows]
    featured_ids = {item["featured_product_id"] for item in items if item["featured_product_id"]}
    if featured_ids:
        visible = set(db.scalars(product_catalog(select(Product.id)).where(
            Product.id.in_(featured_ids), *public_product_conditions(),
        )))
        for item in items:
            if item["featured_product_id"] not in visible:
                item["featured_product_id"] = None
    return {"items": items, "total": total}


def public_live_detail(db: Session, session_id: UUID, gate, show_shop: bool, *, member_locked: bool = False):
    result = db.execute(public_rows().where(LiveSession.id == session_id,
                                            LiveSession.status.in_(PUBLIC_STATUSES), gate)).one_or_none()
    if result is None:
        raise HTTPException(404, "直播场次不存在或未公开", headers={"Cache-Control": "no-store"})
    row, name = result
    products = db.scalars(public_session_products(select(Product), session_id)
                          .order_by(LiveSessionProduct.position)).all()
    bindings = bindings_for_products(db, [product.id for product in products]) if show_shop else {}
    connection = db.get(WechatShopConnection, row.store_id) if bindings else None
    status = connection_view(row.store_id, connection)["status"] if bindings else "not_connected"
    active_coupon = active_live_coupon(db, row)
    base = _apply_live_member_gate(summary(row, name), locked=member_locked)
    return {**base, "wechat_channels": None if member_locked else channels_view(row),
            "featured_product_id": next((p.id for p in products if p.id == row.featured_product_id), None),
            "active_coupon": serialize_coupon(active_coupon),
            "products": [{**ProductOut.model_validate(product).model_dump(mode="json"),
                          "wechat_shop": mapping_view(bindings.get(product.id), connection, status, public=True)}
                         for product in products]}


@router.get(PUBLIC + "/{session_id}")
def public_detail(session_id: UUID, db: Db, response: Response, viewer: OptionalConsumer = None):
    gate_enabled = get_settings().private_membership_gate_enabled
    locked = gate_enabled and (viewer is None or not is_active_member(db, viewer.id))
    db.rollback()
    db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
    response.headers["Cache-Control"] = "no-store"
    gate, approved = public_gate(db)
    return public_live_detail(db, session_id, gate, approved == session_id, member_locked=locked)


@router.get(PUBLIC + "/{session_id}/pilot-preview")
def pilot_preview(session_id: UUID, db: Db, consumer: Consumer, response: Response):
    consumer_id = consumer.id
    db.rollback()
    db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
    response.headers["Cache-Control"] = "no-store"
    return public_live_detail(db, session_id, preview_scene(db, session_id, consumer_id), show_shop=True)


@router.post("/live/visit")
def visit(payload: VisitIn, db: Db):
    db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
    gate, _ = public_gate(db)
    query = public_session_products(select(Product.id), payload.session_id).join(
        LiveSession, LiveSession.id == LiveSessionProduct.session_id,
    ).where(Product.id == payload.product_id, LiveSession.store_id == Product.store_id, LiveSession.status == "live", gate)
    if db.scalar(query) is None:
        return {"token": None, "expires_at": None}
    expires_at = utc_now() + LIVE_VISIT_TTL
    return {"token": live_visit_token(payload.session_id, payload.product_id, expires_at), "expires_at": expires_at}


@router.get(MERCHANT + "/stores/{store_id}/products")
def product_options(store_id: UUID, db: Db, auth: MerchantAuth, limit: Limit = 20, offset: Offset = 0,
                    q: str | None = Query(default=None, max_length=80)):
    owned_store(db, auth.merchant.id, store_id)
    query = product_catalog(select(Product)).where(Product.store_id == store_id, *public_product_conditions())
    if q and q.strip():
        query = query.where(Product.name.icontains(q.strip(), autoescape=True))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(query.order_by(Product.name, Product.id).offset(offset).limit(limit)).all()
    bindings = bindings_for_products(db, [product.id for product in rows])
    connection = db.get(WechatShopConnection, store_id)
    status = connection_view(store_id, connection)["status"]
    return {"items": [product_row(product, mapping_view(bindings.get(product.id), connection, status))
                      for product in rows], "total": total}


def product_store(db: Session, merchant_id: UUID, product_id: UUID, *, lock: bool = False) -> UUID:
    identifier = db.scalar(select(Store.id).join(Product, Product.store_id == Store.id)
                           .where(Product.id == product_id, Product.deleted_at.is_(None), Store.merchant_id == merchant_id))
    if identifier is None:
        raise HTTPException(404, "商品不存在")
    if lock:
        # Serialize connection and mapping changes, including competing wildcard SKU mappings.
        owned_store(db, merchant_id, identifier, lock=True)
        if db.scalar(select(Product.id).where(Product.id == product_id, Product.deleted_at.is_(None))) is None:
            raise HTTPException(404, "商品不存在")
    return identifier


@router.get(SHOP)
def get_shop_connection(store_id: UUID, db: Db, auth: MerchantAuth):
    owned_store(db, auth.merchant.id, store_id)
    return connection_view(store_id, db.get(WechatShopConnection, store_id))


@router.put(SHOP)
def connect_shop(store_id: UUID, db: Db, auth: MerchantAuth):
    merchant_id = auth.merchant.id
    owned_store(db, merchant_id, store_id)
    credentials = configured_shops().get(store_id)
    if credentials is None:
        raise HTTPException(409, "请联系平台为本店配置微信小店接入")
    before = db.get(WechatShopConnection, store_id)
    previous = (before.generation, before.checked_at) if before else None
    db.rollback()
    name = None
    try:
        name = wechat_shop_client().verify(credentials)
        status = "connected"
    except ShopAPIError as error:
        if error.reason not in CONNECTION_FAILURES:
            raise remote_error(error)
        status = error.reason
    owned_store(db, merchant_id, store_id, lock=True)
    current = db.get(WechatShopConnection, store_id, populate_existing=True)
    if (current and (current.generation, current.checked_at)) != previous:
        raise HTTPException(409, "微信小店连接已更新，请刷新后重试")
    saved = save_connection(db, store_id, credentials, status, name)
    db.commit()
    return connection_view(store_id, saved)


@router.delete(SHOP)
def disconnect_shop(store_id: UUID, db: Db, auth: MerchantAuth):
    owned_store(db, auth.merchant.id, store_id, lock=True)
    row = db.get(WechatShopConnection, store_id)
    if row and row.status != "not_connected":
        row.status = "not_connected"
        row.generation = uuid4()
        row.checked_at = None
        db.commit()
    return connection_view(store_id, row)


def record_shop_failure(db: Session, store_id: UUID, merchant_id: UUID, generation: UUID, credentials: ShopCredentials,
                        error: ShopAPIError) -> None:
    if error.reason in CONNECTION_FAILURES:
        owned_store(db, merchant_id, store_id, lock=True)
        assert_connection_generation(db, store_id, generation)
        save_connection(db, store_id, credentials, error.reason)
        db.commit()


@router.get(SHOP + "/products")
def shop_products(store_id: UUID, db: Db, auth: MerchantAuth, cursor: str | None = Query(default=None, max_length=2048)):
    return read_shop_catalog(store_id, db, auth.merchant.id, cursor=cursor)


@router.get(SHOP + "/products/{shop_product_id}")
def shop_product(store_id: UUID, shop_product_id: ShopID, db: Db, auth: MerchantAuth):
    return read_shop_catalog(store_id, db, auth.merchant.id, product_id=shop_product_id)


def read_shop_catalog(store_id: UUID, db: Session, merchant_id: UUID, *, product_id: str | None = None,
                      cursor: str | None = None):
    owned_store(db, merchant_id, store_id)
    connection, credentials = active_connection(db, store_id)
    generation = connection.generation
    db.rollback()
    client = wechat_shop_client()
    try:
        result = client.product(credentials, product_id) if product_id else client.products(credentials, cursor)
    except ShopAPIError as error:
        record_shop_failure(db, store_id, merchant_id, generation, credentials, error)
        raise remote_error(error)
    assert_connection_generation(db, store_id, generation)
    return result


@router.put(BINDING)
def save_wechat_shop_binding(product_id: UUID, payload: WechatShopBindingIn, db: Db, auth: MerchantAuth):
    merchant_id = auth.merchant.id
    store_id = product_store(db, merchant_id, product_id)
    connection, credentials = active_connection(db, store_id)
    if payload.shop_appid != connection.appid:
        raise HTTPException(422, "所选微信小店与本店已验证的连接不一致")
    generation = connection.generation
    db.rollback()
    try:
        verify_mapping(wechat_shop_client(), credentials, payload.shop_product_id, payload.shop_sku_id)
    except ShopAPIError as error:
        record_shop_failure(db, store_id, merchant_id, generation, credentials, error)
        raise remote_error(error)
    product_store(db, merchant_id, product_id, lock=True)
    connection = assert_connection_generation(db, store_id, generation)
    binding = WechatShopProductBinding
    conflicts = select(binding.product_id).join(Product, Product.id == binding.product_id).where(
        Product.store_id == store_id, Product.deleted_at.is_(None), Product.id != product_id,
        binding.shop_appid == payload.shop_appid, binding.shop_product_id == payload.shop_product_id,
    )
    if payload.shop_sku_id is not None:
        conflicts = conflicts.where(or_(binding.shop_sku_id.is_(None), binding.shop_sku_id == payload.shop_sku_id))
    if db.scalar(conflicts.limit(1)) is not None:
        raise HTTPException(409, "该微信小店商品或规格已与本店的其他商品绑定")
    saved = db.get(binding, product_id)
    if saved is None:
        saved = binding(product_id=product_id)
        db.add(saved)
    saved.shop_appid = payload.shop_appid
    saved.shop_product_id = payload.shop_product_id
    saved.shop_sku_id = payload.shop_sku_id
    saved.verification_status = "verified"
    saved.verification_generation = generation
    saved.checked_at = utc_now()
    db.commit()
    return mapping_view(saved, connection, "connected")


@router.post(BINDING + "/recheck")
def recheck_wechat_shop_binding(product_id: UUID, db: Db, auth: MerchantAuth):
    merchant_id = auth.merchant.id
    store_id = product_store(db, merchant_id, product_id)
    saved = db.get(WechatShopProductBinding, product_id)
    if saved is None:
        raise HTTPException(404, "此商品尚未绑定微信小店")
    connection, credentials = active_connection(db, store_id)
    if saved.shop_appid != connection.appid:
        raise HTTPException(422, "原绑定属于其他微信小店，请重新选择商品")
    generation = connection.generation
    external_product_id, sku_id, checked_at = saved.shop_product_id, saved.shop_sku_id, saved.checked_at
    db.rollback()
    status = "verified"
    try:
        verify_mapping(wechat_shop_client(), credentials, external_product_id, sku_id)
    except ShopAPIError as error:
        status = error.reason
    product_store(db, merchant_id, product_id, lock=True)
    connection = assert_connection_generation(db, store_id, generation)
    saved = db.get(WechatShopProductBinding, product_id, populate_existing=True)
    if saved is None or (saved.shop_appid, saved.shop_product_id, saved.shop_sku_id, saved.checked_at) != (
        credentials.appid, external_product_id, sku_id, checked_at,
    ):
        raise HTTPException(409, "商品绑定已更新，请刷新后重试")
    if status in CONNECTION_FAILURES:
        connection = save_connection(db, store_id, credentials, status)
    saved.verification_status = status
    saved.verification_generation = connection.generation
    saved.checked_at = utc_now()
    current_status = connection.status
    db.commit()
    return mapping_view(saved, connection, current_status)


@router.delete(BINDING, status_code=204)
def remove_wechat_shop_binding(product_id: UUID, db: Db, auth: MerchantAuth):
    product_store(db, auth.merchant.id, product_id, lock=True)
    db.execute(delete(WechatShopProductBinding).where(WechatShopProductBinding.product_id == product_id))
    db.commit()
    return Response(status_code=204)


@router.get(MERCHANT + "/sessions")
def list_merchant(db: Db, auth: MerchantAuth, status: Status | None = None, limit: Limit = 20, offset: Offset = 0):
    query = managed_rows().where(Store.merchant_id == auth.merchant.id)
    return managed_page(db, query, status, limit, offset)


@router.get(MERCHANT + "/sessions/{session_id}")
def get_merchant(session_id: UUID, db: Db, auth: MerchantAuth):
    return managed_detail(db, *owned_session(db, auth.merchant.id, session_id))


def managed_shop_report(db: Session, row: LiveSession, name: str, filters: ShopReportQuery):
    binding = db.get(WechatShopLiveBinding, row.id)
    if binding is None:
        raise HTTPException(409, "关联微信直播场次后即可查看经营复盘")
    result = live_shop_report(db, binding, filters.tab, filters.limit, filters.offset,
                              order_filter=filters.order_filter, kind=filters.kind, direction=filters.direction)
    return {"session": summary(row, name), **result}


def begin_shop_report(db: Session) -> None:
    # The authentication dependency has already read the database. Use a fresh snapshot for totals and detail rows.
    db.rollback()
    db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))


def deliver_shop_workbook(db: Session, filename: str, write):
    exported_at = utc_now()
    directory = TemporaryDirectory(prefix="xianlinji-live-report-")
    path = Path(directory.name) / "report.xlsx"
    try:
        write(path=path, exported_at=exported_at)
    except ExportTooLarge as error:
        directory.cleanup()
        raise HTTPException(422, str(error)) from None
    except BaseException:
        directory.cleanup()
        raise
    finally:
        db.rollback()
    return FileResponse(
        path, filename=f"{filename}-{exported_at.astimezone(SHANGHAI):%Y%m%d}.xlsx",
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Cache-Control": "no-store"}, background=BackgroundTask(directory.cleanup),
    )


@router.get(MERCHANT + "/shop-comparison")
def merchant_shop_comparison(db: Db, auth: MerchantAuth, scope: ShopCompareFilters, limit: Limit = 20, offset: Offset = 0):
    merchant_id = auth.merchant.id
    begin_shop_report(db)
    return comparison_page(db, scope, merchant_id, limit, offset)


@router.get(MERCHANT + "/shop-comparison/export")
def merchant_shop_comparison_export(db: Db, auth: MerchantAuth, scope: ShopCompareFilters):
    merchant_id = auth.merchant.id
    begin_shop_report(db)
    return deliver_shop_workbook(db, "微信小店直播场次对比", partial(write_comparison_workbook, db, scope, merchant_id))


@router.get(PLATFORM_SHOP_COMPARE)
def platform_shop_comparison(db: Db, admin: Admin, scope: ShopCompareFilters, limit: Limit = 20, offset: Offset = 0):
    begin_shop_report(db)
    return comparison_page(db, scope, None, limit, offset)


@router.get(PLATFORM_SHOP_COMPARE + "/export")
def platform_shop_comparison_export(db: Db, admin: Admin, scope: ShopCompareFilters):
    begin_shop_report(db)
    return deliver_shop_workbook(db, "微信小店直播场次对比", partial(write_comparison_workbook, db, scope, None))


def prepare_product_report(db: Session, session_id: UUID | None, merchant_id: UUID | None):
    begin_shop_report(db)
    if session_id is None:
        return
    if merchant_id is not None:
        owned_session(db, merchant_id, session_id)
    elif db.get(LiveSession, session_id) is None:
        raise HTTPException(404, "直播场次不存在")
    if db.get(WechatShopLiveBinding, session_id) is None:
        raise HTTPException(409, "关联微信直播场次后即可查看商品复盘")


@router.get(MERCHANT_SHOP_PRODUCTS)
def merchant_shop_products(db: Db, auth: MerchantAuth, scope: ShopCompareFilters, filters: ShopProductFilters,
                           session_id: UUID | None = None):
    merchant_id = auth.merchant.id
    prepare_product_report(db, session_id, merchant_id)
    datasets = product_datasets(product_sessions(scope, merchant_id, session_id))
    return product_page(db, datasets, filters.view, filters.level, filters.selection, filters.limit, filters.offset)


@router.get(PLATFORM_SHOP_PRODUCTS)
def platform_shop_products(db: Db, admin: Admin, scope: ShopCompareFilters, filters: ShopProductFilters,
                           session_id: UUID | None = None):
    prepare_product_report(db, session_id, None)
    datasets = product_datasets(product_sessions(scope, None, session_id))
    return product_page(db, datasets, filters.view, filters.level, filters.selection, filters.limit, filters.offset)


@router.get(MERCHANT_SHOP_PRODUCTS + "/export")
def merchant_shop_products_export(db: Db, auth: MerchantAuth, scope: ShopCompareFilters, session_id: UUID | None = None):
    merchant_id = auth.merchant.id
    prepare_product_report(db, session_id, merchant_id)
    return deliver_shop_workbook(db, "微信小店直播商品复盘", partial(write_product_workbook, db, scope, merchant_id, session_id))


@router.get(PLATFORM_SHOP_PRODUCTS + "/export")
def platform_shop_products_export(db: Db, admin: Admin, scope: ShopCompareFilters, session_id: UUID | None = None):
    prepare_product_report(db, session_id, None)
    return deliver_shop_workbook(db, "微信小店直播商品复盘", partial(write_product_workbook, db, scope, None, session_id))


@router.get(MERCHANT + "/sessions/{session_id}/wechat-shop-report")
def merchant_shop_report(session_id: UUID, db: Db, auth: MerchantAuth, filters: ShopReportFilters):
    merchant_id = auth.merchant.id
    begin_shop_report(db)
    return managed_shop_report(db, *owned_session(db, merchant_id, session_id), filters)


def require_playback(row: LiveSession) -> None:
    if row.stream_mode == "cloud_cdn" and not row.playback_hls_url:
        raise HTTPException(422, "请先配置云直播 HLS 拉流地址")
    if row.stream_mode == "wechat_channels" and not row.wechat_finder_id:
        raise HTTPException(422, "请先配置视频号")


def update_fields(db: Session, row: LiveSession, payload: SessionIn):
    if payload.product_ids:
        selectable = set(db.scalars(product_catalog(select(Product.id)).where(
            Product.id.in_(payload.product_ids), Product.store_id == row.store_id, *public_product_conditions(),
        )).all())
        if selectable != set(payload.product_ids):
            raise HTTPException(422, "只能挂载本店审核通过且已上架的商品")
    if row.status == "scheduled" and (not payload.scheduled_at or (
            payload.scheduled_at != row.scheduled_at and payload.scheduled_at <= utc_now())):
        raise HTTPException(422, "已公开的预告需要有效的未来开播时间")
    if row.status in ("scheduled", "live") and not payload.product_ids:
        raise HTTPException(422, "已公开的场次至少保留一件商品")
    row.title, row.description, row.scheduled_at = payload.title, payload.description, payload.scheduled_at
    row.featured_product_id = payload.featured_product_id
    ensure_stream_key(row)
    if "wechat_channels" in payload.model_fields_set:
        channels = payload.wechat_channels
        row.wechat_finder_id = channels.finder_id if channels else None
        row.wechat_feed_id = channels.feed_id if channels else None
        row.wechat_nonce_id = channels.nonce_id if channels else None
    if "playback_hls_url" in payload.model_fields_set:
        row.playback_hls_url = payload.playback_hls_url or None
    if "playback_flv_url" in payload.model_fields_set:
        row.playback_flv_url = payload.playback_flv_url or None
    if "stream_mode" in payload.model_fields_set and payload.stream_mode is not None:
        if row.stream_mode != payload.stream_mode:
            row.stream_online = False
        row.stream_mode = payload.stream_mode
    elif row.stream_mode is None:
        row.stream_mode = "wechat_channels" if row.wechat_finder_id else "self_hosted"
    if row.status == "live":
        require_playback(row)
    db.flush()
    db.execute(delete(LiveSessionProduct).where(LiveSessionProduct.session_id == row.id))
    db.add_all([LiveSessionProduct(session_id=row.id, product_id=product_id, position=index)
                for index, product_id in enumerate(payload.product_ids)])


@router.post(MERCHANT + "/sessions", status_code=201)
def create(session: SessionIn, db: Db, auth: MerchantAuth):
    store = owned_store(db, auth.merchant.id, session.store_id)
    row = LiveSession(store_id=store.id, title=session.title, status="draft")
    db.add(row)
    update_fields(db, row, session)
    db.commit()
    return managed_detail(db, row, store.name)


@router.put(MERCHANT + "/sessions/{session_id}")
def edit(session_id: UUID, session: SessionIn, db: Db, auth: MerchantAuth):
    row, store_name = owned_session(db, auth.merchant.id, session_id, lock=True)
    if row.status not in EDITABLE:
        raise HTTPException(409, "场次已结束")
    if session.store_id != row.store_id:
        raise HTTPException(422, "场次所属店铺在创建时确定")
    update_fields(db, row, session)
    db.commit()
    return managed_detail(db, row, store_name)


@router.post(MERCHANT + "/sessions/{session_id}/{action}")
def change_status(session_id: UUID, action: Action, db: Db, auth: MerchantAuth):
    row, name = owned_session(db, auth.merchant.id, session_id, lock=True)
    sources, target = {
        "publish": (("draft",), "scheduled"), "unpublish": (("scheduled",), "draft"),
        "start": (("draft", "scheduled"), "live"), "end": (("live",), "ended"),
    }[action]
    if row.status == target:
        return managed_detail(db, row, name)
    if row.status not in sources:
        raise HTTPException(409, "当前场次状态不支持此操作")
    now = utc_now()
    if action == "publish" and (row.scheduled_at is None or row.scheduled_at <= now):
        raise HTTPException(422, "请先设置未来的开播时间")
    if action in ("publish", "start") and db.scalar(public_session_products(select(Product.id), row.id).limit(1)) is None:
        raise HTTPException(422, "请先挂载至少一件当前可售的商品")
    if action == "start":
        require_playback(row)
    row.status = target
    if action == "start":
        row.started_at = now
        gate, _ = public_gate(db)
        if db.scalar(public_rows().with_only_columns(LiveSession.id).where(LiveSession.id == row.id, gate).limit(1)):
            live_start_message(db, row, name)
    if action == "end":
        row.ended_at = now
        row.stream_online = False
    db.commit()
    if action == "end":
        live_room_broker.publish_sync(row.id, {"type": "session_ended", "status": "ended"})
    return managed_detail(db, row, name)


@router.get(PLATFORM)
def report(db: Db, admin: Admin, status: Status | None = None, limit: Limit = 20, offset: Offset = 0):
    return managed_page(db, managed_rows(), status, limit, offset)


@router.get(PLATFORM + "/{session_id}")
def platform_detail(session_id: UUID, db: Db, admin: Admin):
    result = db.execute(managed_rows().where(LiveSession.id == session_id)).one_or_none()
    if result is None:
        raise HTTPException(404, "直播场次不存在")
    return managed_detail(db, *result)


@router.get(PLATFORM + "/{session_id}/wechat-shop-report")
def platform_shop_report(session_id: UUID, db: Db, admin: Admin, filters: ShopReportFilters):
    begin_shop_report(db)
    result = db.execute(managed_rows().where(LiveSession.id == session_id)).one_or_none()
    if result is None:
        raise HTTPException(404, "直播场次不存在")
    return managed_shop_report(db, *result, filters)

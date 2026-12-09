"""Merchant and platform access to the read-only WeChat Shop workbench."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import AwareDatetime, BaseModel, ConfigDict, model_validator
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.core.security import MerchantIdentity, get_current_merchant, get_current_platform_admin
from app.db.session import get_db
from app.models.live import LiveSession, WechatShopConnection
from app.models.product import Product
from app.models.store import Store
from app.models.user import User
from app.models.wechat_shop_trade import WechatShopLiveBinding, WechatShopOrder, WechatShopRefund, WechatShopSync
from app.services.wechat_shop import APPID_PATTERN
from app.services.wechat_shop_connection import connection_view
from app.services.wechat_shop_live import LIVE_SCENE, OTHER_SCENES, exact_live_source, source_view, unknown_order_scene
from app.services.wechat_shop_snapshots import REFUND_SUCCESSES
from app.services.wechat_shop_sync import KINDS, cancel_sync, sync_once, sync_view
from app.services.wechat_shop_worker import worker_heartbeats

router = APIRouter(tags=["微信小店订单与售后同步"])
MERCHANT = "/merchant/wechat-shop"
PLATFORM = "/platform/wechat-shop"
Db = Annotated[Session, Depends(get_db)]
MerchantAuth = Annotated[MerchantIdentity, Depends(get_current_merchant)]
Admin = Annotated[User, Depends(get_current_platform_admin)]
Kind = Literal["orders", "refunds"]
Attribution = Literal["attributed", "pending", "live_pending", "unknown_source", "other_channel"]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


class PullIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Kind
    start_at: AwareDatetime | None = None
    end_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def paired_range(self):
        if (self.start_at is None) != (self.end_at is None):
            raise ValueError("补拉起止时间需要一起填写")
        return self


class TradeFilters:
    def __init__(self, store_id: UUID | None = None, unmatched: bool = False,
                 q: Annotated[str | None, Query(max_length=64)] = None, limit: Limit = 20, offset: Offset = 0,
                 live_session_id: UUID | None = None, attribution: Attribution | None = None,
                 shop_appid: Annotated[str | None, Query(pattern=APPID_PATTERN)] = None):
        self.store_id = store_id
        self.unmatched = unmatched
        self.q = q.strip() if q else ""
        self.limit = limit
        self.offset = offset
        self.live_session_id = live_session_id
        self.attribution = attribution
        self.shop_appid = shop_appid


Filters = Annotated[TradeFilters, Depends()]


def get_stores(db: Session, merchant_id: UUID | None = None) -> list[dict]:
    query = select(Store, WechatShopConnection).outerjoin(WechatShopConnection, WechatShopConnection.store_id == Store.id)
    if merchant_id is None:
        query = query.where(WechatShopConnection.store_id.is_not(None))
    else:
        query = query.where(Store.merchant_id == merchant_id)
    rows = db.execute(query.order_by(Store.name, Store.id)).all()
    ids = [store.id for store, _ in rows]
    states = {
        (row.store_id, row.shop_appid, row.kind): row
        for row in db.scalars(select(WechatShopSync).where(WechatShopSync.store_id.in_(ids)))
    } if ids else {}
    result = []
    heartbeats = worker_heartbeats() if rows else {}
    for store, connection in rows:
        shop = connection_view(store.id, connection)
        appid = shop["shop_appid"] or (connection.appid if connection else None)
        result.append({
            "id": store.id, "name": store.name, "connection": shop,
            "sync": {kind: sync_view(states.get((store.id, appid, kind)), shop["checked_at"]) for kind in KINDS},
            "worker_heartbeats": heartbeats,
        })
    return result


@router.get(MERCHANT + "/stores")
def merchant_stores(db: Db, auth: MerchantAuth):
    return get_stores(db, auth.merchant.id)


@router.get(PLATFORM + "/stores")
def platform_stores(db: Db, admin: Admin):
    return get_stores(db)


def authorize_store(db: Session, store_id: UUID, merchant_id: UUID) -> None:
    if db.scalar(select(Store.id).where(Store.id == store_id, Store.merchant_id == merchant_id)) is None:
        raise HTTPException(404, "店铺不存在")


@router.post(MERCHANT + "/stores/{store_id}/sync")
def merchant_sync(store_id: UUID, payload: PullIn, db: Db, auth: MerchantAuth):
    authorize_store(db, store_id, auth.merchant.id)
    bounds = (int(payload.start_at.timestamp()), int(payload.end_at.timestamp())) if payload.start_at else None
    return sync_once(db, store_id, payload.kind, bounds)


@router.post(MERCHANT + "/stores/{store_id}/sync/{kind}/cancel")
def merchant_cancel_sync(store_id: UUID, kind: Kind, db: Db, auth: MerchantAuth):
    authorize_store(db, store_id, auth.merchant.id)
    return cancel_sync(db, store_id, kind)


def order_view(row: WechatShopOrder, name: str) -> dict:
    return {
        "id": row.id, "store_id": row.store_id, "store_name": name,
        "shop_appid": row.shop_appid, "order_id": row.order_id,
        "status": row.status, "order_amount_cents": row.order_amount_cents, "freight_cents": row.freight_cents,
        "wechat_created_at": row.wechat_created_at, "wechat_updated_at": row.wechat_updated_at, "paid_at": row.paid_at,
        "unmatched_items": row.unmatched_items, "item_count": len(row.items),
    }


def refund_view(row: WechatShopRefund, name: str) -> dict:
    return {
        "id": row.id, "store_id": row.store_id, "store_name": name,
        "shop_appid": row.shop_appid, "refund_id": row.refund_id, "order_id": row.order_id,
        "status": row.status, "refund_type": row.refund_type, "amount_cents": row.amount_cents,
        "product_id": row.product_id, "sku_id": row.sku_id, "quantity": row.quantity,
        "local_product_id": row.local_product_id, "wechat_created_at": row.wechat_created_at,
        "wechat_updated_at": row.wechat_updated_at, "refund_succeeded": row.status in REFUND_SUCCESSES,
    }


def scoped(query, merchant_id: UUID | None):
    return query.where(Store.merchant_id == merchant_id) if merchant_id is not None else query


def trade_source_columns():
    order = WechatShopOrder
    return (order.source_scene, order.source_finder_id, order.source_live_id,
            WechatShopLiveBinding.session_id, LiveSession.title)


def with_live_source(query):
    return (query.outerjoin(WechatShopLiveBinding, exact_live_source())
            .outerjoin(LiveSession, LiveSession.id == WechatShopLiveBinding.session_id))


def linked_order(refund):
    order = WechatShopOrder
    return and_(order.store_id == refund.store_id, order.shop_appid == refund.shop_appid, order.order_id == refund.order_id)


def live_filter(db: Session, session_id: UUID | None, merchant_id: UUID | None) -> dict | None:
    if session_id is None:
        return None
    query = select(LiveSession.id, LiveSession.title).join(Store, Store.id == LiveSession.store_id)
    row = db.execute(scoped(query, merchant_id).where(LiveSession.id == session_id)).one_or_none()
    if row is None:
        raise HTTPException(404, "直播场次不存在")
    return {"id": row.id, "title": row.title}


def trade_list(db: Session, kind: str, filters: TradeFilters, merchant_id: UUID | None = None):
    is_order = kind == "orders"
    model = WechatShopOrder if is_order else WechatShopRefund
    current_live = live_filter(db, filters.live_session_id, merchant_id)
    query = select(model, Store.name, *trade_source_columns()).select_from(model).join(Store, Store.id == model.store_id)
    if not is_order:
        query = query.outerjoin(WechatShopOrder, linked_order(model))
    query = with_live_source(scoped(query, merchant_id))
    if filters.store_id:
        query = query.where(model.store_id == filters.store_id)
    if filters.shop_appid:
        query = query.where(model.shop_appid == filters.shop_appid)
    if filters.q:
        match = model.order_id == filters.q
        query = query.where(match if is_order else or_(match, model.refund_id == filters.q))
    if filters.unmatched:
        condition = model.unmatched_items > 0 if is_order else (
            model.product_id.is_not(None) & model.local_product_id.is_(None)
        )
        query = query.where(condition)
    source_session = WechatShopLiveBinding.session_id
    scene = WechatShopOrder.source_scene
    if current_live:
        query = query.where(source_session == current_live["id"])
    if filters.attribution == "attributed":
        query = query.where(source_session.is_not(None))
    elif filters.attribution == "other_channel":
        query = query.where(scene.in_(OTHER_SCENES))
    elif filters.attribution == "pending":
        query = query.where(source_session.is_(None), or_(scene.is_(None), scene.not_in(OTHER_SCENES)))
    elif filters.attribution == "live_pending":
        query = query.where(source_session.is_(None), scene == LIVE_SCENE)
    elif filters.attribution == "unknown_source":
        query = query.where(unknown_order_scene(scene))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    results = db.execute(query.order_by(model.wechat_updated_at.desc(), model.id)
                         .offset(filters.offset).limit(filters.limit)).all()
    view = order_view if is_order else refund_view
    return {"items": [{**view(row, name), "attribution": source_view(*evidence)} for row, name, *evidence in results],
            "total": total, "live_filter": current_live}


@router.get(MERCHANT + "/records/{kind}")
def merchant_records(kind: Kind, db: Db, auth: MerchantAuth, filters: Filters):
    return trade_list(db, kind, filters, auth.merchant.id)


@router.get(PLATFORM + "/records/{kind}")
def platform_records(kind: Kind, db: Db, admin: Admin, filters: Filters):
    return trade_list(db, kind, filters)


def order_detail(db: Session, identifier: UUID, merchant_id: UUID | None = None):
    order = WechatShopOrder
    query = select(order, Store.name, *trade_source_columns()).select_from(order).join(Store, Store.id == order.store_id)
    result = db.execute(with_live_source(scoped(query, merchant_id)).where(order.id == identifier)).one_or_none()
    if result is None:
        raise HTTPException(404, "微信小店订单不存在")
    row, name, *evidence = result
    attribution = source_view(*evidence)
    model = WechatShopRefund
    related = (model.store_id == row.store_id, model.shop_appid == row.shop_appid, model.order_id == row.order_id)
    refunds = db.scalars(select(model).where(*related).order_by(model.wechat_updated_at.desc(), model.id).limit(100))
    count = db.scalar(select(func.count()).select_from(model).where(*related))
    confirmed = db.scalar(select(func.sum(model.amount_cents)).where(*related, model.status.in_(REFUND_SUCCESSES)))
    product_ids = {UUID(item["local_product_id"]) for item in row.items if item.get("local_product_id")}
    names = {str(product_id): name for product_id, name in db.execute(
        select(Product.id, Product.name).where(Product.store_id == row.store_id, Product.id.in_(product_ids))
    )} if product_ids else {}
    return {
        **order_view(row, name),
        "attribution": attribution,
        "items": [{**item, "local_product_name": names.get(item.get("local_product_id"))} for item in row.items],
        "refunds": [{**refund_view(refund, name), "attribution": attribution} for refund in refunds],
        "refund_count": count, "confirmed_refund_cents": int(confirmed) if confirmed is not None else None,
    }


@router.get(MERCHANT + "/orders/{identifier}")
def merchant_order_detail(identifier: UUID, db: Db, auth: MerchantAuth):
    return order_detail(db, identifier, auth.merchant.id)


@router.get(PLATFORM + "/orders/{identifier}")
def platform_order_detail(identifier: UUID, db: Db, admin: Admin):
    return order_detail(db, identifier)

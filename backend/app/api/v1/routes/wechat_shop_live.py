"""Verify a WeChat Shop live source before associating it with a local session."""

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from app.api.v1.routes.live import Db, MerchantAuth, managed_detail, owned_session, owned_store
from app.models.wechat_shop_trade import WechatShopLiveBinding, WechatShopOrder
from app.services.live import utc_now
from app.services.wechat_shop import LIVE_ID_PATTERN, ShopAPIError, ShopCredentials, ShopID, wechat_shop_client
from app.services.wechat_shop_connection import active_connection, assert_connection_generation, remote_error
from app.services.wechat_shop_live import LIVE_SCENE
from app.services.wechat_shop_snapshots import epoch

router = APIRouter(tags=["微信小店直播归因"])
ATTRIBUTION = "/merchant/live/sessions/{session_id}/wechat-shop-attribution"


class SourceIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    live_id: str = Field(pattern=LIVE_ID_PATTERN)
    day: date | None = None
    order_id: ShopID | None = None

    @model_validator(mode="after")
    def one_source(self):
        if (self.day is None) == (self.order_id is None):
            raise ValueError("请选择开播记录日期或填写一笔已同步的直播订单")
        return self


def source_context(db: Db, merchant_id: UUID, session_id: UUID):
    session, _ = owned_session(db, merchant_id, session_id)
    if not session.wechat_finder_id:
        raise HTTPException(409, "请先保存本场次的视频号 ID")
    connection, credentials = active_connection(db, session.store_id)
    return session, connection.generation, credentials


def order_evidence(db: Db, store_id: UUID, appid: str, finder_id: str, order_id: str) -> dict:
    model = WechatShopOrder
    order = db.scalar(select(model).where(
        model.store_id == store_id, model.shop_appid == appid, model.order_id == order_id,
    ))
    if order is None:
        raise HTTPException(404, "本店未找到这笔已同步的小店订单")
    if order.source_scene != LIVE_SCENE or order.source_finder_id != finder_id or not order.source_live_id:
        raise HTTPException(422, "该订单缺少与本场视频号一致的直播来源")
    return {"live_id": order.source_live_id, "title": None, "started_at": None, "evidence_order_id": order.order_id}


def compass_evidence(credentials: ShopCredentials, finder_id: str, day: date) -> list[dict]:
    try:
        items = wechat_shop_client().shop_lives(credentials, finder_id, day.strftime("%Y%m%d"))
    except ShopAPIError as error:
        if error.reason == "permission_denied":
            raise HTTPException(409, "小店缺少开播数据读取权限，可用已同步的直播订单确认来源")
        raise remote_error(error)
    return [{
        "live_id": item["live_id"], "title": item["title"], "started_at": epoch(item["started"]),
        "evidence_order_id": None,
    } for item in items]


@router.get(ATTRIBUTION + "/candidates")
def candidates(session_id: UUID, db: Db, auth: MerchantAuth, day: date | None = None,
               order_id: Annotated[ShopID | None, Query()] = None):
    if (day is None) == (order_id is None):
        raise HTTPException(422, "请选择开播记录日期或填写一笔已同步的直播订单")
    merchant_id = auth.merchant.id
    session, generation, credentials = source_context(db, merchant_id, session_id)
    store_id, finder_id = session.store_id, session.wechat_finder_id
    if order_id:
        return {"items": [order_evidence(db, store_id, credentials.appid, finder_id, order_id)]}
    db.rollback()
    items = compass_evidence(credentials, finder_id, day)
    assert_connection_generation(db, store_id, generation)
    return {"items": items}


@router.put(ATTRIBUTION)
def save_attribution(session_id: UUID, payload: SourceIn, db: Db, auth: MerchantAuth):
    merchant_id = auth.merchant.id
    session, generation, credentials = source_context(db, merchant_id, session_id)
    store_id, finder_id = session.store_id, session.wechat_finder_id
    compass = None
    if payload.day:
        db.rollback()
        compass = compass_evidence(credentials, finder_id, payload.day)
    owned_store(db, merchant_id, store_id, lock=True)
    session, name = owned_session(db, merchant_id, session_id, lock=True)
    assert_connection_generation(db, store_id, generation)
    if session.wechat_finder_id != finder_id:
        raise HTTPException(409, "场次视频号已更新，请刷新后重试")
    choices = compass if compass is not None else [order_evidence(db, store_id, credentials.appid, finder_id, payload.order_id)]
    evidence = next((item for item in choices if item["live_id"] == payload.live_id), None)
    if evidence is None:
        raise HTTPException(422, "微信返回的记录未确认该直播 ID")
    binding = WechatShopLiveBinding
    duplicate = db.scalar(select(binding.session_id).where(
        binding.store_id == store_id, binding.shop_appid == credentials.appid, binding.finder_id == finder_id,
        binding.live_id == payload.live_id, binding.session_id != session_id,
    ))
    if duplicate is not None:
        raise HTTPException(409, "这场微信直播已关联到本店的另一场自戎贡耕直播")
    saved = db.get(binding, session_id)
    if saved is None:
        saved = binding(session_id=session_id, store_id=store_id)
        db.add(saved)
    saved.shop_appid, saved.finder_id = credentials.appid, finder_id
    saved.live_id, saved.title, saved.started_at = evidence["live_id"], evidence["title"], evidence["started_at"]
    saved.evidence_order_id = evidence["evidence_order_id"]
    saved.verified_at = utc_now()
    db.commit()
    return managed_detail(db, session, name)


@router.delete(ATTRIBUTION)
def remove_attribution(session_id: UUID, db: Db, auth: MerchantAuth):
    merchant_id = auth.merchant.id
    session, _ = owned_session(db, merchant_id, session_id)
    owned_store(db, merchant_id, session.store_id, lock=True)
    session, name = owned_session(db, merchant_id, session_id, lock=True)
    binding = db.get(WechatShopLiveBinding, session_id)
    if binding:
        db.delete(binding)
        db.commit()
    return managed_detail(db, session, name)

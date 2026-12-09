"""Authorize one consumer-facing WeChat Shop scene while leaving trade processing independent."""

from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.live import LiveSession, LiveSessionProduct, WechatShopConnection, WechatShopProductBinding
from app.models.product import Product
from app.models.store import Store
from app.models.user import User
from app.models.wechat_shop_pilot import WechatShopPilotEvent as Event
from app.services.live import PUBLIC_STATUSES, public_session_products, utc_now
from app.services.wechat_shop_connection import connection_view, mapping_status
from app.services.wechat_shop_live import EMPTY_SHOP_METRICS, shop_session_metrics
from app.services.wechat_shop_readiness import get_store, readiness

PilotAction = Literal["preview", "open", "pause"]


def current_event(db: Session) -> Event | None:
    return db.scalar(select(Event).order_by(Event.revision.desc()).limit(1))


def exposure_for(db: Session, scene: LiveSession | None) -> dict | None:
    if not scene or scene.status not in PUBLIC_STATUSES or not scene.wechat_finder_id:
        return None
    saved = db.get(WechatShopConnection, scene.store_id)
    if not saved or connection_view(scene.store_id, saved)["status"] != "connected":
        return None
    # The public catalog query filters off-sale and foreign products. Count all mounts as well.
    bindings = db.scalars(public_session_products(select(WechatShopProductBinding), scene.id)
        .join(WechatShopProductBinding, WechatShopProductBinding.product_id == Product.id)
        .order_by(Product.id)).all()
    mounted_count = db.scalar(select(func.count()).select_from(LiveSessionProduct)
                              .where(LiveSessionProduct.session_id == scene.id))
    if not bindings or len(bindings) != mounted_count or any(
        not row.shop_sku_id or mapping_status(row, saved, "connected") != "verified" for row in bindings
    ):
        return None
    return {
        "appid": saved.appid,
        "generation": str(saved.generation),
        "channels": [scene.wechat_finder_id, scene.wechat_feed_id, scene.wechat_nonce_id],
        "products": [{"product_id": str(row.product_id), "shop_product_id": row.shop_product_id,
                      "shop_sku_id": row.shop_sku_id} for row in bindings],
    }


def eligible_scene(db: Session, event: Event | None) -> UUID | None:
    if not event or not event.session_id or event.state == "paused":
        return None
    scene = db.get(LiveSession, event.session_id)
    if not scene or scene.store_id != event.store_id or exposure_for(db, scene) != event.exposure:
        return None
    return scene.id


def public_gate(db: Session):
    event = current_event(db)
    approved = eligible_scene(db, event) if event and event.state == "open" else None
    previously_managed = select(Event.revision).where(Event.session_id == LiveSession.id).correlate(LiveSession).exists()
    native = LiveSession.wechat_finder_id.is_(None) & ~previously_managed
    return (or_(native, LiveSession.id == approved) if approved else native), approved


def preview_scene(db: Session, scene_id: UUID, consumer_id: UUID) -> bool:
    if consumer_id not in get_settings().wechat_shop_pilot_test_consumer_ids:
        return False
    event = current_event(db)
    return bool(event and event.session_id == scene_id and eligible_scene(db, event) == scene_id)


def event_view(event: Event, actor: str | None) -> dict:
    return {"revision": event.revision, "state": event.state, "store_id": event.store_id, "store_name": event.store_name,
            "session_id": event.session_id, "session_title": event.session_title, "day": event.day, "note": event.note,
            "actor": actor, "at": event.recorded_at, "products": event.exposure["products"]}


def workbench(db: Session) -> dict:
    history = list(db.execute(select(Event, User.nickname).outerjoin(User, User.id == Event.actor_id)
                              .order_by(Event.revision.desc()).limit(15)))
    current = history[0][0] if history else None
    watch = None
    if current and current.store_id and current.session_id:
        store = db.get(Store, current.store_id)
        scene = db.get(LiveSession, current.session_id)
        if store and scene:
            checked = readiness(db, store, scene.id, current.day)
            watch = {"eligible": eligible_scene(db, current) == scene.id, "status": scene.status,
                     "health": checked["automatic"], "manual": checked["manual"], "period_id": checked["period_id"],
                     "appid": checked["store"]["appid"],
                     "metrics": shop_session_metrics(db, [scene.id]).get(scene.id, EMPTY_SHOP_METRICS)}
    return {"revision": current.revision if current else 0,
            "current": event_view(*history[0]) if history else None,
            "history": [event_view(*row) for row in history], "watch": watch, "as_of": utc_now(),
            "tester_count": len(set(get_settings().wechat_shop_pilot_test_consumer_ids))}


def decide(db: Session, action: PilotAction, revision: int, note: str, actor_id: UUID, *,
           store_id: UUID | None, session_id: UUID | None, day: date | None) -> None:
    db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended("wechat-shop-first-pilot", 0))))
    current = current_event(db)
    if revision != (current.revision if current else 0):
        raise HTTPException(409, "灰度状态已更新，请刷新后重试")
    values = {}
    if action == "pause":
        if not current or current.state == "paused":
            raise HTTPException(409, "当前没有可暂停的灰度场次")
        values = {key: getattr(current, key) for key in ("store_id", "session_id", "store_name", "session_title", "day", "exposure")}
    else:
        if not store_id or not session_id or not day:
            raise HTTPException(422, "请选择试点店铺、场次与记账日")
        if current and current.state == "open":
            raise HTTPException(409, "请先暂停当前公开场次")
        store = get_store(db, store_id, None, lock=True)
        scene = db.scalar(select(LiveSession).where(LiveSession.id == session_id, LiveSession.store_id == store.id).with_for_update())
        if scene is None:
            raise HTTPException(404, "此店铺下没有该场次")
        exposure = exposure_for(db, scene)
        if exposure is None:
            raise HTTPException(409, "请确认场次和视频号、微信小店授权，以及全部挂载商品的具体 SKU 均已核验")
        checked = readiness(db, store, scene.id, day)
        if day > checked["latest_day"]:
            raise HTTPException(409, "请选择已开放的记账日")
        if action == "open":
            if (not current or current.state != "preview" or current.session_id != scene.id or current.exposure != exposure):
                raise HTTPException(409, "请先用当前场次和商品配置开启验收预览")
            if scene.status not in ("scheduled", "live") or (
                scene.status == "scheduled" and (not scene.scheduled_at or scene.scheduled_at <= utc_now())
            ):
                raise HTTPException(409, "灰度公开需要有效预告或进行中的场次")
            if checked["status"] != "passed":
                raise HTTPException(409, "请先完成系统检查及四项真机与真实单据验收")
            if any(item["result"]["at"] < current.recorded_at for item in checked["manual"]
                   if item["id"] in ("channels", "product_card")):
                raise HTTPException(409, "请用当前预览重新核验视频号入口和商品卡并记录结果")
        values = {"store_id": store.id, "session_id": scene.id, "store_name": store.name,
                  "session_title": scene.title, "day": day, "exposure": exposure}
    db.add(Event(revision=revision + 1, state="paused" if action == "pause" else action,
                 actor_id=actor_id, note=note, recorded_at=utc_now(), **values))
    db.commit()

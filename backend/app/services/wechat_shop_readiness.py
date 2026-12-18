"""Evaluate a selected WeChat Shop pilot scene and retain manual results."""

from datetime import timedelta
from typing import Literal

from fastapi import HTTPException
from sqlalchemy import case, func, or_, select, tuple_

from app.core.config import get_settings
from app.models.live import LiveSession, LiveSessionProduct, WechatShopConnection, WechatShopProductBinding
from app.models.merchant import Merchant
from app.models.product import Product
from app.models.store import Store
from app.models.user import User
from app.models.wechat_shop_alert import WechatShopAlert
from app.models.wechat_shop_period import WechatShopPeriod as Period, WechatShopPeriodCase as PeriodCase, WechatShopPeriodFlow as PeriodFlow
from app.models.wechat_shop_readiness import WechatShopAcceptanceResult as Result
from app.models.wechat_shop_trade import WechatShopLiveBinding
from app.services.catalog import public_store_conditions
from app.services.live import public_session_products, utc_now
from app.services.wechat_shop_alerts import monitor_heartbeat
from app.services.wechat_shop_connection import connection_view, mapping_status
from app.services.wechat_shop_operations import SYNC_ISSUES, sync_states, trade_health, trial_stores
from app.services.wechat_shop_period_review import ACTIVE_CASES
from app.services.wechat_shop_settlement import published_through
from app.services.wechat_shop_worker import worker_heartbeats

ManualKind = Literal["channels", "product_card", "shop_trade", "native_payment"]
MANUAL_TASKS = {
    "channels": ("视频号直播入口", "用体验版验证预告、直播中和结束后的跳转，检查打开的是本场对应的视频号。"),
    "product_card": ("微信小店商品卡", "在小程序进入验收场次，打开商品卡，核对商品和实际可选规格。"),
    "shop_trade": ("小店真实成交、部分退款与结算", "选择本场实付订单和一笔部分退款，核对订单号、SKU、退款金额、记账日和报表导出。"),
    "native_payment": ("自戎贡耕站内微信支付与退款", "使用体验版完成一笔站内支付和退款，核对回调、用户订单状态与支付账单。"),
}


def store_list(db, merchant_id):
    query = trial_stores(select(Store.id, Store.name), merchant_id).order_by(Store.name, Store.id)
    return [{"id": row.id, "name": row.name} for row in db.execute(query)]


def get_store(db, store_id, merchant_id, *, lock=False):
    query = select(Store).where(Store.id == store_id)
    if merchant_id is not None:
        query = query.where(Store.merchant_id == merchant_id)
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise HTTPException(404, "店铺不存在")
    return row


def scenes(db, store_id, requested=None):
    order = case((LiveSession.status == "live", 0), (LiveSession.status == "scheduled", 1),
                 (LiveSession.status == "draft", 2), else_=3)
    base = select(LiveSession).where(LiveSession.store_id == store_id)
    candidates = db.scalars(base.order_by(order, LiveSession.started_at.desc().nulls_last(),
                                         LiveSession.created_at.desc(), LiveSession.id).limit(30)).all()
    selected = next((row for row in candidates if row.id == requested), None) if requested else next(iter(candidates), None)
    if requested and selected is None:
        selected = db.scalar(base.where(LiveSession.id == requested))
        if selected is None:
            raise HTTPException(404, "此店铺下没有该验收场次")
        candidates.append(selected)
    return selected, candidates


def evaluation_day(now, requested):
    latest = published_through(now).date() - timedelta(days=1)
    return requested or latest, latest


def manual_scope(appid, scene, day):
    live = f"{appid}/{scene.id}" if appid and scene else None
    return {
        "channels": live, "product_card": live, "shop_trade": f"{live}/{day}" if live else None,
        "native_payment": "miniapp/" + (get_settings().wechat_appid or "current"),
    }


def recent_results(db, store_id, scopes):
    keys = [(kind, key) for kind, key in scopes.items() if key]
    if not keys:
        return {}
    ranked = select(Result.id, func.row_number().over(
        partition_by=Result.kind, order_by=(Result.recorded_at.desc(), Result.id.desc()),
    ).label("rank")).where(Result.store_id == store_id, tuple_(Result.kind, Result.scope_key).in_(keys)).subquery()
    return {row.kind: (row, name) for row, name in db.execute(
        select(Result, User.nickname).join(ranked, Result.id == ranked.c.id).outerjoin(User, User.id == Result.actor_id)
        .where(ranked.c.rank == 1)
    )}


def manual_items(db, store_id, scopes):
    results = recent_results(db, store_id, scopes)
    items = []
    for kind, (title, instructions) in MANUAL_TASKS.items():
        item, actor = results.get(kind, (None, None))
        items.append({"id": kind, "title": title, "instructions": instructions,
                      "status": item.status if item else "manual", "scope": scopes[kind],
                      "result": {"id": item.id, "note": item.note, "actor": actor, "at": item.recorded_at} if item else None})
    return items


def record_manual(db, store, kind, status, scope, expected_id, note, actor_id, requested_scene, requested_day):
    scene, _ = scenes(db, store.id, requested_scene)
    day, _ = evaluation_day(utc_now(), requested_day)
    appid = connection_view(store.id, db.get(WechatShopConnection, store.id))["shop_appid"]
    current_scope = manual_scope(appid, scene, day)[kind]
    if not current_scope or scope != current_scope:
        raise HTTPException(409, "当前验收范围已变化，请刷新后重新选择")
    current = recent_results(db, store.id, {kind: current_scope}).get(kind)
    if expected_id != (current[0].id if current else None):
        raise HTTPException(409, "此项验收已有更新，请刷新后重试")
    recorded_at = utc_now()
    if current:
        recorded_at = max(recorded_at, current[0].recorded_at + timedelta(microseconds=1))
    db.add(Result(store_id=store.id, kind=kind, scope_key=scope, status=status, note=note,
                  actor_id=actor_id, recorded_at=recorded_at))
    db.commit()


def check(key, title, passed, detail, action=None):
    return {"id": key, "title": title, "status": "passed" if passed else "blocked", "detail": detail, "action": action}


def scene_checks(db, scene, connection, saved):
    if scene is None:
        return [
            check("scene", "直播场次与视频号", False, "此店还没有可选场次。", "live"),
            check("mapping", "挂载商品与 SKU 映射", False, "新建或选择试点场次后检查该场挂载商品。", "live"),
        ]
    appid = connection["shop_appid"]
    binding = db.get(WechatShopLiveBinding, scene.id)
    configured = bool(scene.wechat_finder_id)
    correct_binding = (binding and binding.store_id == scene.store_id and binding.shop_appid == appid
                       and binding.finder_id == scene.wechat_finder_id)
    planned = scene.status in ("draft", "scheduled") and binding is None
    if not configured:
        scene_detail = "请在场次中保存视频号 ID。"
    elif planned:
        scene_detail = "场次已配置视频号。实际开播后可关联微信直播 ID。"
    elif correct_binding:
        scene_detail = "场次已关联当前小店的微信直播。"
    else:
        scene_detail = "已开播场次需要核对并关联当前小店的微信直播。"
    available = set(db.scalars(public_session_products(select(Product.id), scene.id)))
    mounted = db.execute(select(LiveSessionProduct.product_id, WechatShopProductBinding).outerjoin(
        WechatShopProductBinding, WechatShopProductBinding.product_id == LiveSessionProduct.product_id,
    ).where(LiveSessionProduct.session_id == scene.id)).all()
    verified = sum(product_id in available and saved is not None and mapping is not None
                   and mapping_status(mapping, saved, connection["status"]) == "verified"
                   for product_id, mapping in mounted)
    return [
        check("scene", "直播场次与视频号", configured and (planned or correct_binding), scene_detail, "live"),
        check("mapping", "挂载商品与 SKU 映射", bool(mounted and verified == len(mounted)),
              f"可售且已核验 {verified} / {len(mounted)} 件。请在场次详情核对待处理商品。" if verified != len(mounted)
              else f"可售且已核验 {verified} / {len(mounted)} 件。" if mounted else "请在场次中挂载至少一件可售商品。", "live"),
    ]


def period_check(db, store_id, appid, day, latest):
    if day > latest:
        return check("period", "资金账期与复核", False, "所选记账日尚未进入账期开放范围。", "period"), None
    period = db.scalar(select(Period).where(Period.store_id == store_id, Period.shop_appid == appid, Period.day == day))
    if period is None or period.published_generation is None:
        return check("period", "资金账期与复核", False, "所选记账日尚未完整发布。", "period"), period.id if period else None
    reviews = db.scalar(select(func.count()).select_from(PeriodCase).where(
        PeriodCase.period_id == period.id, PeriodCase.status.in_(ACTIVE_CASES),
    ))
    pending = db.scalar(select(func.count()).select_from(PeriodFlow).where(
        PeriodFlow.period_id == period.id, PeriodFlow.generation == period.published_generation,
        or_(PeriodFlow.dirty.is_(True), PeriodFlow.outcome.in_(("pending_check", "pending_source"))),
    ))
    if period.last_error or period.published_generation != period.generation:
        detail = "账期已保留历史快照，当前一轮读取或重跑仍待完成。"
    elif pending or reviews:
        detail = f"已发布账期，仍有 {pending} 笔流水待核查、{reviews} 笔待复核。"
    else:
        detail = "所选账期已完整发布，当前没有待核查或待复核流水。"
    return check("period", "资金账期与复核", not (period.last_error or period.published_generation != period.generation
                                                        or pending or reviews), detail, "period"), period.id


def readiness(db, store, requested_scene, requested_day):
    now = utc_now()
    scene, candidates = scenes(db, store.id, requested_scene)
    day, latest = evaluation_day(now, requested_day)
    saved = db.get(WechatShopConnection, store.id)
    connection = connection_view(store.id, saved)
    appid = connection["shop_appid"]
    workers = worker_heartbeats()
    monitor = monitor_heartbeat()
    public = db.scalar(select(Store.id).join(Merchant).where(Store.id == store.id, *public_store_conditions()))
    automated = [
        check("store", "店铺经营状态", public is not None,
              "店铺已启用，商家经营状态与资质均已通过。" if public else "请核对店铺启用、商家经营状态和资质审核。", "store"),
        check("connection", "当前微信小店连接", connection["status"] == "connected", connection["status"], "connection"),
        *scene_checks(db, scene, connection, saved),
    ]
    states = sync_states(db, [(store.id, appid)]) if appid else {}
    for kind, title in (("orders", "订单增量同步"), ("refunds", "售后增量同步")):
        state = trade_health(states.get((store.id, appid, kind)), connection, workers[kind], now)
        usable = state["state"] not in {*SYNC_ISSUES, "connection_required"} and state["checkpoint"] is not None
        automated.append({**check(kind, title, usable, state["state"], kind), "checkpoint": state["checkpoint"]})
    account, period_id = period_check(db, store.id, appid, day, latest)
    automated.append(account)
    missing = [label for key, label in (("orders", "订单"), ("refunds", "售后"), ("settlement", "资金"))
               if not workers.get(key)]
    if not monitor:
        missing.append("告警")
    automated.append(check("workers", "后台巡检与告警进程", not missing,
                           "未检测到：" + "、".join(missing) if missing else "已收到订单、售后、资金和告警巡检记录。", "connection"))
    active = db.scalar(select(func.count()).select_from(WechatShopAlert).where(
        WechatShopAlert.store_id == store.id, WechatShopAlert.shop_appid == appid, WechatShopAlert.ended_at.is_(None),
    )) if appid else 0
    automated.append(check("alerts", "当前小店未恢复告警", appid and not active,
                           f"当前有 {active} 条未恢复告警。" if appid else "完成小店接入后查看本店告警。", "alerts"))
    manual = manual_items(db, store.id, manual_scope(appid, scene, day))
    summary = {status: sum(item["status"] == status for item in (*automated, *manual))
               for status in ("passed", "blocked", "manual")}
    return {
        "store": {"id": store.id, "name": store.name, "appid": appid},
        "scenes": [{"id": row.id, "title": row.title, "status": row.status} for row in candidates],
        "session_id": scene.id if scene else None, "period_id": period_id, "day": day, "latest_day": latest,
        "as_of": now, "automatic": automated, "manual": manual, "summary": summary,
        "status": "blocked" if summary["blocked"] else "manual" if summary["manual"] else "passed",
    }

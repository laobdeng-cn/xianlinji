"""Read-only operational health of WeChat Shop connections and local snapshots."""

from datetime import timedelta

from sqlalchemy import and_, func, or_, select, tuple_

from app.models.live import LiveSession, WechatShopConnection
from app.models.store import Store
from app.models.wechat_shop_alert import WechatShopAlert
from app.models.wechat_shop_period import WechatShopPeriod as Period, WechatShopPeriodCase as PeriodCase
from app.models.wechat_shop_trade import (
    WechatShopLiveBinding as Binding, WechatShopOrder as Order, WechatShopSettlement as Settlement,
    WechatShopSettlementJob as SettlementJob, WechatShopSync as Sync,
)
from app.services import wechat_shop_connection
from app.services.live import utc_now
from app.services.wechat_shop_live import LIVE_SCENE, exact_live_source, unknown_order_scene
from app.services.wechat_shop_period_review import ACTIVE_CASES
from app.services.wechat_shop_sync import KINDS, sync_view
from app.services.wechat_shop_worker import worker_heartbeats

SCHEDULE_GRACE = timedelta(minutes=15)
SYNC_ISSUES = {"awaiting_first", "blocked", "failed", "worker_unseen", "overdue"}


def trade_health(row, connection, heartbeat, now):
    def state():
        if connection["status"] != "connected":
            return "connection_required"
        if progress["authorization_blocked"]:
            return "blocked"
        if progress["phase"] == "running":
            return "running"
        if progress["error"] and progress["error"] not in wechat_shop_connection.CONNECTION_FAILURES:
            return "failed"
        if not heartbeat:
            return "worker_unseen"
        if progress["next_automatic_at"] and progress["next_automatic_at"] + SCHEDULE_GRACE < now:
            return "overdue"
        if progress["phase"] in ("pending", "failed"):
            return "pending"
        return "ready" if progress["checkpoint"] else "awaiting_first"

    progress = sync_view(row, connection["checked_at"] if connection["status"] == "connected" else None)
    return {
        "state": state(), "checkpoint": progress["checkpoint"], "last_success_at": progress["last_success_at"],
        "next_automatic_at": progress["next_automatic_at"], "error": progress["error"],
    }


def sync_states(db, shop_keys):
    if not shop_keys:
        return {}
    query = select(Sync).where(tuple_(Sync.store_id, Sync.shop_appid).in_(shop_keys))
    return {(row.store_id, row.shop_appid, row.kind): row for row in db.scalars(query)}


def period_health(db, shop_keys):
    if not shop_keys:
        return {}
    failed = Period.due_at.is_not(None) & Period.last_error.is_not(None)
    key = tuple_(Period.store_id, Period.shop_appid)
    all_rows = db.execute(select(
        Period.store_id, Period.shop_appid,
        func.max(Period.day).filter(Period.published_generation.is_not(None)).label("latest_day"),
        func.max(Period.published_at).label("last_success_at"),
        func.count().filter(Period.due_at.is_not(None)).label("pending"),
        func.count().filter(failed).label("failed"),
    ).where(key.in_(shop_keys)).group_by(Period.store_id, Period.shop_appid)).mappings()
    result = {(row["store_id"], row["shop_appid"]): dict(row) for row in all_rows}
    failures = select(
        Period.store_id, Period.shop_appid, Period.id, Period.day, Period.last_error,
        func.row_number().over(partition_by=(Period.store_id, Period.shop_appid), order_by=Period.day.desc()).label("rank"),
    ).where(key.in_(shop_keys), failed).subquery()
    latest_failures = db.execute(select(
        failures.c.store_id, failures.c.shop_appid, failures.c.id, failures.c.day, failures.c.last_error,
    ).where(failures.c.rank == 1))
    for store_id, appid, period_id, day, error in latest_failures:
        result[(store_id, appid)]["last_failure"] = {"id": period_id, "day": day, "error": error}
    reviews = db.execute(select(
        Period.store_id, Period.shop_appid, func.count(),
    ).join(PeriodCase, PeriodCase.period_id == Period.id)
       .where(key.in_(shop_keys), PeriodCase.status.in_(ACTIVE_CASES)).group_by(Period.store_id, Period.shop_appid))
    for store_id, appid, count in reviews:
        result[(store_id, appid)]["reviews"] = count
    return result


def settlement_health(db, shop_keys):
    if not shop_keys:
        return {}
    active = SettlementJob.due_at.is_not(None)
    failed = active & SettlementJob.last_error.is_not(None)
    rows = db.execute(select(
        Order.store_id, Order.shop_appid, func.max(Settlement.checked_at).label("last_success_at"),
        func.count().filter(active).label("pending"), func.count().filter(failed).label("failed"),
        func.array_agg(func.distinct(SettlementJob.last_error)).filter(failed).label("errors"),
    ).select_from(Order).outerjoin(Settlement, Settlement.order_snapshot_id == Order.id)
       .outerjoin(SettlementJob, SettlementJob.order_snapshot_id == Order.id)
       .where(Order.cash_paid, tuple_(Order.store_id, Order.shop_appid).in_(shop_keys))
       .group_by(Order.store_id, Order.shop_appid)).mappings()
    return {(row["store_id"], row["shop_appid"]): dict(row) for row in rows}


def attribution_health(db, shop_keys, store_ids):
    order_counts = {}
    unlinked = Binding.session_id.is_(None)
    if shop_keys:
        rows = db.execute(select(
            Order.store_id, Order.shop_appid,
            func.count().filter(Order.source_scene == LIVE_SCENE, unlinked).label("pending_live_orders"),
            func.count().filter(unknown_order_scene(Order.source_scene)).label("unknown_source_orders"),
        ).select_from(Order).outerjoin(Binding, exact_live_source())
           .where(tuple_(Order.store_id, Order.shop_appid).in_(shop_keys))
           .group_by(Order.store_id, Order.shop_appid)).mappings()
        order_counts = {(row["store_id"], row["shop_appid"]): dict(row) for row in rows}

    pending = select(
        LiveSession.store_id, LiveSession.id, LiveSession.title,
        func.count().over(partition_by=LiveSession.store_id).label("total"),
        func.row_number().over(partition_by=LiveSession.store_id, order_by=(
            LiveSession.started_at.desc().nulls_last(), LiveSession.id,
        )).label("rank"),
    ).select_from(LiveSession).outerjoin(Binding, Binding.session_id == LiveSession.id).where(
        LiveSession.store_id.in_(store_ids), LiveSession.wechat_finder_id.is_not(None),
        LiveSession.status.in_(("live", "ended")), unlinked,
    ).subquery()
    scenes = {row.store_id: {"count": row.total, "id": row.id, "title": row.title}
              for row in db.execute(select(pending).where(pending.c.rank == 1))}
    return order_counts, scenes


def trial_stores(query, merchant_id):
    configured = wechat_shop_connection.configured_shops()
    if merchant_id is not None:
        return query.where(Store.merchant_id == merchant_id)
    was_bound = select(Binding.session_id).where(Binding.store_id == Store.id).exists()
    was_connected = select(WechatShopConnection.store_id).where(WechatShopConnection.store_id == Store.id).correlate(Store).exists()
    return query.where(or_(Store.id.in_(configured), was_connected, was_bound))


def shop_operations(db, merchant_id, store_id, name_query, issues_only, limit, offset):
    query = trial_stores(select(Store.id, Store.name, WechatShopConnection)
                        .outerjoin(WechatShopConnection, WechatShopConnection.store_id == Store.id), merchant_id)
    if store_id is not None:
        query = query.where(Store.id == store_id)
    if name_query:
        query = query.where(Store.name.icontains(name_query, autoescape=True))
    now = utc_now()
    workers = worker_heartbeats()
    stores = []
    for key, name, saved in db.execute(query.order_by(Store.name, Store.id)):
        connection = wechat_shop_connection.connection_view(key, saved)
        appid = connection["shop_appid"] or (saved.appid if saved else None)
        stores.append((key, name, connection, appid))
    shop_keys = [(key, appid) for key, _, _, appid in stores if appid]
    sync = sync_states(db, shop_keys)
    periods = period_health(db, shop_keys)
    settlements = settlement_health(db, shop_keys)
    order_counts, scenes = attribution_health(db, shop_keys, [key for key, *_ in stores]) if stores else ({}, {})
    result = []
    for key, name, connection, appid in stores:
        short_key = (key, appid)
        trade = {kind: trade_health(sync.get((*short_key, kind)), connection, workers[kind], now) for kind in KINDS}
        period = {"latest_day": None, "last_success_at": None, "pending": 0, "failed": 0, "last_failure": None, "reviews": 0,
                  **{field: value for field, value in periods.get(short_key, {}).items() if field not in ("store_id", "shop_appid")}}
        settlement = {"last_success_at": None, "pending": 0, "failed": 0, "errors": None,
                      **{field: value for field, value in settlements.get(short_key, {}).items()
                         if field not in ("store_id", "shop_appid")}}
        attribution = {
            "pending_live_orders": order_counts.get(short_key, {}).get("pending_live_orders", 0),
            "unknown_source_orders": order_counts.get(short_key, {}).get("unknown_source_orders", 0),
            "unlinked_session": scenes.get(key),
        }
        attention = bool(
            connection["status"] not in ("connected", "not_configured")
            or any(row["state"] in SYNC_ISSUES for row in trade.values())
            or period["failed"] or period["reviews"] or settlement["failed"]
            or attribution["pending_live_orders"] or attribution["unlinked_session"] or attribution["unknown_source_orders"]
            or (connection["status"] == "connected" and workers["settlement"] is None and (period["pending"] or settlement["pending"]))
            or (connection["status"] == "not_configured" and appid)
        )
        result.append({"id": key, "name": name, "connection": connection, "data_appid": appid, "trade": trade,
                       "period": period, "settlement": settlement, "attribution": attribution, "attention": attention})
    selected = [row for row in result if row["attention"] or not issues_only]
    selected.sort(key=lambda row: not row["attention"])
    active_alerts = db.scalar(select(func.count()).select_from(WechatShopAlert).where(
        WechatShopAlert.store_id.in_([row["id"] for row in result]), WechatShopAlert.ended_at.is_(None),
    )) if result else 0
    return {
        "as_of": now, "workers": workers,
        "summary": {"stores": len(result), "attention": sum(row["attention"] for row in result),
                    "connected": sum(row["connection"]["status"] == "connected" for row in result), "active_alerts": active_alerts},
        "total": len(selected), "items": selected[offset:offset + limit],
    }


def live_data_status(db, session_id, merchant_id):
    query = (select(LiveSession, Binding, WechatShopConnection).select_from(LiveSession)
             .join(Store, Store.id == LiveSession.store_id)
             .outerjoin(Binding, and_(Binding.session_id == LiveSession.id, Binding.store_id == Store.id))
             .outerjoin(WechatShopConnection, WechatShopConnection.store_id == Store.id)
             .where(LiveSession.id == session_id))
    if merchant_id is not None:
        query = query.where(Store.merchant_id == merchant_id)
    row = db.execute(query).one_or_none()
    if row is None:
        return None
    session, binding, saved = row
    connection = wechat_shop_connection.connection_view(session.store_id, saved)
    appid = binding.shop_appid if binding else None
    historical = bool(appid and connection["shop_appid"] and appid != connection["shop_appid"])
    trade = None
    if appid:
        sync = sync_states(db, [(session.store_id, appid)])
        workers, now = worker_heartbeats(), utc_now()
        trade = {kind: trade_health(sync.get((session.store_id, appid, kind)), connection, workers[kind], now) for kind in KINDS}
        for stream in trade.values():
            checkpoint = stream["checkpoint"]
            stream["behind_end"] = bool(session.ended_at and (not checkpoint or checkpoint < session.ended_at))
    return {
        "store_id": session.store_id, "title": session.title, "bound": binding is not None,
        "historical": historical, "connection": connection, "trade": trade,
    }

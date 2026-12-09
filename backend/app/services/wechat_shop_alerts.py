"""Detect and resolve operational incidents using committed WeChat Shop evidence."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from redis.exceptions import RedisError
from sqlalchemy import func, select, tuple_

from app.core.cache import redis_client
from app.models.live import WechatShopConnection
from app.models.wechat_shop_alert import WechatShopAlert as Alert, WechatShopAlertEvent
from app.models.wechat_shop_period import WechatShopPeriod as Period
from app.models.wechat_shop_trade import WechatShopOrder as Order, WechatShopSettlementJob as SettlementJob, WechatShopSync as Sync
from app.services import wechat_shop_connection
from app.services.wechat_shop import CONNECTION_FAILURES
from app.services.wechat_shop_settlement_queue import SETTLEMENT_STREAM
from app.services.wechat_shop_sync import KINDS, authorization_blocked
from app.services.wechat_shop_worker import read_worker_heartbeats

MONITOR_BEAT = "wechat-shop-alerts:monitor:heartbeat"
POLL_SECONDS = 30
WORKER_GRACE = timedelta(minutes=10)
FAILED_ATTEMPTS = 3
AlertKey = tuple[UUID, str, str, str]


@dataclass
class Signal:
    reason: str
    at: datetime
    evidence: dict = field(default_factory=dict)


def monitor_heartbeat() -> str | None:
    try:
        return redis_client.get(MONITOR_BEAT)
    except RedisError:
        return None


def add_event(db, alert, action, now, *, actor_id=None, note=None, reason=None):
    alert.revision += 1
    db.add(WechatShopAlertEvent(alert_id=alert.id, revision=alert.revision, actor_id=actor_id,
                                action=action, reason=reason or alert.reason, note=note, created_at=now))


def observe(db, alert, key, signal, now):
    if alert is None:
        store_id, appid, kind, subject = key
        alert = Alert(store_id=store_id, shop_appid=appid, kind=kind, subject=subject, reason=signal.reason,
                      opened_at=now, last_failure_at=signal.at, evidence=signal.evidence, revision=0)
        db.add(alert)
        db.flush()
        add_event(db, alert, "detected", now)
        return True
    evidence = signal.evidence
    if alert.kind == "trade":
        evidence = {"checkpoint": max(alert.evidence["checkpoint"], evidence["checkpoint"])}
    elif alert.kind == "period":
        evidence = {"periods": alert.evidence["periods"] | evidence["periods"]}
    # A new failure time is useful in the list, but doesn't invalidate an operator's note.
    if signal.reason != alert.reason or evidence != alert.evidence:
        alert.reason, alert.evidence = signal.reason, evidence
        add_event(db, alert, "changed", now)
    alert.last_failure_at = max(alert.last_failure_at, signal.at)
    return False


def finish(db, alert, now, action="recovered"):
    alert.status, alert.ended_at = action, now
    add_event(db, alert, action, now, reason="shop_changed" if action == "inactive" else "source_recovered")


def trade_signal(row, connection, now):
    if not row or not row.error:
        return None
    blocked = authorization_blocked(row, connection.checked_at)
    if not blocked and (row.error in CONNECTION_FAILURES or row.consecutive_failures < FAILED_ATTEMPTS):
        return None
    return Signal(row.error, row.last_failure_at or row.last_attempt_at or now, {"checkpoint": row.checkpoint or 0})


def period_signal(rows, active, now):
    failures = []
    previous = active.evidence["periods"] if active else {}
    for row in rows:
        if row.last_error == "source_changed" or (row.last_error not in ("authorization", "page_limit")
                                                   and row.failures < FAILED_ATTEMPTS):
            continue
        seen = previous.get(str(row.id))
        stamp = row.last_failure_at or (datetime.fromisoformat(seen["failed_at"]) if seen else now)
        failures.append((stamp, row))
    if not failures:
        return None
    at, recent = max(failures, key=lambda pair: (pair[0], pair[1].day))
    targets = {str(row.id): {"day": row.day.isoformat(), "generation": row.generation, "failed_at": stamp.isoformat()}
               for stamp, row in failures}
    return Signal(recent.last_error, at, {"periods": targets})


def settlement_due(db, shop_keys, now):
    periods = db.execute(select(Period.store_id, Period.shop_appid).where(
        Period.due_at <= now, tuple_(Period.store_id, Period.shop_appid).in_(shop_keys),
    ).distinct())
    orders = db.execute(select(Order.store_id, Order.shop_appid).join(SettlementJob, SettlementJob.order_snapshot_id == Order.id)
                        .where(SettlementJob.due_at <= now, tuple_(Order.store_id, Order.shop_appid).in_(shop_keys)).distinct())
    return {(store_id, appid) for store_id, appid in periods} | {(store_id, appid) for store_id, appid in orders}


def scan_alerts(db, now, beats) -> dict[str, int]:
    """Run one database transaction. A separate runner can detect a stopped sync worker."""
    counts = {"created": 0, "recovered": 0, "inactive": 0, "skipped": 0}
    lock = select(func.pg_try_advisory_xact_lock(func.hashtextextended("wechat-shop-alert-monitor", 0)))
    if not db.scalar(lock):
        return {**counts, "skipped": 1}

    configured = wechat_shop_connection.configured_shops()
    shop_keys = [(store_id, credentials.appid) for store_id, credentials in configured.items()]
    if not shop_keys:
        return counts

    connections = {row.store_id: row for row in db.scalars(select(WechatShopConnection)
                                                           .where(WechatShopConnection.store_id.in_(configured)))}
    sync = {(row.store_id, row.shop_appid, row.kind): row for row in db.scalars(
        select(Sync).where(tuple_(Sync.store_id, Sync.shop_appid).in_(shop_keys))
    )}
    period_failures = {}
    for row in db.scalars(select(Period).where(Period.due_at.is_not(None), Period.last_error.is_not(None),
                                               tuple_(Period.store_id, Period.shop_appid).in_(shop_keys))):
        period_failures.setdefault((row.store_id, row.shop_appid), []).append(row)
    finance_due = settlement_due(db, shop_keys, now) if beats is not None else set()
    active, tracked_periods = {}, set()
    for row in db.scalars(select(Alert).where(Alert.ended_at.is_(None), Alert.store_id.in_(configured)).with_for_update()):
        active.setdefault(row.store_id, {})[(row.shop_appid, row.kind, row.subject)] = row
        if row.kind == "period":
            tracked_periods.update(UUID(key) for key in row.evidence["periods"])
    published = {str(row.id): row for row in db.scalars(select(Period).where(Period.id.in_(tracked_periods)))} if tracked_periods else {}

    for store_id, appid in shop_keys:
        store_alerts = active.get(store_id, {})
        connection = connections.get(store_id)
        status = wechat_shop_connection.connection_status(connection, configured[store_id])
        current = status == "connected"
        signals = {}
        if status in CONNECTION_FAILURES:
            signals["connection", "connection"] = Signal(status, connection.checked_at or now)
        if current:
            for kind in KINDS:
                signal = trade_signal(sync.get((store_id, appid, kind)), connection, now)
                if signal:
                    signals["trade", kind] = signal
            period_alert = store_alerts.get((appid, "period", "period"))
            signal = period_signal(period_failures.get((store_id, appid), []), period_alert, now)
            if signal:
                signals["period", "period"] = signal

            if beats is not None and connection.checked_at and connection.checked_at + WORKER_GRACE <= now:
                for stream in (*KINDS, SETTLEMENT_STREAM):
                    if stream == SETTLEMENT_STREAM and (store_id, appid) not in finance_due:
                        continue
                    beat = beats.get(stream)
                    if beat is None or beat + WORKER_GRACE < now:
                        signals["worker", stream] = Signal("worker_missing", now)

        for (kind, subject), signal in signals.items():
            alert = store_alerts.pop((appid, kind, subject), None)
            counts["created"] += int(observe(db, alert, (store_id, appid, kind, subject), signal, now))
        # Resolve only from advancing source evidence. Cleared errors and empty queues are insufficient.
        for alert in store_alerts.values():
            if alert.shop_appid != appid:
                finish(db, alert, now, "inactive")
                counts["inactive"] += 1
            elif current and recovered(alert, connection, sync, published, beats):
                finish(db, alert, now)
                counts["recovered"] += 1

    return counts


def recovered(alert, connection, sync, published, beats):
    if alert.kind == "connection":
        return connection.checked_at and connection.checked_at > alert.last_failure_at
    if alert.kind == "worker":
        beat = beats.get(alert.subject) if beats is not None else None
        return beat and beat > alert.last_failure_at
    if alert.kind == "trade":
        row = sync.get((alert.store_id, alert.shop_appid, alert.subject))
        return (row and not row.error and row.last_incremental_success_at and row.last_incremental_success_at > alert.last_failure_at
                and (row.checkpoint or 0) > alert.evidence["checkpoint"])
    if alert.kind == "period":
        for period_id, evidence in alert.evidence["periods"].items():
            period = published.get(period_id)
            if (not period or not period.published_at or period.published_at <= datetime.fromisoformat(evidence["failed_at"])
                    or (period.published_generation or 0) < evidence["generation"]):
                return False
        return True
    return False


def scan_with_heartbeat(session_factory, now, poll_seconds):
    try:
        beats = read_worker_heartbeats()
    except RedisError:
        beats = None
    with session_factory.begin() as db:
        counts = scan_alerts(db, now, beats)
    if not counts["skipped"]:
        try:
            redis_client.set(MONITOR_BEAT, now.isoformat(), ex=max(120, 3 * poll_seconds))
        except RedisError:
            pass
    return counts

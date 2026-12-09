"""Schedule WeChat Shop trade sync and read-only settlement reconciliation."""

import logging
from datetime import datetime, timedelta, timezone
from threading import Event
from uuid import UUID

from fastapi import HTTPException
from redis.exceptions import RedisError
from sqlalchemy import and_, select
from sqlalchemy.exc import SQLAlchemyError

from app.core.cache import redis_client
from app.db.session import SessionLocal
from app.models.live import WechatShopConnection
from app.models.wechat_shop_trade import WechatShopOrder, WechatShopSync
from app.services import wechat_shop_connection
from app.services.wechat_shop_period import pull_period_page, reconcile_period_flows
from app.services.wechat_shop_settlement import SettlementPullError, refresh_settlement
from app.services.wechat_shop_settlement_queue import SETTLEMENT_STREAM, claim_next, claimed_job, finish_job
from app.services.wechat_shop_sync import KINDS, LEASE_SECONDS, automatic_due, sync_once, utc_now

log = logging.getLogger(__name__)
HEARTBEAT_KEYS = {kind: f"wechat-shop-sync:worker:{kind}:heartbeat" for kind in (*KINDS, SETTLEMENT_STREAM)}
EARLIEST = datetime.min.replace(tzinfo=timezone.utc)


def worker_heartbeats() -> dict[str, datetime | None]:
    try:
        return read_worker_heartbeats()
    except RedisError:
        return dict.fromkeys(HEARTBEAT_KEYS)


def read_worker_heartbeats() -> dict[str, datetime | None]:
    values = redis_client.mget(list(HEARTBEAT_KEYS.values()))
    return {kind: _parse_timestamp(value) for kind, value in zip(HEARTBEAT_KEYS, values, strict=True)}


def _parse_timestamp(value: str | None) -> datetime | None:
    try:
        stamp = datetime.fromisoformat(value) if value else None
        return stamp if stamp and stamp.tzinfo else None
    except ValueError:
        return None


def _heartbeat(kinds: tuple[str, ...], poll_seconds: int) -> None:
    expires = 2 * LEASE_SECONDS + 2 * poll_seconds
    try:
        with redis_client.pipeline(transaction=False) as pipe:
            for kind in kinds:
                pipe.set(HEARTBEAT_KEYS[kind], utc_now().isoformat(), ex=expires)
            pipe.execute()
    except RedisError:
        log.warning("WeChat Shop worker heartbeat could not be published")


def _due_streams(kinds: tuple[str, ...]) -> list[tuple[UUID, str]]:
    configured = wechat_shop_connection.configured_shops()
    if not configured:
        return []
    now = utc_now()
    connection, job = WechatShopConnection, WechatShopSync
    ready = []
    with SessionLocal() as db:
        for kind in kinds:
            query = (select(connection, job).outerjoin(job, and_(
                connection.store_id == job.store_id, connection.appid == job.shop_appid, job.kind == kind,
            )).where(connection.store_id.in_(configured), connection.status == "connected"))
            for row, state in db.execute(query):
                if (wechat_shop_connection.connection_status(row, configured.get(row.store_id)) == "connected"
                        and automatic_due(state, row.checked_at, now)):
                    due = state.next_automatic_at if state else None
                    ready.append((due or EARLIEST, row.store_id, kind))
    return [(store, kind) for _, store, kind in sorted(ready)]


def _settlement_shops() -> list[tuple[UUID, str]]:
    configured = wechat_shop_connection.configured_shops()
    if not configured:
        return []
    model = WechatShopConnection
    with SessionLocal() as db:
        rows = db.scalars(select(model).where(model.store_id.in_(configured), model.status == "connected").order_by(model.store_id))
        return [(row.store_id, row.appid) for row in rows
                if wechat_shop_connection.connection_status(row, configured[row.store_id]) == "connected"]


def _settlement_failure(claim, error: Exception) -> str:
    reason = error.reason if isinstance(error, SettlementPullError) else "provider_unavailable"
    if isinstance(error, HTTPException) and not isinstance(error, SettlementPullError):
        reason = "source_changed" if error.status_code in (404, 409) else "provider_unavailable"
    with SessionLocal() as db:
        job = claimed_job(db, claim)
        if job:
            seconds = {"authorization": 3600, "rate_limited": 300, "source_changed": 15}.get(reason)
            finished = utc_now() + timedelta(seconds=seconds or 30 * 2**min(job.consecutive_failures, 6))
            finish_job(job, claim, finished, error=reason)
            db.commit()
    return reason


def _settlement_batches(max_batches: int, poll_seconds: int, stop: Event | None, counts: dict) -> None:
    for store_id, appid in _settlement_shops():
        for _ in range(max_batches):
            if stop and stop.is_set():
                return
            _heartbeat((SETTLEMENT_STREAM,), poll_seconds)
            claim = None
            try:
                with SessionLocal() as db:
                    claim = claim_next(db, store_id, appid, utc_now())
                    if claim is None:
                        break
                    counts["batches"] += 1
                    order = db.get(WechatShopOrder, claim.order_id)
                    if order is None or not order.cash_paid:
                        raise HTTPException(404)
                    refresh_settlement(db, order, claim=claim)
            except Exception as error:
                counts["failed"] += 1
                reason = _settlement_failure(claim, error) if claim else type(error).__name__
                log.warning("WeChat Shop settlement %s (store=%s)", reason, store_id)
                break


def _period_batches(max_batches: int, stop: Event | None, counts: dict) -> None:
    for store_id, appid in _settlement_shops():
        for _ in range(max_batches):
            if stop and stop.is_set():
                return
            with SessionLocal() as db:
                imported = pull_period_page(db, store_id, appid)
            with SessionLocal() as db:
                checked = reconcile_period_flows(db, store_id, appid)
            if not imported and not checked:
                break
            counts["batches"] += int(imported) + int(bool(checked))


def run_due(*, kinds: tuple[str, ...], interval: int, max_batches: int,
            poll_seconds: int, stop: Event | None = None) -> dict:
    """Bound work for each stream and recheck the shared lease before each batch."""
    _heartbeat(kinds, poll_seconds)
    counts = {"batches": 0, "failed": 0}
    last_heartbeat = utc_now()
    try:
        trade_kinds = tuple(kind for kind in kinds if kind in KINDS)
        streams = _due_streams(trade_kinds) if trade_kinds else []
    except SQLAlchemyError as error:
        log.error("WeChat Shop worker could not load due streams (%s)", type(error).__name__)
        counts["failed"] += 1
        return counts
    for store, kind in streams:
        if stop and stop.is_set():
            break
        if (utc_now() - last_heartbeat).total_seconds() >= poll_seconds:
            _heartbeat(kinds, poll_seconds)
            last_heartbeat = utc_now()
        for _ in range(max_batches):
            if stop and stop.is_set():
                return counts
            try:
                with SessionLocal() as db:
                    state = sync_once(db, store, kind, automatic=True, interval=interval)
            except Exception as error:
                # A failure between lease acquisition and commit can be retried after the lease expires.
                log.error("WeChat Shop automatic batch raised %s (store=%s stream=%s)", type(error).__name__, store, kind)
                counts["failed"] += 1
                break
            if state is None:
                break
            counts["batches"] += 1
            if state["phase"] == "failed":
                counts["failed"] += 1
                log.warning("WeChat Shop sync %s (store=%s stream=%s)", state["error"], store, kind)
            if state["phase"] != "pending":
                break
    if SETTLEMENT_STREAM in kinds and (stop is None or not stop.is_set()):
        try:
            _settlement_batches(max_batches, poll_seconds, stop, counts)
            _period_batches(max_batches, stop, counts)
        except SQLAlchemyError as error:
            log.error("WeChat Shop settlement queue could not be accessed (%s)", type(error).__name__)
            counts["failed"] += 1
    return counts

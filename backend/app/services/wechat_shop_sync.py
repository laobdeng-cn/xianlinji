"""Resume a bounded WeChat Shop sync after timeouts, retries and overlapping pulls."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.live import WechatShopConnection
from app.models.store import Store
from app.models.wechat_shop_trade import WechatShopSync
from app.services.live import utc_now
from app.services.wechat_shop import CONNECTION_FAILURES, ShopAPIError, ShopCredentials, wechat_shop_client
from app.services.wechat_shop_connection import active_connection, connection_status, configured_shops
from app.services.wechat_shop_snapshots import epoch, normalize_order, normalize_refund, save_orders, save_refunds

WINDOW_SECONDS = 24 * 60 * 60
OVERLAP_SECONDS = 5 * 60
VISIBILITY_DELAY_SECONDS = 2 * 60
BATCH_SIZE = 8
KINDS = ("orders", "refunds")
DEFAULT_SYNC_INTERVAL = 5 * 60
LEASE_SECONDS = 2 * 60
MANUAL_GRACE_SECONDS = 30


@dataclass(frozen=True)
class Batch:
    token: UUID
    generation: UUID
    start: int
    end: int
    cursor: str | None
    pending: list[str]
    next_cursor: str | None


def lock_store(db: Session, store_id: UUID) -> None:
    if db.scalar(select(Store.id).where(Store.id == store_id).with_for_update()) is None:
        raise HTTPException(404, "店铺不存在")


def authorization_blocked(row: WechatShopSync, checked_at: datetime | None) -> bool:
    return row.authorization_blocked_at is not None and (
        checked_at is None or checked_at <= row.authorization_blocked_at
    )


def automatic_due(row: WechatShopSync | None, checked_at: datetime | None, now: datetime) -> bool:
    if row is None:
        return True
    last_attempt = row.last_attempt_at
    recent_manual = (
        row.manual and row.run_end is not None and last_attempt is not None
        and row.last_automatic_at != last_attempt
        and last_attempt + timedelta(seconds=MANUAL_GRACE_SECONDS) > now
    )
    return (
        (row.lease_until is None or row.lease_until <= now)
        and not recent_manual
        and not authorization_blocked(row, checked_at)
        and (row.next_automatic_at is None or row.next_automatic_at <= now)
    )


def sync_view(row: WechatShopSync | None, checked_at: datetime | None = None) -> dict:
    if row is None:
        return {"phase": "idle", "checkpoint": None, "last_attempt_at": None, "last_success_at": None,
                "last_automatic_at": None, "next_automatic_at": None, "authorization_blocked": False,
                "error": None, "processed": 0, "run_start": None, "run_end": None, "window_end": None, "manual": False}
    running = row.lease_until is not None and row.lease_until > utc_now()
    phase = "running" if running else "failed" if row.error else "pending" if row.run_end is not None else "idle"
    return {"phase": phase, "checkpoint": epoch(row.checkpoint), "last_attempt_at": row.last_attempt_at,
            "last_success_at": row.last_success_at, "last_automatic_at": row.last_automatic_at,
            "next_automatic_at": row.next_automatic_at, "authorization_blocked": authorization_blocked(row, checked_at),
            "error": row.error, "processed": row.processed, "run_start": epoch(row.run_start),
            "run_end": epoch(row.run_end), "window_end": epoch(row.window_end), "manual": row.manual}


def _begin(row: WechatShopSync, bounds: tuple[int, int] | None) -> bool:
    now = int(utc_now().timestamp())
    if bounds is not None:
        start, end = bounds
        if not 0 < start < end <= now:
            raise HTTPException(422, "请选择有效的历史时间范围")
    else:
        end = now - VISIBILITY_DELAY_SECONDS
        if row.checkpoint is not None and row.checkpoint >= end:
            return False
        start = row.checkpoint - OVERLAP_SECONDS if row.checkpoint is not None else end - WINDOW_SECONDS
    row.run_start, row.run_end = start, end
    row.window_start, row.window_end = start, min(end, start + WINDOW_SECONDS)
    row.manual, row.processed = bounds is not None, 0
    row.cursor, row.pending_ids, row.next_cursor, row.error = None, [], None, None
    return True


def _clear_run(row: WechatShopSync) -> None:
    row.run_start = row.run_end = row.window_start = row.window_end = None
    row.cursor, row.pending_ids, row.next_cursor = None, [], None
    row.manual = False


def cancel_sync(db: Session, store_id: UUID, kind: str) -> dict:
    lock_store(db, store_id)
    configured = configured_shops().get(store_id)
    row = db.get(WechatShopSync, (store_id, configured.appid, kind)) if configured else None
    if row is None:
        return sync_view(None)
    if row.lease_until and row.lease_until > utc_now():
        raise HTTPException(409, "本批正在同步，请稍后再结束任务")
    connection = db.get(WechatShopConnection, store_id)
    checked_at = connection.checked_at if connection else None
    row.lease = row.lease_until = None
    if not authorization_blocked(row, checked_at):
        row.error = None
    _clear_run(row)
    db.commit()
    return sync_view(row, checked_at)


def _stop_batch(row: WechatShopSync, error: str | None = None) -> None:
    row.lease = row.lease_until = None
    row.error = error


def _advance(row: WechatShopSync, remaining: list[str], next_cursor: str | None) -> None:
    if remaining:
        row.pending_ids, row.next_cursor = remaining, next_cursor
        return
    row.pending_ids, row.next_cursor, row.cursor = [], None, next_cursor
    if next_cursor is not None:
        return
    if not row.manual:
        row.checkpoint = max(row.checkpoint or 0, row.window_end)
    if row.window_end == row.run_end:
        _clear_run(row)
    else:
        # Re-include the boundary second in the next window. Snapshot keys deduplicate it.
        row.window_start = row.window_end
        row.window_end = min(row.window_start + WINDOW_SECONDS, row.run_end)


def _read_batch(credentials: ShopCredentials, kind: str, batch: Batch) -> tuple[list[dict], list[str], str | None]:
    client = wechat_shop_client()
    ids, next_cursor = (batch.pending, batch.next_cursor) if batch.pending else client.trade_ids(
        credentials, kind, batch.start, batch.end, batch.cursor,
    )
    normalize = normalize_order if kind == "orders" else normalize_refund

    def fetch(external_id: str) -> dict:
        return normalize(client.trade_detail(credentials, kind, external_id))

    with ThreadPoolExecutor(max_workers=4) as pool:
        snapshots = list(pool.map(fetch, ids[:BATCH_SIZE]))
    return snapshots, ids[BATCH_SIZE:], next_cursor


def _record_failure(row: WechatShopSync, batch: Batch, error: ShopAPIError) -> None:
    if error.code == 606006 and batch.cursor:
        row.cursor, row.pending_ids, row.next_cursor = None, [], None
        _stop_batch(row, "cursor_reset")
    elif error.code == 31042 and batch.end - batch.start > 1:
        row.window_end = batch.start + (batch.end - batch.start) // 2
        row.cursor, row.pending_ids, row.next_cursor = None, [], None
        _stop_batch(row, "window_reduced")
    elif error.code in {429, 45011}:
        _stop_batch(row, "rate_limited")
    elif error.code == 45009:
        _stop_batch(row, "quota_exhausted")
    else:
        _stop_batch(row, error.reason)


def _schedule_next(row: WechatShopSync, interval: int, now: datetime) -> None:
    if row.error is None:
        row.consecutive_failures = 0
        row.authorization_blocked_at = None
        if row.run_end is None:
            row.last_success_at = now
            row.next_automatic_at = now + timedelta(seconds=interval)
        elif row.manual and row.last_automatic_at != row.last_attempt_at:
            row.next_automatic_at = max(now, row.last_attempt_at + timedelta(seconds=MANUAL_GRACE_SECONDS))
        else:
            row.next_automatic_at = now
        return

    row.consecutive_failures += 1
    row.last_failure_at = now
    if row.error in CONNECTION_FAILURES:
        row.authorization_blocked_at = now
        row.next_automatic_at = None
        return
    row.authorization_blocked_at = None
    delay = min(30 * (2 ** min(row.consecutive_failures - 1, 6)), 30 * 60)
    if row.error in {"cursor_reset", "window_reduced"}:
        delay = 0
    elif row.error == "rate_limited":
        delay = max(delay, 60)
    elif row.error == "quota_exhausted":
        delay = max(delay, 60 * 60)
    row.next_automatic_at = now + timedelta(seconds=delay)


def sync_once(db: Session, store_id: UUID, kind: str, bounds: tuple[int, int] | None = None, *,
              automatic: bool = False, interval: int = DEFAULT_SYNC_INTERVAL) -> dict | None:
    lock_store(db, store_id)
    try:
        connection, credentials = active_connection(db, store_id)
    except HTTPException:
        if automatic:
            return None
        raise
    key = (store_id, credentials.appid, kind)
    row = db.get(WechatShopSync, key)
    now = utc_now()
    if automatic and not automatic_due(row, connection.checked_at, now):
        return None
    if row is None:
        row = WechatShopSync(store_id=store_id, shop_appid=credentials.appid, kind=kind)
        db.add(row)
    if row.lease_until and row.lease_until > now:
        raise HTTPException(409, "该店铺已有同类批次在同步")
    if row.run_end is not None and bounds is not None:
        raise HTTPException(409, "请先继续或结束当前同步任务")
    if row.run_end is None and not _begin(row, bounds):
        if automatic:
            row.next_automatic_at = now + timedelta(seconds=interval)
            db.commit()
        return sync_view(row, connection.checked_at)
    batch = Batch(uuid4(), connection.generation, row.window_start, row.window_end, row.cursor,
                  row.pending_ids, row.next_cursor)
    row.lease, row.lease_until = batch.token, now + timedelta(seconds=LEASE_SECONDS)
    row.last_attempt_at = now
    if automatic:
        row.last_automatic_at = now
    db.commit()

    error = None
    try:
        snapshots, remaining, next_cursor = _read_batch(credentials, kind, batch)
    except ShopAPIError as failure:
        error = failure

    lock_store(db, store_id)
    row = db.get(WechatShopSync, key, populate_existing=True)
    if row is None or row.lease != batch.token:
        if automatic:
            return None
        raise HTTPException(409, "同步批次已更新，请刷新后重试")
    connection = db.get(WechatShopConnection, store_id, populate_existing=True)
    configured = configured_shops().get(store_id)
    manual_range = row.manual
    if connection_status(connection, configured) != "connected" or connection.generation != batch.generation:
        _stop_batch(row, "connection_changed")
    elif error:
        _record_failure(row, batch, error)
    else:
        save = save_orders if kind == "orders" else save_refunds
        save(db, store_id, credentials.appid, batch.generation, snapshots)
        row.processed += len(snapshots)
        _advance(row, remaining, next_cursor)
        _stop_batch(row)
    finished_at = utc_now()
    if row.error is None and not manual_range and row.run_end is None:
        row.last_incremental_success_at = finished_at
    _schedule_next(row, interval, finished_at)
    db.commit()
    return sync_view(row, connection.checked_at if connection else None)

"""Read a full shop account day and check the published flows against local sources."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from functools import partial
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import delete, exists, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.wechat_shop_period import WechatShopPeriod as Period, WechatShopPeriodCase as Case, WechatShopPeriodFlow as Flow
from app.models.wechat_shop_trade import WechatShopOrder as Order, WechatShopRefund as Refund, WechatShopSettlement
from app.services.live import utc_now
from app.services.wechat_shop import CONNECTION_FAILURES, ShopAPIError, wechat_shop_client
from app.services.wechat_shop_connection import active_connection, assert_connection_generation, remote_error
from app.services.wechat_shop_period_review import fingerprint, track_case
from app.services.wechat_shop_settlement import SettlementPullError, flow_time, published_through
from app.services.wechat_shop_settlement_queue import enqueue_order
from app.services.wechat_shop_snapshots import REFUND_SUCCESSES, identifier, integer, normalize_order, normalize_refund, object_fields, save_orders, save_refunds
from app.services.wechat_shop_sync import lock_store
from app.services.wechat_time import SHANGHAI

PAGE_SIZE = 20
MAX_PAGES = 5000
LEASE_FOR = timedelta(minutes=3)
FLOW_CHECKS = {
    1: {"receipt"}, 3: {"booked_refund", "buyer_refund"},
    10: {"promoter_commission", "promoter_reversal"}, 11: {"platform_commission"}, 12: {"supplier_commission"},
}


@dataclass(frozen=True)
class PeriodPage:
    period_id: UUID
    lease: UUID
    generation: int
    page: int
    cursor: str


def day_bounds(day):
    start = datetime.combine(day, time(), tzinfo=SHANGHAI)
    return start, start + timedelta(days=1)


def queue_day(db: Session, store_id: UUID, day, *, restart: bool = False) -> Period:
    now = utc_now()
    if day_bounds(day)[1] > published_through(now):
        raise HTTPException(409, "该账期尚未出账，请在次日 16:00 后重试")
    lock_store(db, store_id)
    _, credentials = active_connection(db, store_id)
    period = db.scalar(select(Period).where(Period.store_id == store_id, Period.shop_appid == credentials.appid, Period.day == day))
    if period is None:
        period = Period(store_id=store_id, shop_appid=credentials.appid, day=day, due_at=now)
        db.add(period)
    elif period.due_at is not None:
        if period.last_error and not (period.lease_until and period.lease_until > now):
            if restart:
                db.execute(delete(Flow).where(Flow.period_id == period.id, Flow.generation == period.generation))
                period.generation += 1
                period.next_page, period.cursor = 1, None
            period.due_at, period.last_error, period.failures = now, None, 0
    elif restart:
        period.generation += 1
        period.due_at, period.last_error, period.failures = now, None, 0
        period.next_page, period.cursor = 1, None
    db.commit()
    return period


def normalize_period_flow(flow_id, raw, day, now) -> dict:
    row = {"flow_id": flow_id, "kind": None, "direction": None, "cents": None, "booked_at": None,
           "order_refs": [], "refund_refs": [], "issue": "detail_missing", "outcome": "pending_check",
           "imported_at": now, "dirty": True}
    if raw is None:
        return row
    refs = raw.get("related_info_list", [])
    if not isinstance(refs, list):
        raise ShopAPIError("invalid_response")
    orders, refunds, times = set(), set(), set()
    ambiguous = False
    for entry in refs:
        ref = object_fields(entry)
        kind = ref.get("related_type")
        if ref.get("order_id") and kind in (1, 2):
            orders.add(identifier(ref["order_id"]))
        if kind == 2 and ref.get("aftersale_id"):
            refunds.add(identifier(ref["aftersale_id"]))
        if kind == 7:
            group = ref.get("group_present_sub_order_id_list")
            if not isinstance(group, str) or not group or len(group) > 16000:
                ambiguous = True
            else:
                orders.update(identifier(value.strip()) for value in group.split(","))
        if parsed := flow_time(ref.get("bookkeeping_time")):
            times.add(parsed)
    booked = flow_time(raw.get("bookkeeping_time")) or (next(iter(times)) if len(times) == 1 else None)
    direction = integer(raw.get("flow_type"))
    if direction not in (1, 2):
        raise ShopAPIError("invalid_response")
    issue = None
    if booked and booked.astimezone(SHANGHAI).date() != day:
        issue = "outside_day"
    elif ambiguous or (not booked and len(times) > 1):
        issue = "unassigned"
    return {**row, "kind": integer(raw.get("funds_type"), maximum=2**31 - 1),
            "direction": direction, "cents": integer(raw.get("amount")), "booked_at": booked,
            "order_refs": sorted(orders), "refund_refs": sorted(refunds), "issue": issue}


def read_page(client, credentials, day, batch: PeriodPage) -> tuple[list[dict], bool, str]:
    start, end = day_bounds(day)
    payload = client.fund_flow_page(credentials, None, int(start.timestamp()), int(end.timestamp()) - 1, batch.page, batch.cursor)
    ids, more, cursor = payload.get("flow_ids"), payload.get("has_more"), payload.get("next_key") or ""
    if not isinstance(ids, list) or len(ids) > PAGE_SIZE or type(more) is not bool or not isinstance(cursor, str) or len(cursor) > 4096:
        raise ShopAPIError("invalid_response")
    if more and (not ids or (cursor and cursor == batch.cursor) or (batch.page * PAGE_SIZE >= 10000 and not cursor)):
        raise ShopAPIError("invalid_response")
    if more and batch.page >= MAX_PAGES:
        raise ShopAPIError("page_limit")
    unique = list(dict.fromkeys(identifier(value) for value in ids))
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = [normalize_period_flow(key, raw, day, utc_now()) for key, raw in
                zip(unique, pool.map(partial(client.fund_flow, credentials), unique), strict=True)]
    return rows, more, cursor


def error_delay(error, failures):
    if error.reason in CONNECTION_FAILURES:
        return "authorization", timedelta(hours=1)
    if error.code in (429, 45009, 45011, 45028):
        return "rate_limited", timedelta(minutes=5)
    if error.reason == "page_limit":
        return "page_limit", timedelta(days=1)
    return "provider_unavailable", timedelta(seconds=30 * 2**min(failures, 6))


def publish(db, period, now):
    # An amended statement can remove a flow; its audit record remains addressable.
    present = exists().where(Flow.period_id == period.id, Flow.generation == period.generation, Flow.flow_id == Case.flow_id)
    for case in db.scalars(select(Case).where(Case.period_id == period.id, Case.outcome != "withdrawn", ~present)):
        old = db.get(Flow, (period.id, period.published_generation, case.flow_id)) if period.published_generation else None
        if old:
            track_case(db, old, "withdrawn", fingerprint(old, "withdrawn"), now)
    period.published_generation, period.published_at, period.due_at = period.generation, now, None
    db.execute(delete(Flow).where(Flow.period_id == period.id, Flow.generation != period.generation))


def pull_period_page(db: Session, store_id: UUID, appid: str) -> bool:
    now = utc_now()
    scope = (Period.store_id == store_id, Period.shop_appid == appid)
    if db.scalar(select(Period.id).where(*scope, Period.last_error.in_(("authorization", "rate_limited")), Period.due_at > now).limit(1)):
        return False
    period = db.scalar(select(Period).where(
        *scope, Period.due_at <= now, or_(Period.lease_until.is_(None), Period.lease_until <= now),
    ).order_by(Period.due_at, Period.day).with_for_update(skip_locked=True).limit(1))
    if period is None:
        return False
    try:
        connection, credentials = active_connection(db, store_id)
    except HTTPException:
        return False
    if credentials.appid != appid:
        return False
    generation, day = connection.generation, period.day
    batch = PeriodPage(period.id, uuid4(), period.generation, period.next_page, period.cursor or "")
    period.lease, period.lease_until = batch.lease, now + LEASE_FOR
    db.commit()

    error = None
    try:
        rows, more, cursor = read_page(wechat_shop_client(), credentials, day, batch)
    except ShopAPIError as failure:
        error = failure

    lock_store(db, store_id)
    period = db.get(Period, batch.period_id, with_for_update=True, populate_existing=True)
    if period is None or period.generation != batch.generation or period.lease != batch.lease:
        return False
    now = utc_now()
    try:
        assert_connection_generation(db, store_id, generation)
    except HTTPException:
        period.due_at, period.last_error = now + timedelta(minutes=1), "source_changed"
    else:
        if error:
            reason, delay = error_delay(error, period.failures)
            period.failures += 1
            period.due_at, period.last_error = now + delay, reason
        else:
            if rows:
                values = [{**row, "period_id": period.id, "generation": period.generation} for row in rows]
                insert_flow = insert(Flow).values(values)
                db.execute(insert_flow.on_conflict_do_update(
                    index_elements=[Flow.period_id, Flow.generation, Flow.flow_id],
                    set_={field: getattr(insert_flow.excluded, field) for field in values[0] if field not in ("period_id", "generation", "flow_id")},
                    where=(Flow.issue == "detail_missing") & (insert_flow.excluded.cents.is_not(None)),
                ))
            period.failures, period.last_error = 0, None
            if more:
                period.next_page, period.cursor, period.due_at = batch.page + 1, cursor or None, now
            else:
                publish(db, period, now)
    if period.last_error:
        period.last_failure_at = now
    period.lease = period.lease_until = None
    db.commit()
    return True


def local_link(db, period, flow):
    refund_scope = (Refund.store_id == period.store_id, Refund.shop_appid == period.shop_appid)
    refunds = (db.scalars(select(Refund).where(*refund_scope, Refund.refund_id.in_(flow.refund_refs))).all()
               if flow.refund_refs else [])
    order_ids = set(flow.order_refs) | {refund.order_id for refund in refunds}
    if len(order_ids) > 1:
        return "unassigned", None, None, refunds
    order_id = next(iter(order_ids), None)
    order = db.scalar(select(Order).where(Order.store_id == period.store_id, Order.shop_appid == period.shop_appid,
                                          Order.order_id == order_id)) if order_id else None
    if order_id and order is None:
        return "missing_order", order_id, None, refunds
    if len(refunds) < len(flow.refund_refs):
        return "missing_refund", order_id, order, refunds
    if order is None:
        return "unassigned", None, None, refunds
    if flow.kind == 3:
        if not flow.refund_refs:
            refunds = db.scalars(select(Refund).where(*refund_scope, Refund.order_id == order_id)).all()
        if not refunds:
            return "missing_refund", order_id, order, refunds
        if any(refund.status not in REFUND_SUCCESSES for refund in refunds) and (
            flow.refund_refs or not any(refund.status in REFUND_SUCCESSES for refund in refunds)
        ):
            return "pending_source", order_id, order, refunds
    return "linked", order_id, order, refunds


def reconciliation_outcome(db, period, flow, now, queued):
    if flow.issue:
        return flow.issue, None, None, None
    if flow.kind not in FLOW_CHECKS:
        return "other", None, None, None

    outcome, order_id, order, refunds = local_link(db, period, flow)
    if outcome != "linked":
        return outcome, order_id, order, None
    if not order.cash_paid:
        return "pending_source", order_id, order, None
    report = db.get(WechatShopSettlement, order.id)
    checks, expected_flow, stale = [], None, True
    if report is not None:
        evidence = report.evidence
        checks = [check for check in evidence.get("checks", []) if check["key"] in FLOW_CHECKS[flow.kind]]
        expected_flow = next((row for row in evidence.get("flows", []) if row["id"] == flow.flow_id), None)
        through = flow_time(evidence.get("published_through"))
        source_update = max([order.updated_at] + [refund.updated_at for refund in refunds])
        stale = through is None or through < day_bounds(period.day)[1] or report.checked_at < source_update
        stale |= expected_flow is None and report.checked_at < flow.imported_at
        stale |= bool(expected_flow and report.checked_at < flow.imported_at and (
            expected_flow["kind"], expected_flow["direction"], expected_flow["cents"]
        ) != (flow.kind, flow.direction, flow.cents))
    if stale:
        if order.id not in queued:
            enqueue_order(db, order, now, only_if_later=True)
            queued.add(order.id)
        return "pending_check", order_id, order, None
    if any(check["status"] in ("missing", "mismatch") for check in checks):
        return "amount_difference", order_id, order, checks
    if checks and all(check["status"] == "matched" for check in checks):
        exact = expected_flow and (expected_flow["kind"], expected_flow["direction"], expected_flow["cents"]) == (
            flow.kind, flow.direction, flow.cents,
        )
        return ("matched" if exact else "amount_difference"), order_id, order, checks
    if report.status == "no_settlement":
        return "amount_difference", order_id, order, report.status
    if report.status in ("incomplete", "missing_order_flow"):
        return "check_incomplete", order_id, order, report.status
    return "pending_check", order_id, order, None


def reconcile_period_flows(db: Session, store_id: UUID, appid: str, *, only_period=None, only_flow=None, limit: int = 40) -> int:
    query = select(Flow, Period).join(Period, Period.id == Flow.period_id).where(
        Period.store_id == store_id, Period.shop_appid == appid, Flow.generation == Period.published_generation, Flow.dirty.is_(True),
    )
    if only_period is not None:
        query = query.where(Period.id == only_period)
    if only_flow is not None:
        query = query.where(Flow.flow_id == only_flow)
    if not db.scalar(select(query.exists())):
        return 0
    lock_store(db, store_id)
    rows = db.execute(query.order_by(Period.day, Flow.flow_id).limit(limit)).all()
    now, queued = utc_now(), set()
    for flow, period in rows:
        outcome, order_id, order, facts = reconciliation_outcome(db, period, flow, now, queued)
        flow.outcome, flow.resolved_order, flow.dirty = outcome, order_id, False
        flow.order_snapshot_id = order.id if order else None
        track_case(db, flow, outcome, fingerprint(flow, outcome, order_id, facts), now)
    db.commit()
    return len(rows)


def repair_sources(db: Session, period: Period, flow: Flow) -> None:
    if flow.dirty or flow.outcome not in ("missing_order", "missing_refund"):
        raise HTTPException(409, "当前流水没有可补同步的明确缺项")
    store_id, appid, period_id, flow_id = period.store_id, period.shop_appid, period.id, flow.flow_id
    published_generation = period.published_generation
    connection, credentials = active_connection(db, store_id)
    generation = connection.generation
    if credentials.appid != appid:
        raise HTTPException(409, "该账期属于历史微信小店授权")
    order_id = flow.resolved_order
    refund_ids = flow.refund_refs if flow.outcome == "missing_refund" else []
    if len(refund_ids) > PAGE_SIZE:
        raise HTTPException(409, "流水关联多笔售后，请通过售后同步补齐")
    if not refund_ids and (not order_id or flow.outcome == "missing_refund"):
        raise HTTPException(409, "流水缺少明确售后单号，请通过订单与售后同步补齐")
    db.rollback()
    orders, refunds = [], []
    client = wechat_shop_client()
    try:
        if refund_ids:
            refunds = [normalize_refund(client.trade_detail(credentials, "refunds", key)) for key in refund_ids]
            known_orders = {value["order_id"] for value in refunds} | ({order_id} if order_id else set())
            if len(known_orders) != 1:
                raise HTTPException(409, "关联售后属于多笔订单，请由平台复核")
            order_id = next(iter(known_orders))
        if order_id:
            orders = [normalize_order(client.trade_detail(credentials, "orders", order_id))]
    except ShopAPIError as error:
        if error.reason in CONNECTION_FAILURES:
            raise remote_error(error) from None
        raise SettlementPullError(503, "暂时无法读取微信小店原单或售后，请稍后重试", "provider_unavailable") from None
    lock_store(db, store_id)
    assert_connection_generation(db, store_id, generation)
    current = db.get(Period, period_id, populate_existing=True)
    if current is None or current.published_generation != published_generation:
        raise HTTPException(409, "账期流水已更新，请刷新后处理")
    save_orders(db, store_id, appid, generation, orders)
    save_refunds(db, store_id, appid, generation, refunds)
    db.commit()
    reconcile_period_flows(db, store_id, appid, only_period=period_id, only_flow=flow_id)

"""Compare a synced WeChat Shop order with its published shop-account flows."""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta, timezone
from functools import partial
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.wechat_shop_trade import WechatShopOrder, WechatShopRefund, WechatShopSettlement
from app.services.live import utc_now
from app.services.wechat_shop import CONNECTION_FAILURES, ShopAPIError, wechat_shop_client
from app.services.wechat_shop_connection import active_connection, assert_connection_generation, remote_error
from app.services.wechat_shop_period_dirty import mark_period_flows
from app.services.wechat_shop_snapshots import REFUND_SUCCESSES, identifier, integer, object_fields, timestamp
from app.services.wechat_shop_settlement_queue import SettlementClaim, claimed_job, finish_job, follow_up
from app.services.wechat_shop_settlement_review import reopen_changed_review
from app.services.wechat_shop_sync import lock_store
from app.services.wechat_time import SHANGHAI

FEE_TYPES = {10: "promoter_commission", 11: "platform_commission", 12: "supplier_commission"}
UNSETTLED = {1, 100}
AMOUNTS = (
    "mch_received_amount", "mch_settle_amount", "buyer_paid_amount", "buyer_refund_amount",
    "refund_before_settlement", "original_platform_commission_amount",
    *(f"{fee}_amount" for fee in FEE_TYPES.values()),
)
MAX_FUND_PAGES = 10
MAX_FUND_DETAILS = 100


def published_through(now: datetime) -> datetime:
    local = now.astimezone(SHANGHAI)
    midnight = datetime.combine(local.date(), time(), tzinfo=SHANGHAI)
    return midnight if local.hour >= 16 else midnight - timedelta(days=1)


def order_terms(client, credentials, order_id: str) -> dict | None:
    cursor = ""
    found = None
    seen = set()
    for _ in range(5):
        payload = client.order_flow_page(credentials, order_id, cursor)
        rows = payload.get("data_list")
        following = payload.get("page_ctx", "")
        if not isinstance(rows, list) or len(rows) > 20 or not isinstance(following, str) or len(following) > 4096:
            raise ShopAPIError("invalid_response")
        for raw in rows:
            row = object_fields(raw)
            if identifier(row.get("order_id")) != order_id or (found is not None and found != row):
                raise ShopAPIError("invalid_response")
            found = row
        if not following:
            return found
        if following in seen:
            break
        seen.add(following)
        cursor = following
    raise ShopAPIError("invalid_response")


def flow_time(value: object) -> datetime | None:
    try:
        if type(value) is int or (isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 12):
            return timestamp(int(value), optional=True)
        if isinstance(value, str) and 10 < len(value) <= 40:
            parsed = datetime.fromisoformat(value)
            return (parsed if parsed.tzinfo else parsed.replace(tzinfo=SHANGHAI)).astimezone(timezone.utc)
    except (ShopAPIError, ValueError, OverflowError):
        pass
    return None


def normalize_flow(raw: dict, order_id: str, refund_ids: set[str], cutoff: datetime) -> dict | None:
    relations = raw.get("related_info_list", [])
    if not isinstance(relations, list):
        raise ShopAPIError("invalid_response")
    orders, refunds = set(), set()
    times = set()
    for entry in relations:
        rel = object_fields(entry)
        kind = rel.get("related_type")
        if kind == 1:
            orders.add(identifier(rel.get("order_id")))
        elif kind == 2:
            refunds.add(identifier(rel.get("aftersale_id")))
        elif kind == 7:
            group = rel.get("group_present_sub_order_id_list")
            if not isinstance(group, str) or not group:
                return None
            orders.update(identifier(item.strip()) for item in group.split(","))
        if kind in (1, 2, 7):
            related_time = flow_time(rel.get("bookkeeping_time"))
            if related_time:
                times.add(related_time)
    if orders - {order_id} or (not orders and (not refunds or refunds - refund_ids)):
        return None
    booked = flow_time(raw.get("bookkeeping_time")) or (next(iter(times)) if len(times) == 1 else None)
    if booked and booked >= cutoff:
        raise ShopAPIError("invalid_response")
    direction = integer(raw.get("flow_type"))
    if direction not in (1, 2):
        raise ShopAPIError("invalid_response")
    return {
        "id": identifier(raw.get("flow_id")), "kind": integer(raw.get("funds_type"), maximum=2**31 - 1),
        "direction": direction, "cents": integer(raw.get("amount")),
        "booked_at": booked.isoformat() if booked else None, "refund_ids": sorted(refunds & refund_ids),
    }


def fund_entries(client, credentials, transaction: str, order_id: str, refund_ids: set[str],
                 start: datetime, cutoff: datetime) -> tuple[list[dict], int, bool]:
    ids = {}
    seen = set()
    cursor = ""
    truncated = True
    for page in range(1, MAX_FUND_PAGES + 1):
        response = client.fund_flow_page(credentials, transaction, int(start.timestamp()), int(cutoff.timestamp()) - 1, page, cursor)
        batch, more = response.get("flow_ids"), response.get("has_more")
        if not isinstance(batch, list) or len(batch) > 20 or type(more) is not bool:
            raise ShopAPIError("invalid_response")
        ids.update(dict.fromkeys(identifier(flow_id) for flow_id in batch))
        if len(ids) > MAX_FUND_DETAILS:
            break
        if not more:
            truncated = False
            break
        following = response.get("next_key") or ""
        if not isinstance(following, str) or len(following) > 4096 or (following and following in seen) or not batch:
            raise ShopAPIError("invalid_response")
        if following:
            seen.add(following)
        cursor = following
    fetch = partial(client.fund_flow, credentials)
    flows = []
    skipped = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        for raw in pool.map(fetch, list(ids)[:MAX_FUND_DETAILS]):
            normalized = normalize_flow(raw, order_id, refund_ids, cutoff) if raw is not None else None
            if normalized is None:
                skipped += 1
            else:
                flows.append(normalized)
    flows.sort(key=lambda row: (row["booked_at"] or "", row["id"]))
    return flows, skipped, truncated


def comparison(key: str, expected: int | None, actual: int | None, pending: bool = False) -> dict:
    if pending:
        status = "pending"
    elif expected is None or actual is None:
        status = "unknown"
    elif expected == actual:
        status = "matched"
    elif expected > 0 and actual == 0:
        status = "missing"
    else:
        status = "mismatch"
    return {"key": key, "expected_cents": expected, "actual_cents": actual, "status": status}


def reconcile(raw: dict | None, evidence: dict, cutoff: datetime, synced_paid: int | None, synced_refund: int | None,
              latest_refund: datetime | None) -> str:
    if raw is None:
        return "missing_order_flow"
    state = integer(raw.get("order_settle_state"))
    amounts = {name: integer(raw.get(name), optional=True) for name in AMOUNTS}
    after = object_fields(raw.get("post_settlement_expense"))
    amounts.update({f"after_{key}": integer(after.get(key), optional=True)
                    for key in ("buyer_refund_amount", "platform_discount_refund_amount", "promoter_refund_amount")})
    settled_at = timestamp(raw.get("mch_settle_time"), optional=True)
    evidence.update(order_state=state, amounts=amounts, settled_at=settled_at.isoformat() if settled_at else None)
    if state in UNSETTLED:
        return "partial_settlement" if state == 100 else "pending_settlement"
    if state == 2 and not evidence["flows"] and not evidence["issues"]:
        return "no_settlement"
    if state != 60 or evidence["issues"]:
        return "incomplete"
    if settled_at is None:
        evidence["issues"].append("missing_settle_time")
        return "incomplete"

    credit, debit = defaultdict(int), defaultdict(int)
    for flow in evidence["flows"]:
        (credit if flow["direction"] == 1 else debit)[flow["kind"]] += flow["cents"]
    recent = settled_at >= cutoff
    recent_refund = latest_refund is not None and latest_refund >= cutoff
    buyer_refund = amounts["buyer_refund_amount"]
    # Pre-settlement refunds may already be reflected in merchant receipts.
    merchant_refund = amounts["after_buyer_refund_amount"]
    if merchant_refund is None and (buyer_refund == 0 or amounts["refund_before_settlement"] == 0):
        merchant_refund = buyer_refund
    checks = [
        comparison("receipt", amounts["mch_received_amount"], credit[1] - debit[1], recent),
        comparison("buyer_paid", amounts["buyer_paid_amount"], synced_paid),
        comparison("buyer_refund", buyer_refund, synced_refund, recent_refund),
        comparison("booked_refund", merchant_refund, debit[3] - credit[3], recent or recent_refund),
    ]
    for kind, fee in FEE_TYPES.items():
        fee_state = integer(raw.get(f"{fee}_settle_state"), optional=True)
        fee_time = timestamp(raw.get(f"{fee}_settle_time"), optional=True)
        expected = amounts[f"{fee}_amount"]
        if fee_state == 2 and expected is None:
            expected = 0
        if expected and fee_state not in {2, 60} | UNSETTLED:
            expected = None
        pending = recent or recent_refund or fee_state in UNSETTLED or bool(fee_time and fee_time >= cutoff)
        reversal = amounts["after_promoter_refund_amount"] if kind == 10 else None
        if reversal:
            checks.append(comparison("promoter_reversal", reversal, credit[kind], pending))
        actual = debit[kind] if reversal else debit[kind] - credit[kind]
        checks.append(comparison(fee, expected, actual, pending))
    evidence["checks"] = checks
    statuses = {check["status"] for check in checks}
    if any(check["status"] == "missing" and check["key"] in ("buyer_paid", "buyer_refund") for check in checks):
        return "amount_mismatch"
    for check, result in (("mismatch", "amount_mismatch"), ("missing", "missing_funds"),
                          ("pending", "awaiting_statement"), ("unknown", "incomplete")):
        if check in statuses:
            return result
    return "matched"


class SettlementPullError(HTTPException):
    def __init__(self, status_code: int, detail: str, reason: str):
        super().__init__(status_code, detail)
        self.reason = reason


def settlement_refunds(db: Session, order: WechatShopOrder):
    model = WechatShopRefund
    return db.execute(select(model.refund_id, model.status, model.amount_cents, model.wechat_updated_at).where(
        model.store_id == order.store_id, model.shop_appid == order.shop_appid, model.order_id == order.order_id,
    ).order_by(model.refund_id)).all()


def refund_facts(rows) -> list[dict]:
    return [{"id": row.refund_id, "status": row.status, "amount_cents": row.amount_cents} for row in rows]


def refresh_settlement(db: Session, order: WechatShopOrder, *, claim: SettlementClaim | None = None) -> None:
    key, store_id, appid, order_id = order.id, order.store_id, order.shop_appid, order.order_id
    connection, credentials = active_connection(db, store_id)
    generation = connection.generation
    if credentials.appid != appid:
        raise HTTPException(409, "该订单属于历史微信小店，无法使用当前授权核对")
    refund_rows = settlement_refunds(db, order)
    successful = [row for row in refund_rows if row.status in REFUND_SUCCESSES]
    synced_refund = None if any(row.amount_cents is None for row in successful) else sum(row.amount_cents for row in successful)
    latest_refund = max((row.wechat_updated_at for row in successful), default=None)
    refund_ids = {row.refund_id for row in refund_rows}
    revision = order.wechat_updated_at
    refund_revision = max((row.wechat_updated_at for row in refund_rows), default=None)
    paid_at, created, synced_paid = order.paid_at, order.wechat_created_at, order.order_amount_cents
    started = utc_now()
    cutoff = published_through(started)
    db.rollback()

    evidence = {
        "published_through": cutoff.isoformat(), "order_revision": revision.isoformat(),
        "refund_revision": refund_revision.isoformat() if refund_revision else None,
        "refund_count": len(refund_rows), "synced_refund_cents": synced_refund,
        "refund_facts": refund_facts(refund_rows), "synced_paid_cents": synced_paid,
        "checks": [], "flows": [], "issues": [], "skipped_flows": 0,
    }
    client = wechat_shop_client()
    try:
        terms = order_terms(client, credentials, order_id)
        if terms and terms.get("order_settle_state") in (2, 60, 100):
            raw_order = client.trade_detail(credentials, "orders", order_id)
            payment = object_fields(object_fields(raw_order.get("order_detail")).get("pay_info"))
            transaction = identifier(payment.get("transaction_id"), optional=True)
            paid = timestamp(payment.get("pay_time"), optional=True) or paid_at or created
            start = datetime.combine(paid.astimezone(SHANGHAI).date(), time(), tzinfo=SHANGHAI)
            if not transaction:
                evidence["issues"].append("missing_transaction")
            elif start < cutoff:
                flows, skipped, truncated = fund_entries(client, credentials, transaction, order_id, refund_ids, start, cutoff)
                evidence.update(flows=flows, skipped_flows=skipped)
                if skipped:
                    evidence["issues"].append("unassigned_flows")
                if truncated:
                    evidence["issues"].append("truncated_flows")
        status = reconcile(terms, evidence, cutoff, synced_paid, synced_refund, latest_refund)
    except ShopAPIError as error:
        if error.reason == "permission_denied":
            raise SettlementPullError(409, "微信小店未开放资金接口读取权限，请检查结算与资金流水授权", "authorization") from None
        if error.reason in CONNECTION_FAILURES:
            raise SettlementPullError(409, remote_error(error).detail, "authorization") from None
        reason = "rate_limited" if error.code in (429, 45009, 45011, 45028) else "provider_unavailable"
        raise SettlementPullError(503, "暂时无法完整读取微信小店资金数据，请稍后重试", reason) from None

    lock_store(db, store_id)
    assert_connection_generation(db, store_id, generation)
    current = db.get(WechatShopOrder, key, populate_existing=True)
    if current is None or not current.cash_paid:
        raise HTTPException(404, "微信小店订单不存在")
    now = utc_now()
    job = claimed_job(db, claim) if claim else None
    if claim and (job is None or job.lease_until <= now or job.request_version != claim.version):
        raise SettlementPullError(409, "对账任务已有更新，将按最新数据核对", "source_changed")
    if (current.wechat_updated_at, current.paid_at, current.order_amount_cents) != (revision, paid_at, synced_paid) or (
        settlement_refunds(db, current) != refund_rows
    ):
        raise SettlementPullError(409, "核对期间订单或售后已更新，请重新核对", "source_changed")
    row = db.get(WechatShopSettlement, key)
    if row is None:
        row = WechatShopSettlement(order_snapshot_id=key)
        db.add(row)
    if row.checked_at is None or row.checked_at <= started:
        row.checked_at, row.status, row.evidence = started, status, evidence
        settled = datetime.fromisoformat(evidence["settled_at"]) if evidence.get("settled_at") else None
        row.settlement_day = settled.astimezone(SHANGHAI).date() if settled and evidence["order_state"] in (60, 100) else None
        reopen_changed_review(db, row, now)
        mark_period_flows(db, store_id, appid, orders={order_id})
    if job:
        finish_job(job, claim, follow_up(row, current, now))
    db.commit()

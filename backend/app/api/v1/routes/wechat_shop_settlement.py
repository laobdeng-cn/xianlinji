"""Read-only financial reconciliation for synced WeChat Shop orders."""

from datetime import date, datetime, time, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import case, func, select, tuple_

from app.api.v1.routes.wechat_shop_trade import (
    MERCHANT, PLATFORM, Admin, Db, Limit, MerchantAuth, Offset, authorize_store, live_filter, scoped, with_live_source,
)
from app.models.store import Store
from app.models.user import User
from app.models.wechat_shop_trade import (
    WechatShopLiveBinding, WechatShopOrder, WechatShopRefund, WechatShopSettlement, WechatShopSettlementJob,
    WechatShopSettlementReview,
)
from app.services.live import utc_now
from app.services.wechat_shop_connection import active_connection
from app.services.wechat_shop_settlement import refresh_settlement, refund_facts, settlement_refunds
from app.services.wechat_shop_settlement_queue import SETTLEMENT_STREAM, enqueue_backfill
from app.services.wechat_shop_settlement_review import (
    DIFFERENCE_STATUSES, OPEN_STATES, evidence_hash, record_decision, review_actions, review_history, review_state,
)
from app.services.wechat_shop_sync import lock_store
from app.services.wechat_shop_worker import worker_heartbeats
from app.services.wechat_time import SHANGHAI

router = APIRouter(tags=["微信小店结算与佣金对账"])
ORDER = WechatShopOrder
REPORT = WechatShopSettlement
REFUND = WechatShopRefund
JOB = WechatShopSettlementJob
REVIEW = WechatShopSettlementReview
Status = Literal[
    "unchecked", "pending_settlement", "partial_settlement", "awaiting_statement", "no_settlement", "matched",
    "amount_mismatch", "missing_funds", "missing_order_flow", "incomplete",
]
Triage = Literal["all", "differences", "open_reviews"]
REVIEW_STATE = func.coalesce(REVIEW.status, case((REPORT.status.in_(DIFFERENCE_STATUSES), "unhandled"), else_="none"))


class BackfillIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    store_id: UUID
    start_day: date
    end_day: date

    @model_validator(mode="after")
    def valid_dates(self):
        if not 0 <= (self.end_day - self.start_day).days < 31 or self.end_day > utc_now().astimezone(SHANGHAI).date():
            raise ValueError("请选择不超过 31 天的支付日期范围，结束日期须在今天或之前")
        return self


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal["claim", "note", "close"]
    revision: Annotated[int, Field(ge=0)]
    evidence_hash: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    note: Annotated[str, Field(max_length=500)] = ""

    @model_validator(mode="after")
    def require_reason(self):
        if self.action in ("note", "close") and not self.note:
            raise ValueError("请填写核查记录或关闭原因")
        return self


class SettlementFilters:
    def __init__(self, store_id: UUID | None = None, live_session_id: UUID | None = None,
                 q: Annotated[str | None, Query(max_length=64)] = None, status: Status | None = None,
                 triage: Triage = "all", start_day: date | None = None, end_day: date | None = None,
                 date_basis: Literal["paid", "settled"] = "paid", limit: Limit = 20, offset: Offset = 0):
        if (start_day and end_day and start_day > end_day) or end_day == date.max:
            raise HTTPException(422, "请选择有效的起止日期")
        self.store_id = store_id
        self.live_session_id = live_session_id
        self.q = q.strip() if q else ""
        self.status = status
        self.triage = triage
        self.limit = limit
        self.offset = offset
        self.start_day = start_day
        self.end_day = end_day
        self.date_basis = date_basis


Filters = Annotated[SettlementFilters, Depends()]


def base_query(merchant_id: UUID | None, *columns):
    return scoped(select(*columns).select_from(ORDER).join(Store, Store.id == ORDER.store_id),
                  merchant_id).where(ORDER.cash_paid.is_(True))


def report_view(order, name, status, checked, evidence, *, stale=False, settlement_day=None, review="none", job=None):
    return {
        "id": order.id, "store_id": order.store_id, "store_name": name, "order_id": order.order_id,
        "paid_at": order.paid_at, "order_amount_cents": order.order_amount_cents,
        "status": status or "unchecked", "checked_at": checked, "stale": stale,
        "amounts": (evidence or {}).get("amounts", {}),
        "synced_refund_cents": (evidence or {}).get("synced_refund_cents"),
        "settlement_day": settlement_day, "review_status": review, "job": job,
    }


def job_view(due_at, lease_until, error, now):
    if due_at is None:
        return None
    phase = "running" if lease_until and lease_until > now else "retrying" if error else "queued" if due_at <= now else "scheduled"
    return {"phase": phase, "due_at": due_at, "error": error}


def order_identity(order):
    return order.store_id, order.shop_appid, order.order_id


def refund_revisions(db: Db, orders: list[WechatShopOrder]) -> dict:
    if not orders:
        return {}
    identity = (REFUND.store_id, REFUND.shop_appid, REFUND.order_id)
    rows = db.execute(select(*identity, func.max(REFUND.wechat_updated_at), func.count()).where(
        tuple_(*identity).in_([order_identity(order) for order in orders]),
    ).group_by(*identity))
    return {(store, shop, order): (latest.isoformat(), count) for store, shop, order, latest, count in rows}


def is_stale(order, revision, cached_refund, cached_count, revisions):
    if revision is None:
        return False
    latest_refund, refund_count = revisions.get(order_identity(order), (None, 0))
    return (revision != order.wechat_updated_at.isoformat() or cached_refund != latest_refund or cached_count != refund_count)


def settlement_list(db: Db, filters: SettlementFilters, merchant_id: UUID | None = None):
    current_live = live_filter(db, filters.live_session_id, merchant_id)
    query = base_query(
        merchant_id, ORDER, Store.name, REPORT.status, REPORT.checked_at, REPORT.evidence["amounts"],
        REPORT.evidence["synced_refund_cents"], REPORT.evidence["order_revision"].astext,
        REPORT.evidence["refund_revision"].astext, REPORT.evidence["refund_count"].as_integer(),
        REPORT.settlement_day, REVIEW_STATE, JOB.due_at, JOB.lease_until, JOB.last_error,
    ).outerjoin(REPORT, REPORT.order_snapshot_id == ORDER.id).outerjoin(
        REVIEW, REVIEW.order_snapshot_id == ORDER.id,
    ).outerjoin(JOB, JOB.order_snapshot_id == ORDER.id)
    if current_live:
        query = with_live_source(query).where(WechatShopLiveBinding.session_id == current_live["id"])
    if filters.store_id:
        query = query.where(ORDER.store_id == filters.store_id)
    if filters.q:
        query = query.where(ORDER.order_id == filters.q)
    if filters.date_basis == "settled":
        if filters.start_day:
            query = query.where(REPORT.settlement_day >= filters.start_day)
        if filters.end_day:
            query = query.where(REPORT.settlement_day <= filters.end_day)
    else:
        paid = func.coalesce(ORDER.paid_at, ORDER.wechat_created_at)
        if filters.start_day:
            query = query.where(paid >= datetime.combine(filters.start_day, time(), tzinfo=SHANGHAI))
        if filters.end_day:
            query = query.where(paid < datetime.combine(filters.end_day + timedelta(days=1), time(), tzinfo=SHANGHAI))
    now = utc_now()
    metrics = db.execute(query.with_only_columns(
        func.count().label("orders"),
        func.count().filter(REPORT.status == "matched").label("matched"),
        func.count().filter(REPORT.status.in_(("pending_settlement", "partial_settlement", "awaiting_statement"))).label("waiting"),
        func.count().filter(REVIEW_STATE.in_(OPEN_STATES)).label("open_reviews"),
        func.count().filter(JOB.due_at <= now).label("due"),
        func.count().filter(JOB.last_error.is_not(None)).label("retrying"),
    )).mappings().one()
    if filters.status:
        query = query.where(REPORT.status.is_(None) if filters.status == "unchecked" else REPORT.status == filters.status)
    if filters.triage == "differences":
        query = query.where(REPORT.status.in_(DIFFERENCE_STATUSES))
    if filters.triage == "open_reviews":
        query = query.where(REVIEW_STATE.in_(OPEN_STATES))
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    rows = db.execute(query.order_by(ORDER.paid_at.desc().nulls_last(), ORDER.id)
                      .offset(filters.offset).limit(filters.limit)).all()
    revisions = refund_revisions(db, [row[0] for row in rows if row[3] is not None])
    return {
        "items": [report_view(
            order, name, status, checked, {"amounts": amounts or {}, "synced_refund_cents": synced_refund},
            stale=is_stale(order, revision, refund_revision, refund_count, revisions),
            settlement_day=settlement_day, review=review, job=job_view(due, lease, error, now),
        ) for (order, name, status, checked, amounts, synced_refund, revision, refund_revision, refund_count,
               settlement_day, review, due, lease, error) in rows],
        "total": total, "live_filter": current_live, "summary": dict(metrics),
        "worker_heartbeat": worker_heartbeats().get(SETTLEMENT_STREAM),
    }


def target_order(db: Db, order_key: UUID, merchant_id: UUID | None):
    row = db.execute(base_query(merchant_id, ORDER, Store.name).where(ORDER.id == order_key)).one_or_none()
    if row is None:
        raise HTTPException(404, "找不到可核对的微信小店已支付订单")
    return row


def settlement_detail(db: Db, order_key: UUID, merchant_id: UUID | None = None, *, actor_id: UUID | None = None):
    order, name = target_order(db, order_key, merchant_id)
    report = db.get(REPORT, order_key)
    job = db.get(JOB, order_key)
    queue = job_view(job.due_at, job.lease_until, job.last_error, utc_now()) if job else None
    if report is None:
        return {**report_view(order, name, None, None, None, job=queue), "evidence": None, "review": None}
    evidence = report.evidence
    stale = detail_stale(db, order, evidence)
    review = db.get(REVIEW, order_key)
    state = review_state(report.status, review)
    view = report_view(order, name, report.status, report.checked_at, evidence, stale=stale,
                       settlement_day=report.settlement_day, review=state, job=queue)
    # Internal decision notes and the conflict token are only returned to platform operators.
    public_evidence = {key: value for key, value in evidence.items() if key not in ("refund_facts", "synced_paid_cents")}
    return {**view, "evidence": public_evidence,
            "review": reviewer_view(db, report, review, state, actor_id, stale) if actor_id else None}


def detail_stale(db: Db, order, evidence) -> bool:
    rows = settlement_refunds(db, order)
    latest = max((row.wechat_updated_at for row in rows), default=None)
    return (
        order.wechat_updated_at.isoformat() != evidence["order_revision"]
        or (latest.isoformat() if latest else None) != evidence["refund_revision"]
        or len(rows) != evidence["refund_count"]
        or ("refund_facts" in evidence and refund_facts(rows) != evidence["refund_facts"])
        or ("synced_paid_cents" in evidence and order.order_amount_cents != evidence["synced_paid_cents"])
    )


def reviewer_view(db: Db, report, review, state: str, actor_id: UUID, stale: bool) -> dict:
    owner_id = review.owner_id if review else None
    return {
        "revision": review.revision if review else 0, "owner": db.scalar(select(User.nickname).where(User.id == owner_id)) if owner_id else None,
        "updated_at": review.updated_at if review else None, "evidence_hash": evidence_hash(report.status, report.evidence),
        "actions": [] if stale else review_actions(state, owner_id, actor_id, report.status),
        "history": review_history(db, report.order_snapshot_id, 10, 0) if review else [],
    }


@router.get(MERCHANT + "/settlements")
def merchant_list(db: Db, auth: MerchantAuth, filters: Filters):
    return settlement_list(db, filters, auth.merchant.id)


@router.get(PLATFORM + "/settlements")
def platform_list(db: Db, admin: Admin, filters: Filters):
    return settlement_list(db, filters)


@router.get(MERCHANT + "/settlements/{order_key}")
def merchant_detail(order_key: UUID, db: Db, auth: MerchantAuth):
    return settlement_detail(db, order_key, auth.merchant.id)


@router.get(PLATFORM + "/settlements/{order_key}")
def platform_detail(order_key: UUID, db: Db, admin: Admin):
    return settlement_detail(db, order_key, actor_id=admin.id)


@router.post(MERCHANT + "/settlements/{order_key}/refresh")
def merchant_refresh(order_key: UUID, db: Db, auth: MerchantAuth):
    merchant_id = auth.merchant.id
    order, _ = target_order(db, order_key, merchant_id)
    refresh_settlement(db, order)
    return settlement_detail(db, order_key, merchant_id)


@router.post(PLATFORM + "/settlements/{order_key}/refresh")
def platform_refresh(order_key: UUID, db: Db, admin: Admin):
    actor_id = admin.id
    order, _ = target_order(db, order_key, None)
    refresh_settlement(db, order)
    return settlement_detail(db, order_key, actor_id=actor_id)


def backfill(db: Db, payload: BackfillIn):
    lock_store(db, payload.store_id)
    _, credentials = active_connection(db, payload.store_id)
    return enqueue_backfill(db, payload.store_id, credentials.appid, payload.start_day, payload.end_day, utc_now())


@router.post(MERCHANT + "/settlements/backfill", status_code=202)
def merchant_backfill(payload: BackfillIn, db: Db, auth: MerchantAuth):
    authorize_store(db, payload.store_id, auth.merchant.id)
    return backfill(db, payload)


@router.post(PLATFORM + "/settlements/backfill", status_code=202)
def platform_backfill(payload: BackfillIn, db: Db, admin: Admin):
    return backfill(db, payload)


@router.get(PLATFORM + "/settlements/{order_key}/review")
def platform_review_history(order_key: UUID, db: Db, admin: Admin, limit: Limit = 20, offset: Offset = 0):
    target_order(db, order_key, None)
    return {"items": review_history(db, order_key, limit, offset)}


@router.post(PLATFORM + "/settlements/{order_key}/review")
def platform_review(order_key: UUID, payload: ReviewIn, db: Db, admin: Admin):
    actor_id = admin.id
    order, _ = target_order(db, order_key, None)
    lock_store(db, order.store_id)
    db.refresh(order)
    report = db.get(REPORT, order_key)
    if not order.cash_paid or report is None:
        raise HTTPException(404, "当前订单没有可复核的对账证据")
    if detail_stale(db, order, report.evidence):
        raise HTTPException(409, "本地订单或售后已有更新，请先重新核对")
    record_decision(db, report, actor_id, payload.revision, payload.evidence_hash, payload.action,
                    payload.note or None, utc_now())
    return settlement_detail(db, order_key, actor_id=actor_id)

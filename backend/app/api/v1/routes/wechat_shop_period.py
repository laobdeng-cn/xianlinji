"""Merchant and platform access to read-only shop account day reconciliation."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import and_, func, select

from app.api.v1.routes.wechat_shop_settlement import ReviewIn
from app.api.v1.routes.wechat_shop_trade import MERCHANT, PLATFORM, Admin, Db, Limit, MerchantAuth, Offset, authorize_store, scoped
from app.models.store import Store
from app.models.user import User
from app.models.wechat_shop_period import WechatShopPeriod as Period, WechatShopPeriodCase as Case, WechatShopPeriodFlow as Flow
from app.services.live import utc_now
from app.services.wechat_shop_period import PAGE_SIZE, queue_day, repair_sources
from app.services.wechat_shop_period_review import ACTIVE_CASES, DIFFERENCES, case_actions, period_history, record_period_review
from app.services.wechat_shop_sync import lock_store
from app.services.wechat_shop_worker import worker_heartbeats

router = APIRouter(tags=["微信小店账期汇总"])
PATH = "/fund-periods"
FlowKey = Annotated[str, Query(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")]
Triage = Literal["all", "missing", "differences", "open", "history"]


class QueueIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    store_id: UUID
    day: date
    restart: bool = False


def period_view(period, store_name):
    now = utc_now()
    phase = "running" if period.lease_until and period.lease_until > now else (
        "retrying" if period.last_error else "queued" if period.due_at is not None else "published"
    )
    return {
        "id": period.id, "store_id": period.store_id, "store_name": store_name, "shop_appid": period.shop_appid,
        "day": period.day, "phase": phase, "published_at": period.published_at, "next_page": period.next_page,
        "error": period.last_error, "due_at": period.due_at,
    }


def periods(db, store_id, from_day, to_day, limit, offset, merchant_id=None):
    query = scoped(select(Period, Store.name).join(Store, Store.id == Period.store_id), merchant_id)
    if store_id:
        query = query.where(Period.store_id == store_id)
    if from_day:
        query = query.where(Period.day >= from_day)
    if to_day:
        query = query.where(Period.day <= to_day)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.execute(query.order_by(Period.day.desc(), Period.id).limit(limit).offset(offset))
    return {"items": [period_view(period, name) for period, name in rows], "total": total,
            "worker_heartbeat": worker_heartbeats().get("settlement")}


class PeriodFilters:
    def __init__(self, store_id: UUID | None = None, from_day: date | None = None, to_day: date | None = None,
                 limit: Limit = 20, offset: Offset = 0):
        if from_day and to_day and from_day > to_day:
            raise HTTPException(422, "起始账期应早于结束账期")
        self.values = store_id, from_day, to_day, limit, offset


Filters = Annotated[PeriodFilters, Depends()]


def target(db, period_id, merchant_id=None):
    row = db.execute(scoped(select(Period, Store.name).join(Store, Store.id == Period.store_id), merchant_id)
                     .where(Period.id == period_id)).one_or_none()
    if row is None:
        raise HTTPException(404, "微信小店账期不存在")
    return row


def flow_view(flow, case):
    result = {
        "flow_id": flow.flow_id if flow else case.flow_id, "outcome": (
            ("pending_check" if flow.dirty else flow.outcome) if flow else case.outcome
        ),
        "case_status": case.status if case else None, "kind": flow.kind if flow else None,
        "direction": flow.direction if flow else None, "cents": flow.cents if flow else None,
        "booked_at": flow.booked_at if flow else None, "order_id": flow.resolved_order if flow else None,
        "order_snapshot_id": flow.order_snapshot_id if flow else None, "order_refs": flow.order_refs if flow else [],
        "refund_refs": flow.refund_refs if flow else [],
        "can_repair": bool(flow and not flow.dirty and (
            (flow.outcome == "missing_order" and flow.resolved_order)
            or (flow.outcome == "missing_refund" and 0 < len(flow.refund_refs) <= PAGE_SIZE)
        )),
    }
    return result


def detail(db, period_id, triage, limit, offset, merchant_id=None):
    period, name = target(db, period_id, merchant_id)
    if period.published_generation is None:
        return {**period_view(period, name), "summary": None, "items": [], "total": 0}
    scope = (Flow.period_id == period.id, Flow.generation == period.published_generation)
    items, pending, missing, matched, excluded = db.execute(select(
        func.count(), func.count().filter(Flow.dirty.is_(True) | Flow.outcome.in_(("pending_check", "pending_source"))),
        func.count().filter(Flow.dirty.is_(False), Flow.outcome.in_(("missing_order", "missing_refund"))),
        func.count().filter(Flow.dirty.is_(False), Flow.outcome == "matched"),
        func.count().filter(Flow.issue.in_(("detail_missing", "outside_day"))),
    ).where(*scope)).one()
    totals = db.execute(select(Flow.kind, Flow.direction, func.sum(Flow.cents), func.count()).where(
        *scope, Flow.cents.is_not(None), Flow.issue.is_distinct_from("outside_day"),
    ).group_by(Flow.kind, Flow.direction).order_by(Flow.kind, Flow.direction)).all()
    active = db.scalar(select(func.count()).select_from(Case).where(Case.period_id == period.id, Case.status.in_(ACTIVE_CASES)))
    match_case = and_(Case.period_id == Flow.period_id, Case.flow_id == Flow.flow_id)
    if triage in ("open", "history"):
        query = select(Flow, Case).select_from(Case).outerjoin(Flow, and_(match_case, *scope)).where(Case.period_id == period.id)
        if triage == "open":
            query = query.where(Case.status.in_(ACTIVE_CASES))
    else:
        query = select(Flow, Case).outerjoin(Case, match_case).where(*scope)
        if triage == "missing":
            query = query.where(Flow.dirty.is_(False), Flow.outcome.in_(("missing_order", "missing_refund")))
        elif triage == "differences":
            query = query.where(Flow.dirty.is_(False), Flow.outcome.in_(DIFFERENCES))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.execute(query.order_by(func.coalesce(Flow.flow_id, Case.flow_id)).limit(limit).offset(offset))
    return {
        **period_view(period, name), "items": [flow_view(flow, case) for flow, case in rows], "total": total,
        "summary": {"flows": items, "pending": pending, "matched": matched, "missing": missing,
                    "excluded": excluded, "open": active,
                    "totals": [{"kind": kind, "direction": direction, "cents": int(cents), "count": count}
                               for kind, direction, cents, count in totals]},
    }


def flow_detail(db, period, key, *, actor=None):
    flow = db.get(Flow, (period.id, period.published_generation, key)) if period.published_generation else None
    case = db.get(Case, (period.id, key))
    if flow is None and case is None:
        raise HTTPException(404, "账期流水不存在")
    item = flow_view(flow, case)
    audit = None
    if case and actor:
        owner = db.scalar(select(User.nickname).where(User.id == case.owner_id)) if case.owner_id else None
        audit = {"revision": case.revision, "evidence_hash": case.evidence_hash, "owner": owner,
                 "history": period_history(db, period.id, key, 10, 0),
                 "actions": case_actions(case, actor) if flow and not flow.dirty else []}
    return {**item, "audit": audit}


@router.get(MERCHANT + PATH)
def merchant_periods(db: Db, auth: MerchantAuth, filters: Filters):
    return periods(db, *filters.values, merchant_id=auth.merchant.id)


@router.get(PLATFORM + PATH)
def platform_periods(db: Db, admin: Admin, filters: Filters):
    return periods(db, *filters.values)


def queue(db, payload):
    if payload.day.year < 1970 or payload.day == date.max:
        raise HTTPException(422, "请选择有效账期")
    period = queue_day(db, payload.store_id, payload.day, restart=payload.restart)
    return period_view(period, db.scalar(select(Store.name).where(Store.id == period.store_id)))


@router.post(MERCHANT + PATH, status_code=202)
def merchant_queue(payload: QueueIn, db: Db, auth: MerchantAuth):
    authorize_store(db, payload.store_id, auth.merchant.id)
    return queue(db, payload)


@router.post(PLATFORM + PATH, status_code=202)
def platform_queue(payload: QueueIn, db: Db, admin: Admin):
    return queue(db, payload)


@router.get(MERCHANT + PATH + "/{period_id}")
def merchant_detail(period_id: UUID, db: Db, auth: MerchantAuth, triage: Triage = "all", limit: Limit = 20, offset: Offset = 0):
    return detail(db, period_id, triage, limit, offset, auth.merchant.id)


@router.get(PLATFORM + PATH + "/{period_id}")
def platform_detail(period_id: UUID, db: Db, admin: Admin, triage: Triage = "all", limit: Limit = 20, offset: Offset = 0):
    return detail(db, period_id, triage, limit, offset)


@router.get(MERCHANT + PATH + "/{period_id}/flow")
def merchant_flow(period_id: UUID, flow_id: FlowKey, db: Db, auth: MerchantAuth):
    period, _ = target(db, period_id, auth.merchant.id)
    return flow_detail(db, period, flow_id)


@router.get(PLATFORM + PATH + "/{period_id}/flow")
def platform_flow(period_id: UUID, flow_id: FlowKey, db: Db, admin: Admin):
    period, _ = target(db, period_id)
    return flow_detail(db, period, flow_id, actor=admin.id)


def repair(db, period_id, key, merchant_id=None, actor=None):
    period, _ = target(db, period_id, merchant_id)
    flow = db.get(Flow, (period.id, period.published_generation, key)) if period.published_generation else None
    if flow is None:
        raise HTTPException(404, "账期流水不存在")
    repair_sources(db, period, flow)
    period, _ = target(db, period_id, merchant_id)
    return flow_detail(db, period, key, actor=actor)


@router.post(MERCHANT + PATH + "/{period_id}/repair")
def merchant_repair(period_id: UUID, flow_id: FlowKey, db: Db, auth: MerchantAuth):
    return repair(db, period_id, flow_id, merchant_id=auth.merchant.id)


@router.post(PLATFORM + PATH + "/{period_id}/repair")
def platform_repair(period_id: UUID, flow_id: FlowKey, db: Db, admin: Admin):
    return repair(db, period_id, flow_id, actor=admin.id)


@router.get(PLATFORM + PATH + "/{period_id}/review")
def platform_history(period_id: UUID, flow_id: FlowKey, db: Db, admin: Admin, limit: Limit = 20, offset: Offset = 0):
    target(db, period_id)
    return {"items": period_history(db, period_id, flow_id, limit, offset)}


@router.post(PLATFORM + PATH + "/{period_id}/review")
def platform_review(period_id: UUID, flow_id: FlowKey, payload: ReviewIn, db: Db, admin: Admin):
    actor = admin.id
    period, _ = target(db, period_id)
    lock_store(db, period.store_id)
    db.refresh(period)
    case = db.get(Case, (period.id, flow_id))
    flow = db.get(Flow, (period.id, period.published_generation, flow_id)) if period.published_generation else None
    if case is None or flow is None or flow.dirty:
        raise HTTPException(409, "流水核对结果尚未更新，请稍后重试")
    record_period_review(db, case, actor, payload.revision, payload.evidence_hash, payload.action, payload.note or None, utc_now())
    return flow_detail(db, period, flow_id, actor=actor)

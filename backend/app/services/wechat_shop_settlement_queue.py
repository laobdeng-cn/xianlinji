"""Durable per-order work for the read-only WeChat Shop settlement worker."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from uuid import UUID, uuid4

from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.wechat_shop_trade import WechatShopOrder, WechatShopSettlement, WechatShopSettlementJob
from app.services.wechat_time import SHANGHAI

JOB = WechatShopSettlementJob
ORDER = WechatShopOrder
LEASE_FOR = timedelta(minutes=5)
FOLLOW_UP_FOR = timedelta(days=30)
SETTLEMENT_STREAM = "settlement"


def statement_publication(moment: datetime) -> datetime:
    day = moment.astimezone(SHANGHAI).date() + timedelta(days=1)
    return datetime.combine(day, time(16), tzinfo=SHANGHAI)


def next_publication(now: datetime) -> datetime:
    local = now.astimezone(SHANGHAI)
    today = datetime.combine(local.date(), time(16), tzinfo=SHANGHAI)
    return today if local < today else today + timedelta(days=1)


def paid_range(begin: date, end: date) -> tuple[datetime, datetime]:
    return datetime.combine(begin, time(), tzinfo=SHANGHAI), datetime.combine(end + timedelta(days=1), time(), tzinfo=SHANGHAI)


def enqueue_order(db: Session, order: WechatShopOrder, now: datetime, *, only_if_later: bool = False) -> None:
    if not order.cash_paid:
        return
    due = max(now, statement_publication(order.paid_at or order.wechat_created_at))
    query = insert(JOB).values(order_snapshot_id=order.id, due_at=due, request_version=uuid4())
    expedite = and_(JOB.last_error.is_(None), or_(JOB.lease_until.is_(None), JOB.lease_until <= now),
                    or_(JOB.due_at.is_(None), JOB.due_at > due)) if only_if_later else None
    db.execute(query.on_conflict_do_update(index_elements=[JOB.order_snapshot_id], set_={
        "due_at": func.least(JOB.due_at, query.excluded.due_at),
        "request_version": query.excluded.request_version, "consecutive_failures": 0, "last_error": None,
    }, where=expedite))


def enqueue_backfill(db: Session, store_id: UUID, appid: str, begin: date, end: date, now: datetime) -> dict:
    start, stop = paid_range(begin, end)
    paid = func.coalesce(ORDER.paid_at, ORDER.wechat_created_at)
    first_statement = func.timezone("Asia/Shanghai", func.date_trunc("day", func.timezone("Asia/Shanghai", paid))
                                    + timedelta(days=1, hours=16))
    filters = (ORDER.store_id == store_id, ORDER.shop_appid == appid, ORDER.cash_paid.is_(True), paid >= start, paid < stop)
    query = insert(JOB).from_select(["order_snapshot_id", "due_at", "request_version"],
                                  select(ORDER.id, func.greatest(now, first_statement), func.gen_random_uuid()).where(*filters))
    due_updates = query.on_conflict_do_update(index_elements=[JOB.order_snapshot_id], set_={
        "due_at": query.excluded.due_at, "request_version": query.excluded.request_version,
        "consecutive_failures": 0, "last_error": None,
    }, where=and_(
        or_(JOB.lease_until.is_(None), JOB.lease_until <= now),
        or_(JOB.due_at.is_(None), JOB.due_at > query.excluded.due_at),
    )).returning(JOB.order_snapshot_id).cte("queued_settlements")
    queued = db.scalar(select(func.count()).select_from(due_updates))
    eligible = db.scalar(select(func.count()).select_from(ORDER).where(*filters))
    db.commit()
    return {"eligible": eligible, "queued": queued}


@dataclass(frozen=True)
class SettlementClaim:
    order_id: UUID
    lease: UUID
    version: UUID


def claim_next(db: Session, store_id: UUID, appid: str, now: datetime) -> SettlementClaim | None:
    scope = (ORDER.store_id == store_id, ORDER.shop_appid == appid, ORDER.cash_paid.is_(True))
    cooldown = db.scalar(select(JOB.order_snapshot_id).join(ORDER, ORDER.id == JOB.order_snapshot_id).where(
        *scope, JOB.last_error.in_(("authorization", "rate_limited")), JOB.due_at > now,
    ).limit(1))
    if cooldown:
        return None
    job = db.scalar(select(JOB).join(ORDER, ORDER.id == JOB.order_snapshot_id).where(
        *scope, JOB.due_at <= now, or_(JOB.lease_until.is_(None), JOB.lease_until <= now),
    ).order_by(JOB.due_at, JOB.order_snapshot_id).with_for_update(of=JOB, skip_locked=True).limit(1))
    if job is None:
        return None
    job.lease, job.lease_until = uuid4(), now + LEASE_FOR
    result = SettlementClaim(job.order_snapshot_id, job.lease, job.request_version)
    db.commit()
    return result


def claimed_job(db: Session, claim: SettlementClaim) -> WechatShopSettlementJob | None:
    job = db.get(JOB, claim.order_id, populate_existing=True, with_for_update=True)
    return job if job and job.lease == claim.lease else None


def follow_up(report: WechatShopSettlement, order: WechatShopOrder, now: datetime) -> datetime | None:
    next_day = next_publication(now)
    if report.status in ("awaiting_statement", "pending_settlement", "partial_settlement"):
        return next_day
    evidence = report.evidence
    recent = max(moment for moment in (
        order.paid_at or order.wechat_created_at, order.wechat_updated_at,
        *(datetime.fromisoformat(evidence[key]) for key in ("settled_at", "refund_revision") if evidence.get(key)),
    ))
    end = recent + FOLLOW_UP_FOR
    if report.status in ("matched", "no_settlement"):
        return min(next_day + timedelta(days=6), end) if end > next_day else None
    return next_day if next_day <= end else None


def finish_job(job: WechatShopSettlementJob, claim: SettlementClaim, due_at: datetime | None, *, error: str | None = None) -> None:
    if job.request_version == claim.version:
        job.due_at = due_at
        job.consecutive_failures = job.consecutive_failures + 1 if error else 0
        job.last_error = error
    job.lease = job.lease_until = None

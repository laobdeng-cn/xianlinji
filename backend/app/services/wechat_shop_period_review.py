"""Audit flow-level differences using the platform settlement review actions."""

from hashlib import sha256
from json import dumps

from fastapi import HTTPException
from sqlalchemy import select

from app.models.user import User
from app.models.wechat_shop_period import WechatShopPeriodCase as Case, WechatShopPeriodEvent as Event
from app.services.wechat_shop_settlement_review import review_actions

DIFFERENCES = (
    "missing_order", "missing_refund", "unassigned", "detail_missing", "outside_day", "amount_difference", "check_incomplete",
)
ACTIVE_CASES = ("unhandled", "reviewing", "reopened", "waiting")


def fingerprint(flow, outcome, order_id=None, facts=None):
    booked = flow.booked_at.isoformat() if flow.booked_at else None
    evidence = [outcome, flow.kind, flow.direction, flow.cents, booked, flow.order_refs, flow.refund_refs, order_id, facts]
    return sha256(dumps(evidence, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def append_event(db, case, action, now, *, actor=None, note=None):
    case.revision += 1
    case.updated_at = now
    db.add(Event(period_id=case.period_id, flow_id=case.flow_id, revision=case.revision, action=action,
                 outcome=case.outcome, note=note, actor_id=actor, created_at=now, evidence_hash=case.evidence_hash))


def track_case(db, flow, outcome, signature, now):
    case = db.get(Case, (flow.period_id, flow.flow_id))
    if case is None:
        if outcome not in DIFFERENCES:
            return
        case = Case(period_id=flow.period_id, flow_id=flow.flow_id, status="unhandled", revision=0, outcome=outcome,
                    evidence_hash=signature, updated_at=now)
        db.add(case)
        db.flush()
        append_event(db, case, "detected", now)
        return
    if case.evidence_hash == signature:
        return
    case.outcome, case.evidence_hash = outcome, signature
    if outcome in ("matched", "other", "withdrawn"):
        case.status, case.owner_id = "resolved", None
        append_event(db, case, "resolved", now)
    elif outcome in DIFFERENCES:
        case.status, case.owner_id = "reopened", None
        append_event(db, case, "reopen", now)
    else:
        case.status, case.owner_id = "waiting", None
        append_event(db, case, "recheck", now)


def case_actions(case, actor):
    if case is None or case.outcome not in DIFFERENCES:
        return []
    return review_actions(case.status, case.owner_id, actor, case.outcome)


def record_period_review(db, case, actor, revision, signature, action, note, now):
    if case.revision != revision or case.evidence_hash != signature:
        raise HTTPException(409, "证据或复核进度已更新，请刷新后重试")
    if action not in case_actions(case, actor):
        raise HTTPException(409, "当前复核状态或领取人已变化")
    if action == "claim":
        case.status, case.owner_id = "reviewing", actor
    elif action == "close":
        case.status = "closed"
    append_event(db, case, action, now, actor=actor, note=note)
    db.commit()


def period_history(db, period_id, flow_id, limit, offset):
    rows = db.execute(select(Event, User.nickname).outerjoin(User, User.id == Event.actor_id).where(
        Event.period_id == period_id, Event.flow_id == flow_id,
    ).order_by(Event.revision.desc()).limit(limit).offset(offset))
    return [{"revision": event.revision, "outcome": event.outcome, "action": event.action, "note": event.note,
             "actor_name": name, "created_at": event.created_at} for event, name in rows]

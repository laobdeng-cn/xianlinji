"""Track platform decisions against the specific financial evidence reviewed."""

import hashlib
import json
from datetime import datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import User
from app.models.wechat_shop_trade import WechatShopSettlement, WechatShopSettlementReview, WechatShopSettlementReviewEvent

DIFFERENCE_STATUSES = ("amount_mismatch", "missing_funds", "missing_order_flow", "incomplete")
OPEN_STATES = ("unhandled", "reviewing", "reopened")
REVIEW = WechatShopSettlementReview
EVENT = WechatShopSettlementReviewEvent


def evidence_hash(outcome: str, evidence: dict) -> str:
    facts = {key: evidence.get(key) for key in (
        "amounts", "order_state", "settled_at", "synced_refund_cents", "checks", "issues", "skipped_flows", "flows",
    )}
    facts["refunds"] = evidence.get("refund_facts", [])
    facts["paid"] = evidence.get("synced_paid_cents")
    return hashlib.sha256(json.dumps([outcome, facts], sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def review_state(outcome: str | None, review: REVIEW | None) -> str:
    if review:
        return review.status
    return "unhandled" if outcome in DIFFERENCE_STATUSES else "none"


def review_actions(state: str, owner: UUID | None, actor: UUID, outcome: str) -> list[str]:
    if state in ("unhandled", "reopened") or (state == "reviewing" and owner is None):
        return ["claim"]
    if state == "reviewing" and owner == actor:
        return ["note", "close"] if outcome not in ("pending_settlement", "partial_settlement", "awaiting_statement") else ["note"]
    return []


def add_event(db: Session, review: REVIEW, action: str, outcome: str, now: datetime, *,
              actor: UUID | None = None, note: str | None = None) -> None:
    review.revision += 1
    review.updated_at = now
    db.add(EVENT(order_snapshot_id=review.order_snapshot_id, revision=review.revision,
                 actor_id=actor, action=action, note=note, outcome=outcome,
                 evidence_hash=review.evidence_hash, created_at=now))


def reopen_changed_review(db: Session, report: WechatShopSettlement, now: datetime) -> None:
    review = db.get(REVIEW, report.order_snapshot_id)
    if review is None:
        return
    fingerprint = evidence_hash(report.status, report.evidence)
    if fingerprint != review.evidence_hash:
        review.status, review.owner_id, review.evidence_hash = "reopened", None, fingerprint
        add_event(db, review, "reopen", report.status, now, note="核对证据发生变化")


def record_decision(db: Session, report: WechatShopSettlement, actor: UUID, revision: int, fingerprint: str,
                    action: str, note: str | None, now: datetime) -> None:
    review = db.get(REVIEW, report.order_snapshot_id)
    current = evidence_hash(report.status, report.evidence)
    if current != fingerprint or revision != (review.revision if review else 0):
        raise HTTPException(409, "核对证据或复核进度已更新，请刷新详情后重试")
    state = review_state(report.status, review)
    if action not in review_actions(state, review.owner_id if review else None, actor, report.status):
        raise HTTPException(409, "当前复核状态或领取人已变化，请刷新详情")
    if review is None:
        review = REVIEW(order_snapshot_id=report.order_snapshot_id, revision=0, evidence_hash=current, updated_at=now)
        db.add(review)
    if action == "claim":
        review.status, review.owner_id = "reviewing", actor
    elif action == "close":
        review.status = "closed"
    db.flush()
    add_event(db, review, action, report.status, now, actor=actor, note=note)
    db.commit()


def review_history(db: Session, order_id: UUID, limit: int, offset: int) -> list[dict]:
    rows = db.execute(select(EVENT, User.nickname).outerjoin(User, User.id == EVENT.actor_id)
                      .where(EVENT.order_snapshot_id == order_id)
                      .order_by(EVENT.revision.desc()).limit(limit).offset(offset))
    return [{"revision": event.revision, "action": event.action, "note": event.note, "outcome": event.outcome,
             "actor_name": name, "created_at": event.created_at} for event, name in rows]

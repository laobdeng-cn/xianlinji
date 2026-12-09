"""Audit manual reconciliation without changing payments or refunds."""

import hashlib
import json
from collections.abc import Iterable

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.models.user import User
from app.models.wechat_trade_bill import WechatTradeBill, WechatTradeBillReviewEvent


def lock_bill_day(db: Session, merchant_no: str, appid: str, bill_date) -> None:
    # Serialize new imports and review writes for the same statement day.
    key = f"wechat-bill:{merchant_no}:{appid}:{bill_date}"
    db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(key, 0))))


def latest_bill_id(db: Session, bill: WechatTradeBill):
    model = type(bill)
    return db.scalar(select(model.id).where(
        model.merchant_no == bill.merchant_no, model.appid == bill.appid, model.bill_date == bill.bill_date,
    ).order_by(model.created_at.desc(), model.id.desc()).limit(1))


def event_scope(bill: WechatTradeBill, event=WechatTradeBillReviewEvent):
    return (event.merchant_no == bill.merchant_no, event.appid == bill.appid, event.bill_date == bill.bill_date)


def evidence_hash(row: dict) -> str:
    # Row numbering, operator notes, and local fallback times do not change the financial evidence.
    facts = {field: row[field] for field in (
        "source", "record_key", "wechat_time", "trade_number", "transaction_id", "refund_number", "refund_id",
        "refund_state", "cents", "local_transaction_id", "local_refund_id", "local_cents", "outcome", "issues",
    )}
    if row["source"] == "bill":
        facts["trade_time"] = row["trade_time"]
    return hashlib.sha256(json.dumps(facts, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def event_view(event: WechatTradeBillReviewEvent, actor_name: str) -> dict:
    return {
        "revision": event.revision, "bill_id": event.bill_id, "actor_id": event.actor_id, "actor_name": actor_name,
        "action": event.action, "note": event.note, "created_at": event.created_at,
        "outcome": event.snapshot["outcome"], "issues": event.snapshot["issues"],
    }


def audit_events(db: Session, bill: WechatTradeBill, key: str, limit: int, offset: int, *, event=WechatTradeBillReviewEvent) -> list[dict]:
    rows = db.execute(select(event, User.nickname).join(User, User.id == event.actor_id)
                      .where(*event_scope(bill, event), event.record_key == key)
                      .order_by(event.revision.desc()).limit(limit).offset(offset))
    return [event_view(row, actor_name) for row, actor_name in rows]


def review_summary(row: dict, event: WechatTradeBillReviewEvent | None, actor_name: str | None, fingerprint: str) -> dict:
    if event is None:
        status = "none" if row["outcome"] in ("matched", "other") else "unhandled"
    elif event.action in ("start", "reopen"):
        status = "reviewing"
    elif event.evidence_hash != fingerprint:
        status = "reopened"
    else:
        status = "resolved" if event.action == "close" else "accepted"
    actions: list[str] = []
    if status == "unhandled":
        actions = ["start"]
    elif status in ("reviewing", "reopened"):
        actions = ["start", "close"] if row["outcome"] == "matched" else ["start", "accept"]
    elif status in ("resolved", "accepted"):
        actions = ["reopen"]
    return {
        "status": status, "revision": event.revision if event else 0, "evidence_hash": fingerprint,
        "actor_name": actor_name, "updated_at": event.created_at if event else None, "actions": actions,
    }


def reviewed_rows(db: Session, bill: WechatTradeBill, results: Iterable[dict], *,
                  event=WechatTradeBillReviewEvent, fingerprint=evidence_hash) -> list[dict]:
    revisions = (select(event.record_key, func.max(event.revision).label("revision"))
                 .where(*event_scope(bill, event)).group_by(event.record_key).subquery())
    latest = {row.record_key: (row, nickname) for row, nickname in db.execute(
        select(event, User.nickname).join(User, User.id == event.actor_id)
        .join(revisions, and_(revisions.c.record_key == event.record_key, revisions.c.revision == event.revision))
        .where(*event_scope(bill, event)).order_by(event.record_key),
    )}
    rows = []
    for result in results:
        current, name = latest.pop(result["record_key"], (None, None))
        rows.append({**result, "review": review_summary(result, current, name, fingerprint(result))})
    # Keep the audit addressable when a corrected file drops the original row.
    for current, name in latest.values():
        result = {**current.snapshot, "source": "history", "line": None, "missing": False, "outcome": "pending",
                  "issues": ["当前核对未再列出这笔记录，请核查原交易和账单来源"]}
        rows.append({**result, "review": review_summary(result, current, name, fingerprint(result))})
    return rows


def needs_attention(row: dict) -> bool:
    return row["review"]["status"] in ("unhandled", "reviewing", "reopened")

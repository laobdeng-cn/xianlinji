"""Strict state machine for refund provider evidence.

Only verified WeChat Pay query responses or signed/decrypted refund callbacks
can set refund state to 'succeeded'. No UI or merchant approval has that power.
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.order import ConsumerOrder
from app.models.refund import RefundEvent, RefundRecord

PROVIDER_STATES = {"PROCESSING": "processing", "SUCCESS": "succeeded",
                   "CLOSED": "closed", "ABNORMAL": "abnormal"}
TERMINAL_STATES = {"succeeded", "closed"}


def refund_snapshot(db: Session, row: RefundRecord | None) -> dict | None:
    if row is None:
        return None
    events = db.scalars(select(RefundEvent).where(
        RefundEvent.refund_id == row.id,
    ).order_by(RefundEvent.created_at, RefundEvent.id)).all()
    return {
        "id": row.id, "out_refund_no": row.out_refund_no,
        "amount": f"{row.refund_cents / 100:.2f}",
        "status": row.state, "exception_code": row.exception_code,
        "requested_at": row.requested_at,
        "verified_at": row.verified_at,
        "events": [{"id": e.id, "source": e.source, "action": e.action,
                    "created_at": e.created_at} for e in events],
        "funds_settled": row.state == "succeeded",
    }


def add_refund_event(db: Session, row: RefundRecord, source: str, action: str,
                     actor: uuid.UUID | None = None,
                     event_id: str | None = None, note: str | None = None) -> None:
    db.add(RefundEvent(
        refund_id=row.id, source=source, action=action, actor_user_id=actor,
        provider_event_id=event_id, note=note,
    ))


def apply_refund_evidence(db: Session, record: RefundRecord, order: ConsumerOrder,
                          data: dict, *, source: str, actor: uuid.UUID | None = None,
                          event_id: str | None = None, mchid: str | None = None) -> bool:
    """Caller MUST lock parent order and refund record, in that order.

    Validated response data is trusted ONLY when it came from the verified
    WechatPay HTTPS method or the AES-GCM signed refund callback.
    """
    if not isinstance(data, dict):
        return False
    state = data.get("refund_status" if source == "callback" else "status")
    amount = data.get("amount")
    if (state not in PROVIDER_STATES
            or data.get("out_refund_no") != record.out_refund_no
            or data.get("transaction_id") != record.original_transaction_id
            or data.get("out_trade_no") != order.id.hex
            or not isinstance(amount, dict)
            or type(amount.get("refund")) is not int or amount["refund"] != record.refund_cents
            or type(amount.get("total")) is not int or amount["total"] != record.total_cents
            or amount.get("currency") != "CNY"
            or (mchid is not None and data.get("mchid") != mchid)):
        record.exception_code = "refund_provider_payload_mismatch"
        add_refund_event(db, record, source, "verification_required", actor, event_id,
                         note="provider_identity_or_amount_mismatch")
        return False
    wx_refund_id = data.get("refund_id")
    if not isinstance(wx_refund_id, str) or not 6 <= len(wx_refund_id) <= 64:
        record.exception_code = "refund_id_missing"
        add_refund_event(db, record, source, "verification_required", actor, event_id)
        return False
    if record.wx_refund_id and record.wx_refund_id != wx_refund_id:
        record.exception_code = "refund_id_conflict"
        add_refund_event(db, record, source, "verification_required", actor, event_id)
        return False
    target = PROVIDER_STATES[state]
    if record.state in TERMINAL_STATES and record.state != target:
        record.exception_code = "refund_terminal_state_conflict"
        add_refund_event(db, record, source, "verification_required", actor, event_id)
        return False
    if (source == "query" and record.state == target
            and record.wx_refund_id == wx_refund_id
            and record.exception_code is None):
        # Polling the same verified status must not inflate the audit trail.
        # Provider callback event IDs are still logged individually.
        return True
    record.wx_refund_id = wx_refund_id
    record.state = target
    if target == "succeeded":
        record.verified_at = record.verified_at or datetime.now(timezone.utc)
    record.exception_code = None
    add_refund_event(db, record, source, target, actor, event_id)
    return True

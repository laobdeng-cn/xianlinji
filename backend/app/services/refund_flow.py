"""Strict state machine for refund provider evidence.

Only verified WeChat Pay query responses or signed/decrypted refund callbacks
can set refund state to 'succeeded'. No UI or merchant approval has that power.
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.after_sales import AfterSaleRequest
from app.models.order import ConsumerOrder, MerchantOrder
from app.models.refund import RefundEvent, RefundRecord
from app.services.after_sales import (
    record_total_refund_cents,
    record_wallet_refund_cents,
    record_wechat_refund_cents,
)
from app.services.affiliate import reverse_refunded_commission
from app.services.affiliate_settlement import lock_child_promoters
from app.services.consumer_points import reconcile_refund_points
from app.services.consumer_inbox import sale_message
from app.services.shipping_reports import enqueue_shipping_report
from app.services.wallet_checkout import cash_payable_cents, restore_wallet_for_order_detailed
from app.services.wechat_time import provider_time

PROVIDER_STATES = {"PROCESSING": "processing", "SUCCESS": "succeeded",
                   "CLOSED": "closed", "ABNORMAL": "abnormal"}
TERMINAL_STATES = {"succeeded", "closed"}


def refund_snapshot(db: Session, row: RefundRecord | None) -> dict | None:
    if row is None:
        return None
    events = db.scalars(select(RefundEvent).where(
        RefundEvent.refund_id == row.id,
    ).order_by(RefundEvent.created_at, RefundEvent.id)).all()
    total_cents = record_total_refund_cents(row)
    wx_cents = record_wechat_refund_cents(row)
    wal_cents = record_wallet_refund_cents(row)
    wal_principal = int(row.wallet_principal_refund_cents or 0)
    wal_bonus = int(row.wallet_bonus_refund_cents or 0)
    return {
        "id": row.id, "out_refund_no": row.out_refund_no,
        "amount": f"{total_cents / 100:.2f}",
        "total_refund_cents": total_cents,
        "wechat_refund_cents": wx_cents,
        "wallet_refund_cents": wal_cents,
        "wallet_principal_refund_cents": wal_principal,
        "wallet_bonus_refund_cents": wal_bonus,
        "wechat_refund_amount": f"{wx_cents / 100:.2f}",
        "wallet_refund_amount": f"{wal_cents / 100:.2f}",
        "wallet_principal_refund_amount": f"{wal_principal / 100:.2f}",
        "wallet_bonus_refund_amount": f"{wal_bonus / 100:.2f}",
        "wallet_split_needs_reconciliation": bool(wal_cents > 0 and (wal_principal + wal_bonus) != wal_cents),
        "status": row.state, "exception_code": row.exception_code,
        "requested_at": row.requested_at,
        "wechat_accepted_at": row.wx_accepted_at,
        "verified_at": row.verified_at,
        "events": [{"id": e.id, "source": e.source, "action": e.action,
                    "created_at": e.created_at} for e in events],
        "funds_settled": row.state == "succeeded" and row.verified_at is not None,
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
    claim = db.get(AfterSaleRequest, record.after_sale_request_id)
    child = db.get(MerchantOrder, claim.merchant_order_id) if claim else None
    claim_cents = int(claim.requested_amount * 100) if claim is not None else -1
    wallet_part = claim_cents - record.refund_cents if claim is not None else -1
    wallet_rem = int(order.wallet_applied_cents or 0) - int(order.wallet_refunded_cents or 0)
    expected_wx_total = cash_payable_cents(order)
    if (not isinstance(state, str) or state not in PROVIDER_STATES
            or order.status != "paid" or not order.paid_at
            or record.consumer_order_id != order.id or child is None or child.consumer_order_id != order.id
            or record.original_transaction_id != order.wx_transaction_id
            or record.total_cents != expected_wx_total
            or wallet_part < 0
            or (record.verified_at is None and wallet_part > wallet_rem)
            or claim.requested_amount > child.charge_amount
            or data.get("out_refund_no") != record.out_refund_no
            or data.get("transaction_id") != record.original_transaction_id
            or data.get("out_trade_no") != order.id.hex
            or not isinstance(amount, dict)
            or type(amount.get("refund")) is not int or amount["refund"] != record.refund_cents
            or type(amount.get("total")) is not int or amount["total"] != record.total_cents
            # The JSAPI refund callback has no currency field. The matched original
            # payment and submitted refund have already been validated as CNY.
            or amount.get("currency", "CNY" if source == "callback" else None) != "CNY"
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
    if source == "query" and record.wx_accepted_at is None:
        record.wx_accepted_at = provider_time(data.get("create_time"))
    if (source == "query" and record.state == target
            and record.wx_refund_id == wx_refund_id
            and (target != "succeeded" or record.verified_at is not None)
            and record.exception_code is None):
        # Polling the same verified status must not inflate the audit trail.
        # Provider callback event IDs are still logged individually.
        return True
    record.wx_refund_id = wx_refund_id
    record.wechat_refund_cents = record.refund_cents
    record.wallet_refund_cents = wallet_part
    record.state = target
    if target == "succeeded" and record.verified_at is None:
        record.verified_at = datetime.now(timezone.utc)
        if wallet_part > 0:
            _, principal_restored, bonus_restored = restore_wallet_for_order_detailed(
                db,
                order,
                wallet_part,
                note=f"混合支付售后退回储值余额 #{claim.id.hex[:8].upper()}",
                reference_id=str(claim.id),
            )
            record.wallet_principal_refund_cents = principal_restored
            record.wallet_bonus_refund_cents = bonus_restored
        else:
            record.wallet_principal_refund_cents = 0
            record.wallet_bonus_refund_cents = 0
        lock_child_promoters(db, claim.merchant_order_id)
        reverse_refunded_commission(db, order.id, record.after_sale_request_id, claim_cents)
        db.flush()
        reconcile_refund_points(db, order, claim)
        if wallet_part > 0:
            sale_message(
                db, order, claim, "settled", "退款已完成",
                f"微信已确认退款 ¥{record.refund_cents / 100:.2f}，另 ¥{wallet_part / 100:.2f} 已原路退回储值钱包。",
            )
        else:
            sale_message(db, order, claim, "settled", "退款已完成", f"支付渠道已确认退款 ¥{claim.requested_amount}。")
        enqueue_shipping_report(db, order)
    record.exception_code = None
    add_refund_event(db, record, source, target, actor, event_id)
    return True

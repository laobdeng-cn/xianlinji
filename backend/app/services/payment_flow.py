"""Order payment state changes. Every caller must lock the parent order row first."""
import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.order import ConsumerOrder, MerchantOrder
from app.models.payment_notification import PaymentNotification
from app.models.user import User


def amount_cents(amount: Decimal) -> int:
    cents = amount * Decimal("100")
    if cents != cents.to_integral_value() or cents < 1:
        raise ValueError("订单金额无效，无法发起微信支付")
    return int(cents)


def paid_payload_reason(db: Session, order: ConsumerOrder, data: dict, *, merchant_id: str, appid: str) -> str | None:
    if data.get("trade_state") != "SUCCESS":
        return "trade_state_not_success"
    if data.get("out_trade_no") != order.id.hex:
        return "trade_number_mismatch"
    if data.get("appid") != appid or data.get("mchid") != merchant_id:
        return "merchant_or_appid_mismatch"
    transaction_id = data.get("transaction_id")
    if not isinstance(transaction_id, str) or not 6 <= len(transaction_id) <= 64:
        return "missing_transaction_id"
    amount = data.get("amount")
    if not isinstance(amount, dict) or type(amount.get("total")) is not int:
        return "invalid_payment_amount"
    if amount["total"] != amount_cents(order.total_amount) or amount.get("currency", "CNY") != "CNY":
        return "amount_mismatch"
    user = db.get(User, order.user_id)
    payer = data.get("payer")
    if not user or not user.wechat_openid or not isinstance(payer, dict) or payer.get("openid") != user.wechat_openid:
        return "openid_mismatch"
    if not order.payment_initiated_at:
        return "payment_not_initiated"
    return None


def apply_verified_payment(
    db: Session, order: ConsumerOrder, data: dict,
    *, merchant_id: str, appid: str, event_id: str | None = None,
) -> str:
    """Update after verified provider callback or signed order lookup only.

    Never ship on mismatched payment or after inventory was released.
    """
    if event_id:
        existing = db.scalar(select(PaymentNotification).where(PaymentNotification.event_id == event_id))
        if existing:
            return existing.outcome

    reason = paid_payload_reason(db, order, data, merchant_id=merchant_id, appid=appid)
    transaction_id = data.get("transaction_id") if isinstance(data.get("transaction_id"), str) else None
    if reason is None:
        if order.status == "paid":
            reason = None if order.wx_transaction_id == transaction_id else "transaction_id_conflict"
            outcome = "duplicate" if reason is None else "exception"
        elif order.status != "pending_payment":
            reason = "paid_after_order_closed"
            outcome = "exception"
        else:
            order.status = "paid"
            order.paid_at = datetime.now(timezone.utc)
            order.wx_transaction_id = transaction_id
            children = db.scalars(select(MerchantOrder).where(
                MerchantOrder.consumer_order_id == order.id
            ).order_by(MerchantOrder.id).with_for_update()).all()
            for child in children:
                child.status = "awaiting_fulfillment"
            outcome = "applied"
    else:
        outcome = "exception"

    if outcome == "exception":
        order.payment_exception = reason or "payment_anomaly"
    if event_id:
        db.add(PaymentNotification(
            event_id=event_id, consumer_order_id=order.id, outcome=outcome,
            reason=reason, transaction_id=transaction_id,
        ))
    return outcome


def log_unknown_notification(db: Session, event_id: str, reason: str, transaction_id: str | None):
    if db.scalar(select(PaymentNotification).where(PaymentNotification.event_id == event_id)):
        return
    db.add(PaymentNotification(
        event_id=event_id, outcome="exception", reason=reason,
        transaction_id=transaction_id,
    ))

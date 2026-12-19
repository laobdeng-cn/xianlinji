"""Order payment state changes. Every caller must lock the parent order row first."""
import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.models.order import ConsumerOrder, MerchantOrder
from app.services.consumer_inbox import order_message
from app.services.coupons import finish_coupon
from app.models.payment_notification import PaymentNotification
from app.models.user import User
from app.services.affiliate import accrue_order_commission
from app.services.consumer_points import record_redemption
from app.services.wallet_checkout import cash_payable_cents
from app.services.wechat_time import provider_time

TRANSIENT_EXCEPTIONS = {
    "expiry_gateway_unavailable", "expiry_query_failed",
    "expiry_provider_mismatch", "expiry_close_unconfirmed", "expiry_close_failed",
    "expiry_remote_state_unresolved",
    "payment_query_unavailable", "payment_query_failed", "payment_query_unresolved",
}


def unattempted_payment():
    return (
        ConsumerOrder.payment_initiated_at.is_(None),
        ConsumerOrder.payment_exception.is_(None),
        ~exists(select(PaymentNotification.id).where(PaymentNotification.consumer_order_id == ConsumerOrder.id)),
    )


def is_unattempted_payment(db: Session, order: ConsumerOrder) -> bool:
    return db.scalar(select(ConsumerOrder.id).where(ConsumerOrder.id == order.id, *unattempted_payment())) is not None


def requires_manual_payment_review(order: ConsumerOrder) -> bool:
    return bool(order.payment_exception and order.payment_exception not in TRANSIENT_EXCEPTIONS)


def flag_payment_exception(order: ConsumerOrder, code: str) -> None:
    if not requires_manual_payment_review(order):
        order.payment_exception = code


def matches_order(order: ConsumerOrder, gateway, remote: dict) -> bool:
    return (
        isinstance(remote, dict) and remote.get("out_trade_no") == order.id.hex
        and remote.get("mchid") == gateway.mchid and remote.get("appid") == gateway.appid
        and (not order.wx_pay_mchid or order.wx_pay_mchid == gateway.mchid)
        and (not order.wx_pay_appid or order.wx_pay_appid == gateway.appid)
    )


def amount_cents(amount: Decimal) -> int:
    cents = amount * Decimal("100")
    if cents != cents.to_integral_value() or cents < 1:
        raise ValueError("订单金额无效，无法发起微信支付")
    return int(cents)


def paid_payload_reason(db: Session, order: ConsumerOrder, data: dict, *, merchant_id: str, appid: str,
                        already_refunded: bool = False) -> str | None:
    if data.get("trade_state") != ("REFUND" if already_refunded else "SUCCESS"):
        return "trade_state_not_success"
    if data.get("out_trade_no") != order.id.hex:
        return "trade_number_mismatch"
    if data.get("appid") != appid or data.get("mchid") != merchant_id:
        return "merchant_or_appid_mismatch"
    if ((order.wx_pay_mchid and order.wx_pay_mchid != merchant_id)
            or (order.wx_pay_appid and order.wx_pay_appid != appid)):
        return "merchant_or_appid_mismatch"
    transaction_id = data.get("transaction_id")
    if not isinstance(transaction_id, str) or not 6 <= len(transaction_id) <= 64:
        return "missing_transaction_id"
    amount = data.get("amount")
    if not isinstance(amount, dict) or type(amount.get("total")) is not int:
        return "invalid_payment_amount"
    try:
        expected_cents = cash_payable_cents(order)
        if expected_cents < 1:
            return "invalid_order_amount"
    except ValueError:
        return "invalid_order_amount"
    if amount["total"] != expected_cents or amount.get("currency", "CNY") != "CNY":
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

    already_refunded = event_id is None and order.status == "paid" and data.get("trade_state") == "REFUND"
    reason = paid_payload_reason(db, order, data, merchant_id=merchant_id, appid=appid, already_refunded=already_refunded)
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
            accrue_order_commission(db, order.id)
            record_redemption(db, order)
            finish_coupon(db, order, paid=True)
            order_message(db, order, "paid", "订单支付成功", "已确认收款，商家将开始处理订单。")
            outcome = "applied"
    else:
        outcome = "exception"

    if outcome in ("applied", "duplicate"):
        order.wx_pay_mchid, order.wx_pay_appid = merchant_id, appid
        if order.payment_exception in TRANSIENT_EXCEPTIONS:
            order.payment_exception = None
        if order.wx_paid_at is None:
            order.wx_paid_at = provider_time(data.get("success_time"))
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

"""Platform-only payment exception queue and signed remote recheck.

A signed trade lookup is not a daily reconciliation statement. No operator can
set a payment to succeeded merely by submitting a decision or note.
"""
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session

from app.core.security import get_current_platform_admin
from app.db.session import get_db
from app.models.order import ConsumerOrder
from app.models.order_expiry_event import OrderExpiryEvent
from app.models.payment_investigation import PaymentInvestigation
from app.models.payment_notification import PaymentNotification
from app.models.user import User
from app.services.checkout import close_unpaid_order
from app.services.payment_flow import TRANSIENT_EXCEPTIONS, apply_verified_payment, matches_order, requires_manual_payment_review
from app.services.payment_status import QUERY_OUTCOMES
from app.services.wechatpay import GatewayError, WechatPay

router = APIRouter(prefix="/platform/payment-anomalies", tags=["平台支付异常对账"])
Db = Annotated[Session, Depends(get_db)]
Admin = Annotated[User, Depends(get_current_platform_admin)]


def result_item(order: ConsumerOrder) -> dict:
    return {
        "id": order.id,
        "status": order.status, "total_amount": order.total_amount,
        "created_at": order.created_at,
        "payment_initiated": order.payment_initiated_at is not None,
        "wechat_paid_at": order.wx_paid_at,
        "exception_code": order.payment_exception,
        # No delivery address, email, raw callback, API secrets, or openid.
    }


@router.get("")
def anomalies(db: Db, admin: Admin, limit: int = Query(default=30, ge=1, le=100), offset: int = Query(default=0, ge=0)):
    exceptions = exists(select(PaymentNotification.id).where(
        PaymentNotification.consumer_order_id == ConsumerOrder.id,
        PaymentNotification.outcome == "exception",
    ))
    where = or_(ConsumerOrder.payment_exception.is_not(None), exceptions)
    statement = select(ConsumerOrder).where(where)
    orders = db.scalars(statement.order_by(
        ConsumerOrder.created_at.desc(), ConsumerOrder.id.desc(),
    ).offset(offset).limit(limit)).all()
    total = db.scalar(select(func.count(ConsumerOrder.id)).where(where)) or 0
    unlinked = db.scalars(select(PaymentNotification).where(
        PaymentNotification.outcome == "exception",
        PaymentNotification.consumer_order_id.is_(None),
    ).order_by(PaymentNotification.created_at.desc()).limit(20)).all()
    return {
        "items": [result_item(row) for row in orders],
        "total": total,
        "unlinked_notifications": [
            {"id": e.id, "event_id": e.event_id, "reason": e.reason, "created_at": e.created_at}
            for e in unlinked
        ],
        "note": "这里展示已验签的支付异常。每日账单明细可在平台交易账单对账中查看。"
    }


@router.get("/{order_id}")
def anomaly_detail(order_id: uuid.UUID, db: Db, admin: Admin):
    order = db.get(ConsumerOrder, order_id)
    if order is None:
        raise HTTPException(404, "订单不存在")
    investigations = db.scalars(select(PaymentInvestigation).where(
        PaymentInvestigation.consumer_order_id == order_id,
    ).order_by(PaymentInvestigation.created_at, PaymentInvestigation.id)).all()
    notifications = db.scalars(select(PaymentNotification).where(
        PaymentNotification.consumer_order_id == order_id,
    ).order_by(PaymentNotification.created_at, PaymentNotification.id)).all()
    checks = db.scalars(select(OrderExpiryEvent).where(
        OrderExpiryEvent.consumer_order_id == order_id, OrderExpiryEvent.outcome.in_(QUERY_OUTCOMES),
    ).order_by(OrderExpiryEvent.created_at.desc(), OrderExpiryEvent.id.desc()).limit(20)).all()
    return {
        **result_item(order),
        "investigations": [{
            "id": e.id, "remote_state": e.remote_state,
            "result": e.result, "created_at": e.created_at,
        } for e in investigations],
        "notifications": [{
            "id": e.id, "event_id": e.event_id, "outcome": e.outcome,
            "reason": e.reason, "created_at": e.created_at,
        } for e in notifications],
        "payment_checks": [{
            "remote_state": row.remote_state, "result": row.outcome,
            "reason": row.exception_code, "created_at": row.created_at,
        } for row in checks],
    }


@router.post("/{order_id}/recheck")
def signed_recheck(order_id: uuid.UUID, db: Db, admin: Admin):
    # Verify admin permission and order existence before invoking the paid gateway.
    exists_order = db.scalar(select(ConsumerOrder.id).where(ConsumerOrder.id == order_id))
    if exists_order is None:
        raise HTTPException(404, "订单不存在")
    # Gateway requires real credentials; dev databases fail closed with 503.
    gateway = WechatPay()
    order = db.scalar(select(ConsumerOrder).where(ConsumerOrder.id == order_id).with_for_update())
    if order is None:
        raise HTTPException(404, "订单不存在")
    try:
        remote = gateway.query(order.id.hex)  # requires a verified provider response
    except GatewayError as exc:
        db.rollback()
        raise HTTPException(502, "微信支付查询失败，订单和库存保持不变") from exc
    if not matches_order(order, gateway, remote):
        db.rollback()
        raise HTTPException(502, "微信支付返回的订单号或商户号不匹配，拒绝更新")
    state = str(remote.get("trade_state", ""))[:32]
    outcome = "needs_manual_review"
    if state == "SUCCESS" or (state == "REFUND" and order.status == "paid"):
        outcome = apply_verified_payment(db, order, remote, merchant_id=gateway.mchid, appid=gateway.appid)
    elif state == "CLOSED" and order.status == "pending_payment" and order.payment_initiated_at:
        if not requires_manual_payment_review(order):
            close_unpaid_order(db, order, expired=True)
            outcome = "confirmed_closed_stock_released"
    else:
        outcome = "hold_inventory_or_no_change"
    if outcome in ("applied", "confirmed_closed_stock_released") and order.payment_exception in TRANSIENT_EXCEPTIONS:
        order.payment_exception = None
    db.add(PaymentInvestigation(
        consumer_order_id=order.id, reviewer_user_id=admin.id,
        remote_state=state or "UNKNOWN", result=outcome,
        note="signed_provider_query",
    ))
    db.commit()
    return {
        "order_id": order.id,
        "remote_state": state, "result": outcome,
        "warning": "签名查单不是账单总对账；异常订单不得自动发货或标记退款成功",
    }

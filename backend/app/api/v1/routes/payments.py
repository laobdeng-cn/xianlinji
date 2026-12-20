"""Real WeChat Pay integration; fails closed with missing merchant credentials."""
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.consumer_auth import get_current_consumer
from app.db.session import get_db
from app.models.order import ConsumerOrder
from app.models.user import User
from app.schemas.consumer import PaymentStatusRefreshOut
from app.services.checkout import snapshot
from app.services.consumer_points import lock_wallet
from app.services.coupons import check_first_payment
from app.services.payment_flow import apply_verified_payment, amount_cents, is_unattempted_payment, log_unknown_notification
from app.services.payment_status import check_pending_payment, retry_after
from app.services.private_membership import require_private_member_access
from app.services.shipping_reports import ensure_reportable_payment
from app.services.wallet_checkout import cash_payable_cents
from app.services.wechatpay import GatewayError, WechatPay, configured


router = APIRouter(tags=["微信支付"])
Db = Annotated[Session, Depends(get_db)]
Auth = Annotated[User, Depends(get_current_consumer)]


@router.get("/payments/capabilities")
def capabilities():
    # Front end must not infer payment success from this readiness flag.
    return {"wechat_pay_enabled": configured()}


@router.post("/consumer/orders/{order_id}/wechat-prepay")
def initiate_wechat_payment(order_id: uuid.UUID, db: Db, user: Auth):
    require_private_member_access(db, user, action_label="发起订单付款")
    gateway = WechatPay()
    if user.wechat_openid is None or user.wechat_openid.startswith("dev:"):
        raise HTTPException(403, "本地开发账号不能发起真实微信付款，请使用正式微信登录")
    order = db.scalar(select(ConsumerOrder).where(
        ConsumerOrder.id == order_id, ConsumerOrder.user_id == user.id,
    ).with_for_update())
    if not order:
        raise HTTPException(404, "订单不存在")
    if order.status != "pending_payment" or not is_unattempted_payment(db, order):
        raise HTTPException(409, "订单已发起过支付或状态已变化，请先进行查单/对账")
    if order.expires_at <= datetime.now(timezone.utc) + timedelta(seconds=90):
        raise HTTPException(409, "订单即将到期，请重新下单")
    lock_wallet(db, order.user_id)
    check_first_payment(db, order)
    ensure_reportable_payment(db, order.id)
    cents = cash_payable_cents(order)
    if cents < 1:
        raise HTTPException(409, "订单已由储值余额全额支付，无需发起微信付款")
    # Commit the reservation marker BEFORE network I/O. If request times out,
    # the order is held for remote reconciliation and cannot release stock.
    order.payment_initiated_at = datetime.now(timezone.utc)
    order.wx_pay_mchid, order.wx_pay_appid = gateway.mchid, gateway.appid
    db.commit()
    try:
        return gateway.prepay(order.id.hex, cents, user.wechat_openid, order.expires_at)
    except GatewayError as exc:
        raise HTTPException(502, "微信预支付结果不确定；库存已保留，需先查单后再处理") from exc


@router.post("/consumer/orders/{order_id}/payment-status/refresh", response_model=PaymentStatusRefreshOut)
def refresh_payment_status(order_id: uuid.UUID, db: Db, user: Auth):
    order = db.scalar(select(ConsumerOrder).where(
        ConsumerOrder.id == order_id, ConsumerOrder.user_id == user.id,
    ).with_for_update())
    if order is None:
        raise HTTPException(404, "订单不存在")
    cooldown = 0
    if order.status == "pending_payment" and order.payment_initiated_at is not None:
        cooldown = retry_after(db, order)
        if not cooldown:
            check_pending_payment(db, order, WechatPay)
            db.commit()
            if order.status == "pending_payment":
                cooldown = retry_after(db, order)
    return {"order": snapshot(db, order, history_limit=1), "retry_after_seconds": cooldown}


@router.post("/payments/wechat/notify", status_code=204)
async def wechat_callback(request: Request, db: Db):
    gateway = WechatPay()
    raw = await request.body()
    try:
        event_id, data = gateway.decode_callback(request.headers, raw)
    except GatewayError as exc:
        # No audit of unverified data; never trust caller-provided amounts.
        raise HTTPException(401, "微信支付通知验签或解密失败") from exc

    raw_transaction = data.get("transaction_id")
    safe_transaction = raw_transaction if isinstance(raw_transaction, str) and len(raw_transaction) <= 64 else None
    trade = data.get("out_trade_no")
    if not isinstance(trade, str) or not re.fullmatch(r"[0-9a-f]{32}", trade):
        log_unknown_notification(db, event_id, "invalid_trade_number", safe_transaction)
        db.commit()
        return Response(status_code=204)
    order_id = uuid.UUID(hex=trade)
    order = db.scalar(select(ConsumerOrder).where(ConsumerOrder.id == order_id).with_for_update())
    if not order:
        log_unknown_notification(db, event_id, "order_not_found", safe_transaction)
        db.commit()
        return Response(status_code=204)
    apply_verified_payment(db, order, data, merchant_id=gateway.mchid, appid=gateway.appid, event_id=event_id)
    db.commit()
    return Response(status_code=204)

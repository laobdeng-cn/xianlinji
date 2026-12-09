"""Signed order lookups shared by the consumer and the checkout worker."""

import logging
from collections import Counter
from datetime import datetime, timedelta, timezone
from math import ceil

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.order import ConsumerOrder
from app.models.order_expiry_event import OrderExpiryEvent
from app.services.payment_flow import (
    apply_verified_payment, flag_payment_exception, matches_order,
)
from app.services.wechatpay import GatewayError, WechatPay

log = logging.getLogger(__name__)
QUERY_INTERVAL = timedelta(seconds=60)
INITIAL_DELAY = timedelta(seconds=30)
QUERY_OUTCOMES = ("payment_query_pending", "payment_query_paid", "payment_query_held")


def last_query(order_id):
    return select(func.max(OrderExpiryEvent.created_at)).where(
        OrderExpiryEvent.consumer_order_id == order_id, OrderExpiryEvent.outcome.in_(QUERY_OUTCOMES),
    ).correlate(ConsumerOrder).scalar_subquery()


def retry_after(db: Session, order: ConsumerOrder) -> int:
    last = db.scalar(select(last_query(order.id)))
    return max(0, ceil((last + QUERY_INTERVAL - datetime.now(timezone.utc)).total_seconds())) if last else 0


def check_pending_payment(db: Session, order: ConsumerOrder, gateway_factory=WechatPay) -> str:
    """Run after locking a pending, initiated order. Only confirmed success updates payment."""
    state = "UNKNOWN"
    outcome = "held"
    code = None
    try:
        gateway = gateway_factory()
    except (GatewayError, HTTPException, OSError):
        code = "payment_query_unavailable"
    else:
        try:
            remote = gateway.query(order.id.hex)
        except (GatewayError, HTTPException, OSError):
            code = "payment_query_failed"
        else:
            if not matches_order(order, gateway, remote):
                state, code = "MISMATCH", "payment_query_provider_mismatch"
            else:
                state = str(remote.get("trade_state") or "UNKNOWN")[:32]
                if state == "SUCCESS":
                    result = apply_verified_payment(db, order, remote, merchant_id=gateway.mchid, appid=gateway.appid)
                    if result == "applied":
                        outcome = "paid"
                    else:
                        code = order.payment_exception
                elif state in ("NOTPAY", "USERPAYING", "CLOSED"):
                    # Inventory release and the signed close sequence belong to the expiry worker.
                    outcome = "pending"
                else:
                    code = "payment_query_unresolved"

    if code:
        flag_payment_exception(order, code)
    db.add(OrderExpiryEvent(consumer_order_id=order.id, remote_state=state,
                            outcome="payment_query_" + outcome, exception_code=code,
                            created_at=datetime.now(timezone.utc)))
    return outcome


def scan_pending_payments(batch_size: int, *, gateway_factory=WechatPay) -> dict[str, int]:
    stats: Counter[str] = Counter()
    seen = set()
    for _ in range(batch_size):
        try:
            with SessionLocal() as db, db.begin():
                now = datetime.now(timezone.utc)
                last = last_query(ConsumerOrder.id)
                order = db.scalar(select(ConsumerOrder).where(
                    ConsumerOrder.status == "pending_payment", ConsumerOrder.expires_at > now,
                    ConsumerOrder.payment_initiated_at <= now - INITIAL_DELAY,
                    or_(last.is_(None), last <= now - QUERY_INTERVAL), ConsumerOrder.id.not_in(seen),
                ).order_by(last.asc().nulls_first(), ConsumerOrder.expires_at, ConsumerOrder.id)
                  .limit(1).with_for_update(skip_locked=True))
                if order is None:
                    break
                seen.add(order.id)
                # Under READ COMMITTED the correlated selector may have started before
                # a concurrent query committed its audit event. Recheck under the lock.
                if retry_after(db, order):
                    continue
                result = check_pending_payment(db, order, gateway_factory)
            stats[result] += 1
        except Exception:
            stats["error"] += 1
            log.exception("Pending payment worker transaction rolled back")
    return dict(stats)

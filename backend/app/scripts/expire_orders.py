"""Check pending WeChat payments and release overdue checkout inventory safely.

Usage (from backend/, after configuring backend/.env):
    python -m app.scripts.expire_orders                 # read-only counts
    python -m app.scripts.expire_orders --apply         # one bounded pass
    python -m app.scripts.expire_orders --apply --watch # repeat every 60 seconds

Run --watch as a *separate supervised worker*, never inside the FastAPI reload
process. Multiple workers are safe: PostgreSQL SKIP LOCKED and row-level
locks serialize each order. Real payment attempts require signed WeChat queries.
"""
import argparse
import logging
import time
import uuid
from collections import Counter
from collections.abc import Callable
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models.order import ConsumerOrder
from app.models.order_expiry_event import OrderExpiryEvent
from app.services.checkout import close_unpaid_order
from app.services.payment_flow import (
    TRANSIENT_EXCEPTIONS, apply_verified_payment, flag_payment_exception, matches_order,
    requires_manual_payment_review, unattempted_payment,
)
from app.services.payment_status import scan_pending_payments
from app.services.wechatpay import GatewayError, WechatPay, configured

log = logging.getLogger("xianlinji.order_expiry")
MAX_BATCH = 200


def pending_counts() -> dict[str, int]:
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        base = (ConsumerOrder.status == "pending_payment", ConsumerOrder.expires_at <= now)
        fresh = db.scalar(select(func.count(ConsumerOrder.id)).where(
            *base, *unattempted_payment(),
        )) or 0
        initiated = db.scalar(select(func.count(ConsumerOrder.id)).where(
            *base, ConsumerOrder.payment_initiated_at.is_not(None),
        )) or 0
    return {"not_initiated": fresh, "payment_initiated": initiated}


def record(db: Session, order: ConsumerOrder, *, state: str, outcome: str, code: str | None = None) -> None:
    db.add(OrderExpiryEvent(
        consumer_order_id=order.id,
        remote_state=state[:32],
        outcome=outcome[:40],
        exception_code=code,
    ))


def resolve_initiated(db: Session, order: ConsumerOrder, gateway_factory: Callable[[], WechatPay]) -> str:
    """Caller has SELECT FOR UPDATE lock on a still-pending, overdue order.

    All provider operations use the normal WechatPay signed-request/verified-
    response client. Network ambiguity never permits stock release.
    """
    try:
        gateway = gateway_factory()
    except (HTTPException, GatewayError, OSError) as exc:
        flag_payment_exception(order, "expiry_gateway_unavailable")
        record(db, order, state="UNAVAILABLE", outcome="held", code="expiry_gateway_unavailable")
        log.warning("order=%s: payment gateway not configured/available (%s)", order.id, type(exc).__name__)
        return "held"

    def verified_query() -> dict | None:
        try:
            remote = gateway.query(order.id.hex)
        except (GatewayError, HTTPException) as exc:
            flag_payment_exception(order, "expiry_query_failed")
            record(db, order, state="UNKNOWN", outcome="held", code="expiry_query_failed")
            log.warning("order=%s: verified query failed (%s)", order.id, type(exc).__name__)
            return None
        if not matches_order(order, gateway, remote):
            flag_payment_exception(order, "expiry_provider_mismatch")
            record(db, order, state="MISMATCH", outcome="held", code="expiry_provider_mismatch")
            log.error("order=%s: verified query returned mismatched identifiers", order.id)
            return None
        return remote

    remote = verified_query()
    if remote is None:
        return "held"

    state = str(remote.get("trade_state", ""))[:32]
    if state == "SUCCESS":
        outcome = apply_verified_payment(
            db, order, remote, merchant_id=gateway.mchid, appid=gateway.appid,
        )
        if outcome == "applied":
            if order.payment_exception in TRANSIENT_EXCEPTIONS:
                order.payment_exception = None
            record(db, order, state=state, outcome="confirmed_paid")
            return "paid"
        record(db, order, state=state, outcome="held", code=order.payment_exception or "payment_validation_failed")
        return "held"

    if state == "CLOSED":
        if requires_manual_payment_review(order):
            record(db, order, state=state, outcome="held", code="preexisting_payment_exception")
            return "held"
        if close_unpaid_order(db, order, expired=True):
            if order.payment_exception in TRANSIENT_EXCEPTIONS:
                order.payment_exception = None
            record(db, order, state=state, outcome="confirmed_closed")
            return "expired"
        return "held"

    if state == "NOTPAY":
        if requires_manual_payment_review(order):
            record(db, order, state=state, outcome="held", code="preexisting_payment_exception")
            return "held"
        # Close is only attempted *after* a signed and matched NOTPAY query.
        try:
            gateway.close(order.id.hex)
        except (GatewayError, HTTPException) as exc:
            flag_payment_exception(order, "expiry_close_failed")
            record(db, order, state="NOTPAY", outcome="held", code="expiry_close_failed")
            log.warning("order=%s: close attempt failed/ambiguous (%s)", order.id, type(exc).__name__)
            return "held"
        # Even a successful close API response is NOT treated as proof of closure.
        # Re-query and release only when the verified state is CLOSED.
        confirmed = verified_query()
        if confirmed is None:
            return "held"
        new_state = str(confirmed.get("trade_state", ""))[:32]
        if new_state == "CLOSED":
            if requires_manual_payment_review(order):
                record(db, order, state=new_state, outcome="held", code="preexisting_payment_exception")
                return "held"
            if close_unpaid_order(db, order, expired=True):
                if order.payment_exception in TRANSIENT_EXCEPTIONS:
                    order.payment_exception = None
                record(db, order, state="CLOSED", outcome="confirmed_closed")
                return "expired"
            return "held"
        if new_state == "SUCCESS":
            outcome = apply_verified_payment(
                db, order, confirmed, merchant_id=gateway.mchid, appid=gateway.appid,
            )
            if outcome == "applied":
                if order.payment_exception in TRANSIENT_EXCEPTIONS:
                    order.payment_exception = None
                record(db, order, state=new_state, outcome="confirmed_paid")
                return "paid"
            record(db, order, state=new_state, outcome="held", code=order.payment_exception or "payment_validation_failed")
            return "held"
        flag_payment_exception(order, "expiry_close_unconfirmed")
        record(db, order, state=new_state or "UNKNOWN", outcome="held", code="expiry_close_unconfirmed")
        return "held"

    # USERPAYING / REFUND / PAYERROR / unrecognized states are never safe.
    flag_payment_exception(order, "expiry_remote_state_unresolved")
    record(db, order, state=state or "UNKNOWN", outcome="held", code="expiry_remote_state_unresolved")
    return "held"


def run_once(
    batch_size: int = 50,
    *,
    gateway_factory: Callable[[], WechatPay] = WechatPay,
    target_order_id: uuid.UUID | None = None,
    initiated_only: bool = False,
) -> dict[str, int]:
    """Process at most batch_size overdue orders, preserving transactions.

    Each candidate gets its own DB transaction. A failed candidate is not
    retried in the same pass, preventing an infinite loop on gateway errors.
    Scan non-initiated orders first, then initiated-payment orders.
    """
    if not 1 <= batch_size <= MAX_BATCH:
        raise ValueError(f"batch_size must be between 1 and {MAX_BATCH}")
    stats: Counter[str] = Counter()
    seen: set = set()
    for initiated in ((True,) if initiated_only else (False, True)):
        while sum(stats.values()) < batch_size:
            try:
                with SessionLocal() as db, db.begin():
                    conditions = [
                        ConsumerOrder.status == "pending_payment",
                        ConsumerOrder.expires_at <= datetime.now(timezone.utc),
                    ]
                    if initiated:
                        conditions.append(ConsumerOrder.payment_initiated_at.is_not(None))
                    else:
                        conditions.extend(unattempted_payment())
                    # Eligibility is evaluated under row lock at every attempt.
                    # Never release an anomalous signed callback just because
                    # payment_initiated_at is NULL.
                    if target_order_id is not None:
                        conditions.append(ConsumerOrder.id == target_order_id)
                    if seen:
                        conditions.append(ConsumerOrder.id.not_in(seen))
                    order = db.scalar(
                        select(ConsumerOrder).where(*conditions)
                        .order_by(ConsumerOrder.expires_at, ConsumerOrder.id)
                        .limit(1).with_for_update(skip_locked=True)
                    )
                    if order is None:
                        break
                    seen.add(order.id)
                    if initiated:
                        result = resolve_initiated(db, order, gateway_factory)
                    else:
                        result = "expired" if close_unpaid_order(db, order, expired=True) else "held"
                stats[result] += 1
            except Exception:
                # The active transaction has rolled back, including any stock
                # movement. IDs in 'seen' prevent hot-looping on bad records.
                stats["error"] += 1
                log.exception("Order expiry worker failed processing candidate; transaction rolled back")
    return {name: int(stats[name]) for name in ("expired", "paid", "held", "error")}


def main() -> None:
    parser = argparse.ArgumentParser(description="Expire uninitiated checkout orders; reconcile initiated payments safely")
    parser.add_argument("--apply", action="store_true", help="Enable DB mutations (default is read-only)")
    parser.add_argument("--watch", action="store_true", help="Repeat indefinitely as a dedicated worker")
    parser.add_argument("--interval", type=int, default=60, help="Seconds between scans with --watch, minimum 10")
    parser.add_argument("--batch-size", type=int, default=50, help=f"Max attempts per scan, 1..{MAX_BATCH}")
    args = parser.parse_args()
    if not 1 <= args.batch_size <= MAX_BATCH:
        parser.error(f"--batch-size must be 1..{MAX_BATCH}")
    if args.watch and not args.apply:
        parser.error("--watch must be used with --apply")
    if args.interval < 10:
        parser.error("--interval must be >= 10")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    from app.core.config import enforce_production_safety
    enforce_production_safety()
    if not args.apply:
        counts = pending_counts()
        print(f"待释放超时订单: {counts['not_initiated']}；已发起支付需核查: {counts['payment_initiated']}；未修改数据库。")
        return
    while True:
        from app.api.v1.routes.p2_local import expire_overdue_pickup_reservations_detailed
        from app.services.fulfillment_followup import followup_scan

        stats = run_once(args.batch_size)
        with SessionLocal() as res_db:
            res_stats = expire_overdue_pickup_reservations_detailed(res_db, batch_size=args.batch_size)
            if res_stats["expired"]:
                res_db.commit()
                log.info(
                    "自提预约超时处理：共 %s 条（自动回库 %s 条，待人工核库 %s 条）",
                    res_stats["expired"],
                    res_stats["released"],
                    res_stats["manual_review"],
                )
        tracking_updated, auto_received = followup_scan(args.batch_size)
        if tracking_updated or auto_received:
            log.info("履约跟进：刷新承运商轨迹 %s 个，自动确认收货 %s 个", tracking_updated, auto_received)
        if configured():
            log.info("主动查单结果 %s", scan_pending_payments(args.batch_size))
        if get_settings().wechat_shipping_enabled:
            from app.scripts.report_wechat_shipping import run_once as report_shipping_once

            try:
                shipping_stats = report_shipping_once(limit=min(args.batch_size, 100))
                if any(shipping_stats.values()):
                    log.info("微信发货信息上报结果 %s", shipping_stats)
            except Exception:
                log.exception("微信发货信息上报本轮异常，下轮将重试")
        print(
            f"本次已释放 {stats['expired']} 个超时订单，"
            f"确认付款 {stats['paid']}，保留待核查 {stats['held']}，异常 {stats['error']}。",
            flush=True,
        )
        if not args.watch:
            break
        try:
            time.sleep(args.interval)
        except KeyboardInterrupt:
            print("订单超时工作进程已停止。")
            break


if __name__ == "__main__":
    main()

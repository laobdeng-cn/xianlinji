"""Safely reconcile and close expired payment-initiated orders.

Never release stock unless a SIGNED WeChat Pay order query confirms CLOSED.
Usage: python -m app.scripts.reconcile_wechat             # read-only
       python -m app.scripts.reconcile_wechat --apply     # network + DB writes
Run with trusted scheduler every minute after full gateway setup.
"""
import argparse
from datetime import datetime, timezone
from sqlalchemy import func, select

from app.db.session import SessionLocal
from app.models.order import ConsumerOrder
from app.services.checkout import close_unpaid_order
from app.services.payment_flow import apply_verified_payment
from app.services.wechatpay import GatewayError, WechatPay


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--apply", action="store_true")
    args = p.parse_args()
    with SessionLocal() as db:
        condition = (
            ConsumerOrder.status == "pending_payment",
            ConsumerOrder.payment_initiated_at.is_not(None),
            ConsumerOrder.expires_at <= datetime.now(timezone.utc),
        )
        pending = db.scalar(select(func.count(ConsumerOrder.id)).where(*condition)) or 0
        if not args.apply:
            print(f"已发起微信支付、超时待对账订单: {pending}；未修改数据库")
            return
        db.rollback()
        gateway = WechatPay()
        ids = db.scalars(select(ConsumerOrder.id).where(*condition).order_by(
            ConsumerOrder.expires_at, ConsumerOrder.id,
        ).limit(200)).all()
        db.rollback()
        closed = paid = held = 0
        for order_id in ids:
            try:
                with db.begin():
                    order = db.scalar(select(ConsumerOrder).where(
                        ConsumerOrder.id == order_id,
                    ).with_for_update(skip_locked=True))
                    if not order or order.status != "pending_payment" or order.payment_initiated_at is None:
                        continue
                    if order.expires_at > datetime.now(timezone.utc):
                        continue
                    remote = gateway.query(order.id.hex)
                    state = remote.get("trade_state")
                    if state == "SUCCESS":
                        outcome = apply_verified_payment(db, order, remote, merchant_id=gateway.mchid, appid=gateway.appid)
                        if outcome == "applied":
                            paid += 1
                        else:
                            held += 1
                    elif state == "CLOSED":
                        if close_unpaid_order(db, order, expired=True):
                            closed += 1
                    elif state == "NOTPAY":
                        # A successful close call alone is not proof; re-query.
                        gateway.close(order.id.hex)
                        remote2 = gateway.query(order.id.hex)
                        if remote2.get("trade_state") == "CLOSED":
                            if close_unpaid_order(db, order, expired=True):
                                closed += 1
                        elif remote2.get("trade_state") == "SUCCESS":
                            if apply_verified_payment(db, order, remote2, merchant_id=gateway.mchid, appid=gateway.appid) == "applied":
                                paid += 1
                        else:
                            held += 1
                    else:
                        held += 1
            except GatewayError:
                db.rollback()
                held += 1
            except Exception:
                db.rollback()
                held += 1
                raise
        print(f"对账结束：确认关闭并释放 {closed}，确认支付 {paid}，继续保留库存 {held}")


if __name__ == "__main__":
    main()

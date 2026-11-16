"""Release expired, unpaid orders atomically; safe for repeated invocation.

Usage:
  python -m app.scripts.expire_orders       # read-only dry-run
  python -m app.scripts.expire_orders --apply

Schedule as a trusted server-side job (e.g. once per minute) before production.
"""

import argparse
from datetime import datetime, timezone
from sqlalchemy import func, select

from app.db.session import SessionLocal
from app.models.order import ConsumerOrder
from app.services.checkout import close_unpaid_order


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--apply", action="store_true")
    args = p.parse_args()
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        count = db.scalar(select(func.count(ConsumerOrder.id)).where(
            ConsumerOrder.status == "pending_payment", ConsumerOrder.payment_initiated_at.is_(None), ConsumerOrder.expires_at <= now,
        )) or 0
        if not args.apply:
            print(f"待释放超时订单: {count}；未修改数据库。")
            return
        # One transaction per order, so one inconsistent record cannot roll back all.
        completed = 0
        # The dry-run count already opened a read transaction.
        db.rollback()
        while True:
            with db.begin():
                order = db.scalar(select(ConsumerOrder).where(
                    ConsumerOrder.status == "pending_payment",
                    ConsumerOrder.payment_initiated_at.is_(None),
                    ConsumerOrder.expires_at <= datetime.now(timezone.utc),
                ).order_by(ConsumerOrder.expires_at, ConsumerOrder.id).with_for_update(skip_locked=True).limit(1))
                if order is None:
                    break
                if close_unpaid_order(db, order, expired=True):
                    completed += 1
        print(f"本次已释放 {completed} 个超时订单。")


if __name__ == "__main__":
    main()

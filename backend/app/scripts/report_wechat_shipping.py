"""Run the durable WeChat shipping queue. Requires explicit server opt-in."""

import argparse
from datetime import timedelta
from uuid import UUID

from sqlalchemy import delete, select, update

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models.order import ConsumerOrder
from app.models.wechat_shipping import WechatShippingReport
from app.services.shipping_reports import remote_shipping_status, report_payload, utc_now
from app.services.wallet_checkout import cash_payable_cents
from app.services.wechat_open_shipping import WechatShippingError, wechat_shipping_client

LEASE = timedelta(minutes=2)
RETRY_DELAYS = (1, 5, 20, 60)


def claim(target_order_id: UUID | None) -> tuple[UUID, int, bool] | None:
    now = utc_now()
    with SessionLocal() as db, db.begin():
        due = select(WechatShippingReport).where(
            WechatShippingReport.status.in_(("queued", "retry_wait", "processing")),
            WechatShippingReport.available_at <= now,
        )
        if target_order_id is not None:
            due = due.where(WechatShippingReport.order_id == target_order_id)
        report = db.scalar(due.order_by(WechatShippingReport.available_at, WechatShippingReport.order_id)
                           .limit(1).with_for_update(skip_locked=True))
        if report is None:
            return None
        report.status = "processing"
        report.attempts += 1
        report.available_at = now + LEASE
        return report.order_id, report.attempts, report.submitted_at is not None


def update_claim(order_id: UUID, attempt: int, **values) -> bool:
    with SessionLocal() as db, db.begin():
        return db.scalar(update(WechatShippingReport).where(
            WechatShippingReport.order_id == order_id, WechatShippingReport.attempts == attempt,
            WechatShippingReport.status == "processing",
        ).values(**values).returning(WechatShippingReport.order_id)) is not None


def process(gateway, order_id: UUID, attempt: int, already_submitted: bool) -> str:
    # Retire ONLY genuine zero-cash (pure-wallet) legacy queue items.
    # Paid orders with positive cash payable that are missing wx_transaction_id MUST enter
    # needs_review with an auditable reason instead of being silently deleted.
    with SessionLocal() as db, db.begin():
        parent = db.get(ConsumerOrder, order_id)
        if parent is not None and parent.status == "paid":
            cash_cents = cash_payable_cents(parent)
            if cash_cents <= 0:
                deleted = db.execute(
                    delete(WechatShippingReport).where(
                        WechatShippingReport.order_id == order_id,
                        WechatShippingReport.attempts == attempt,
                        WechatShippingReport.status == "processing",
                    )
                ).rowcount
                return "not_applicable" if deleted else "stale"
            if not parent.wx_transaction_id:
                updated = db.scalar(
                    update(WechatShippingReport)
                    .where(
                        WechatShippingReport.order_id == order_id,
                        WechatShippingReport.attempts == attempt,
                        WechatShippingReport.status == "processing",
                    )
                    .values(
                        status="needs_review",
                        last_code="missing_wx_transaction_id",
                        available_at=utc_now(),
                    )
                    .returning(WechatShippingReport.order_id)
                )
                return "needs_review" if updated is not None else "stale"
    try:
        with SessionLocal() as db:
            payload = report_payload(db, order_id)
        remote = gateway.get_order(payload["order_key"]["transaction_id"])
        status = remote_shipping_status(order_id, payload, remote)
        if status != "synced":
            if already_submitted:
                raise WechatShippingError("submission_unconfirmed", transient=True)
            now = utc_now()
            # Reserve the write before contacting WeChat. Any ambiguous result is read back
            # on future attempts, without risking the one permitted remote correction.
            if not update_claim(order_id, attempt, submitted_at=now, available_at=now + LEASE):
                return "stale"
            payload["upload_time"] = now.isoformat(timespec="milliseconds")
            gateway.upload(payload)
        status, code, after = "synced", None, utc_now()
    except WechatShippingError as exc:
        retry = exc.transient and attempt <= len(RETRY_DELAYS)
        status, code = ("retry_wait" if retry else "needs_review"), exc.code
        after = utc_now() + timedelta(minutes=RETRY_DELAYS[attempt - 1] if retry else 0)
    recorded = update_claim(order_id, attempt, status=status, last_code=code, available_at=after,
                            synced_at=after if status == "synced" else None)
    return status if recorded else "stale"


def run_once(*, limit: int = 30, target_order_id: UUID | None = None, gateway=None) -> dict[str, int]:
    if not get_settings().wechat_shipping_enabled:
        return {}
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    client = gateway if gateway is not None else wechat_shipping_client()
    counts: dict[str, int] = {}
    for _ in range(limit):
        claimed = claim(target_order_id)
        if not claimed:
            break
        status = process(client, *claimed)
        counts[status] = counts.get(status, 0) + 1
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="处理待同步到微信小程序的发货记录")
    parser.add_argument("--limit", type=int, default=30, choices=range(1, 101), metavar="1-100")
    parser.add_argument("--order-id", type=UUID)
    args = parser.parse_args()
    print(run_once(limit=args.limit, target_order_id=args.order_id))


if __name__ == "__main__":
    main()

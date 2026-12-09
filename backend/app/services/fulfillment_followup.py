"""Check carrier progress and complete eligible parcels in the order worker."""

import logging
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models.logistics import LogisticsEvent
from app.models.order import ConsumerOrder, MerchantOrder
from app.services.after_sales import shipment_blocked_by_after_sale
from app.services.carrier_tracking import TRACKING_INTERVAL, carrier_adapter, refresh_carrier
from app.services.consumer_inbox import order_message
from app.services.consumer_points import award_receipt_points

log = logging.getLogger(__name__)


def record_receipt(db: Session, parent: ConsumerOrder, child: MerchantOrder, *, actor: UUID | None):
    child.status = "completed"
    child.completed_at = datetime.now(timezone.utc)
    award_receipt_points(db, parent, child)
    db.add(LogisticsEvent(merchant_order_id=child.id, actor_user_id=actor,
        event_type="received" if actor else "auto_received",
        description="消费者确认收货" if actor else "达到签收后的确认期限，系统自动确认收货"))
    order_message(db, parent, f"received:{child.id}", "订单已完成", f"{child.store_name_snapshot}的订单已确认收货。")


def _finish_due_receipts(limit: int, now: datetime) -> int:
    with SessionLocal() as db:
        candidates = db.execute(select(MerchantOrder.consumer_order_id, MerchantOrder.id).where(
            MerchantOrder.status == "shipped", MerchantOrder.receipt_due_at <= now,
            ~shipment_blocked_by_after_sale(MerchantOrder.id),
        ).order_by(MerchantOrder.receipt_due_at, MerchantOrder.id).limit(limit)).all()
    completed = 0
    for parent_id, child_id in candidates:
        try:
            with SessionLocal.begin() as db:
                parent = db.get(ConsumerOrder, parent_id, with_for_update=True)
                child = db.get(MerchantOrder, child_id, with_for_update=True)
                if (not parent or parent.status != "paid" or not child or child.status != "shipped"
                        or not child.receipt_due_at or child.receipt_due_at > now
                        or db.scalar(select(shipment_blocked_by_after_sale(child.id)))):
                    continue
                record_receipt(db, parent, child, actor=None)
            completed += 1
        except Exception:
            log.exception("Automatic receipt transaction rolled back for package %s", child_id)
    return completed


def followup_scan(limit: int) -> tuple[int, int]:
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        package_ids = list(db.scalars(select(MerchantOrder.id).where(
            MerchantOrder.status == "shipped", MerchantOrder.shipping_tracking.is_not(None),
            MerchantOrder.shipped_at >= now - timedelta(days=60), MerchantOrder.receipt_due_at.is_(None),
            or_(MerchantOrder.tracking_checked_at.is_(None), MerchantOrder.tracking_checked_at <= now - TRACKING_INTERVAL),
        ).order_by(MerchantOrder.tracking_checked_at.asc().nulls_first(), MerchantOrder.id).limit(limit))) if carrier_adapter() else []
    checked = 0
    for child_id in package_ids:
        try:
            with SessionLocal() as db:
                child = db.get(MerchantOrder, child_id, with_for_update=True)
                if child and refresh_carrier(db, child) == "updated":
                    checked += 1
        except Exception:
            log.exception("Carrier refresh transaction rolled back for package %s", child_id)
    completed = _finish_due_receipts(limit, now) if get_settings().shipping_auto_receipt_days else 0
    return checked, completed

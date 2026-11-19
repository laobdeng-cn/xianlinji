"""Order event and after-sales response DTOs.

All event sources are first-party audit entries, NOT carrier-verified tracking
or confirmations of refund settlement.
"""
import uuid
from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.models.after_sales import AfterSaleRequest, AfterSaleEvent
from app.models.logistics import LogisticsEvent
from app.models.refund import RefundRecord
from app.services.refund_flow import refund_snapshot


def shipment_blocked_by_after_sale(child_id):
    return exists(select(AfterSaleRequest.id).where(
        AfterSaleRequest.merchant_order_id == child_id,
        AfterSaleRequest.status.in_(("requested", "approved_pending_refund")),
    ))


def logistics_history(db: Session, child_id: uuid.UUID) -> list[dict]:
    events = db.scalars(select(LogisticsEvent).where(
        LogisticsEvent.merchant_order_id == child_id,
    ).order_by(LogisticsEvent.created_at, LogisticsEvent.id)).all()
    return [{
        "id": item.id, "event_type": item.event_type,
        "description": item.description, "created_at": item.created_at,
        "source": "merchant_record" if item.event_type != "received" else "customer_confirmation",
    } for item in events]


def after_sale_snapshot(db: Session, row: AfterSaleRequest | None) -> dict | None:
    if row is None:
        return None
    refund = refund_snapshot(db, db.scalar(select(RefundRecord).where(
        RefundRecord.after_sale_request_id == row.id,
    )))
    events = db.scalars(select(AfterSaleEvent).where(
        AfterSaleEvent.request_id == row.id,
    ).order_by(AfterSaleEvent.created_at, AfterSaleEvent.id)).all()
    return {
        "id": row.id, "merchant_order_id": row.merchant_order_id,
        "status": row.status, "reason": row.reason,
        "requested_amount": str(row.requested_amount),
        "created_at": row.created_at,
        "review_note": row.review_note, "reviewed_at": row.reviewed_at,
        "events": [{
            "id": event.id, "action": event.action,
            "note": event.note, "created_at": event.created_at,
        } for event in events],
        "refund": refund,
        "funds_settled": bool(refund and refund["funds_settled"]),
        "notice": "仅微信支付已验证的退款 SUCCESS 才显示退款成功；售后审核与退款受理均不代表到账",
    }


def after_sale_for_child(db: Session, child_id: uuid.UUID) -> dict | None:
    return after_sale_snapshot(db, db.scalar(select(AfterSaleRequest).where(
        AfterSaleRequest.merchant_order_id == child_id,
    )))

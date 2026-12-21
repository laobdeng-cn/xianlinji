"""Order event and after-sales response DTOs.

All event sources are first-party audit entries, NOT carrier-verified tracking
or confirmations of refund settlement.
"""
from decimal import Decimal
import uuid
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.after_sales import AfterSaleEvent, AfterSaleItem, AfterSaleRequest, AfterSaleReturnEvent
from app.models.logistics import CarrierEvent, LogisticsEvent
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.refund import RefundRecord
from app.services.refund_flow import refund_snapshot
from app.services.after_sales import (
    full_refund,
    open_case,
    record_wallet_refund_cents,
    record_wechat_refund_cents,
    refunded_items,
)


def after_sale_refund_notice(order: ConsumerOrder | None, rec: RefundRecord | None) -> str:
    """Channel-accurate refund settlement notice for pure wallet, mixed, and pure WeChat orders."""
    if rec is not None:
        wx_cents = record_wechat_refund_cents(rec)
        wal_cents = record_wallet_refund_cents(rec)
        if wal_cents > 0 and wx_cents > 0:
            return "混合支付退款将分渠道返还：储值余额部分退回钱包账本后即时到账，微信支付部分仅在微信确认退款 SUCCESS 后表示到账"
        if wal_cents > 0 and wx_cents == 0:
            return "纯储值退款将按原比例退回储值本金与赠金余额，退款确认完成后即时到账；售后审核通过前不代表已退回"
    elif order is not None:
        total_cents = int((order.total_amount * Decimal("100")).quantize(Decimal("1")))
        wallet_cents = int(order.wallet_applied_cents or 0)
        if wallet_cents > 0 and wallet_cents >= total_cents:
            return "纯储值订单退款将按原比例退回储值本金与赠金余额，退款确认完成后即时到账；售后审核通过前不代表已退回"
        if wallet_cents > 0:
            return "混合支付订单退款将分渠道返还：储值部分退回钱包余额，微信支付部分仅在微信确认退款 SUCCESS 后表示到账"
    return "仅微信支付已验证的退款 SUCCESS 才显示退款成功；售后审核与退款受理均不代表到账"


def logistics_history(db: Session, child_id: uuid.UUID) -> list[dict]:
    events = db.scalars(select(LogisticsEvent).where(
        LogisticsEvent.merchant_order_id == child_id,
    ).order_by(LogisticsEvent.created_at, LogisticsEvent.id)).all()
    first_party = [{
        "id": item.id, "event_type": item.event_type,
        "description": item.description, "created_at": item.created_at,
        "source": {"received": "customer_confirmation", "auto_received": "system_confirmation"}.get(item.event_type, "merchant_record"),
    } for item in events]
    carrier = [{"id": item.id, "event_type": item.event_type, "description": item.description,
                "created_at": item.occurred_at, "source": "carrier"} for item in db.scalars(select(CarrierEvent).where(
                    CarrierEvent.merchant_order_id == child_id).order_by(CarrierEvent.occurred_at, CarrierEvent.id))]
    return sorted(first_party + carrier, key=lambda item: item["created_at"])


def tracking_view(db: Session, child_id: uuid.UUID) -> dict:
    items = logistics_history(db, child_id)
    return {"items": items, "tracking_type": "carrier_and_order_records" if any(item["source"] == "carrier" for item in items)
            else "merchant_reported_not_carrier_verified"}


def return_tracking_history(db: Session, request_id: uuid.UUID) -> list[dict]:
    rows = db.scalars(select(AfterSaleReturnEvent).where(
        AfterSaleReturnEvent.request_id == request_id,
    ).order_by(AfterSaleReturnEvent.occurred_at, AfterSaleReturnEvent.id)).all()
    return [{
        "id": item.id, "event_type": item.event_type, "description": item.description,
        "created_at": item.occurred_at, "source": "carrier",
    } for item in rows]


def return_tracking_view(db: Session, ticket: AfterSaleRequest) -> dict:
    items = return_tracking_history(db, ticket.id)
    return {
        "request_id": ticket.id,
        "return_waybill": {"carrier": ticket.return_carrier, "number": ticket.return_tracking_number}
        if ticket.return_tracking_number else None,
        "items": items,
        "tracking_type": "carrier_verified" if items else "waybill_reported_not_carrier_verified",
    }


def after_sale_items(db: Session, request_id: uuid.UUID) -> list[dict]:
    rows = db.execute(select(
        AfterSaleItem.order_item_id, OrderItem.product_name_snapshot.label("name"),
        OrderItem.unit_snapshot.label("unit"), AfterSaleItem.quantity, AfterSaleItem.amount,
    ).join(OrderItem, OrderItem.id == AfterSaleItem.order_item_id)
      .where(AfterSaleItem.request_id == request_id).order_by(OrderItem.id)).mappings()
    return [dict(row, amount=str(row["amount"])) for row in rows]


def after_sale_snapshot(db: Session, row: AfterSaleRequest | None) -> dict | None:
    if row is None:
        return None
    rec = db.scalar(select(RefundRecord).where(
        RefundRecord.after_sale_request_id == row.id,
    ))
    refund = refund_snapshot(db, rec)
    child = db.get(MerchantOrder, row.merchant_order_id)
    parent = db.get(ConsumerOrder, child.consumer_order_id) if child else None
    events = db.scalars(select(AfterSaleEvent).where(
        AfterSaleEvent.request_id == row.id,
    ).order_by(AfterSaleEvent.created_at, AfterSaleEvent.id)).all()
    items = after_sale_items(db, row.id)
    return {
        "id": row.id, "merchant_order_id": row.merchant_order_id,
        "status": row.status, "reason": row.reason, "kind": row.kind,
        "return_address": row.return_address,
        "return_waybill": {"carrier": row.return_carrier, "number": row.return_tracking_number}
        if row.return_tracking_number else None,
        "return_tracking": return_tracking_history(db, row.id),
        "scope": "items" if items else "whole_order", "items": items,
        "requested_amount": str(row.requested_amount),
        "points_return": row.points_return,
        "created_at": row.created_at,
        "review_note": row.review_note, "reviewed_at": row.reviewed_at,
        "events": [{
            "id": event.id, "action": event.action,
            "note": event.note, "created_at": event.created_at,
        } for event in events],
        "refund": refund,
        "funds_settled": bool(refund and refund["funds_settled"]),
        "notice": after_sale_refund_notice(parent, rec),
    }


def after_sale_history(db: Session, child_id: uuid.UUID, *, limit: int = 20, offset: int = 0) -> list[dict]:
    rows = db.scalars(select(AfterSaleRequest).where(AfterSaleRequest.merchant_order_id == child_id)
                      .order_by(AfterSaleRequest.created_at.desc(), AfterSaleRequest.id.desc())
                      .limit(limit).offset(offset)).all()
    return [after_sale_snapshot(db, row) for row in rows]


def after_sale_options(db: Session, child: MerchantOrder, lines: list[OrderItem], *, paid: bool) -> tuple[dict, dict]:
    eligible = paid and child.status in ("awaiting_fulfillment", "shipped", "completed")
    full = eligible and db.scalar(select(full_refund(child.id)))
    active = eligible and db.scalar(select(AfterSaleRequest.id).where(
        AfterSaleRequest.merchant_order_id == child.id, open_case(),
    ).limit(1)) is not None
    refunded = {row.order_item_id: row.quantity for row in db.execute(refunded_items([line.id for line in lines]))} if eligible and not full else {}
    remaining = {line.id: 0 if not eligible or full else line.quantity - refunded.get(line.id, 0) for line in lines}
    options = {
        "in_progress": active,
        "whole_order_available": eligible and not active and not full and not refunded and child.charge_amount > 0,
        "items_available": eligible and not active and any(remaining[line.id] > 0 and line.unit_price > 0 for line in lines),
        "fulfillment_skipped": child.status == "awaiting_fulfillment" and eligible and (full or not any(remaining.values())),
    }
    return options, remaining


def after_sale_count(db: Session, child_id: uuid.UUID) -> int:
    return db.scalar(select(func.count(AfterSaleRequest.id)).where(AfterSaleRequest.merchant_order_id == child_id)) or 0

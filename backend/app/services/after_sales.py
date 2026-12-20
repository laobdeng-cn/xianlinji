"""Refund availability shared by checkout, fulfillment and commission settlement."""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import and_, case as sa_case, exists, func, or_, select
from sqlalchemy.orm import Session

from app.models.after_sales import AfterSaleItem, AfterSaleRequest
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.refund import RefundRecord

MAX_REFUNDS_PER_PAYMENT = 50
ZERO = Decimal("0.00")


def record_total_refund_cents_expr():
    """Single source of truth for a RefundRecord's total refund cents across WeChat + wallet channels."""
    breakdown_sum = RefundRecord.wechat_refund_cents + RefundRecord.wallet_refund_cents
    return sa_case((breakdown_sum > 0, breakdown_sum), else_=RefundRecord.refund_cents)


def record_wechat_refund_cents_expr():
    """WeChat Pay channel refund cents for a RefundRecord."""
    breakdown_sum = RefundRecord.wechat_refund_cents + RefundRecord.wallet_refund_cents
    return sa_case(
        (breakdown_sum > 0, RefundRecord.wechat_refund_cents),
        (RefundRecord.original_transaction_id.like("WALLET-%"), 0),
        else_=RefundRecord.refund_cents,
    )


def record_wallet_refund_cents_expr():
    """Stored-value wallet channel refund cents for a RefundRecord."""
    breakdown_sum = RefundRecord.wechat_refund_cents + RefundRecord.wallet_refund_cents
    return sa_case(
        (breakdown_sum > 0, RefundRecord.wallet_refund_cents),
        (RefundRecord.original_transaction_id.like("WALLET-%"), RefundRecord.refund_cents),
        else_=0,
    )


def record_total_refund_cents(record: RefundRecord) -> int:
    wx = int(record.wechat_refund_cents or 0)
    wal = int(record.wallet_refund_cents or 0)
    return (wx + wal) if (wx + wal) > 0 else int(record.refund_cents)


def record_wechat_refund_cents(record: RefundRecord) -> int:
    wx = int(record.wechat_refund_cents or 0)
    wal = int(record.wallet_refund_cents or 0)
    if (wx + wal) > 0:
        return wx
    return 0 if (record.original_transaction_id or "").startswith("WALLET-") else int(record.refund_cents)


def record_wallet_refund_cents(record: RefundRecord) -> int:
    wx = int(record.wechat_refund_cents or 0)
    wal = int(record.wallet_refund_cents or 0)
    if (wx + wal) > 0:
        return wal
    return int(record.refund_cents) if (record.original_transaction_id or "").startswith("WALLET-") else 0


def item_case(request_id):
    return exists(select(AfterSaleItem.request_id).where(AfterSaleItem.request_id == request_id))


def open_case():
    return and_(
        AfterSaleRequest.status.in_(("requested", "awaiting_return", "return_in_transit", "return_received", "approved_pending_refund")),
        ~exists(select(RefundRecord.id).where(RefundRecord.after_sale_request_id == AfterSaleRequest.id,
                                             or_(confirmed_refund(), RefundRecord.state == "closed"))),
    )


def confirmed_refund():
    return and_(RefundRecord.state == "succeeded", RefundRecord.verified_at.is_not(None))


def full_refund(child_id):
    return exists(
        select(AfterSaleRequest.id)
        .join(RefundRecord, RefundRecord.after_sale_request_id == AfterSaleRequest.id)
        .join(ConsumerOrder, ConsumerOrder.id == RefundRecord.consumer_order_id)
        .where(
            AfterSaleRequest.merchant_order_id == child_id,
            ~item_case(AfterSaleRequest.id),
            confirmed_refund(),
            or_(
                record_total_refund_cents_expr() >= AfterSaleRequest.requested_amount * 100,
                and_(
                    ConsumerOrder.wallet_applied_cents > 0,
                    RefundRecord.refund_cents + ConsumerOrder.wallet_refunded_cents >= AfterSaleRequest.requested_amount * 100,
                ),
            ),
        )
    )


def refunded_items(item_ids, *, exclude_case: UUID | None = None):
    statement = (select(AfterSaleItem.order_item_id, func.sum(AfterSaleItem.quantity).label("quantity"),
                   func.sum(AfterSaleItem.amount).label("amount"))
            .join(RefundRecord, RefundRecord.after_sale_request_id == AfterSaleItem.request_id)
            .where(AfterSaleItem.order_item_id.in_(item_ids), confirmed_refund())
            .group_by(AfterSaleItem.order_item_id))
    if exclude_case is not None:
        statement = statement.where(AfterSaleItem.request_id != exclude_case)
    return statement


def shipped_or_remaining(db: Session, child: MerchantOrder, items: list[OrderItem]) -> dict[UUID, int]:
    if child.status in ("shipped", "completed"):
        return {item.id: item.quantity if item.shipped_quantity is None else item.shipped_quantity for item in items}
    if db.scalar(select(full_refund(child.id))):
        return dict.fromkeys((item.id for item in items), 0)
    refunded = {row.order_item_id: row.quantity for row in db.execute(refunded_items([item.id for item in items]))}
    return {item.id: item.quantity - refunded.get(item.id, 0) for item in items}


def has_remaining_items(child_id, *item_conditions):
    refunded = (select(func.sum(AfterSaleItem.quantity))
                .join(RefundRecord, RefundRecord.after_sale_request_id == AfterSaleItem.request_id)
                .where(AfterSaleItem.order_item_id == OrderItem.id, confirmed_refund())
                .correlate(OrderItem).scalar_subquery())
    return exists(select(OrderItem.id).where(
        OrderItem.merchant_order_id == child_id, OrderItem.quantity > func.coalesce(refunded, 0), *item_conditions,
    ).correlate(MerchantOrder))


def shipment_blocked_by_after_sale(child_id):
    pending = exists(select(AfterSaleRequest.id).where(AfterSaleRequest.merchant_order_id == child_id, open_case()))
    return or_(pending, full_refund(child_id), ~has_remaining_items(child_id))

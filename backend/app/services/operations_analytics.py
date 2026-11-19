"""Read-only operational signals derived from order and inventory facts."""

from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.after_sales import AfterSaleRequest
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.product import Product
from app.models.refund import RefundRecord
from app.models.store import Store
from app.services.catalog import product_catalog, public_product_conditions
from app.services.order_followup import shipment_blocked_by_after_sale

EXAMPLE_LIMIT = 5
MATURE_ORDER_HOURS = 48
FULFILLMENT_GRACE_HOURS = 48
MIN_CONVERSION_ORDERS = 10
LOW_CONVERSION_PERCENT = 30
MIN_ZERO_SALES_DAYS = 14


def verified_paid():
    return (ConsumerOrder.status == "paid", ConsumerOrder.paid_at.is_not(None))


def paid_in_window(lo, hi):
    return (*verified_paid(), ConsumerOrder.paid_at >= lo, ConsumerOrder.paid_at < hi)


def product_sales(lo, hi, store_id: UUID | None):
    stmt = (select(OrderItem.product_id.label("pid"),
                   func.sum(OrderItem.quantity).label("units"),
                   func.sum(OrderItem.line_total).label("gmv"))
            .join(MerchantOrder, MerchantOrder.id == OrderItem.merchant_order_id)
            .join(ConsumerOrder, ConsumerOrder.id == MerchantOrder.consumer_order_id)
            .where(*paid_in_window(lo, hi))
            .group_by(OrderItem.product_id))
    if store_id is not None:
        stmt = stmt.where(MerchantOrder.store_id == store_id)
    return stmt.subquery()


def _scope(stmt, store_id: UUID | None):
    return stmt if store_id is None else stmt.where(Store.id == store_id)


def _inventory_signal(db: Session, stmt, code: str, priority: str):
    rows = db.execute(stmt.order_by(Product.stock_quantity, Product.id).limit(EXAMPLE_LIMIT)).all()
    return {
        "code": code, "priority": priority, "count": rows[0].total if rows else 0,
        "examples": [{"id": str(row.id), "name": row.name, "store_id": str(row.store_id),
                      "store_name": row.store_name, "store_status": row.store_status,
                      "value": row.stock_quantity} for row in rows],
    }


def _order_signal(db: Session, stmt, code: str):
    groups = stmt.group_by(Store.id).subquery()
    rows = db.execute(select(groups, func.sum(groups.c.volume).over().label("total"))
                      .order_by(groups.c.volume.desc(), groups.c.store_id).limit(EXAMPLE_LIMIT)).all()
    return {
        "code": code, "priority": "high", "count": int(rows[0].total) if rows else 0,
        "examples": [{"id": str(row.store_id), "name": row.store_name,
                      "store_id": str(row.store_id), "store_name": row.store_name,
                      "store_status": row.store_status,
                      "value": row.volume} for row in rows],
    }


def build_diagnostics(db: Session, lo: datetime, hi: datetime, *, now: datetime,
                      store_id: UUID | None, threshold: int) -> dict:
    maturity_cutoff = now - timedelta(hours=MATURE_ORDER_HOURS)
    fulfillment_cutoff = now - timedelta(hours=FULFILLMENT_GRACE_HOURS)
    order = ConsumerOrder if store_id is None else MerchantOrder
    cohort = select(func.count(order.id), func.count(order.id).filter(
        *verified_paid(), ConsumerOrder.paid_at <= now,
    )).where(order.created_at >= lo, order.created_at < hi, order.created_at <= maturity_cutoff)
    if store_id is not None:
        cohort = (cohort.join(ConsumerOrder, ConsumerOrder.id == MerchantOrder.consumer_order_id)
                  .where(MerchantOrder.store_id == store_id))
    created, paid = db.execute(cohort).one()

    inventory = _scope(product_catalog(select(
        Product.id, Product.name, Product.stock_quantity, Product.store_id,
        Store.name.label("store_name"), Store.status.label("store_status"),
        func.count().over().label("total"),
    )).where(*public_product_conditions()), store_id)
    out = _inventory_signal(db, inventory.where(Product.stock_quantity == 0), "out_of_stock", "high")
    low = _inventory_signal(db, inventory.where(
        Product.stock_quantity > 0, Product.stock_quantity <= threshold,
    ), "low_stock", "attention")

    elapsed_days = max(0, (min(hi, now) - lo).days)
    zero_sales = None
    if elapsed_days >= MIN_ZERO_SALES_DAYS:
        sales = product_sales(lo, min(hi, now), store_id)
        zero_sales = _inventory_signal(db, inventory.outerjoin(sales, sales.c.pid == Product.id).where(
            Product.stock_quantity > threshold, Product.created_at <= lo,
            Product.reviewed_at <= lo, func.coalesce(sales.c.units, 0) == 0,
        ), "zero_sales", "attention")

    delayed = _order_signal(db, _scope(select(
        Store.id.label("store_id"), Store.name.label("store_name"), Store.status.label("store_status"),
        func.count(MerchantOrder.id).label("volume"),
    ).join(MerchantOrder, MerchantOrder.store_id == Store.id)
     .join(ConsumerOrder, ConsumerOrder.id == MerchantOrder.consumer_order_id)
     .where(*paid_in_window(lo, hi), ConsumerOrder.paid_at <= fulfillment_cutoff,
            MerchantOrder.status == "awaiting_fulfillment",
            ~shipment_blocked_by_after_sale(MerchantOrder.id)), store_id), "late_fulfillment")

    refunds = _order_signal(db, _scope(select(
        Store.id.label("store_id"), Store.name.label("store_name"), Store.status.label("store_status"),
        func.count(RefundRecord.id).label("volume"),
    ).join(MerchantOrder, MerchantOrder.store_id == Store.id)
     .join(AfterSaleRequest, AfterSaleRequest.merchant_order_id == MerchantOrder.id)
     .join(RefundRecord, RefundRecord.after_sale_request_id == AfterSaleRequest.id)
     .where(RefundRecord.created_at >= lo, RefundRecord.created_at < hi, RefundRecord.created_at <= now,
            or_(RefundRecord.state.in_(("closed", "abnormal", "verification_required")),
                RefundRecord.exception_code.is_not(None))), store_id), "refund_review")

    low_conversion = None
    if created >= MIN_CONVERSION_ORDERS and paid * 100 < created * LOW_CONVERSION_PERCENT:
        low_conversion = {"code": "low_conversion", "priority": "attention",
                          "count": created - paid, "examples": []}

    rate = (Decimal(paid) * 100 / created).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if created else None
    return {
        "items": [signal for signal in (refunds, delayed, out, low, low_conversion, zero_sales)
                  if signal and signal["count"]],
        "example_limit": EXAMPLE_LIMIT,
        "mature_order_hours": MATURE_ORDER_HOURS,
        "fulfillment_grace_hours": FULFILLMENT_GRACE_HOURS,
        "conversion": {"created": created, "paid": paid, "minimum_orders": MIN_CONVERSION_ORDERS,
                       "threshold_percent": LOW_CONVERSION_PERCENT,
                       "rate_percent": str(rate) if rate is not None else None},
        "zero_sales": {"elapsed_days": elapsed_days, "minimum_days": MIN_ZERO_SALES_DAYS},
    }

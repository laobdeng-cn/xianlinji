"""Read-only, platform-admin operational analytics based on persisted business facts.

Amounts are exact Decimal / integer cents. No unverified callbacks, pending
payments or merely approved refunds count as settled funds. Metrics use a
Shanghai-local inclusive calendar window and UTC half-open SQL predicates.
The dashboard does not claim to be a WeChat settlement statement.
"""
import csv
import io
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import get_current_platform_admin
from app.db.session import get_db
from app.models.after_sales import AfterSaleRequest
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.product import Product
from app.models.refund import RefundRecord
from app.models.store import Store
from app.models.user import User
from app.services.after_sales import (
    record_total_refund_cents_expr,
    record_wallet_refund_cents_expr,
    record_wechat_refund_cents_expr,
)
from app.services.catalog import product_catalog, public_product_conditions

router = APIRouter(prefix="/platform/analytics", tags=["平台运营与数据分析"])
Db = Annotated[Session, Depends(get_db)]
Admin = Annotated[User, Depends(get_current_platform_admin)]
LOCAL_TZ = ZoneInfo("Asia/Shanghai")
ZERO = Decimal("0.00")
FULFILLMENT = ("awaiting_fulfillment", "shipped", "completed")
SALES = ("requested", "approved_pending_refund", "rejected")
REFUND = ("submitting", "processing", "succeeded", "closed", "abnormal", "verification_required")
ORDER_STATES = ("pending_payment", "cancelled", "expired", "paid")


def money(value: Decimal | int | None) -> str:
    return str(Decimal(value or 0).quantize(Decimal("0.01")))


def dates(start: date | None, end: date | None):
    today = datetime.now(LOCAL_TZ).date()
    end_date = end or today
    start_date = start or (end_date - timedelta(days=29))
    if end_date < start_date or (end_date - start_date).days > 179:
        raise HTTPException(422, "请选择连续 1～180 天的有效日期范围")
    if start_date < date(2020, 1, 1) or end_date > date(2100, 12, 30):
        raise HTTPException(422, "日期超出统计支持范围")
    start_utc = datetime.combine(start_date, time.min, LOCAL_TZ).astimezone(timezone.utc)
    end_utc = datetime.combine(end_date + timedelta(days=1), time.min, LOCAL_TZ).astimezone(timezone.utc)
    return start_date, end_date, start_utc, end_utc


def aggregate(db: Session, start: date | None, end: date | None, threshold: int) -> dict:
    first, last, lo, hi = dates(start, end)
    paid = (ConsumerOrder.status == "paid",
            ConsumerOrder.paid_at.is_not(None),
            ConsumerOrder.paid_at >= lo, ConsumerOrder.paid_at < hi)
    verified_refund = (RefundRecord.state == "succeeded",
                       RefundRecord.verified_at.is_not(None),
                       RefundRecord.verified_at >= lo, RefundRecord.verified_at < hi)
    creation = (ConsumerOrder.created_at >= lo, ConsumerOrder.created_at < hi)

    order_groups = dict(db.execute(select(
        ConsumerOrder.status, func.count(ConsumerOrder.id),
    ).where(*creation).group_by(ConsumerOrder.status)).all())
    lifecycle = {key: order_groups.get(key, 0) for key in ORDER_STATES}
    paid_count, gross = db.execute(select(
        func.count(ConsumerOrder.id), func.sum(ConsumerOrder.total_amount),
    ).where(*paid)).one()
    total_refund_expr = record_total_refund_cents_expr()
    wechat_refund_expr = record_wechat_refund_cents_expr()
    wallet_refund_expr = record_wallet_refund_cents_expr()
    refund_count, refund_cents, wechat_refund_cents, wallet_refund_cents = db.execute(select(
        func.count(RefundRecord.id),
        func.sum(total_refund_expr),
        func.sum(wechat_refund_expr),
        func.sum(wallet_refund_expr),
    ).where(*verified_refund)).one()

    flow = {day: {"date": day.isoformat(), "paid_orders": 0, "gmv": "0.00",
                  "refunds": "0.00", "refund_count": 0}
            for day in (first + timedelta(days=offset)
                        for offset in range((last - first).days + 1))}
    local_paid_day = func.date(func.timezone("Asia/Shanghai", ConsumerOrder.paid_at))
    for day, count, amount in db.execute(select(
        local_paid_day, func.count(ConsumerOrder.id), func.sum(ConsumerOrder.total_amount),
    ).where(*paid).group_by(local_paid_day)):
        flow[day]["paid_orders"] = count
        flow[day]["gmv"] = money(amount)
    local_refund_day = func.date(func.timezone("Asia/Shanghai", RefundRecord.verified_at))
    for day, count, cents in db.execute(select(
        local_refund_day, func.count(RefundRecord.id), func.sum(total_refund_expr),
    ).where(*verified_refund).group_by(local_refund_day)):
        flow[day]["refund_count"] = count
        flow[day]["refunds"] = money(Decimal(cents) / 100)

    fulfillment_rows = dict(db.execute(select(
        MerchantOrder.status, func.count(MerchantOrder.id),
    ).join(ConsumerOrder, ConsumerOrder.id == MerchantOrder.consumer_order_id)
      .where(*paid).group_by(MerchantOrder.status)).all())
    fulfillment = {state: fulfillment_rows.get(state, 0) for state in FULFILLMENT}

    sales_rows = dict(db.execute(select(
        AfterSaleRequest.status, func.count(AfterSaleRequest.id),
    ).where(AfterSaleRequest.created_at >= lo, AfterSaleRequest.created_at < hi)
      .group_by(AfterSaleRequest.status)).all())
    after_sales = {state: sales_rows.get(state, 0) for state in SALES}
    refund_rows = dict(db.execute(select(
        RefundRecord.state, func.count(RefundRecord.id),
    ).where(RefundRecord.created_at >= lo, RefundRecord.created_at < hi)
      .group_by(RefundRecord.state)).all())
    refund_cases = {state: refund_rows.get(state, 0) for state in REFUND}

    store_rows = db.execute(select(
        Store.id, Store.name,
        func.count(MerchantOrder.id), func.sum(MerchantOrder.subtotal_amount + MerchantOrder.delivery_fee),
    ).join(MerchantOrder, MerchantOrder.store_id == Store.id)
      .join(ConsumerOrder, ConsumerOrder.id == MerchantOrder.consumer_order_id)
      .where(*paid).group_by(Store.id, Store.name)
      .order_by(func.sum(MerchantOrder.subtotal_amount + MerchantOrder.delivery_fee).desc(), Store.id).limit(8)).all()
    top_stores = [{"id": str(store_id), "name": name, "paid_orders": count,
                   "gmv": money(amount)} for store_id, name, count, amount in store_rows]

    product_rows = db.execute(select(
        Product.id, Product.name,
        func.sum(OrderItem.quantity), func.sum(OrderItem.line_total),
    ).join(OrderItem, OrderItem.product_id == Product.id)
      .join(MerchantOrder, MerchantOrder.id == OrderItem.merchant_order_id)
      .join(ConsumerOrder, ConsumerOrder.id == MerchantOrder.consumer_order_id)
      .where(*paid).group_by(Product.id, Product.name)
      .order_by(func.sum(OrderItem.line_total).desc(), Product.id).limit(8)).all()
    top_products = [{"id": str(product_id), "name": name, "units": int(units),
                     "gmv": money(amount)} for product_id, name, units, amount in product_rows]

    low_filters = (*public_product_conditions(), Product.stock_quantity <= threshold)
    low_count = db.scalar(product_catalog(select(func.count(Product.id))).where(*low_filters)) or 0
    low_rows = db.execute(product_catalog(select(
        Product.id, Product.name, Product.sku, Product.stock_quantity, Store.name,
    )).where(*low_filters)
      .order_by(Product.stock_quantity, Product.id).limit(20)).all()
    low_inventory = [{"id": str(pid), "name": pname, "sku": sku,
                      "stock": qty, "store_name": sname}
                     for pid, pname, sku, qty, sname in low_rows]

    all_stores, active_stores = db.execute(select(
        func.count(Store.id), func.count(Store.id).filter(Store.status == "active"),
    )).one()
    all_products, sellable = db.execute(product_catalog(select(
        func.count(Product.id),
        func.count(Product.id).filter(*public_product_conditions()),
    )).where(Product.deleted_at.is_(None))).one()

    gross_amount = Decimal(gross or 0)
    refund_amount = Decimal(refund_cents or 0) / 100
    wechat_refund_amount = Decimal(wechat_refund_cents or 0) / 100
    wallet_refund_amount = Decimal(wallet_refund_cents or 0) / 100
    return {
        "window": {
            "start": first.isoformat(), "end": last.isoformat(),
            "timezone": "Asia/Shanghai", "generated_at": datetime.now(timezone.utc).isoformat(),
            "note": "成交额按可信支付时间，退款额按可信退款确认时间（含微信与储值分渠道退回）；二者可能属于不同原交易周期。总成交额和店铺成交额含配送费，商品销售额按商品行金额统计。微信渠道对账以微信账单为准。",
        },
        "summary": {
            "created_orders": sum(lifecycle.values()), "paid_orders": paid_count,
            "verified_gmv": money(gross_amount), "verified_refunds": money(refund_amount),
            "verified_wechat_refunds": money(wechat_refund_amount),
            "verified_wallet_refunds": money(wallet_refund_amount),
            "net_verified_flow": money(gross_amount - refund_amount),
            "refund_success_count": refund_count,
        },
        "lifecycle": lifecycle, "fulfillment": fulfillment,
        "after_sales": after_sales, "refund_cases": refund_cases,
        "daily": list(flow.values()), "top_stores": top_stores,
        "top_products": top_products,
        "catalog": {
            "stores": all_stores, "active_stores": active_stores,
            "products": all_products, "on_sale_approved": sellable,
        },
        "inventory": {
            "threshold": threshold, "low_stock_total": low_count,
            "items": low_inventory, "limit": 20,
        },
    }


@router.get("/overview")
def overview(
    db: Db, admin: Admin,
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    low_stock_threshold: int = Query(default=10, ge=0, le=100),
):
    return aggregate(db, start, end, low_stock_threshold)


@router.get("/daily.csv")
def export_daily(
    db: Db, admin: Admin,
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
):
    data = aggregate(db, start, end, 10)
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(["日期(北京时间)", "可信支付订单数", "可信成交额(CNY)",
                     "可信退款成功笔数", "已验证退款额(CNY)"])
    for row in data["daily"]:
        writer.writerow([row["date"], row["paid_orders"], row["gmv"],
                         row["refund_count"], row["refunds"]])
    filename = f'xianlinji-operations-{data["window"]["start"]}-{data["window"]["end"]}.csv'
    return Response(
        content="\ufeff" + buffer.getvalue(), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"',
                 "Cache-Control": "no-store"},
    )

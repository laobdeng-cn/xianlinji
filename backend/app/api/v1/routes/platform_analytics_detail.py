"""Phase 7.1: platform-only actionable, trustworthy store and product analytics.

Payment/return figures use verified-provider states only. Conversion is a
creation cohort measured AS OF NOW, not a same-day checkout attribution.
Inventory cover is explicitly a rough *current stock / past paid sales pace*
estimate; it is not inventory turnover, historical stock, or a purchasing plan.
"""
import csv
import io
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session

from app.api.v1.routes.platform_analytics import dates, money, LOCAL_TZ
from app.core.security import get_current_platform_admin
from app.db.session import get_db
from app.models.after_sales import AfterSaleRequest
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.product import Product
from app.models.refund import RefundRecord
from app.models.store import Store
from app.models.user import User

router = APIRouter(prefix="/platform/analytics", tags=["平台运营与数据分析"])
Db = Annotated[Session, Depends(get_db)]
Admin = Annotated[User, Depends(get_current_platform_admin)]
MAX_CSV_ROWS = 5000


def safe_csv_cell(value: object) -> str:
    """Prevent spreadsheet formula injection in merchant-controlled fields."""
    s = str(value if value is not None else "")
    if s.lstrip().startswith(("=", "+", "-", "@", "\t", "\r", "\n")):
        return "'" + s
    return s


def _percent(numerator: int, denominator: int) -> str | None:
    if denominator == 0:
        return None
    return str((Decimal(numerator) * 100 / Decimal(denominator)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP,
    ))


def _count_and_sum(db: Session, statement):
    count, total = db.execute(statement).one()
    return int(count or 0), Decimal(total or 0)


def _store(db: Session, store_id: uuid.UUID | None):
    if store_id is None:
        return {"id": None, "name": "全平台", "type": "platform"}
    store = db.get(Store, store_id)
    if store is None:
        raise HTTPException(404, "店铺不存在")
    return {"id": str(store.id), "name": store.name, "type": "store"}


def _paid_condition(lo, hi):
    return (
        ConsumerOrder.status == "paid", ConsumerOrder.paid_at.is_not(None),
        ConsumerOrder.paid_at >= lo, ConsumerOrder.paid_at < hi,
    )


def _refund_condition(lo, hi):
    return (
        RefundRecord.state == "succeeded",
        RefundRecord.verified_at.is_not(None),
        RefundRecord.verified_at >= lo, RefundRecord.verified_at < hi,
    )


def store_performance(db: Session, lo, hi, store_id: uuid.UUID | None, limit: int):
    paid_sub = (select(
        MerchantOrder.store_id.label("sid"),
        func.count(MerchantOrder.id).label("paid_count"),
        func.sum(MerchantOrder.subtotal_amount).label("gmv"),
    ).join(ConsumerOrder, ConsumerOrder.id == MerchantOrder.consumer_order_id)
      .where(*_paid_condition(lo, hi))
      .group_by(MerchantOrder.store_id).subquery())

    created_sub = (select(
        MerchantOrder.store_id.label("sid"),
        func.count(MerchantOrder.id).label("cohort_count"),
        func.count(MerchantOrder.id).filter(
            ConsumerOrder.status == "paid", ConsumerOrder.paid_at.is_not(None),
        ).label("cohort_paid"),
    ).join(ConsumerOrder, ConsumerOrder.id == MerchantOrder.consumer_order_id)
      .where(MerchantOrder.created_at >= lo, MerchantOrder.created_at < hi)
      .group_by(MerchantOrder.store_id).subquery())

    refunds_sub = (select(
        MerchantOrder.store_id.label("sid"),
        func.count(RefundRecord.id).label("refund_count"),
        func.sum(RefundRecord.refund_cents).label("refund_cents"),
    ).join(AfterSaleRequest, AfterSaleRequest.id == RefundRecord.after_sale_request_id)
      .join(MerchantOrder, MerchantOrder.id == AfterSaleRequest.merchant_order_id)
      .where(*_refund_condition(lo, hi))
      .group_by(MerchantOrder.store_id).subquery())

    stmt = (select(
        Store.id, Store.name, Store.status,
        func.coalesce(created_sub.c.cohort_count, 0),
        func.coalesce(created_sub.c.cohort_paid, 0),
        func.coalesce(paid_sub.c.paid_count, 0),
        func.coalesce(paid_sub.c.gmv, Decimal("0")),
        func.coalesce(refunds_sub.c.refund_count, 0),
        func.coalesce(refunds_sub.c.refund_cents, 0),
    ).outerjoin(created_sub, created_sub.c.sid == Store.id)
     .outerjoin(paid_sub, paid_sub.c.sid == Store.id)
     .outerjoin(refunds_sub, refunds_sub.c.sid == Store.id)
     .order_by(func.coalesce(paid_sub.c.gmv, Decimal("0")).desc(), Store.id))
    if store_id is not None:
        stmt = stmt.where(Store.id == store_id)
    rows = db.execute(stmt.limit(limit)).all()
    items = []
    for sid, name, status, created, paid_cohort, paid_count, gmv, refund_count, cents in rows:
        gross = Decimal(gmv)
        refunds = Decimal(cents) / 100
        items.append({
            "id": str(sid), "name": name, "status": status,
            "created_suborders": int(created),
            "cohort_paid_suborders": int(paid_cohort),
            "cohort_conversion_percent": _percent(int(paid_cohort), int(created)),
            "paid_suborders": int(paid_count), "verified_gmv": money(gross),
            "verified_refunds": money(refunds), "refund_success_count": int(refund_count),
            "net_flow": money(gross - refunds),
        })
    return items


def product_performance(db: Session, lo, hi, store_id: uuid.UUID | None, limit: int,
                        *, only_sellable: bool = False, stock_threshold: int = 10,
                        days: int = 30):
    sales = (select(
        OrderItem.product_id.label("pid"),
        func.sum(OrderItem.quantity).label("units"),
        func.sum(OrderItem.line_total).label("gmv"),
    ).join(MerchantOrder, MerchantOrder.id == OrderItem.merchant_order_id)
      .join(ConsumerOrder, ConsumerOrder.id == MerchantOrder.consumer_order_id)
      .where(*_paid_condition(lo, hi))
      .group_by(OrderItem.product_id).subquery())
    stmt = (select(
        Product.id, Product.name, Product.sku, Product.status, Product.review_status,
        Product.stock_quantity, Product.deleted_at, Store.name, Store.status,
        func.coalesce(sales.c.units, 0), func.coalesce(sales.c.gmv, Decimal("0")),
    ).join(Store, Store.id == Product.store_id)
      .outerjoin(sales, sales.c.pid == Product.id))
    if store_id is not None:
        stmt = stmt.where(Product.store_id == store_id)
    if only_sellable:
        stmt = stmt.where(
            Product.deleted_at.is_(None), Product.status == "on_sale",
            Product.review_status == "approved", Store.status == "active",
        ).order_by(Product.stock_quantity.asc(), Product.id)
    else:
        stmt = stmt.order_by(func.coalesce(sales.c.gmv, Decimal("0")).desc(), Product.id)
    rows = db.execute(stmt.limit(limit)).all()
    result = []
    for pid, name, sku, status, review, stock, deleted, store_name, store_status, units, gmv in rows:
        units = int(units)
        is_sellable = deleted is None and status == "on_sale" and review == "approved" and store_status == "active"
        daily = Decimal(units) / days
        # 1-decimal-day estimate, NOT historical inventory turnover.
        cover = ((Decimal(stock) / daily).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
                 if daily > 0 else None)
        if not is_sellable:
            risk = "not_sellable"
        elif stock == 0:
            risk = "out_of_stock"
        elif stock <= stock_threshold:
            risk = "low_stock"
        elif units == 0:
            risk = "no_paid_sales"
        else:
            risk = "normal"
        result.append({
            "id": str(pid), "store_name": store_name, "name": name, "sku": sku,
            "status": status, "is_sellable": is_sellable,
            "stock": int(stock), "paid_units": units, "verified_gmv": money(gmv),
            "avg_daily_paid_units": str(daily.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
            "estimated_stock_cover_days": str(cover) if cover is not None else None,
            "risk": risk,
        })
    return result


def build_insights(db: Session, start: date | None, end: date | None,
                   store_id: uuid.UUID | None, threshold: int, limit: int) -> dict:
    first, last, lo, hi = dates(start, end)
    scope = _store(db, store_id)
    days = (last - first).days + 1

    if store_id is None:
        created, converted = db.execute(select(
            func.count(ConsumerOrder.id),
            func.count(ConsumerOrder.id).filter(
                ConsumerOrder.status == "paid", ConsumerOrder.paid_at.is_not(None),
            ),
        ).where(ConsumerOrder.created_at >= lo, ConsumerOrder.created_at < hi)).one()
        paid_count, gross = _count_and_sum(db, select(
            func.count(ConsumerOrder.id), func.sum(ConsumerOrder.total_amount),
        ).where(*_paid_condition(lo, hi)))
    else:
        created, converted = db.execute(select(
            func.count(MerchantOrder.id),
            func.count(MerchantOrder.id).filter(
                ConsumerOrder.status == "paid", ConsumerOrder.paid_at.is_not(None),
            ),
        ).join(ConsumerOrder, ConsumerOrder.id == MerchantOrder.consumer_order_id)
          .where(MerchantOrder.store_id == store_id,
                 MerchantOrder.created_at >= lo, MerchantOrder.created_at < hi)).one()
        paid_count, gross = _count_and_sum(db, select(
            func.count(MerchantOrder.id), func.sum(MerchantOrder.subtotal_amount),
        ).join(ConsumerOrder, ConsumerOrder.id == MerchantOrder.consumer_order_id)
          .where(MerchantOrder.store_id == store_id, *_paid_condition(lo, hi)))

    refunds_stmt = (select(func.count(RefundRecord.id),
                           func.sum(RefundRecord.refund_cents))
        .join(AfterSaleRequest, AfterSaleRequest.id == RefundRecord.after_sale_request_id)
        .join(MerchantOrder, MerchantOrder.id == AfterSaleRequest.merchant_order_id)
        .where(*_refund_condition(lo, hi)))
    if store_id is not None:
        refunds_stmt = refunds_stmt.where(MerchantOrder.store_id == store_id)
    refund_count, refund_cents = _count_and_sum(db, refunds_stmt)
    refund_yuan = refund_cents / 100

    paid_time = func.date(func.timezone("Asia/Shanghai", ConsumerOrder.paid_at))
    if store_id is None:
        trend_stmt = (select(paid_time, func.count(ConsumerOrder.id),
                             func.sum(ConsumerOrder.total_amount))
                      .where(*_paid_condition(lo, hi)).group_by(paid_time))
    else:
        trend_stmt = (select(paid_time, func.count(MerchantOrder.id),
                             func.sum(MerchantOrder.subtotal_amount))
                      .join(ConsumerOrder, ConsumerOrder.id == MerchantOrder.consumer_order_id)
                      .where(MerchantOrder.store_id == store_id, *_paid_condition(lo, hi))
                      .group_by(paid_time))
    refund_time = func.date(func.timezone("Asia/Shanghai", RefundRecord.verified_at))
    refund_trend = (select(refund_time, func.count(RefundRecord.id),
                           func.sum(RefundRecord.refund_cents))
                    .join(AfterSaleRequest, AfterSaleRequest.id == RefundRecord.after_sale_request_id)
                    .join(MerchantOrder, MerchantOrder.id == AfterSaleRequest.merchant_order_id)
                    .where(*_refund_condition(lo, hi)))
    if store_id is not None:
        refund_trend = refund_trend.where(MerchantOrder.store_id == store_id)
    refund_trend = refund_trend.group_by(refund_time)
    daily = {first + timedelta(days=i): {
        "date": (first + timedelta(days=i)).isoformat(),
        "paid_orders": 0, "gmv": "0.00", "refund_count": 0, "refunds": "0.00",
    } for i in range(days)}
    for day, count, total in db.execute(trend_stmt):
        daily[day]["paid_orders"], daily[day]["gmv"] = int(count), money(total)
    for day, count, cents in db.execute(refund_trend):
        daily[day]["refund_count"], daily[day]["refunds"] = int(count), money(Decimal(cents) / 100)

    stores = store_performance(db, lo, hi, store_id, limit)
    products = product_performance(db, lo, hi, store_id, limit, days=days,
                                   stock_threshold=threshold)
    inventory = product_performance(db, lo, hi, store_id, limit,
                                    only_sellable=True, days=days, stock_threshold=threshold)
    base_inventory = (select(func.count(Product.id))
        .join(Store, Store.id == Product.store_id)
        .where(Product.deleted_at.is_(None), Product.status == "on_sale",
               Product.review_status == "approved", Store.status == "active"))
    if store_id is not None:
        base_inventory = base_inventory.where(Product.store_id == store_id)
    sellable_count = int(db.scalar(base_inventory) or 0)
    return {
        "scope": scope,
        "window": {"start": first.isoformat(), "end": last.isoformat(),
                   "timezone": "Asia/Shanghai",
                   "generated_at": datetime.now(timezone.utc).isoformat()},
        "conversion": {
            "created_cohort": int(created), "cohort_paid_as_of_now": int(converted),
            "rate_percent": _percent(int(converted), int(created)),
            "denominator": "父订单" if store_id is None else "本店铺子订单",
            "note": "统计窗口内创建的订单，截止查询时已支付的比例；付款可发生在窗口之后。不是访问到支付的漏斗转化率。",
        },
        "cash_flow": {
            "paid_orders": paid_count, "verified_gmv": money(gross),
            "verified_refunds": money(refund_yuan),
            "net_verified_flow": money(gross - refund_yuan),
            "successful_refund_count": refund_count,
            "average_paid_order_value": money(gross / paid_count if paid_count else 0),
        },
        "daily": list(daily.values()),
        "stores": {"items": stores, "limit": limit},
        "products": {"items": products, "limit": limit},
        "inventory": {
            "items": inventory, "limit": limit, "sellable_count": sellable_count,
            "threshold": threshold,
            "note": "基于当前可售库存和所选日期内可信已付销量估算静态可售覆盖天数；不是标准库存周转率。无已付销量时覆盖天数为空。库存为实时快照。",
        },
    }


@router.get("/stores")
def stores(db: Db, admin: Admin, q: str | None = Query(default=None, max_length=80),
           limit: int = Query(default=100, ge=1, le=200)):
    stmt = select(Store.id, Store.name, Store.status).order_by(Store.name, Store.id)
    if q and q.strip():
        stmt = stmt.where(Store.name.ilike("%" + q.strip().replace("%", "\\%").replace("_", "\\_") + "%", escape="\\"))
    rows = db.execute(stmt.limit(limit)).all()
    return {"items": [{"id": str(id), "name": name, "status": status}
                      for id, name, status in rows], "limit": limit}


@router.get("/insights")
def insights(db: Db, admin: Admin,
             start: date | None = Query(default=None),
             end: date | None = Query(default=None),
             store_id: uuid.UUID | None = Query(default=None),
             low_stock_threshold: int = Query(default=10, ge=0, le=100),
             limit: int = Query(default=30, ge=1, le=100)):
    return build_insights(db, start, end, store_id, low_stock_threshold, limit)


@router.get("/export/{kind}.csv")
def export_details(db: Db, admin: Admin,
                   kind: Literal["daily", "stores", "products", "inventory"],
                   start: date | None = Query(default=None),
                   end: date | None = Query(default=None),
                   store_id: uuid.UUID | None = Query(default=None),
                   low_stock_threshold: int = Query(default=10, ge=0, le=100)):
    data = build_insights(db, start, end, store_id, low_stock_threshold, MAX_CSV_ROWS + 1)
    headers = {
        "daily": ["日期(北京时间)", "可信支付订单数", "可信成交额(CNY)", "可信退款成功笔数", "已验证退款额(CNY)"],
        "stores": ["店铺", "店铺状态", "窗口创建子订单数", "创建队列已付款子订单", "创建队列支付转化率(%)",
                   "窗口确认付款子订单数", "可信成交额(CNY)", "已验证退款额(CNY)", "净验证资金流(CNY)"],
        "products": ["店铺", "商品", "SKU", "当前在售", "窗口可信已付销量(件)",
                     "销售金额(CNY)", "实时库存(件)", "日均已付销量(件)"],
        "inventory": ["店铺", "商品", "SKU", "实时库存(件)", "窗口可信已付销量(件)",
                      "静态覆盖天数估算", "风险等级"],
    }
    if kind == "daily":
        rows = [[x["date"], x["paid_orders"], x["gmv"], x["refund_count"], x["refunds"]]
                for x in data["daily"]]
    elif kind == "stores":
        rows = [[safe_csv_cell(x["name"]), x["status"], x["created_suborders"],
                 x["cohort_paid_suborders"], x["cohort_conversion_percent"] or "",
                 x["paid_suborders"], x["verified_gmv"], x["verified_refunds"],
                 x["net_flow"]] for x in data["stores"]["items"]]
    elif kind == "products":
        rows = [[safe_csv_cell(x["store_name"]), safe_csv_cell(x["name"]),
                 safe_csv_cell(x["sku"]), "是" if x["is_sellable"] else "否",
                 x["paid_units"], x["verified_gmv"], x["stock"],
                 x["avg_daily_paid_units"]] for x in data["products"]["items"]]
    else:
        rows = [[safe_csv_cell(x["store_name"]), safe_csv_cell(x["name"]),
                 safe_csv_cell(x["sku"]), x["stock"], x["paid_units"],
                 x["estimated_stock_cover_days"] or "", x["risk"]]
                for x in data["inventory"]["items"]]
    if len(rows) > MAX_CSV_ROWS:
        raise HTTPException(422, "导出超过5000行，请按店铺缩小范围后重试")
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(headers[kind])
    writer.writerows(rows)
    suffix = "all" if store_id is None else str(store_id)
    filename = f'xianlinji-{kind}-{suffix}-{data["window"]["start"]}-{data["window"]["end"]}.csv'
    return Response(
        content="\ufeff" + output.getvalue(), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"',
                 "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )

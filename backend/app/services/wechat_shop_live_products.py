"""Review product sales and successful refunds from verified livestream snapshots."""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from sqlalchemy import BigInteger, String, and_, case, cast, column, func, literal, null, select, true, union_all
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql.selectable import CTE

from app.models.store import Store
from app.models.wechat_shop_trade import WechatShopLiveBinding as Binding, WechatShopOrder as Order, WechatShopRefund as Refund
from app.services.wechat_shop_live_compare import CompareScope, comparison_query
from app.services.wechat_shop_live_report import live_orders, live_refunds
from app.services.wechat_shop_snapshots import REFUND_SUCCESSES

ProductLevel = Literal["product", "sku"]
ProductView = Literal["summary", "sessions", "orders", "refunds", "unassigned"]


@dataclass(frozen=True)
class ProductSelection:
    store_id: UUID
    shop_appid: str
    product_id: str
    sku_id: str | None


def product_sessions(scope: CompareScope, merchant_id: UUID | None, session_id: UUID | None = None):
    query = comparison_query(scope, merchant_id).add_columns(Binding.shop_appid, Binding.finder_id, Binding.live_id)
    if session_id is not None:
        query = query.where(Binding.session_id == session_id)
    return query.order_by(None).cte("live_product_sessions")


@dataclass
class ProductDatasets:
    sessions: CTE
    lines: CTE
    refunds: CTE

    def summary(self, level: ProductLevel, selection: ProductSelection | None = None, *, by_session: bool = False):
        lines, refunds = self.lines, self.refunds
        # Keep sales and refunds as separate rows so multiple refunds cannot multiply sales.
        events = union_all(
            select(lines.c.session_id, lines.c.store_id, lines.c.shop_appid, lines.c.product_id, lines.c.sku_id,
                   lines.c.title, lines.c.sku_label, lines.c.quantity.label("paid_quantity"), lines.c.order_snapshot_id,
                   literal(False).label("is_refund"), cast(null(), BigInteger).label("refund_cents"),
                   cast(null(), BigInteger).label("refund_quantity")).where(lines.c.cash_paid),
            select(refunds.c.session_id, refunds.c.store_id, refunds.c.shop_appid, refunds.c.product_id, refunds.c.sku_id,
                   refunds.c.title, refunds.c.sku_label, literal(0), cast(null(), lines.c.order_snapshot_id.type),
                   literal(True), refunds.c.amount_cents, refunds.c.quantity).where(self.attributed(level)),
        ).subquery()
        group = [events.c.store_id, events.c.shop_appid, events.c.product_id]
        sku = events.c.sku_id if level == "sku" else cast(null(), String)
        if level == "sku":
            group.append(sku)
        if by_session:
            group.append(events.c.session_id)
        refund_count = func.count().filter(events.c.is_refund)
        result = select(
            *group, *([sku.label("sku_id")] if level == "product" else []),
            func.max(events.c.title).label("title"),
            (func.max(events.c.sku_label) if level == "sku" else cast(null(), String)).label("sku_label"),
            func.sum(events.c.paid_quantity).label("paid_quantity"),
            func.count(func.distinct(events.c.order_snapshot_id)).label("paid_orders"),
            refund_count.label("refunds"),
            case((refund_count == 0, 0), else_=func.sum(events.c.refund_quantity)).label("refund_quantity"),
            case((refund_count == 0, 0), else_=func.sum(events.c.refund_cents)).label("refund_cents"),
            func.count().filter(events.c.is_refund & events.c.refund_quantity.is_(None)).label("unknown_refund_quantity"),
            func.count().filter(events.c.is_refund & events.c.refund_cents.is_(None)).label("unknown_refund_cents"),
            func.count(func.distinct(events.c.session_id)).label("session_count"),
        ).group_by(*group)
        grouped = filter_selection(result, events, level, selection).subquery()
        session = self.sessions
        query = select(grouped, Store.name.label("store_name")).join(Store, Store.id == grouped.c.store_id)
        if by_session:
            query = query.add_columns(session.c.title.label("session_title"), session.c.started_at).join(
                session, session.c.session_id == grouped.c.session_id,
            ).order_by(session.c.started_at.desc().nulls_last())
        return query.order_by(grouped.c.paid_quantity.desc(), grouped.c.refund_cents.desc().nulls_last(),
                              grouped.c.store_id, grouped.c.shop_appid, grouped.c.product_id, grouped.c.sku_id,
                              *([grouped.c.session_id] if by_session else []))

    def attributed(self, level: ProductLevel):
        statuses = ("sku",) if level == "sku" else ("product", "sku")
        return self.refunds.c.attribution.in_(statuses)

    def detail(self, view: ProductView, level: ProductLevel, selection: ProductSelection | None = None):
        if view == "orders":
            records = self.lines
            query = select(records).where(records.c.cash_paid)
            ordering = (records.c.paid_at.desc().nulls_last(), records.c.order_snapshot_id, records.c.product_id, records.c.sku_id)
        else:
            records = self.refunds
            attribution = records.c.attribution == "unassigned" if view == "unassigned" else self.attributed(level)
            query = select(records).where(attribution)
            ordering = (records.c.wechat_updated_at.desc(), records.c.refund_snapshot_id)
        return filter_selection(query, records, level, selection).add_columns(
            self.sessions.c.title.label("session_title"), self.sessions.c.started_at, self.sessions.c.store_name,
        ).join(self.sessions, self.sessions.c.session_id == records.c.session_id).order_by(*ordering)

    def quality(self, db):
        attribution = self.refunds.c.attribution
        unassigned = attribution == "unassigned"
        result = db.execute(select(
            func.count().filter(unassigned).label("unassigned_refunds"),
            func.count().filter(unassigned & self.refunds.c.amount_cents.is_(None)).label("unassigned_unknown_cents"),
            func.sum(self.refunds.c.amount_cents).filter(unassigned).label("unassigned_refund_cents"),
            func.count().filter(attribution == "product").label("product_only_refunds"),
        )).mappings().one()
        return dict(result)


def filter_selection(query, records, level, selection):
    if selection is None:
        return query
    query = query.where(records.c.store_id == selection.store_id, records.c.shop_appid == selection.shop_appid,
                        records.c.product_id == selection.product_id)
    return query.where(records.c.sku_id.is_not_distinct_from(selection.sku_id)) if level == "sku" else query


def product_datasets(sessions) -> ProductDatasets:
    orders = live_orders(sessions)
    source_items = func.jsonb_array_elements(Order.items).table_valued(column("value", JSONB)).lateral()
    raw = source_items.c.value
    product_id = func.nullif(raw["product_id"].astext, "")
    sku_id = func.nullif(raw["sku_id"].astext, "")
    identity = (orders.c.session_id, orders.c.store_id, orders.c.shop_appid, orders.c.order_snapshot_id,
                orders.c.order_id, orders.c.cash_paid, orders.c.paid_at)
    lines = (select(
        *identity, product_id.label("product_id"), sku_id.label("sku_id"),
        func.max(func.nullif(raw["title"].astext, "")).label("title"),
        func.max(func.nullif(raw["sku_label"].astext, "")).label("sku_label"),
        func.sum(raw["quantity"].as_integer()).label("quantity"),
    ).select_from(orders).join(Order, Order.id == orders.c.order_snapshot_id).join(source_items, true())
             .where(product_id.is_not(None)).group_by(*identity, product_id, sku_id).cte("live_product_lines"))

    purchased_products = select(lines.c.order_snapshot_id, lines.c.product_id, func.max(lines.c.title).label("title")).group_by(
        lines.c.order_snapshot_id, lines.c.product_id,
    ).subquery()
    refunds = live_refunds(orders)
    match_sku = and_(lines.c.order_snapshot_id == refunds.c.order_snapshot_id,
                     lines.c.product_id == Refund.product_id, lines.c.sku_id == Refund.sku_id)
    match_product = and_(purchased_products.c.order_snapshot_id == refunds.c.order_snapshot_id,
                         purchased_products.c.product_id == Refund.product_id)
    refund_events = (select(
        refunds.c.session_id, refunds.c.store_id, refunds.c.shop_appid, refunds.c.order_snapshot_id, refunds.c.order_id,
        refunds.c.refund_snapshot_id, refunds.c.refund_id, refunds.c.wechat_updated_at, Refund.product_id, Refund.sku_id,
        purchased_products.c.title, lines.c.sku_label, Refund.quantity, refunds.c.amount_cents,
        case((lines.c.order_snapshot_id.is_not(None), "sku"), (purchased_products.c.order_snapshot_id.is_not(None), "product"),
             else_="unassigned").label("attribution"),
    ).select_from(refunds).join(Refund, Refund.id == refunds.c.refund_snapshot_id)
                     .outerjoin(purchased_products, match_product).outerjoin(lines, match_sku)
                     .where(refunds.c.status.in_(REFUND_SUCCESSES)).cte("live_product_refunds"))
    return ProductDatasets(sessions, lines, refund_events)


def product_page(db, datasets: ProductDatasets, view: ProductView, level: ProductLevel,
                 selection: ProductSelection | None, limit: int, offset: int):
    if view in ("summary", "sessions"):
        query = datasets.summary(level, selection, by_session=view == "sessions")
    else:
        query = datasets.detail(view, level, selection)
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    items = db.execute(query.limit(limit).offset(offset)).mappings().all()
    return {"items": [dict(row) for row in items], "total": total,
            "quality": datasets.quality(db) if view == "summary" else None}

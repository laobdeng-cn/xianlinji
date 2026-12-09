"""Summarize one verified WeChat livestream using local trade and fund evidence."""

from typing import Literal

from sqlalchemy import BigInteger, Date, DateTime, String, Uuid, and_, case, cast, column, func, literal, null, or_, select, true, union, union_all
from sqlalchemy.dialects.postgresql import JSONB, array
from sqlalchemy.orm import Session

from app.models.wechat_shop_period import WechatShopPeriod as Period, WechatShopPeriodCase as PeriodCase, WechatShopPeriodFlow as Flow
from app.models.wechat_shop_trade import (
    WechatShopLiveBinding as Binding, WechatShopOrder as Order, WechatShopRefund as Refund,
    WechatShopSettlement as Settlement, WechatShopSettlementReview as Review,
)
from app.services.wechat_shop_live import exact_live_source
from app.services.wechat_shop_period_review import ACTIVE_CASES
from app.services.wechat_shop_settlement_review import DIFFERENCE_STATUSES, OPEN_STATES
from app.services.wechat_shop_snapshots import REFUND_SUCCESSES

ReportTab = Literal["orders", "refunds", "funds", "unassigned", "fund_reviews"]
OrderTriage = Literal["all", "paid", "waiting", "unchecked", "stale", "review"]
FUND_TYPES = (1, 3, 10, 11, 12)
WAITING = ("pending_settlement", "partial_settlement", "awaiting_statement")
LINKED_FLOWS = ("matched", "pending_check", "amount_difference", "check_incomplete")


def live_orders(bindings):
    return select(
        bindings.c.session_id, bindings.c.store_id, bindings.c.shop_appid,
        Order.id.label("order_snapshot_id"), Order.order_id, Order.paid_at, Order.cash_paid,
        Order.order_amount_cents, Order.wechat_created_at, Order.wechat_updated_at,
    ).select_from(bindings).join(Order, exact_live_source(bindings.c)).cte("live_report_orders")


def live_refunds(orders):
    return select(
        orders.c.session_id, orders.c.store_id, orders.c.shop_appid,
        Refund.id.label("refund_snapshot_id"), Refund.refund_id, Refund.order_id, Refund.status, Refund.amount_cents,
        Refund.wechat_updated_at, orders.c.order_snapshot_id,
    ).select_from(orders).join(Refund, and_(
        Refund.order_id == orders.c.order_id, Refund.store_id == orders.c.store_id, Refund.shop_appid == orders.c.shop_appid,
    )).cte("live_report_refunds")


def order_rows(orders, refunds):
    revisions = select(
        refunds.c.order_snapshot_id, func.count().label("count"),
        func.max(refunds.c.wechat_updated_at).label("last_update"),
        func.sum(refunds.c.amount_cents).filter(refunds.c.status.in_(REFUND_SUCCESSES)).label("refund_cents"),
    ).group_by(refunds.c.order_snapshot_id).subquery()
    stale = or_(
        cast(Settlement.evidence["order_revision"].astext, DateTime(timezone=True)).is_distinct_from(orders.c.wechat_updated_at),
        cast(Settlement.evidence["refund_revision"].astext, DateTime(timezone=True)).is_distinct_from(revisions.c.last_update),
        Settlement.evidence["refund_count"].as_integer().is_distinct_from(func.coalesce(revisions.c.count, 0)),
    )
    review_state = func.coalesce(Review.status, case((Settlement.status.in_(DIFFERENCE_STATUSES), "unhandled"), else_="none"))
    return select(
        orders.c.session_id, orders.c.order_snapshot_id, orders.c.order_id, orders.c.cash_paid, orders.c.paid_at, orders.c.wechat_created_at,
        orders.c.order_amount_cents, func.coalesce(revisions.c.refund_cents, 0).label("refund_cents"),
        func.coalesce(Settlement.status, "unchecked").label("settlement_status"), Settlement.checked_at,
        Settlement.settlement_day, (Settlement.checked_at.is_not(None) & stale).label("stale"),
        review_state.label("review_status"),
    ).select_from(orders).outerjoin(
        revisions, revisions.c.order_snapshot_id == orders.c.order_snapshot_id,
    ).outerjoin(Settlement, Settlement.order_snapshot_id == orders.c.order_snapshot_id).outerjoin(
        Review, Review.order_snapshot_id == orders.c.order_snapshot_id,
    ).cte("live_report_order_rows")


def cached_flows(orders):
    item = func.jsonb_array_elements(Settlement.evidence["flows"]).table_valued(
        column("value", JSONB),
    ).lateral()
    raw = item.c.value
    booked_at = cast(raw["booked_at"].astext, DateTime(timezone=True))
    return select(
        raw["id"].astext.label("flow_id"), raw["kind"].as_integer().label("kind"),
        raw["direction"].as_integer().label("direction"), raw["cents"].astext.cast(BigInteger).label("cents"),
        booked_at.label("booked_at"), cast(func.timezone("Asia/Shanghai", booked_at), Date).label("booked_day"),
        orders.c.session_id, orders.c.store_id, orders.c.shop_appid, orders.c.order_snapshot_id, orders.c.order_id,
    ).select_from(orders).join(Settlement, Settlement.order_snapshot_id == orders.c.order_snapshot_id).join(
        item, true(),
    ).where(raw["kind"].as_integer().in_(FUND_TYPES), raw["id"].astext.is_not(None)).distinct().cte("live_report_cached_flows")


def statement_flows(bindings, orders, refunds, cached):
    shops = select(bindings.c.store_id, bindings.c.shop_appid).distinct().subquery()
    active = select(
        Period.id, Period.day, Period.published_generation, Period.store_id, Period.shop_appid,
    ).join(shops, and_(shops.c.store_id == Period.store_id, shops.c.shop_appid == Period.shop_appid)).where(
        Period.published_generation.is_not(None),
    ).cte("live_report_active_days")
    key = (Flow.period_id, Flow.generation, Flow.flow_id)
    published = and_(active.c.id == Flow.period_id, active.c.published_generation == Flow.generation)
    scoped_keys = select(*key).select_from(Flow).join(active, published)

    def same_shop(source):
        return and_(source.c.store_id == active.c.store_id, source.c.shop_appid == active.c.shop_appid)

    # A flow is relevant if the current ledger, its reference, or its prior snapshot points to a session.
    candidates = union(
        scoped_keys.add_columns(orders.c.session_id).join(
            orders, same_shop(orders) & (orders.c.order_snapshot_id == Flow.order_snapshot_id),
        ),
        scoped_keys.add_columns(orders.c.session_id).join(
            orders, same_shop(orders) & Flow.order_refs.contains(array([orders.c.order_id], type_=String(64))),
        ),
        scoped_keys.add_columns(refunds.c.session_id).join(
            refunds, same_shop(refunds) & Flow.refund_refs.contains(array([refunds.c.refund_id], type_=String(64))),
        ),
        scoped_keys.add_columns(cached.c.session_id).join(
            cached, same_shop(cached) & (cached.c.flow_id == Flow.flow_id),
        ),
    ).cte("live_report_statement_candidates")
    known_order = and_(orders.c.order_snapshot_id.is_not(None), Flow.dirty.is_(False), Flow.outcome.in_(LINKED_FLOWS))
    issue = case(
        (Flow.issue.is_not(None), Flow.issue),
        (~Flow.kind.in_(FUND_TYPES), "unsupported_type"),
        (Flow.dirty.is_(True), "pending_link"),
        (~known_order, "unassigned"),
        else_=cast(null(), String),
    )
    statement = select(
        candidates.c.session_id, Flow.flow_id, Flow.kind, Flow.direction, Flow.cents, Flow.booked_at,
        active.c.day.label("booked_day"), active.c.id.label("period_id"), orders.c.order_snapshot_id, orders.c.order_id,
        literal("statement").label("source"), PeriodCase.status.label("review_status"), issue.label("issue"),
    ).select_from(candidates).join(Flow, and_(
        Flow.period_id == candidates.c.period_id, Flow.generation == candidates.c.generation,
        Flow.flow_id == candidates.c.flow_id,
    )).join(active, published).outerjoin(
        orders, and_(orders.c.order_snapshot_id == Flow.order_snapshot_id, orders.c.session_id == candidates.c.session_id),
    ).outerjoin(PeriodCase, and_(PeriodCase.period_id == Flow.period_id, PeriodCase.flow_id == Flow.flow_id)).where(
        or_(Flow.kind.in_(FUND_TYPES), Flow.kind.is_(None), select(cached.c.flow_id).where(
            cached.c.flow_id == Flow.flow_id, cached.c.session_id == candidates.c.session_id,
        ).exists()),
    ).cte("live_report_statement_flows")
    return active, statement


def fund_rows(bindings, orders, refunds):
    cached = cached_flows(orders)
    active, statement = statement_flows(bindings, orders, refunds, cached)
    fallback = select(
        cached.c.session_id, cached.c.flow_id, cached.c.kind, cached.c.direction, cached.c.cents,
        cached.c.booked_at, cached.c.booked_day, active.c.id.label("period_id"), cached.c.order_snapshot_id,
        cached.c.order_id, literal("order").label("source"), cast(null(), String).label("review_status"),
        case((active.c.id.is_not(None), "statement_missing"), else_=cast(null(), String)).label("issue"),
    ).select_from(cached).outerjoin(active, and_(
        active.c.day == cached.c.booked_day, active.c.store_id == cached.c.store_id, active.c.shop_appid == cached.c.shop_appid,
    )).where(~select(statement.c.flow_id).where(
        statement.c.session_id == cached.c.session_id, statement.c.flow_id == cached.c.flow_id,
    ).exists())
    candidates = union_all(select(statement), fallback).cte("live_report_fund_candidates")
    partitions = (candidates.c.session_id, candidates.c.flow_id)
    ranked = select(
        candidates, func.count().over(partition_by=partitions).label("occurrences"),
        func.row_number().over(partition_by=partitions, order_by=(
            candidates.c.booked_day.nulls_last(), candidates.c.period_id, candidates.c.order_snapshot_id,
        )).label("rank"),
    ).subquery()
    # A duplicate with competing references cannot be assigned to an order or added to the totals.
    return select(
        ranked.c.session_id, ranked.c.flow_id, ranked.c.kind, ranked.c.direction, ranked.c.cents, ranked.c.booked_at,
        ranked.c.booked_day, ranked.c.period_id, ranked.c.source, ranked.c.review_status,
        case((ranked.c.occurrences == 1, ranked.c.order_snapshot_id), else_=cast(null(), Uuid)).label("order_snapshot_id"),
        case((ranked.c.occurrences == 1, ranked.c.order_id), else_=cast(null(), String)).label("order_id"),
        case((ranked.c.occurrences > 1, "ambiguous_flow"), else_=ranked.c.issue).label("issue"),
    ).where(ranked.c.rank == 1).cte("live_report_fund_rows")


def report_datasets(session_ids):
    bindings = select(
        Binding.session_id, Binding.store_id, Binding.shop_appid, Binding.finder_id, Binding.live_id,
    ).where(Binding.session_id.in_(session_ids)).cte("live_report_bindings")
    sources = live_orders(bindings)
    refunds = live_refunds(sources)
    return order_rows(sources, refunds), refunds, fund_rows(bindings, sources, refunds)


def report_summaries(db, session_ids, orders, refunds, funds):
    summaries = {sid: dict(orders=0, paid_orders=0, paid_cents=0, unknown_paid=0, waiting=0, unchecked=0, stale=0,
                           open_order_reviews=0, refunds=0, refund_cents=0, unknown_refunds=0, booked_flows=0,
                           unassigned_flows=0, open_fund_reviews=0, funds=[]) for sid in session_ids}
    order_totals = db.execute(select(
        orders.c.session_id, func.count().label("orders"), func.count().filter(orders.c.cash_paid).label("paid_orders"),
        func.coalesce(func.sum(orders.c.order_amount_cents).filter(orders.c.cash_paid), 0).label("paid_cents"),
        func.count().filter(orders.c.cash_paid, orders.c.order_amount_cents.is_(None)).label("unknown_paid"),
        func.count().filter(orders.c.cash_paid, orders.c.settlement_status.in_(WAITING)).label("waiting"),
        func.count().filter(orders.c.cash_paid, orders.c.settlement_status == "unchecked").label("unchecked"),
        func.count().filter(orders.c.stale).label("stale"),
        func.count().filter(orders.c.review_status.in_(OPEN_STATES)).label("open_order_reviews"),
    ).group_by(orders.c.session_id)).mappings()
    for row in order_totals:
        values = dict(row)
        key = values.pop("session_id")
        summaries[key].update(values, paid_cents=int(row["paid_cents"]))
    refund_totals = db.execute(select(
        refunds.c.session_id, func.count(), func.coalesce(func.sum(refunds.c.amount_cents), 0),
        func.count().filter(refunds.c.amount_cents.is_(None)),
    ).where(refunds.c.status.in_(REFUND_SUCCESSES)).group_by(refunds.c.session_id))
    for key, count, cents, unknown in refund_totals:
        summaries[key].update(refunds=count, refund_cents=int(cents), unknown_refunds=unknown)
    applicable = funds.c.issue.is_(None)
    groups = db.execute(select(
        funds.c.session_id, funds.c.kind, funds.c.direction, applicable, func.sum(funds.c.cents), func.count(),
        func.count().filter(funds.c.review_status.in_(ACTIVE_CASES)),
    ).group_by(funds.c.session_id, funds.c.kind, funds.c.direction, applicable).order_by(funds.c.kind, funds.c.direction))
    for key, kind, direction, included, cents, count, open_count in groups:
        summary = summaries[key]
        summary["open_fund_reviews"] += open_count
        if included:
            summary["booked_flows"] += count
            summary["funds"].append({"kind": kind, "direction": direction, "cents": int(cents), "count": count})
        else:
            summary["unassigned_flows"] += count
    return summaries


def live_shop_report(db: Session, binding: Binding, tab: ReportTab, limit: int, offset: int, *,
                     kind: int | None = None, direction: int | None = None, order_filter: OrderTriage = "all") -> dict:
    session_ids = [binding.session_id]
    orders, refunds, funds = report_datasets(session_ids)
    summary = report_summaries(db, session_ids, orders, refunds, funds)[binding.session_id]

    if tab == "orders":
        query = select(orders)
        if order_filter == "paid":
            query = query.where(orders.c.cash_paid)
        elif order_filter == "waiting":
            query = query.where(orders.c.cash_paid, orders.c.settlement_status.in_(WAITING))
        elif order_filter == "unchecked":
            query = query.where(orders.c.cash_paid, orders.c.settlement_status == "unchecked")
        elif order_filter == "stale":
            query = query.where(orders.c.stale)
        elif order_filter == "review":
            query = query.where(orders.c.review_status.in_(OPEN_STATES))
        ordering = (orders.c.paid_at.desc().nulls_last(), orders.c.wechat_created_at.desc(), orders.c.order_snapshot_id)
    elif tab == "refunds":
        query = select(refunds).where(refunds.c.status.in_(REFUND_SUCCESSES))
        ordering = (refunds.c.wechat_updated_at.desc(), refunds.c.refund_snapshot_id)
    else:
        criterion = {
            "funds": funds.c.issue.is_(None), "unassigned": funds.c.issue.is_not(None),
            "fund_reviews": funds.c.review_status.in_(ACTIVE_CASES),
        }
        query = select(funds).where(criterion[tab])
        if kind is not None:
            query = query.where(funds.c.kind == kind)
        if direction is not None:
            query = query.where(funds.c.direction == direction)
        ordering = (funds.c.booked_day.desc().nulls_last(), funds.c.booked_at.desc().nulls_last(), funds.c.flow_id)

    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.execute(query.order_by(*ordering).limit(limit).offset(offset)).mappings().all()
    return {"summary": summary, "items": [dict(row) for row in rows], "total": total}

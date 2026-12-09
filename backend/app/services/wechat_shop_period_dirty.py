"""Invalidate reverse checks when an authoritative local source changes."""

from uuid import UUID

from sqlalchemy import or_, update
from sqlalchemy.orm import Session

from app.models.wechat_shop_period import WechatShopPeriod as Period, WechatShopPeriodFlow as Flow


def mark_period_flows(db: Session, store_id: UUID, appid: str, *,
                      orders: set[str] | None = None, refunds: set[str] | None = None) -> None:
    links = []
    if orders:
        links.extend([Flow.order_refs.overlap(sorted(orders)), Flow.resolved_order.in_(orders)])
    if refunds:
        links.append(Flow.refund_refs.overlap(sorted(refunds)))
    if links:
        db.execute(update(Flow).where(
            Flow.period_id == Period.id, Flow.generation == Period.published_generation,
            Period.store_id == store_id, Period.shop_appid == appid, Flow.dirty.is_(False), or_(*links),
        ).values(dirty=True))

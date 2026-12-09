"""Attribute WeChat Shop snapshots using the provider's exact live source."""

from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.models.wechat_shop_trade import WechatShopLiveBinding, WechatShopOrder, WechatShopRefund
from app.services.wechat_shop_snapshots import REFUND_SUCCESSES

LIVE_SCENE = 2
OTHER_SCENES = (1, 3, 4, 5, 6)
EMPTY_SHOP_METRICS = {"orders": 0, "paid_orders": 0, "gross_cents": 0, "refund_cents": 0}


def exact_live_source(binding=WechatShopLiveBinding):
    order = WechatShopOrder
    return and_(order.source_scene == LIVE_SCENE, order.store_id == binding.store_id,
                order.shop_appid == binding.shop_appid, order.source_finder_id == binding.finder_id,
                order.source_live_id == binding.live_id)


def unknown_order_scene(scene):
    return or_(scene.is_(None), scene.not_in((LIVE_SCENE, *OTHER_SCENES)))


def source_view(scene: int | None, finder_id: str | None, live_id: str | None,
                session_id: UUID | None, title: str | None) -> dict:
    return {
        "status": "attributed" if session_id else "other_channel" if scene in OTHER_SCENES else "pending",
        "scene": scene,
        "finder_id": finder_id,
        "live_id": live_id,
        "session_id": session_id,
        "session_title": title,
    }


def binding_view(binding: WechatShopLiveBinding | None) -> dict | None:
    if binding is None:
        return None
    return {
        "shop_appid": binding.shop_appid, "finder_id": binding.finder_id, "live_id": binding.live_id,
        "title": binding.title, "started_at": binding.started_at, "evidence_order_id": binding.evidence_order_id,
        "verified_at": binding.verified_at,
    }


def shop_session_metrics(db: Session, ids: list[UUID]) -> dict[UUID, dict]:
    if not ids:
        return {}
    order, refund, binding = WechatShopOrder, WechatShopRefund, WechatShopLiveBinding
    matched = (select(binding.session_id, order.store_id, order.shop_appid, order.order_id,
                      order.cash_paid, order.order_amount_cents)
               .select_from(binding).join(order, exact_live_source())
               .where(binding.session_id.in_(ids)).cte("matched_wechat_shop_orders"))
    linked = and_(refund.store_id == matched.c.store_id, refund.shop_appid == matched.c.shop_appid,
                  refund.order_id == matched.c.order_id)
    # Aggregate refund rows before joining so multiple refunds cannot multiply order totals.
    refunds = (select(matched.c.session_id, func.sum(refund.amount_cents).label("amount"))
               .select_from(matched).join(refund, linked).where(refund.status.in_(REFUND_SUCCESSES))
               .group_by(matched.c.session_id).subquery())
    rows = db.execute(select(matched.c.session_id, func.count(), func.count().filter(matched.c.cash_paid),
                             func.sum(matched.c.order_amount_cents).filter(matched.c.cash_paid), refunds.c.amount)
                      .select_from(matched).outerjoin(refunds, refunds.c.session_id == matched.c.session_id)
                      .group_by(matched.c.session_id, refunds.c.amount))
    return {sid: {"orders": total, "paid_orders": paid, "gross_cents": int(gross or 0), "refund_cents": int(refund_total or 0)}
            for sid, total, paid, gross, refund_total in rows}

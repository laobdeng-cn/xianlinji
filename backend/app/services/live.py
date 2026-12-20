"""Live click proof and verified order, sales and refund metrics."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

import jwt
from sqlalchemy import and_, case, distinct, func, or_, select
from sqlalchemy.orm import Session

from app.core.security import TOKEN_ISSUER, jwt_key
from app.models.after_sales import AfterSaleItem
from app.models.coupon import CouponCampaign, CouponClaim
from app.models.live import LiveSession, LiveSessionProduct
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.product import Product
from app.models.refund import RefundRecord
from app.services.after_sales import confirmed_refund, full_refund
from app.services.catalog import product_catalog, public_product_conditions

LIVE_AUDIENCE = "xianlinji-live-visit"
LIVE_VISIT_TTL = timedelta(hours=24)
PUBLIC_STATUSES = ("scheduled", "live", "ended")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def available_live_coupons(store_id: UUID):
    now = utc_now()
    claimed = select(func.count()).select_from(CouponClaim).where(
        CouponClaim.campaign_id == CouponCampaign.id,
    ).correlate(CouponCampaign).scalar_subquery()
    return select(CouponCampaign).where(
        CouponCampaign.starts_at <= now, CouponCampaign.ends_at > now,
        claimed < CouponCampaign.quantity_limit,
        (CouponCampaign.scope_type == "all") |
        ((CouponCampaign.scope_type == "store") & (CouponCampaign.store_id == store_id)),
    )


def active_live_coupon(db: Session, row: LiveSession) -> CouponCampaign | None:
    if not row.active_coupon_id or row.status == "ended":
        return None
    return db.scalar(available_live_coupons(row.store_id).where(CouponCampaign.id == row.active_coupon_id))


def public_session_products(statement, session_id: UUID):
    return (product_catalog(statement)
            .join(LiveSessionProduct, LiveSessionProduct.product_id == Product.id)
            .where(LiveSessionProduct.session_id == session_id, *public_product_conditions()))


def live_visit_token(session_id: UUID, product_id: UUID, expires_at: datetime) -> str:
    return jwt.encode({
        "sub": str(session_id), "product": str(product_id), "iss": TOKEN_ISSUER,
        "aud": LIVE_AUDIENCE, "exp": expires_at,
    }, jwt_key(), algorithm="HS256")


def live_source(token: str, product_id: UUID) -> UUID | None:
    try:
        claims = jwt.decode(token, jwt_key(), algorithms=["HS256"], issuer=TOKEN_ISSUER, audience=LIVE_AUDIENCE,
                            options={"require": ["sub", "product", "iss", "aud", "exp"]})
        return UUID(claims["sub"]) if claims["product"] == str(product_id) else None
    except (jwt.InvalidTokenError, ValueError, TypeError):
        return None


def order_live_sources(db: Session, tokens: dict[UUID, str], stores_by_product: dict[UUID, UUID]) -> dict[UUID, UUID]:
    if not tokens:
        return {}
    decoded = {product_id: live_source(tokens[product_id], product_id)
               for product_id in tokens.keys() & stores_by_product.keys()}
    candidates = {session_id for session_id in decoded.values() if session_id is not None}
    if not candidates:
        return {}
    sessions = dict(db.execute(select(LiveSession.id, LiveSession.store_id).where(
        LiveSession.id.in_(candidates), LiveSession.status.in_(("live", "ended")),
    )).all())
    # A click obtained while live remains attributable after the session ends
    # or the product is unpinned. The normal checkout still validates the product.
    return {product_id: session_id for product_id, session_id in decoded.items()
            if session_id in sessions and sessions[session_id] == stores_by_product[product_id]}


def session_metrics(db: Session, session_ids: list[UUID]) -> dict[UUID, dict]:
    if not session_ids:
        return {}
    paid = and_(
        ConsumerOrder.status == "paid",
        ConsumerOrder.paid_at.is_not(None),
        or_(ConsumerOrder.wx_transaction_id.is_not(None), ConsumerOrder.wallet_applied_cents > 0),
    )
    item_refunded = (select(func.sum(AfterSaleItem.amount))
                     .join(RefundRecord, RefundRecord.after_sale_request_id == AfterSaleItem.request_id)
                     .where(AfterSaleItem.order_item_id == OrderItem.id, confirmed_refund())
                     .correlate(OrderItem).scalar_subquery())
    rows = db.execute(select(
        OrderItem.live_session_id, func.count(distinct(ConsumerOrder.id)),
        func.count(distinct(ConsumerOrder.id)).filter(paid), func.sum(OrderItem.line_total).filter(paid),
        func.sum(case((full_refund(MerchantOrder.id), OrderItem.line_total),
                      else_=func.coalesce(item_refunded, 0))).filter(paid),
    ).select_from(OrderItem).join(MerchantOrder, MerchantOrder.id == OrderItem.merchant_order_id)
      .join(ConsumerOrder, ConsumerOrder.id == MerchantOrder.consumer_order_id)
      .where(OrderItem.live_session_id.in_(session_ids)).group_by(OrderItem.live_session_id))
    return {sid: {"orders": orders, "paid_orders": paid_orders, "gross_amount": money(gross),
                  "refund_amount": money(refund)}
            for sid, orders, paid_orders, gross, refund in rows}


def money(value: Decimal | None) -> str:
    return format(value or Decimal("0.00"), ".2f")

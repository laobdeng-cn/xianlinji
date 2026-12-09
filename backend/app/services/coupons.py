"""Server-side coupon validation, allocation, reservation and redemption."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.coupon import CouponCampaign, CouponClaim
from app.models.order import ConsumerOrder, OrderItem
from app.services.checkout_errors import CheckoutError


def has_prior_paid_order(db: Session, user_id: UUID) -> bool:
    return db.scalar(select(ConsumerOrder.id).where(
        ConsumerOrder.user_id == user_id, ConsumerOrder.status == "paid",
    ).limit(1)) is not None


def _eligible_lines(groups: dict, campaign: CouponCampaign) -> list[tuple[UUID, int, int]]:
    rows = []
    for store_id, group in groups.items():
        if campaign.scope_type == "store" and store_id != campaign.store_id:
            continue
        for product, quantity in group.lines:
            if campaign.scope_type == "category" and product.category_id != campaign.category_id:
                continue
            rows.append((product.id, int(product.price * 100), quantity))
    return sorted(rows, key=lambda line: line[0])


def checkout_coupon(db: Session, user_id: UUID, groups: dict, claim_id: UUID | None,
                    points: int, now: datetime, *, lock: bool = False):
    if claim_id is None:
        return None, {}
    if points:
        raise CheckoutError(409, "discount_conflict", "优惠券与积分抵扣每单选择一种")
    statement = select(CouponClaim, CouponCampaign).join(CouponCampaign).where(
        CouponClaim.id == claim_id, CouponClaim.user_id == user_id,
    )
    if lock:
        statement = statement.with_for_update(of=CouponClaim).execution_options(populate_existing=True)
    row = db.execute(statement).one_or_none()
    if not row or row.CouponClaim.status != "available" or not row.CouponCampaign.starts_at <= now < row.CouponCampaign.ends_at:
        raise CheckoutError(409, "coupon_unavailable", "优惠券当前不可用，请重新选择")
    claim, campaign = row
    if (campaign.new_user_only or campaign.coupon_kind == "new") and has_prior_paid_order(db, user_id):
        raise CheckoutError(409, "coupon_new_user_only", "该优惠券仅限新人首单使用")
    lines = _eligible_lines(groups, campaign)
    if not lines:
        raise CheckoutError(409, "coupon_scope_mismatch", "当前订单商品不在该优惠券适用范围内")
    goods = sum(unit * quantity for _, unit, quantity in lines)
    room = sum(max(unit - 1, 0) * quantity for _, unit, quantity in lines)
    if goods < campaign.minimum_cents:
        raise CheckoutError(409, "coupon_minimum", "商品金额未达到优惠券使用门槛")
    if campaign.discount_bps is not None:
        raw_discount = goods * (10000 - campaign.discount_bps) // 10000
        discount = min(raw_discount, campaign.max_discount_cents or raw_discount, room)
        if discount <= 0:
            raise CheckoutError(409, "coupon_minimum", "商品金额不足以抵扣该折扣券")
    else:
        if room < campaign.discount_cents:
            raise CheckoutError(409, "coupon_minimum", "商品金额未达到优惠券使用门槛")
        discount = campaign.discount_cents
    allocation = {}
    cumulative = assigned = 0
    for product_id, unit, quantity in lines:
        cumulative += max(unit - 1, 0) * quantity
        target = discount * cumulative // room
        allocation[product_id] = target - assigned
        assigned = target
    return claim, allocation


def hold_coupon(claim: CouponClaim | None, order: ConsumerOrder):
    if claim:
        claim.status = "held"
        claim.order_id = order.id


def finish_coupon(db: Session, order: ConsumerOrder, *, paid: bool):
    if not order.coupon_discount:
        return
    claim = db.scalar(select(CouponClaim).where(CouponClaim.order_id == order.id)
                      .with_for_update().execution_options(populate_existing=True))
    if not claim or claim.status != "held":
        raise RuntimeError("订单券占用状态与交易不一致")
    claim.status = "used" if paid else "available"
    if not paid:
        claim.order_id = None


def refund_line_coupon(item: OrderItem, already_refunded: int, quantity: int) -> int:
    return item.coupon_discount * (already_refunded + quantity) // item.quantity - item.coupon_discount * already_refunded // item.quantity

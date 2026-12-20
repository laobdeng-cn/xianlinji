"""Server-side coupon validation, allocation, reservation and redemption."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.coupon import CouponCampaign, CouponClaim
from app.models.order import ConsumerOrder
from app.services.checkout_errors import CheckoutError
from app.services.consumer_points import coupon_points_stackable


def has_prior_paid_order(db: Session, user_id: UUID) -> bool:
    return db.scalar(select(ConsumerOrder.id).where(
        ConsumerOrder.user_id == user_id, ConsumerOrder.status == "paid",
    ).limit(1)) is not None


def _reserved_first_orders(user_id: UUID):
    return select(CouponClaim.order_id).join(CouponCampaign).where(
        CouponClaim.user_id == user_id,
        CouponClaim.status == "held",
        or_(CouponCampaign.new_user_only, CouponCampaign.coupon_kind == "new"),
    )


def check_first_payment(db: Session, order: ConsumerOrder) -> None:
    # The caller holds the buyer lock until the prepay marker is committed.
    # A payment already sent to WeChat may succeed before its callback arrives.
    reserved = _reserved_first_orders(order.user_id)
    uses_first_offer = db.scalar(reserved.where(CouponClaim.order_id == order.id)) is not None
    other = select(ConsumerOrder.id).where(
        ConsumerOrder.user_id == order.user_id, ConsumerOrder.id != order.id,
        ConsumerOrder.status == "pending_payment", ConsumerOrder.payment_initiated_at.is_not(None),
    )
    if not uses_first_offer:
        other = other.where(ConsumerOrder.id.in_(reserved))
    if db.scalar(other.limit(1)) is not None:
        raise CheckoutError(409, "first_payment_pending", "首单资格待确认，请先确认另一笔订单的支付结果")
    if uses_first_offer and has_prior_paid_order(db, order.user_id):
        raise CheckoutError(409, "coupon_new_user_only", "首单资格已使用，请取消订单后重新下单")


def _eligible_lines(groups: dict, campaign: CouponCampaign) -> list[tuple[tuple[UUID, UUID | None], int, int]]:
    rows = []
    for store_id, group in groups.items():
        if campaign.scope_type == "store" and store_id != campaign.store_id:
            continue
        entries = (
            group.iter_lines()
            if hasattr(group, "iter_lines")
            else [(product, None, quantity) for product, quantity in group.lines]
        )
        for product, spec, quantity in entries:
            if campaign.scope_type == "category" and product.category_id != campaign.category_id:
                continue
            unit_price = group.line_price(product, spec) if hasattr(group, "line_price") else product.price
            key = (product.id, spec.id if spec is not None else None)
            rows.append((key, int(unit_price * 100), quantity))
    return sorted(rows, key=lambda line: (line[0][0], str(line[0][1] or "")))


def checkout_coupon(db: Session, user_id: UUID, groups: dict, claim_id: UUID | None,
                    points: int, now: datetime, *, lock: bool = False):
    if claim_id is None:
        return None, {}
    if points and not coupon_points_stackable():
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
    if campaign.new_user_only or campaign.coupon_kind == "new":
        if db.scalar(_reserved_first_orders(user_id).limit(1)) is not None:
            raise CheckoutError(409, "coupon_new_user_held", "已有订单占用新人优惠，请先完成或取消该订单")
        if has_prior_paid_order(db, user_id):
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
        if campaign.minimum_cents == 0:
            if room <= 0:
                raise CheckoutError(409, "coupon_minimum", "商品金额不足以抵扣该礼券")
            discount = min(campaign.discount_cents, room)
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


def issue_campaign_coupon_to_user(
    db: Session,
    campaign_id: UUID | None,
    user_id: UUID,
    now: datetime,
) -> CouponClaim | None:
    """Issue a platform/welcome coupon directly to a user (e.g. invite reward); returns None if unavailable."""
    if campaign_id is None:
        return None
    campaign = db.scalar(
        select(CouponCampaign).where(CouponCampaign.id == campaign_id).with_for_update()
    )
    if campaign is None or not (campaign.starts_at <= now < campaign.ends_at):
        return None
    existing = db.scalar(
        select(CouponClaim).where(CouponClaim.campaign_id == campaign.id, CouponClaim.user_id == user_id)
    )
    if existing is not None:
        return existing
    claimed = db.scalar(select(func.count(CouponClaim.id)).where(CouponClaim.campaign_id == campaign.id)) or 0
    if claimed >= campaign.quantity_limit:
        return None
    claim_id = db.scalar(
        insert(CouponClaim)
        .values(campaign_id=campaign.id, user_id=user_id, status="available")
        .on_conflict_do_nothing(constraint="uq_coupon_campaign_user")
        .returning(CouponClaim.id)
    )
    if claim_id is None:
        return db.scalar(
            select(CouponClaim).where(CouponClaim.campaign_id == campaign.id, CouponClaim.user_id == user_id)
        )
    return db.get(CouponClaim, claim_id)

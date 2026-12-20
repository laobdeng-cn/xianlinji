"""Expiring member points, order reservations and exact per-line cash allocations."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.after_sales import AfterSaleItem, AfterSaleRequest
from app.models.consumer_membership import ConsumerMembership
from app.models.consumer_points import PointEvent, PointGrant, PointUse
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.refund import RefundRecord
from app.models.user import User
from app.services.after_sales import confirmed_refund, full_refund
from app.services.checkout_errors import CheckoutError

POINTS_PER_YUAN = 100


def cash_for_points(points: int) -> Decimal:
    return (Decimal(points) / POINTS_PER_YUAN).quantize(Decimal("0.01"))


def lock_wallet(db: Session, user_id: UUID):
    # Use the checkout's buyer lock so wallet uses cannot race the order reservation.
    db.scalar(select(User.id).where(User.id == user_id).with_for_update())


def post_event(db: Session, user_id: UUID, kind: str, ref: UUID, delta: int, order_id: UUID | None = None):
    db.add(PointEvent(user_id=user_id, kind=kind, reference_id=ref, order_id=order_id, delta=delta))


def active_member(db: Session, user_id: UUID, now: datetime) -> bool:
    record = db.get(ConsumerMembership, user_id)
    return bool(record and record.status == "active" and record.expires_at > now)


def award_bonus_points(
    db: Session,
    user_id: UUID,
    points: int,
    *,
    source_kind: str,
    reference_id: UUID,
    now: datetime | None = None,
) -> int:
    """Grant non-order bonus points (e.g. invite welcome / referral reward) idempotently."""
    if points <= 0:
        return 0
    now = now or datetime.now(timezone.utc)
    lock_wallet(db, user_id)
    existing = db.scalar(
        select(PointGrant.id).where(
            PointGrant.user_id == user_id,
            PointGrant.source_kind == source_kind,
            PointGrant.source_ref_id == reference_id,
        )
    )
    if existing is not None:
        return 0
    expires = now + timedelta(days=get_settings().consumer_points_expiry_days)
    db.add(PointGrant(
        user_id=user_id,
        merchant_order_id=None,
        source_kind=source_kind,
        source_ref_id=reference_id,
        issued=points,
        reversed=0,
        forfeited=0,
        remaining=points,
        expires_at=expires,
    ))
    post_event(db, user_id, source_kind, reference_id, points, None)
    return points


def point_balance(db: Session, user_id: UUID, now: datetime) -> int:
    # Reversals can exceed the unused points from a grant. That deficit remains
    # chargeable against future earn even after the original grant expires.
    return max(0, db.scalar(select(func.coalesce(func.sum(PointGrant.remaining), 0)).where(
        PointGrant.user_id == user_id, or_(PointGrant.expires_at > now, PointGrant.remaining < 0),
    )))


def expire_points(db: Session, user_id: UUID, now: datetime):
    for grant in db.scalars(select(PointGrant).where(
        PointGrant.user_id == user_id, PointGrant.expires_at <= now, PointGrant.remaining > 0,
    )):
        post_event(db, user_id, "expire", grant.id, -grant.remaining)
        grant.forfeited += grant.remaining
        grant.remaining = 0


def coupon_points_stackable() -> bool:
    settings = get_settings()
    return settings.consumer_points_enabled and settings.consumer_coupon_points_stack_enabled


def checkout_points(db: Session, user_id: UUID, groups: dict, requested: int, now: datetime,
                    coupon_lines: dict) -> tuple[int, dict, bool]:
    settings = get_settings()
    eligible = settings.consumer_points_enabled and active_member(db, user_id, now)
    if not eligible and not requested:
        return 0, {}, False
    # Apply coupons first. Keep fractional per-unit discounts at line precision.
    raw_lines = []
    for group in groups.values():
        entries = (
            group.iter_lines()
            if hasattr(group, "iter_lines")
            else [(product, None, qty) for product, qty in group.lines]
        )
        for product, spec, qty in entries:
            key = (product.id, spec.id if spec is not None else None)
            unit_price = group.line_price(product, spec) if hasattr(group, "line_price") else product.price
            c_disc = coupon_lines.get(key, coupon_lines.get(product.id, 0))
            raw_lines.append((key, int(unit_price * 100) * qty - c_disc, qty))
    lines = sorted(raw_lines, key=lambda item: (item[0][0], str(item[0][1] or "")))
    # Leave at least 1 fen per non-free unit for partial refunds.
    room = sum(max(0, net - qty) for _, net, qty in lines)
    goods = sum(net for _, net, _ in lines)
    cap = min(room, goods // 10, settings.consumer_points_order_cap, point_balance(db, user_id, now)) if eligible else 0
    if requested > cap:
        raise CheckoutError(409, "points_unavailable", "积分余额或可抵扣额度已变化，请重新报价")
    if not requested:
        return cap, {}, eligible
    cumulative = allocated = 0
    allocation = {}
    for line_key, net, quantity in lines:
        cumulative += max(0, net - quantity)
        target = requested * cumulative // room
        allocation[line_key] = target - allocated
        allocated = target
    return cap, allocation, eligible


def reserve_points(db: Session, order: ConsumerOrder, now: datetime):
    remaining = order.points_applied
    if not remaining:
        return
    expire_points(db, order.user_id, now)
    for grant in db.scalars(select(PointGrant).where(
        PointGrant.user_id == order.user_id, PointGrant.expires_at > now, PointGrant.remaining > 0,
    ).order_by(PointGrant.expires_at, PointGrant.id)):
        use = min(grant.remaining, remaining)
        grant.remaining -= use
        db.add(PointUse(order_id=order.id, grant_id=grant.id, quantity=use, returned=0))
        remaining -= use
        if not remaining:
            break
    if remaining:
        raise CheckoutError(409, "points_unavailable", "积分余额已变化，请重新报价")
    post_event(db, order.user_id, "hold", order.id, -order.points_applied, order.id)


def record_redemption(db: Session, order: ConsumerOrder):
    if order.points_applied:
        post_event(db, order.user_id, "redeem", order.id, 0, order.id)


def restore_points(db: Session, order: ConsumerOrder, count: int, *, kind: str, reference: UUID):
    if not count:
        return
    lock_wallet(db, order.user_id)
    now = datetime.now(timezone.utc)
    expire_points(db, order.user_id, now)
    credits = 0
    for use, grant in db.execute(select(PointUse, PointGrant).join(PointGrant).where(
        PointUse.order_id == order.id, PointUse.returned < PointUse.quantity,
    ).order_by(PointGrant.expires_at, PointGrant.id)):
        restore = min(count, use.quantity - use.returned)
        credit = restore if grant.expires_at > now else min(restore, max(0, -grant.remaining))
        grant.remaining += credit
        use.returned += restore
        credits += credit
        count -= restore
        if not count:
            break
    if count:
        raise RuntimeError("订单积分返还超出原抵扣金额")
    post_event(db, order.user_id, kind, reference, credits, order.id)


def _qualifying_points(db: Session, child: MerchantOrder) -> int:
    if db.scalar(select(full_refund(child.id))):
        return 0
    refunded = db.scalar(select(func.coalesce(func.sum(AfterSaleItem.amount), 0))
                         .join(AfterSaleRequest, AfterSaleRequest.id == AfterSaleItem.request_id)
                         .join(RefundRecord, RefundRecord.after_sale_request_id == AfterSaleRequest.id)
                         .where(AfterSaleRequest.merchant_order_id == child.id, confirmed_refund()))
    return max(0, int(child.subtotal_amount - refunded))


def award_receipt_points(db: Session, order: ConsumerOrder, child: MerchantOrder):
    if not order.point_earning_eligible:
        return
    lock_wallet(db, order.user_id)
    earned = _qualifying_points(db, child)
    if not earned:
        return
    expires = child.completed_at + timedelta(days=get_settings().consumer_points_expiry_days)
    db.add(PointGrant(user_id=order.user_id, merchant_order_id=child.id, issued=earned, reversed=0, forfeited=0,
                      remaining=earned, expires_at=expires))
    post_event(db, order.user_id, "earn", child.id, earned, order.id)


def reconcile_refund_points(db: Session, order: ConsumerOrder, claim: AfterSaleRequest):
    if claim.points_return:
        restore_points(db, order, claim.points_return, kind="refund_return", reference=claim.id)
    if not order.point_earning_eligible:
        return
    lock_wallet(db, order.user_id)
    now = datetime.now(timezone.utc)
    expire_points(db, order.user_id, now)
    grant = db.scalar(select(PointGrant).where(PointGrant.merchant_order_id == claim.merchant_order_id))
    if not grant:
        return
    child = db.get(MerchantOrder, claim.merchant_order_id)
    reversal = grant.issued - grant.reversed - _qualifying_points(db, child)
    if reversal > 0:
        grant.reversed += reversal
        previously_expired = min(reversal, grant.forfeited)
        grant.forfeited -= previously_expired
        debit = reversal - previously_expired
        grant.remaining -= debit
        post_event(db, order.user_id, "refund_reversal", claim.id, -debit, order.id)


def refund_line_discounts(item: OrderItem, already_refunded: int, quantity: int) -> tuple[int, int]:
    """Return (combined discount in fen, points to restore) for this slice.

    Round the combined discount once so two remainders cannot consume the
    last unit's entire price. Split that prefix proportionally, making both
    components monotone and independent of how the buyer groups returns.
    """
    total = item.points_discount + item.coupon_discount
    if not total:
        return 0, 0
    before = total * already_refunded // item.quantity
    after = total * (already_refunded + quantity) // item.quantity
    return after - before, after * item.points_discount // total - before * item.points_discount // total

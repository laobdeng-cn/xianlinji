"""Atomic stored-value wallet deduction/restoration and local pickup order verification."""

from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models.logistics import LogisticsEvent
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.phase5_p1 import ConsumerWalletAccount, ConsumerWalletLedger
from app.models.phase6_p2 import PickupPoint, PickupReservation
from app.services.after_sales import shipment_blocked_by_after_sale, shipped_or_remaining
from app.services.consumer_inbox import order_message
from app.services.consumer_points import award_receipt_points, lock_wallet
from app.services.shipping_reports import enqueue_shipping_report

_PICKUP_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def order_total_cents(order: ConsumerOrder) -> int:
    return int((order.total_amount * Decimal("100")).quantize(Decimal("1")))


def cash_payable_cents(order: ConsumerOrder) -> int:
    return max(0, order_total_cents(order) - int(order.wallet_applied_cents or 0))


def wallet_transaction_ref(order_id: uuid.UUID) -> str:
    return f"WALLET-{order_id.hex[:20]}"


def get_wallet_balance_cents(db: Session, user_id: uuid.UUID) -> int:
    acct = db.scalar(select(ConsumerWalletAccount).where(ConsumerWalletAccount.user_id == user_id))
    return int(acct.balance_cents) if acct is not None else 0


def _lock_wallet_account(db: Session, user_id: uuid.UUID, *, create: bool = True) -> ConsumerWalletAccount | None:
    if create:
        db.execute(
            pg_insert(ConsumerWalletAccount)
            .values(user_id=user_id, balance_cents=0, principal_cents=0, bonus_cents=0)
            .on_conflict_do_nothing(index_elements=[ConsumerWalletAccount.user_id])
        )
    return db.scalar(
        select(ConsumerWalletAccount).where(ConsumerWalletAccount.user_id == user_id).with_for_update()
    )


def deduct_wallet_for_order(db: Session, user_id: uuid.UUID, order: ConsumerOrder, requested_cents: int) -> int:
    """Atomically deduct up to requested_cents from the consumer's stored-value wallet.

    Caller MUST hold the user-level lock (`lock_wallet`) before calling.
    """
    if requested_cents <= 0:
        return 0
    acct = _lock_wallet_account(db, user_id, create=False)
    if acct is None or acct.balance_cents <= 0:
        return 0
    applied = min(int(acct.balance_cents), int(requested_cents))
    if applied <= 0:
        return 0
    principal_used = min(int(acct.principal_cents), applied)
    bonus_used = applied - principal_used
    acct.principal_cents -= principal_used
    acct.bonus_cents -= bonus_used
    acct.balance_cents -= applied
    order.wallet_applied_cents = applied
    order.wallet_principal_cents = principal_used
    order.wallet_bonus_cents = bonus_used
    db.add(
        ConsumerWalletLedger(
            user_id=user_id,
            kind="consume",
            delta_cents=-applied,
            balance_after_cents=acct.balance_cents,
            reference_id=str(order.id),
            note=f"订单结算储值扣款 #{order.id.hex[:8].upper()}",
        )
    )
    return applied


def restore_wallet_for_order_detailed(
    db: Session,
    order: ConsumerOrder,
    refund_cents: int,
    *,
    note: str,
    reference_id: str | None = None,
) -> tuple[int, int, int]:
    """Idempotently restore stored-value balance and return (total, principal, bonus) restored in cents."""
    applied_total = int(order.wallet_applied_cents or 0)
    already_refunded = int(order.wallet_refunded_cents or 0)
    remaining = applied_total - already_refunded
    if refund_cents <= 0 or remaining <= 0 or applied_total <= 0:
        return 0, 0, 0
    actual = min(int(refund_cents), remaining)
    # Lock User row before ConsumerWalletAccount to match checkout's lock order and prevent ABBA deadlocks.
    lock_wallet(db, order.user_id)
    acct = _lock_wallet_account(db, order.user_id, create=True)
    assert acct is not None

    # Prefix-difference allocation guarantees sum(principal_restore) == wallet_principal_cents across N partial refunds.
    orig_principal = int(order.wallet_principal_cents)
    before_principal = (already_refunded * orig_principal) // applied_total
    after_principal = ((already_refunded + actual) * orig_principal) // applied_total
    principal_restore = after_principal - before_principal
    bonus_restore = actual - principal_restore

    acct.principal_cents += principal_restore
    acct.bonus_cents += bonus_restore
    acct.balance_cents += actual
    order.wallet_refunded_cents = already_refunded + actual
    db.add(
        ConsumerWalletLedger(
            user_id=order.user_id,
            kind="refund",
            delta_cents=actual,
            balance_after_cents=acct.balance_cents,
            reference_id=reference_id or str(order.id),
            note=note,
        )
    )
    return actual, principal_restore, bonus_restore


def restore_wallet_for_order(
    db: Session,
    order: ConsumerOrder,
    refund_cents: int,
    *,
    note: str,
    reference_id: str | None = None,
) -> int:
    """Idempotently restore stored-value balance for a cancelled, expired, or refunded order."""
    actual, _, _ = restore_wallet_for_order_detailed(
        db, order, refund_cents, note=note, reference_id=reference_id
    )
    return actual


def generate_order_pickup_code(db: Session) -> str:
    """Generate a unique ZT-XXXXXX pickup code across both reservations and pickup orders."""
    for _ in range(30):
        code = "ZT-" + "".join(secrets.choice(_PICKUP_ALPHABET) for _ in range(6))
        in_res = db.scalar(select(PickupReservation.id).where(PickupReservation.pickup_code == code))
        in_ord = db.scalar(select(ConsumerOrder.id).where(ConsumerOrder.pickup_code == code))
        if in_res is None and in_ord is None:
            return code
    raise HTTPException(500, "自提核销码生成冲突，请重试")


def resolve_active_pickup_point(db: Session, pickup_point_id: uuid.UUID) -> PickupPoint:
    point = db.scalar(
        select(PickupPoint).where(PickupPoint.id == pickup_point_id, PickupPoint.is_active.is_(True))
    )
    if point is None:
        raise HTTPException(409, "所选本地自提点暂不可用，请重新选择自提点")
    return point


def mask_buyer_phone(phone: str | None, *, allow_full: bool) -> str:
    raw = (phone or "").strip()
    if allow_full or not raw:
        return raw
    if len(raw) >= 7:
        return f"{raw[:3]}****{raw[-4:]}"
    return "****"


def pickup_order_fulfillable_summary(db: Session, children: list[MerchantOrder]) -> dict:
    """Canonical remaining deliverable quantities for a pickup order, deducting refunded items."""
    items_detail: list[dict] = []
    ordered_total = 0
    refunded_total = 0
    deliverable_total = 0
    has_blocking_after_sale = False
    for child in children:
        if db.scalar(select(shipment_blocked_by_after_sale(child.id))):
            has_blocking_after_sale = True
        lines = db.scalars(select(OrderItem).where(OrderItem.merchant_order_id == child.id).order_by(OrderItem.id)).all()
        rem_map = shipped_or_remaining(db, child, lines)
        for ln in lines:
            ordered_qty = int(ln.quantity)
            deliverable_qty = max(0, int(rem_map.get(ln.id, 0)))
            refunded_qty = max(0, ordered_qty - deliverable_qty)
            ordered_total += ordered_qty
            refunded_total += refunded_qty
            deliverable_total += deliverable_qty
            items_detail.append({
                "order_item_id": str(ln.id),
                "product_name": ln.product_name_snapshot,
                "spec_label": ln.spec_label_snapshot,
                "sku": ln.product_sku_snapshot,
                "ordered_quantity": ordered_qty,
                "refunded_quantity": refunded_qty,
                "deliverable_quantity": deliverable_qty,
            })

    parts: list[str] = []
    for entry in items_detail:
        if entry["deliverable_quantity"] <= 0 and deliverable_total > 0:
            continue
        spec_part = f"（{entry['spec_label']}）" if entry["spec_label"] else ""
        sku_part = f"[{entry['sku']}]" if entry["sku"] else ""
        if entry["refunded_quantity"] > 0:
            parts.append(
                f"{entry['product_name']}{spec_part}{sku_part}"
                f" 应交×{entry['deliverable_quantity']}（原购{entry['ordered_quantity']}，已退{entry['refunded_quantity']}）"
            )
        else:
            parts.append(f"{entry['product_name']}{spec_part}{sku_part}×{entry['deliverable_quantity']}")
    summary = "、".join(parts[:5])
    if len(parts) > 5:
        summary += f" 等 {len(parts)} 项"
    return {
        "items_summary": summary or "自提订单商品",
        "items_detail": items_detail,
        "ordered_total_qty": ordered_total,
        "refunded_total_qty": refunded_total,
        "deliverable_total_qty": deliverable_total,
        "has_blocking_after_sale": has_blocking_after_sale,
    }


def verify_order_pickup(
    db: Session,
    order: ConsumerOrder,
    *,
    actor_user_id: uuid.UUID,
    restrict_store_ids: set[uuid.UUID] | None = None,
    mask_buyer_pii: bool = False,
) -> dict:
    """Verify a local pickup ConsumerOrder by its pickup_code and complete eligible child orders."""
    if order.fulfillment_mode != "pickup" or not order.pickup_code:
        raise HTTPException(409, "该订单不是本地自提订单")
    if order.status != "paid":
        raise HTTPException(409, "该自提订单尚未完成付款，无法核销提货")
    if order.pickup_verified_at is not None:
        raise HTTPException(409, f"核销码 {order.pickup_code} 已完成提货核销，请勿重复核销")

    children = db.scalars(
        select(MerchantOrder)
        .where(MerchantOrder.consumer_order_id == order.id)
        .order_by(MerchantOrder.id)
        .with_for_update()
    ).all()
    if restrict_store_ids is not None:
        if not any(child.store_id in restrict_store_ids for child in children):
            raise HTTPException(404, "自提订单不存在")

    now = _utc_now()
    point_name = order.pickup_point_name_snapshot or "本地自提点"
    eligible_children = [
        child for child in children
        if restrict_store_ids is None or child.store_id in restrict_store_ids
    ]
    fulfillable = pickup_order_fulfillable_summary(db, eligible_children)
    completed_children = []
    for child in eligible_children:
        if db.scalar(select(shipment_blocked_by_after_sale(child.id))):
            raise HTTPException(409, "该自提订单存在处理中售后或已全额退款，禁止核销提货")
        if child.status in ("awaiting_fulfillment", "shipped"):
            lines = db.scalars(select(OrderItem).where(OrderItem.merchant_order_id == child.id).order_by(OrderItem.id)).all()
            quantities = shipped_or_remaining(db, child, lines)
            if sum(quantities.values()) <= 0:
                raise HTTPException(409, "该自提订单所有商品均已退款，无需核销交付")
            for line in lines:
                line.shipped_quantity = quantities[line.id]
            child.shipping_carrier = "本地自提"
            child.shipping_tracking = order.pickup_code
            if child.shipped_at is None:
                child.shipped_at = now
            child.status = "completed"
            child.completed_at = now
            award_receipt_points(db, order, child)
            db.add(
                LogisticsEvent(
                    merchant_order_id=child.id,
                    actor_user_id=actor_user_id,
                    event_type="received",
                    description=f"已在【{point_name}】凭核销码 {order.pickup_code} 完成自提",
                )
            )
            order_message(
                db,
                order,
                f"pickup_verified:{child.id}",
                "自提核销完成",
                f"您已在【{point_name}】凭核销码 {order.pickup_code} 提取商品，感谢支持自戎贡耕。",
            )
            completed_children.append(child)

    if not completed_children:
        raise HTTPException(409, f"核销码 {order.pickup_code} 无可核销的商品子单或已完成核销")

    if all(child.status == "completed" for child in children):
        order.pickup_verified_at = now
    if order.wx_transaction_id and cash_payable_cents(order) > 0:
        enqueue_shipping_report(db, order)

    return {
        "kind": "order",
        "order_id": str(order.id),
        "pickup_code": order.pickup_code,
        "pickup_point_name": point_name,
        "pickup_point_address": order.pickup_point_address_snapshot or "",
        "pickup_hours": order.pickup_hours_snapshot or "",
        "recipient_name": order.recipient_name,
        "recipient_phone": mask_buyer_phone(order.recipient_phone, allow_full=not mask_buyer_pii),
        "total_amount": str(order.total_amount),
        "items_summary": fulfillable["items_summary"],
        "items_detail": fulfillable["items_detail"],
        "ordered_total_qty": fulfillable["ordered_total_qty"],
        "refunded_total_qty": fulfillable["refunded_total_qty"],
        "deliverable_total_qty": fulfillable["deliverable_total_qty"],
        "verified_at": (order.pickup_verified_at or now).isoformat(),
        "completed_store_count": len(completed_children),
    }

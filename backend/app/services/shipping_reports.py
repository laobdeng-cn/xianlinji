"""Aggregate shipment records for the existing one-payment checkout model."""

from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.user import User
from app.models.wechat_shipping import WechatShippingReport
from app.services.after_sales import shipped_or_remaining
from app.services.wechat_open_shipping import WechatShippingError

LOCAL_CARRIER = "商家配送"
DISPATCHED = ("shipped", "completed")
MAX_PACKAGES = 15


def utc_now():
    return datetime.now(timezone.utc)


def ensure_reportable_checkout(total: int, local: int) -> None:
    if not get_settings().wechat_shipping_enabled:
        return
    if total > MAX_PACKAGES:
        raise HTTPException(422, f"本次结算最多支持 {MAX_PACKAGES} 家快递店铺，请分开下单")
    if local and total > 1:
        raise HTTPException(422, "预约本地配送的店铺需要单独结算，请调整勾选商品")


def ensure_reportable_payment(db: Session, order_id: UUID) -> None:
    if not get_settings().wechat_shipping_enabled:
        return
    count = func.count()
    total, local = db.execute(select(count, count.filter(MerchantOrder.delivery_slot_id.is_not(None)))
                              .where(MerchantOrder.consumer_order_id == order_id)).one()
    ensure_reportable_checkout(total, local)


def has_wechat_cash_payment(order: ConsumerOrder | None) -> bool:
    """True only when an order actually settled a positive cash portion through WeChat Pay."""
    if order is None or order.status != "paid" or not order.wx_transaction_id:
        return False
    total_cents = int((order.total_amount * Decimal("100")).quantize(Decimal("1")))
    return total_cents > int(order.wallet_applied_cents or 0)


def _is_paid_cash_missing_wx_tx(order: ConsumerOrder | None) -> bool:
    """Paid order with positive cash payable (>0) but missing wx_transaction_id."""
    if order is None or order.status != "paid" or order.wx_transaction_id:
        return False
    total_cents = int((order.total_amount * Decimal("100")).quantize(Decimal("1")))
    return total_cents > int(order.wallet_applied_cents or 0)


def any_dispatched_child(db: Session, order_id: UUID) -> bool:
    """True once at least one child store order has been shipped or completed."""
    return db.scalar(
        select(MerchantOrder.id)
        .where(MerchantOrder.consumer_order_id == order_id, MerchantOrder.status.in_(DISPATCHED))
        .limit(1)
    ) is not None


def enqueue_shipping_report(db: Session, parent: ConsumerOrder) -> None:
    """Called in the shipment/refund transaction with the parent row already locked.

    - Pure-wallet zero-cash orders are never enqueued (not_applicable).
    - Paid positive-cash orders missing wx_transaction_id idempotently create/update ONE
      needs_review record (last_code='missing_wx_transaction_id') as soon as ANY child store
      dispatches, so multi-store first-dispatch immediately shows up in the platform queue
      consistently with sync_view.
    - Actual upload queuing ('queued') still strictly requires ALL child stores fulfilled
      (dispatched_children non-empty) AND valid wx_transaction_id. If wx_transaction_id is
      backfilled before all stores finish dispatching, the obsolete missing_wx_transaction_id
      row is cleared back to waiting until the final store ships.
    """
    if not get_settings().wechat_shipping_enabled:
        return
    if parent is None or parent.status != "paid" or _is_pure_zero_cash_paid(parent):
        return
    db.flush()
    existing = db.get(WechatShippingReport, parent.id)
    if _is_paid_cash_missing_wx_tx(parent):
        if not any_dispatched_child(db, parent.id):
            return
        if existing is None:
            db.add(
                WechatShippingReport(
                    order_id=parent.id,
                    status="needs_review",
                    last_code="missing_wx_transaction_id",
                    available_at=utc_now(),
                )
            )
        elif existing.status not in ("synced", "needs_review"):
            existing.status = "needs_review"
            existing.last_code = "missing_wx_transaction_id"
            existing.available_at = utc_now()
        return
    if not has_wechat_cash_payment(parent):
        return
    all_ready = bool(dispatched_children(db, parent.id))
    if not all_ready:
        if existing is not None and existing.status == "needs_review" and existing.last_code == "missing_wx_transaction_id":
            db.delete(existing)
        return
    if existing is None:
        db.add(WechatShippingReport(order_id=parent.id))
    elif existing.status == "needs_review" and existing.last_code == "missing_wx_transaction_id":
        existing.status = "queued"
        existing.last_code = None
        existing.available_at = utc_now()


def dispatched_children(db: Session, order_id: UUID) -> list[MerchantOrder]:
    children = db.scalars(select(MerchantOrder).where(MerchantOrder.consumer_order_id == order_id)
                         .order_by(MerchantOrder.id)).all()
    dispatched = []
    for child in children:
        if child.status in DISPATCHED:
            dispatched.append(child)
        else:
            lines = db.scalars(select(OrderItem).where(OrderItem.merchant_order_id == child.id)).all()
            if not lines or any(shipped_or_remaining(db, child, lines).values()):
                return []
    return dispatched


def _is_pure_zero_cash_paid(order: ConsumerOrder | None) -> bool:
    if order is None or order.status != "paid":
        return False
    total_cents = int((order.total_amount * Decimal("100")).quantize(Decimal("1")))
    return total_cents <= int(order.wallet_applied_cents or 0)


def sync_view(db: Session, parent: ConsumerOrder | None) -> dict:
    enabled = get_settings().wechat_shipping_enabled
    if _is_pure_zero_cash_paid(parent):
        return {"status": "not_applicable", "synced_at": None}
    report = db.get(WechatShippingReport, parent.id) if parent and parent.status == "paid" else None
    if report is not None:
        return {"status": report.status, "synced_at": report.synced_at}
    if enabled and _is_paid_cash_missing_wx_tx(parent):
        return {"status": "needs_review", "synced_at": None}
    return {"status": "waiting" if enabled and has_wechat_cash_payment(parent) else "disabled",
            "synced_at": None}


def masked_receiver(phone: str) -> str | None:
    suffix = "".join(char for char in phone if char in "0123456789")
    return "****" + suffix[-4:] if len(suffix) >= 4 else None


def report_payload(db: Session, order_id: UUID) -> dict:
    order = db.get(ConsumerOrder, order_id)
    user = db.get(User, order.user_id) if order else None
    openid = user.wechat_openid if user else None
    if (not order or not has_wechat_cash_payment(order) or not order.paid_at
            or not order.payment_initiated_at or not openid or openid.startswith("dev:")):
        raise WechatShippingError("payment_identity_missing")
    children = dispatched_children(db, order_id)
    if not children:
        raise WechatShippingError("fulfillment_incomplete")
    is_pickup = order.fulfillment_mode == "pickup"
    local_count = 0 if is_pickup else sum(
        row.delivery_slot_id is not None and row.shipping_carrier == LOCAL_CARRIER for row in children
    )
    if not is_pickup and (len(children) > MAX_PACKAGES or (local_count and len(children) > 1)):
        raise WechatShippingError("fulfillment_layout_unsupported")

    items = db.execute(select(OrderItem.merchant_order_id, OrderItem.product_name_snapshot,
                              func.coalesce(OrderItem.shipped_quantity, OrderItem.quantity))
                       .where(OrderItem.merchant_order_id.in_([row.id for row in children]))
                       .order_by(OrderItem.id))
    descriptions: dict[UUID, list[str]] = {row.id: [] for row in children}
    for child_id, name, quantity in items:
        if quantity > 0:
            descriptions[child_id].append(f"{name}×{quantity}")

    if is_pickup:
        combined = "、".join(
            entry for row in children for entry in descriptions[row.id]
        )[:120]
        if not combined:
            raise WechatShippingError("missing_package_items")
        return {
            "order_key": {"order_number_type": 2, "transaction_id": order.wx_transaction_id},
            "logistics_type": 4,
            "delivery_mode": 1,
            "shipping_list": [{"item_desc": combined}],
            "payer": {"openid": openid},
        }

    packages = []
    seen_waybills: set[tuple[str, str]] = set()
    for child in children:
        description = "、".join(descriptions[child.id])[:120]
        if not description:
            raise WechatShippingError("missing_package_items")
        package: dict = {"item_desc": description}
        if not local_count:
            company, tracking = child.shipping_provider_code, child.shipping_tracking
            if not company or not tracking:
                raise WechatShippingError("courier_code_missing")
            if (company, tracking) in seen_waybills:
                raise WechatShippingError("duplicate_waybill")
            seen_waybills.add((company, tracking))
            package.update(express_company=company, tracking_no=tracking)
            if company == "SF":
                masked = masked_receiver(order.recipient_phone)
                if not masked:
                    raise WechatShippingError("receiver_contact_missing")
                package["contact"] = {"receiver_contact": masked}
        packages.append(package)

    payload = {
        "order_key": {"order_number_type": 2, "transaction_id": order.wx_transaction_id},
        "logistics_type": 2 if local_count else 1, "delivery_mode": 1 if len(packages) == 1 else 2,
        "shipping_list": packages, "payer": {"openid": openid},
    }
    if len(packages) > 1:
        payload["is_all_delivered"] = True
    return payload


def remote_shipping_status(order_id: UUID, payload: dict, remote: dict) -> str:
    if (remote.get("transaction_id") != payload["order_key"]["transaction_id"]
            or remote.get("merchant_trade_no") != order_id.hex
            or remote.get("openid") != payload["payer"]["openid"]):
        raise WechatShippingError("remote_order_mismatch")
    state = remote.get("order_state")
    if type(state) is not int:
        raise WechatShippingError("invalid_order_response", transient=True)
    shipping = remote.get("shipping")
    if isinstance(shipping, dict) and shipping.get("finish_shipping") is True and state in (2, 3, 4, 6):
        if (shipping.get("logistics_type") != payload["logistics_type"]
                or shipping.get("delivery_mode") != payload["delivery_mode"]):
            raise WechatShippingError("remote_shipping_differs")
        if payload["logistics_type"] == 1:
            actual = shipping.get("shipping_list")
            if not isinstance(actual, list) or any(
                not isinstance(box, dict) or not isinstance(box.get("express_company"), str)
                or not isinstance(box.get("tracking_no"), str) for box in actual
            ):
                raise WechatShippingError("remote_shipping_differs")
            actual_waybills = Counter((box["express_company"], box["tracking_no"]) for box in actual)
            expected_waybills = Counter((box["express_company"], box["tracking_no"]) for box in payload["shipping_list"])
            if actual_waybills != expected_waybills:
                raise WechatShippingError("remote_shipping_differs")
        return "synced"
    if state == 1 and (shipping is None or isinstance(shipping, dict) and not (
            shipping.get("shipping_list") or shipping.get("finish_shipping"))):
        return "unshipped"
    raise WechatShippingError("remote_shipping_differs")

"""Atomic checkout and stock release; no fake paid state is ever produced."""

import hashlib
import json
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import case as sa_case, func, or_, select, true
from sqlalchemy.orm import Session, aliased

from app.models.after_sales import AfterSaleEvent, AfterSaleItem, AfterSaleRequest, AfterSaleReturnEvent
from app.models.consumer_address import ConsumerAddress
from app.models.consumer_cart import ConsumerCartLine
from app.models.consumer_review import ConsumerReview
from app.models.inventory_movement import InventoryMovement
from app.models.logistics import CarrierEvent, LogisticsEvent
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.payment_notification import PaymentNotification
from app.models.product import Product, ProductSpec
from app.models.refund import RefundEvent, RefundRecord
from app.models.store import Store
from app.models.user import User
from app.schemas.consumer import CheckoutQuoteIn, CreateOrderIn
from app.schemas.delivery import CheckoutQuoteOut, PickupPointBriefOut, QuoteLineOut, StoreQuoteOut
from app.services.after_sales import (
    confirmed_refund,
    record_total_refund_cents,
    record_total_refund_cents_expr,
    record_wallet_refund_cents,
    record_wechat_refund_cents,
)
from app.services.affiliate import accrue_order_commission, eligible_attributions, save_attribution
from app.services.catalog import product_catalog, public_product_conditions
from app.services.checkout_errors import CheckoutError
from app.services.consumer_inbox import order_message
from app.services.consumer_points import cash_for_points, checkout_points, coupon_points_stackable, lock_wallet, record_redemption, reserve_points, restore_points
from app.services.coupons import checkout_coupon, finish_coupon, hold_coupon
from app.services.delivery import (
    ORDER_HOLD, QUOTE_TTL, ZERO, CartStore, cart_line_key, evaluate_delivery, lock_delivery_stores, quote_amounts, quote_digest, sign_quote, utc_now, verify_quote,
)
from app.services.live import order_live_sources
from app.services.order_followup import after_sale_count, after_sale_history, after_sale_options, after_sale_refund_notice, logistics_history
from app.services.payment_flow import is_unattempted_payment, requires_manual_payment_review
from app.services.product_trace import packed_batches
from app.services.shipping_reports import ensure_reportable_checkout
from app.services.wallet_checkout import (
    cash_payable_cents,
    deduct_wallet_for_order,
    generate_order_pickup_code,
    get_wallet_balance_cents,
    resolve_active_pickup_point,
    restore_wallet_for_order,
)


def _build_fingerprint(payload: CreateOrderIn, *, legacy_empty_spec: bool = False) -> str:
    ordered_items = sorted(
        payload.items,
        key=lambda row: (str(row.product_id), "" if row.spec_id is None else str(row.spec_id), row.quantity),
    )
    data = {
        "address_id": str(payload.address_id) if payload.address_id else None,
        "buyer_note": payload.buyer_note or "",
        "items": [
            (
                str(row.product_id),
                ("" if legacy_empty_spec else None) if row.spec_id is None else str(row.spec_id),
                row.quantity,
            )
            for row in ordered_items
        ],
    }
    if payload.delivery_slots:
        data["delivery_slots"] = sorted((str(store), str(slot)) for store, slot in payload.delivery_slots.items())
    if payload.from_cart:
        data["from_cart"] = True
    if payload.points_to_use:
        data["points_to_use"] = payload.points_to_use
    if payload.coupon_id:
        data["coupon_id"] = str(payload.coupon_id)
    if payload.fulfillment_mode != "delivery":
        data["fulfillment_mode"] = payload.fulfillment_mode
    if payload.pickup_point_id:
        data["pickup_point_id"] = str(payload.pickup_point_id)
    if payload.pickup_contact_name:
        data["pickup_contact_name"] = payload.pickup_contact_name
    if payload.pickup_contact_phone:
        data["pickup_contact_phone"] = payload.pickup_contact_phone
    if payload.use_wallet:
        data["use_wallet"] = True
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def fingerprint(payload: CreateOrderIn) -> str:
    """Canonical order request fingerprint preserving historical None serialization for spec_id."""
    return _build_fingerprint(payload, legacy_empty_spec=False)


def _compatible_fingerprints(payload: CreateOrderIn) -> set[str]:
    """Accept canonical (None) and brief Round 6 ('') spec_id encodings during rolling upgrades."""
    return {
        _build_fingerprint(payload, legacy_empty_spec=False),
        _build_fingerprint(payload, legacy_empty_spec=True),
    }


def _format_refund(row: RefundRecord | None, events: list[RefundEvent]) -> dict | None:
    if row is None:
        return None
    total_cents = record_total_refund_cents(row)
    wx_cents = record_wechat_refund_cents(row)
    wal_cents = record_wallet_refund_cents(row)
    wal_principal = int(row.wallet_principal_refund_cents or 0)
    wal_bonus = int(row.wallet_bonus_refund_cents or 0)
    return {
        "id": row.id, "out_refund_no": row.out_refund_no,
        "amount": f"{total_cents / 100:.2f}",
        "total_refund_cents": total_cents,
        "wechat_refund_cents": wx_cents,
        "wallet_refund_cents": wal_cents,
        "wallet_principal_refund_cents": wal_principal,
        "wallet_bonus_refund_cents": wal_bonus,
        "wechat_refund_amount": f"{wx_cents / 100:.2f}",
        "wallet_refund_amount": f"{wal_cents / 100:.2f}",
        "wallet_principal_refund_amount": f"{wal_principal / 100:.2f}",
        "wallet_bonus_refund_amount": f"{wal_bonus / 100:.2f}",
        "status": row.state, "exception_code": row.exception_code,
        "requested_at": row.requested_at,
        "wechat_accepted_at": row.wx_accepted_at,
        "verified_at": row.verified_at,
        "events": [{"id": e.id, "source": e.source, "action": e.action,
                    "created_at": e.created_at} for e in events],
        "funds_settled": row.state == "succeeded" and row.verified_at is not None,
    }


def snapshots(db: Session, orders: list[ConsumerOrder], *, history_limit: int = 10,
              include_refund_total: bool = False, compact: bool = False) -> list[dict]:
    """Batch-load order snapshots in O(1) SQL queries regardless of page size."""
    if not orders:
        return []
    order_ids = [o.id for o in orders]

    children = db.scalars(select(MerchantOrder).where(
        MerchantOrder.consumer_order_id.in_(order_ids),
    ).order_by(MerchantOrder.created_at, MerchantOrder.id)).all()
    children_by_order: dict[uuid.UUID, list[MerchantOrder]] = defaultdict(list)
    for child in children:
        children_by_order[child.consumer_order_id].append(child)
    child_ids = [c.id for c in children]

    lines_by_child: dict[uuid.UUID, list[OrderItem]] = defaultdict(list)
    completed_line_ids: list[uuid.UUID] = []
    all_line_ids: list[uuid.UUID] = []
    completed_children = {c.id for c in children if c.status == "completed"}
    if child_ids:
        for line in db.scalars(select(OrderItem).where(
            OrderItem.merchant_order_id.in_(child_ids),
        ).order_by(OrderItem.id)).all():
            lines_by_child[line.merchant_order_id].append(line)
            all_line_ids.append(line.id)
            if line.merchant_order_id in completed_children:
                completed_line_ids.append(line.id)

    reviewed = set(db.scalars(select(ConsumerReview.order_item_id).where(
        ConsumerReview.order_item_id.in_(completed_line_ids),
    ))) if completed_line_ids else set()
    batches = packed_batches(db, all_line_ids) if (include_refund_total and all_line_ids) else {}

    logistics_by_child: dict[uuid.UUID, list[dict]] = defaultdict(list)
    if child_ids:
        def milestones(model, timestamp):
            if compact:
                # One index lookup per child, one SQL round trip per source.
                latest = select(model).where(model.merchant_order_id == MerchantOrder.id).order_by(
                    timestamp.desc(), model.id.desc(),
                ).limit(1).correlate(MerchantOrder).lateral()
                return db.scalars(select(aliased(model, latest)).select_from(MerchantOrder).join(
                    latest, true(),
                ).where(MerchantOrder.id.in_(child_ids)))
            return db.scalars(select(model).where(
                model.merchant_order_id.in_(child_ids),
            ).order_by(timestamp, model.id))

        for item in milestones(LogisticsEvent, LogisticsEvent.created_at):
            logistics_by_child[item.merchant_order_id].append({
                "id": item.id, "event_type": item.event_type,
                "description": item.description, "created_at": item.created_at,
                "source": {"received": "customer_confirmation", "auto_received": "system_confirmation"}.get(item.event_type, "merchant_record"),
            })
        for item in milestones(CarrierEvent, CarrierEvent.occurred_at):
            logistics_by_child[item.merchant_order_id].append({
                "id": item.id, "event_type": item.event_type,
                "description": item.description, "created_at": item.occurred_at,
                "source": "carrier",
            })
        for cid in logistics_by_child:
            logistics_by_child[cid].sort(key=lambda entry: entry["created_at"])
            if compact:
                logistics_by_child[cid] = logistics_by_child[cid][-1:]

    all_cases_by_child: dict[uuid.UUID, list[AfterSaleRequest]] = defaultdict(list)
    case_counts: dict[uuid.UUID, int] = {}
    refund_by_case: dict[uuid.UUID, RefundRecord] = {}
    if child_ids:
        case_model = AfterSaleRequest
        child_key = case_model.merchant_order_id
        newest = (case_model.created_at.desc(), case_model.id.desc())
        cases = (select(case_model, RefundRecord)
                 .outerjoin(RefundRecord, RefundRecord.after_sale_request_id == case_model.id)
                 .where(child_key.in_(child_ids)).order_by(*newest))
        if compact:
            # Count before pruning. Older open cases and settled refunds still
            # determine the available actions and refundable quantities.
            ranked = select(
                case_model.id,
                func.row_number().over(partition_by=child_key, order_by=newest).label("position"),
                func.count().over(partition_by=child_key).label("total"),
            ).where(child_key.in_(child_ids)).subquery()
            cases = cases.join(ranked, ranked.c.id == case_model.id).where(or_(
                ranked.c.position <= history_limit,
                (case_model.status != "rejected") & RefundRecord.state.is_distinct_from("closed"),
                RefundRecord.state == "succeeded",
            )).add_columns(ranked.c.total)
        for case, refund, *total in db.execute(cases):
            all_cases_by_child[case.merchant_order_id].append(case)
            if total:
                case_counts[case.merchant_order_id] = total[0]
            if refund is not None:
                refund_by_case[case.id] = refund

    all_case_ids = [case.id for cases in all_cases_by_child.values() for case in cases]
    shown_cases = [case for cases in all_cases_by_child.values() for case in cases[:history_limit]]
    shown_case_ids = [case.id for case in shown_cases]

    shown_refund_ids = [refund_by_case[cid].id for cid in shown_case_ids if cid in refund_by_case]
    refund_events_by_refund: dict[uuid.UUID, list[RefundEvent]] = defaultdict(list)
    if shown_refund_ids and not compact:
        for ev in db.scalars(select(RefundEvent).where(
            RefundEvent.refund_id.in_(shown_refund_ids),
        ).order_by(RefundEvent.created_at, RefundEvent.id)).all():
            refund_events_by_refund[ev.refund_id].append(ev)

    case_events_by_case: dict[uuid.UUID, list[AfterSaleEvent]] = defaultdict(list)
    return_events_by_case: dict[uuid.UUID, list[AfterSaleReturnEvent]] = defaultdict(list)
    if shown_case_ids and not compact:
        for ev in db.scalars(select(AfterSaleEvent).where(
            AfterSaleEvent.request_id.in_(shown_case_ids),
        ).order_by(AfterSaleEvent.created_at, AfterSaleEvent.id)).all():
            case_events_by_case[ev.request_id].append(ev)
        for ev in db.scalars(select(AfterSaleReturnEvent).where(
            AfterSaleReturnEvent.request_id.in_(shown_case_ids),
        ).order_by(AfterSaleReturnEvent.occurred_at, AfterSaleReturnEvent.id)).all():
            return_events_by_case[ev.request_id].append(ev)

    case_items_by_case: dict[uuid.UUID, list[dict]] = defaultdict(list)
    if all_case_ids:
        item_rows = db.execute(select(
            AfterSaleItem.request_id, AfterSaleItem.order_item_id,
            OrderItem.product_name_snapshot.label("name"),
            OrderItem.unit_snapshot.label("unit"),
            AfterSaleItem.quantity, AfterSaleItem.amount,
        ).join(OrderItem, OrderItem.id == AfterSaleItem.order_item_id)
          .where(AfterSaleItem.request_id.in_(all_case_ids))
          .order_by(OrderItem.id)).mappings()
        for row in item_rows:
            case_items_by_case[row["request_id"]].append({
                "order_item_id": row["order_item_id"],
                "name": row["name"],
                "unit": row["unit"],
                "quantity": row["quantity"],
                "amount": str(row["amount"]),
            })

    pending_check_ids = [
        o.id for o in orders
        if o.status == "pending_payment" and o.payment_initiated_at is None and o.payment_exception is None
    ]
    notified_orders = set(db.scalars(select(PaymentNotification.consumer_order_id).where(
        PaymentNotification.consumer_order_id.in_(pending_check_ids),
    ).distinct())) if pending_check_ids else set()

    refund_cents_by_order: dict[uuid.UUID, int] = {}
    if include_refund_total:
        paid_ids = [o.id for o in orders if o.status == "paid"]
        if paid_ids:
            for oid, total_cents in db.execute(
                select(
                    RefundRecord.consumer_order_id,
                    func.sum(record_total_refund_cents_expr()),
                )
                .where(RefundRecord.consumer_order_id.in_(paid_ids), confirmed_refund())
                .group_by(RefundRecord.consumer_order_id)
            ).all():
                refund_cents_by_order[oid] = int(total_cents or 0)

    open_statuses = {"requested", "awaiting_return", "return_in_transit", "return_received", "approved_pending_refund"}

    def _is_confirmed(rec: RefundRecord | None) -> bool:
        return rec is not None and rec.state == "succeeded" and rec.verified_at is not None

    output = []
    for order in orders:
        result = []
        paid = order.status == "paid"
        for child in children_by_order.get(order.id, []):
            lines = lines_by_child.get(child.id, [])
            child_cases = all_cases_by_child.get(child.id, [])
            history = []
            for case in child_cases[:history_limit]:
                rec = refund_by_case.get(case.id)
                refund_dto = _format_refund(rec, refund_events_by_refund.get(rec.id, [])) if rec else None
                items = case_items_by_case.get(case.id, [])
                history.append({
                    "id": case.id, "merchant_order_id": case.merchant_order_id,
                    "status": case.status, "reason": case.reason, "kind": case.kind,
                    "return_address": case.return_address,
                    "return_waybill": {"carrier": case.return_carrier, "number": case.return_tracking_number}
                    if case.return_tracking_number else None,
                    "return_tracking": [{
                        "id": ev.id, "event_type": ev.event_type, "description": ev.description,
                        "created_at": ev.occurred_at, "source": "carrier",
                    } for ev in return_events_by_case.get(case.id, [])],
                    "scope": "items" if items else "whole_order", "items": items,
                    "requested_amount": str(case.requested_amount),
                    "points_return": case.points_return,
                    "created_at": case.created_at,
                    "review_note": case.review_note, "reviewed_at": case.reviewed_at,
                    "events": [{
                        "id": ev.id, "action": ev.action, "note": ev.note, "created_at": ev.created_at,
                    } for ev in case_events_by_case.get(case.id, [])],
                    "refund": refund_dto,
                    "funds_settled": bool(refund_dto and refund_dto["funds_settled"]),
                    "notice": after_sale_refund_notice(order, rec),
                })

            eligible = paid and child.status in ("awaiting_fulfillment", "shipped", "completed")
            full = False
            active = False
            refunded_qty: dict[uuid.UUID, int] = defaultdict(int)
            if eligible:
                for case in child_cases:
                    rec = refund_by_case.get(case.id)
                    confirmed = _is_confirmed(rec)
                    items = case_items_by_case.get(case.id, [])
                    if case.status in open_statuses and not (rec is not None and (confirmed or rec.state == "closed")):
                        active = True
                    if confirmed:
                        if not items and (
                            Decimal(rec.refund_cents) == case.requested_amount * 100
                            or (
                                int(order.wallet_applied_cents or 0) > 0
                                and Decimal(rec.refund_cents + int(order.wallet_refunded_cents or 0)) >= case.requested_amount * 100
                            )
                        ):
                            full = True
                        for entry in items:
                            refunded_qty[entry["order_item_id"]] += entry["quantity"]
            remaining = {
                line.id: 0 if (not eligible or full) else line.quantity - refunded_qty.get(line.id, 0)
                for line in lines
            }
            options = {
                "in_progress": active,
                "whole_order_available": eligible and not active and not full and not refunded_qty and child.charge_amount > 0,
                "items_available": eligible and not active and any(remaining[line.id] > 0 and line.unit_price > 0 for line in lines),
                "fulfillment_skipped": child.status == "awaiting_fulfillment" and eligible and (full or not any(remaining.values())),
            }
            result.append({
                "id": child.id, "store_id": child.store_id, "store_name": child.store_name_snapshot,
                "status": child.status, "subtotal_amount": child.subtotal_amount,
                "points_discount": child.points_discount,
                "coupon_discount": child.coupon_discount,
                "delivery_fee": child.delivery_fee, "delivery_slot": child.delivery_slot,
                "shipping_carrier": child.shipping_carrier, "shipping_tracking": child.shipping_tracking,
                "shipped_at": child.shipped_at, "completed_at": child.completed_at,
                "shipment_reminded_at": child.shipment_reminded_at, "receipt_due_at": child.receipt_due_at,
                "receipt_extended_at": child.receipt_extended_at,
                "logistics": logistics_by_child.get(child.id, []),
                "after_sale": history[0] if history else None,
                "after_sales": history, "after_sale_options": options,
                "after_sale_count": case_counts.get(child.id, len(child_cases)),
                "items": [{
                    "id": line.id, "product_id": line.product_id,
                    "spec_id": line.spec_id, "spec_label": line.spec_label_snapshot,
                    "name": line.product_name_snapshot, "unit": line.unit_snapshot,
                    "unit_price": line.unit_price, "quantity": line.quantity,
                    "line_total": line.line_total, "points_discount": line.points_discount,
                    "coupon_discount": line.coupon_discount,
                    "refundable_quantity": remaining[line.id],
                    "review_submitted": line.id in reviewed,
                    "shipped_quantity": line.shipped_quantity,
                    "trace_batches": batches.get(line.id, []),
                } for line in lines],
            })

        refund_amount = Decimal(refund_cents_by_order.get(order.id, 0)) / 100 if (include_refund_total and paid) else None
        unattempted = (
            order.payment_initiated_at is None
            and order.payment_exception is None
            and order.id not in notified_orders
        )
        wallet_cents = int(order.wallet_applied_cents or 0)
        cash_payable = Decimal(cash_payable_cents(order)) / Decimal("100")
        if order.wx_transaction_id and wallet_cents > 0:
            payment_method = "wallet_wechat"
        elif order.wx_transaction_id:
            payment_method = "wechat"
        elif order.status == "paid" and wallet_cents > 0:
            payment_method = "wallet"
        else:
            payment_method = None
        output.append({
            "id": order.id, "status": order.status, "total_amount": order.total_amount,
            "points_applied": order.points_applied,
            "coupon_discount": order.coupon_discount,
            "wallet_applied_cents": wallet_cents,
            "cash_payable_amount": cash_payable,
            "created_at": order.created_at, "expires_at": order.expires_at,
            "paid_at": order.wx_paid_at or order.paid_at,
            "payment_method": payment_method,
            "payment_pending_confirmation": order.status == "pending_payment" and not unattempted,
            "payment_requires_review": order.status == "pending_payment" and requires_manual_payment_review(order),
            "refund_amount": refund_amount,
            "fulfillment_mode": order.fulfillment_mode or "delivery",
            "pickup_point_name": order.pickup_point_name_snapshot,
            "pickup_point_address": order.pickup_point_address_snapshot,
            "pickup_hours": order.pickup_hours_snapshot,
            "pickup_code": order.pickup_code,
            "pickup_verified_at": order.pickup_verified_at,
            "recipient_name": order.recipient_name, "recipient_phone": order.recipient_phone,
            "address_text": (
                f"本地自提 · {order.pickup_point_name_snapshot} · {order.pickup_point_address_snapshot}"
                if order.fulfillment_mode == "pickup" and order.pickup_point_name_snapshot
                else " ".join([order.province, order.city, order.district, order.address_detail])
            ),
            "buyer_note": order.buyer_note, "stores": result,
        })
    return output


def snapshot(db: Session, order: ConsumerOrder, *, history_limit: int = 10, include_refund_total: bool = False) -> dict:
    return snapshots(db, [order], history_limit=history_limit, include_refund_total=include_refund_total)[0]


def _evaluate_pickup_quotes(cart: dict[uuid.UUID, CartStore], *, include_delivery_issues: bool = False) -> list[StoreQuoteOut]:
    quotes: list[StoreQuoteOut] = []
    for store_id in sorted(cart):
        group = cart[store_id]
        lines = [
            QuoteLineOut(
                product_id=product.id,
                spec_id=spec.id if spec is not None else None,
                spec_label=spec.label if spec is not None else None,
                name=product.name,
                unit_price=group.line_price(product, spec),
            )
            for product, spec, _ in group.iter_lines()
        ] if include_delivery_issues else []
        quotes.append(
            StoreQuoteOut(
                store_id=store_id,
                store_name=group.store.name,
                mode="pickup",
                subtotal_amount=group.subtotal,
                delivery_fee=ZERO,
                free_shipping_threshold=None,
                free_shipping_applied=True,
                slots=[],
                selected_slot_id=None,
                delivery_issue=None,
                lines=lines,
            )
        )
    return quotes


def checkout_cart(db: Session, user_id: uuid.UUID, payload: CheckoutQuoteIn, *, lock: bool = False):
    address: ConsumerAddress | None = None
    pickup_point = None
    if payload.fulfillment_mode == "pickup":
        if payload.pickup_point_id is None:
            raise CheckoutError(409, "pickup_point_required", "请选择本地免费自提点")
        pickup_point = resolve_active_pickup_point(db, payload.pickup_point_id)
        if payload.address_id is not None:
            address = db.scalar(select(ConsumerAddress).where(
                ConsumerAddress.id == payload.address_id, ConsumerAddress.user_id == user_id,
            ))
    else:
        address = db.scalar(select(ConsumerAddress).where(
            ConsumerAddress.id == payload.address_id, ConsumerAddress.user_id == user_id,
        ))
        if not address:
            raise CheckoutError(404, "address_unavailable", "请选择有效的收货地址")

    cart: dict[uuid.UUID, CartStore] = {}
    locked_products: dict[uuid.UUID, tuple[Product, Store]] = {}
    product_total_qty: dict[uuid.UUID, int] = defaultdict(int)

    # All products and specs lock in stable ascending order to prevent overselling and deadlocks.
    sorted_items = sorted(payload.items, key=lambda item: (item.product_id.int, item.spec_id.int if item.spec_id else 0))
    for line in sorted_items:
        cached = locked_products.get(line.product_id)
        if cached is None:
            statement = product_catalog(select(Product, Store)).where(Product.id == line.product_id, *public_product_conditions())
            if lock:
                statement = statement.with_for_update(of=Product)
            row = db.execute(statement).one_or_none()
            if row is None:
                raise CheckoutError(409, "product_unavailable", "部分商品已下架或暂不可购买，请返回选择商品",
                                    product_id=line.product_id)
            product, store = row
            locked_products[line.product_id] = (product, store)
        else:
            product, store = cached

        chosen_spec: ProductSpec | None = None
        if line.spec_id is not None:
            spec_stmt = select(ProductSpec).where(
                ProductSpec.id == line.spec_id,
                ProductSpec.product_id == product.id,
                ProductSpec.is_active.is_(True),
            )
            if lock:
                spec_stmt = spec_stmt.with_for_update()
            chosen_spec = db.scalar(spec_stmt)
            if chosen_spec is None:
                raise CheckoutError(409, "product_unavailable", f"商品【{product.name}】所选规格已下架或不存在",
                                    product_id=product.id, store_id=store.id)
            available_stock = chosen_spec.stock_quantity
            unit_price = chosen_spec.price
            display_label = f"{product.name}（{chosen_spec.label}）"
        else:
            has_active_spec = db.scalar(
                select(ProductSpec.id).where(
                    ProductSpec.product_id == product.id, ProductSpec.is_active.is_(True)
                ).limit(1)
            )
            if has_active_spec is not None:
                raise CheckoutError(409, "spec_required", f"请选择商品【{product.name}】的具体规格后再结算",
                                    product_id=product.id, store_id=store.id)
            available_stock = product.stock_quantity
            unit_price = product.price
            display_label = product.name

        if payload.fulfillment_mode == "pickup" and pickup_point is not None and store.id != pickup_point.store_id:
            raise CheckoutError(
                409, "pickup_store_mismatch",
                f"商品【{product.name}】所属店铺不支持在【{pickup_point.name}】自提，请切换对应自提点或选择配送",
                product_id=product.id, store_id=store.id,
            )

        if available_stock == 0:
            raise CheckoutError(409, "product_sold_out", f"商品【{display_label}】已售罄",
                                product_id=product.id, store_id=store.id)
        if available_stock < line.quantity:
            raise CheckoutError(409, "insufficient_stock", f"商品【{display_label}】库存不足",
                                product_id=product.id, store_id=store.id)
        product_total_qty[product.id] += line.quantity
        if product.is_presale and product.presale_limit is not None:
            remaining_quota = max(0, int(product.presale_limit) - int(product.presale_sold_count or 0))
            if product_total_qty[product.id] > remaining_quota:
                raise CheckoutError(
                    409, "presale_limit_reached",
                    f"预售商品【{product.name}】限量配额不足（仅剩 {remaining_quota} 份）",
                    product_id=product.id, store_id=store.id,
                )
        group = cart.setdefault(store.id, CartStore(store, []))
        group.lines.append((product, line.quantity))
        group.line_specs.append(chosen_spec)
        if chosen_spec is not None:
            group.specs[product.id] = chosen_spec
        group.subtotal += unit_price * line.quantity
    return address, pickup_point, cart


def create_quote(db: Session, user_id: uuid.UUID, payload: CheckoutQuoteIn, *,
                 include_delivery_issues: bool = False) -> CheckoutQuoteOut:
    address, pickup_point, cart = checkout_cart(db, user_id, payload)
    now = utc_now()
    if payload.fulfillment_mode == "pickup":
        quotes = _evaluate_pickup_quotes(cart, include_delivery_issues=include_delivery_issues)
    else:
        assert address is not None
        quotes = evaluate_delivery(db, cart, address, payload.delivery_slots, now=now,
                                   include_delivery_issues=include_delivery_issues)
        ensure_reportable_checkout(len(quotes), sum(quote.mode == "local" for quote in quotes))
    goods, fee, total = quote_amounts(quotes)
    points = payload.points_to_use
    _, coupon_lines = checkout_coupon(db, user_id, cart, payload.coupon_id, points, now)
    coupon_discount = sum(coupon_lines.values())
    cap, allocations, _ = checkout_points(db, user_id, cart, points, now, coupon_lines)
    for quote in quotes:
        quote.points_discount = sum(
            allocations.get(cart_line_key(product.id, spec.id if spec else None), 0)
            for product, spec, _ in cart[quote.store_id].iter_lines()
        )
        quote.coupon_discount = sum(
            coupon_lines.get(cart_line_key(product.id, spec.id if spec else None), 0)
            for product, spec, _ in cart[quote.store_id].iter_lines()
        )
    ready = all(not quote.delivery_issue and (quote.mode != "local" or quote.selected_slot_id) for quote in quotes)
    deliverable = all(quote.delivery_issue not in ("address_out_of_range", "delivery_paused") for quote in quotes)
    net_total = total - cash_for_points(points + coupon_discount) if deliverable else None
    wallet_balance = get_wallet_balance_cents(db, user_id)
    if deliverable and net_total is not None:
        net_cents = int((net_total * Decimal("100")).quantize(Decimal("1")))
        wallet_applied = min(wallet_balance, net_cents) if payload.use_wallet else 0
        cash_payable = Decimal(net_cents - wallet_applied) / Decimal("100")
    else:
        wallet_applied = 0
        cash_payable = None
    expires_at = now + QUOTE_TTL if ready else None
    token = sign_quote(
        user_id,
        quote_digest(
            address, cart, quotes, payload.coupon_id, coupon_lines, allocations,
            fulfillment_mode=payload.fulfillment_mode,
            pickup_point_id=pickup_point.id if pickup_point else None,
            wallet_applied_cents=wallet_applied,
        ),
        expires_at,
    ) if expires_at else None
    return CheckoutQuoteOut(
        stores=quotes,
        goods_amount=goods,
        delivery_amount=fee if deliverable else None,
        total_amount=net_total,
        coupon_points_stackable=coupon_points_stackable(),
        points_limit=cap if not payload.coupon_id or coupon_points_stackable() else 0,
        points_applied=points,
        coupon_id=payload.coupon_id,
        coupon_discount=coupon_discount,
        wallet_balance_cents=wallet_balance,
        wallet_applied_cents=wallet_applied,
        cash_payable_amount=cash_payable,
        fulfillment_mode=payload.fulfillment_mode,
        pickup_point=PickupPointBriefOut.model_validate(pickup_point) if pickup_point else None,
        quote_token=token,
        expires_at=expires_at,
    )


def create_order(db: Session, user_id: uuid.UUID, payload: CreateOrderIn) -> ConsumerOrder:
    digest = fingerprint(payload)
    # Lock the user row to serialize requests from one consumer before idempotency lookup.
    lock_wallet(db, user_id)
    existing = db.scalar(select(ConsumerOrder).where(
        ConsumerOrder.user_id == user_id, ConsumerOrder.client_request_id == payload.client_request_id,
    ))
    if existing:
        if existing.request_fingerprint not in _compatible_fingerprints(payload):
            raise CheckoutError(409, "request_conflict", "相同请求编号不能用于不同的订单内容")
        return existing

    address, pickup_point, cart = checkout_cart(db, user_id, payload, lock=True)
    lock_delivery_stores(db, cart.keys())
    now = utc_now()
    if payload.fulfillment_mode == "pickup":
        quotes = _evaluate_pickup_quotes(cart)
    else:
        assert address is not None
        quotes = evaluate_delivery(db, cart, address, payload.delivery_slots, now=now)
        ensure_reportable_checkout(len(quotes), sum(quote.mode == "local" for quote in quotes))
        for quote in quotes:
            if quote.mode == "local" and quote.selected_slot_id is None:
                code = "slot_required" if quote.slots else "no_slots"
                raise CheckoutError(409, code, f"请选择【{quote.store_name}】的配送时段并重新报价", store_id=quote.store_id)
    points = payload.points_to_use
    claim, coupon_lines = checkout_coupon(db, user_id, cart, payload.coupon_id, points, now, lock=True)
    coupon_discount = sum(coupon_lines.values())
    _, allocations, earning = checkout_points(db, user_id, cart, points, now, coupon_lines)
    _, _, total = quote_amounts(quotes)
    net_total = total - cash_for_points(points + coupon_discount)
    net_cents = int((net_total * Decimal("100")).quantize(Decimal("1")))
    expected_wallet = min(get_wallet_balance_cents(db, user_id), net_cents) if payload.use_wallet else 0
    if payload.quote_token:
        verify_quote(
            payload.quote_token,
            user_id,
            quote_digest(
                address, cart, quotes, payload.coupon_id, coupon_lines, allocations,
                fulfillment_mode=payload.fulfillment_mode,
                pickup_point_id=pickup_point.id if pickup_point else None,
                wallet_applied_cents=expected_wallet,
            ),
        )
    elif payload.delivery_slots or points or payload.coupon_id or payload.use_wallet:
        raise CheckoutError(409, "quote_required", "请先获取最新结算报价")

    promotions = eligible_attributions(db, user_id, payload.promotion_tokens,
                                       {item.product_id for item in payload.items})
    live_sources = order_live_sources(db, payload.live_tokens, {
        product.id: group.store.id for group in cart.values() for product, _ in group.lines
    })
    attributed_items = []
    if payload.fulfillment_mode == "pickup":
        assert pickup_point is not None
        user = db.get(User, user_id)
        recipient_name = (
            payload.pickup_contact_name
            or (address.recipient_name if address else None)
            or (user.nickname if user and user.nickname else None)
            or "自提会员"
        )
        recipient_phone = (
            payload.pickup_contact_phone
            or (address.recipient_phone if address else None)
            or (user.phone if user and user.phone else None)
            or "自提点现场核验"
        )
        province = "本地自提"
        city = pickup_point.district or "本地"
        district = pickup_point.name
        address_detail = pickup_point.address
        pickup_code = generate_order_pickup_code(db)
    else:
        assert address is not None
        recipient_name = address.recipient_name
        recipient_phone = address.recipient_phone
        province = address.province
        city = address.city
        district = address.district
        address_detail = address.detail
        pickup_code = None

    order = ConsumerOrder(
        user_id=user_id, client_request_id=payload.client_request_id, request_fingerprint=digest,
        total_amount=net_total, points_applied=points,
        coupon_discount=coupon_discount, point_earning_eligible=earning,
        fulfillment_mode=payload.fulfillment_mode,
        pickup_point_id=pickup_point.id if pickup_point else None,
        pickup_point_name_snapshot=pickup_point.name if pickup_point else None,
        pickup_point_address_snapshot=pickup_point.address if pickup_point else None,
        pickup_hours_snapshot=pickup_point.pickup_hours if pickup_point else None,
        pickup_code=pickup_code,
        status="pending_payment", expires_at=now + ORDER_HOLD,
        recipient_name=recipient_name, recipient_phone=recipient_phone,
        province=province, city=city, district=district,
        address_detail=address_detail, buyer_note=payload.buyer_note,
    )
    db.add(order)
    db.flush()
    reserve_points(db, order, now)
    hold_coupon(claim, order)

    wallet_applied = deduct_wallet_for_order(db, user_id, order, net_cents) if payload.use_wallet else 0
    fully_wallet_paid = wallet_applied > 0 and wallet_applied >= net_cents
    initial_child_status = "awaiting_fulfillment" if fully_wallet_paid else "pending_payment"
    if fully_wallet_paid:
        order.status = "paid"
        order.paid_at = now

    for quote in quotes:
        group = cart[quote.store_id]
        store_points = sum(
            allocations.get(cart_line_key(product.id, spec.id if spec else None), 0)
            for product, spec, _ in group.iter_lines()
        )
        store_coupon = sum(
            coupon_lines.get(cart_line_key(product.id, spec.id if spec else None), 0)
            for product, spec, _ in group.iter_lines()
        )
        child = MerchantOrder(
            consumer_order_id=order.id, store_id=quote.store_id,
            store_name_snapshot=quote.store_name, subtotal_amount=quote.subtotal_amount - cash_for_points(store_points + store_coupon),
            points_discount=store_points, coupon_discount=store_coupon,
            delivery_fee=quote.delivery_fee, delivery_slot_id=quote.selected_slot_id,
            status=initial_child_status,
        )
        db.add(child)
        db.flush()
        for product, chosen_spec, quantity in group.iter_lines():
            line_key = cart_line_key(product.id, chosen_spec.id if chosen_spec else None)
            line_points = allocations.get(line_key, 0)
            line_coupon = coupon_lines.get(line_key, 0)
            qty_before = product.stock_quantity
            if chosen_spec is not None:
                chosen_spec.stock_quantity -= quantity
                product.stock_quantity = max(0, product.stock_quantity - quantity)
                unit_price = chosen_spec.price
                sku_snap = chosen_spec.sku
                unit_snap = chosen_spec.unit
                spec_label = chosen_spec.label
            else:
                product.stock_quantity -= quantity
                unit_price = product.price
                sku_snap = product.sku
                unit_snap = product.unit
                spec_label = None
            presale_reserved = 0
            if product.is_presale and product.presale_limit is not None:
                product.presale_sold_count = int(product.presale_sold_count or 0) + quantity
                presale_reserved = quantity
            item = OrderItem(
                merchant_order_id=child.id, product_id=product.id,
                spec_id=chosen_spec.id if chosen_spec is not None else None,
                spec_label_snapshot=spec_label,
                product_name_snapshot=product.name, product_sku_snapshot=sku_snap,
                unit_snapshot=unit_snap, unit_price=unit_price, live_session_id=live_sources.get(product.id),
                quantity=quantity, line_total=unit_price * quantity - cash_for_points(line_points + line_coupon),
                points_discount=line_points, coupon_discount=line_coupon,
                presale_reserved_qty=presale_reserved,
            )
            db.add(item)
            promotion = promotions.get(product.id)
            if promotion is not None:
                attributed_items.append((item, promotion))
            db.add(InventoryMovement(
                product_id=product.id, actor_user_id=user_id, request_id=uuid.uuid4(),
                delta=-quantity, quantity_before=qty_before,
                quantity_after=product.stock_quantity, reason=f"订单预占 {order.id}",
            ))
    db.flush()
    for item, (link_id, rate) in attributed_items:
        save_attribution(db, item, link_id, rate)
    if payload.from_cart:
        quantities = {(line.product_id, line.spec_id): line.quantity for line in payload.items}
        pid_set = {line.product_id for line in payload.items}
        for row in db.scalars(select(ConsumerCartLine).where(
            ConsumerCartLine.user_id == user_id, ConsumerCartLine.product_id.in_(pid_set),
        )):
            ordered_qty = quantities.get((row.product_id, row.spec_id))
            if ordered_qty is None:
                continue
            if row.quantity <= ordered_qty:
                db.delete(row)
            else:
                row.quantity -= ordered_qty
    if fully_wallet_paid:
        accrue_order_commission(db, order.id)
        record_redemption(db, order)
        finish_coupon(db, order, paid=True)
        pickup_hint = f" 自提核销码：{pickup_code}（{pickup_point.name}）。" if pickup_code and pickup_point else ""
        order_message(db, order, "paid", "储值余额支付成功", f"已使用储值余额全额支付 ¥{net_total:.2f}。{pickup_hint}")
    else:
        order_message(db, order, "placed", "订单已创建", "您可在订单详情查看订单并完成付款。")
    return order


def close_unpaid_order(db: Session, order: ConsumerOrder, *, expired: bool) -> bool:
    if order.status != "pending_payment":
        return False
    restore_points(db, order, order.points_applied, kind="release", reference=order.id)
    if order.wallet_applied_cents > order.wallet_refunded_cents:
        restore_wallet_for_order(
            db,
            order,
            order.wallet_applied_cents - order.wallet_refunded_cents,
            note=f"订单{'超时' if expired else '取消'}退回储值余额 #{order.id.hex[:8].upper()}",
        )
    finish_coupon(db, order, paid=False)
    # Release exactly once; order row must be SELECT ... FOR UPDATE by caller.
    children = db.scalars(select(MerchantOrder).where(MerchantOrder.consumer_order_id == order.id)).all()
    quantities: dict[uuid.UUID, int] = defaultdict(int)
    spec_quantities: dict[uuid.UUID, int] = defaultdict(int)
    unmapped_no_spec_quantities: dict[uuid.UUID, int] = defaultdict(int)
    presale_releases: dict[uuid.UUID, int] = defaultdict(int)
    for child in children:
        for line in db.scalars(select(OrderItem).where(OrderItem.merchant_order_id == child.id)):
            quantities[line.product_id] += line.quantity
            if line.spec_id is not None:
                spec_quantities[line.spec_id] += line.quantity
            else:
                unmapped_no_spec_quantities[line.product_id] += line.quantity
            reserved_ps = int(line.presale_reserved_qty or 0)
            if reserved_ps > 0:
                presale_releases[line.product_id] += reserved_ps
                line.presale_reserved_qty = 0
    # Lock Product BEFORE ProductSpec (identical to checkout_cart) to prevent ABBA deadlocks.
    product_ids_sorted = sorted(quantities, key=lambda value: value.int)
    locked_products: dict[uuid.UUID, Product] = {}
    for product_id in product_ids_sorted:
        product = db.scalar(select(Product).where(Product.id == product_id).with_for_update())
        if product is None:
            raise RuntimeError("预占库存关联商品不存在，订单无法安全关闭")
        locked_products[product_id] = product

    # Lock all ProductSpec rows for affected products in deterministic ID order so parent sellable
    # stock is always recomputed strictly from active specs (disabled specs recover ledger stock
    # without inflating sellable storefront stock).
    all_specs_by_product: dict[uuid.UUID, list[ProductSpec]] = defaultdict(list)
    if product_ids_sorted:
        locked_specs = db.scalars(
            select(ProductSpec)
            .where(ProductSpec.product_id.in_(product_ids_sorted))
            .order_by(ProductSpec.id)
            .with_for_update()
        ).all()
        for spec in locked_specs:
            all_specs_by_product[spec.product_id].append(spec)
            if spec.id in spec_quantities:
                spec.stock_quantity += spec_quantities[spec.id]

    for product_id in product_ids_sorted:
        product = locked_products[product_id]
        before = product.stock_quantity
        specs_for_prod = all_specs_by_product.get(product_id, [])
        unmapped_qty = unmapped_no_spec_quantities.get(product_id, 0)
        unmapped_needs_manual_review = False
        if specs_for_prod:
            if unmapped_qty > 0:
                if len(specs_for_prod) == 1:
                    specs_for_prod[0].stock_quantity += unmapped_qty
                else:
                    # Legacy no-spec order item on a product that later gained multiple specs:
                    # never guess an arbitrary SKU, emit an explicit audit InventoryMovement instead.
                    unmapped_needs_manual_review = True
            after = sum(max(0, s.stock_quantity) for s in specs_for_prod if s.is_active)
        else:
            after = before + quantities[product_id]
        product.stock_quantity = after
        ps_release = presale_releases.get(product_id, 0)
        if ps_release > 0:
            product.presale_sold_count = max(0, int(product.presale_sold_count or 0) - ps_release)
        if after != before or not specs_for_prod:
            db.add(InventoryMovement(
                product_id=product.id, actor_user_id=order.user_id, request_id=uuid.uuid4(),
                delta=after - before, quantity_before=before, quantity_after=after,
                reason=f"订单{'超时' if expired else '取消'}释放 {order.id}",
            ))
        if unmapped_needs_manual_review:
            db.add(InventoryMovement(
                product_id=product.id, actor_user_id=order.user_id, request_id=uuid.uuid4(),
                delta=0, quantity_before=after, quantity_after=after,
                reason=f"订单{'超时' if expired else '取消'}历史无规格行需人工核库（未自动回库 {unmapped_qty} 件） {order.id}",
            ))
    order.status = "expired" if expired else "cancelled"
    order.closed_at = datetime.now(timezone.utc)
    for child in children:
        child.status = order.status
    if expired:
        order_message(db, order, "expired", "订单已超时关闭", "这笔订单超过付款期限，商品库存已释放。")
    return True

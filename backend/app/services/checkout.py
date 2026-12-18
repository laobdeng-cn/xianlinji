"""Atomic checkout and stock release; no fake paid state is ever produced."""

import hashlib
import json
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import func, or_, select, true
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
from app.schemas.consumer import CheckoutQuoteIn, CreateOrderIn
from app.schemas.delivery import CheckoutQuoteOut
from app.services.after_sales import confirmed_refund
from app.services.affiliate import eligible_attributions, save_attribution
from app.services.catalog import product_catalog, public_product_conditions
from app.services.checkout_errors import CheckoutError
from app.services.consumer_inbox import order_message
from app.services.consumer_points import cash_for_points, checkout_points, coupon_points_stackable, lock_wallet, reserve_points, restore_points
from app.services.coupons import checkout_coupon, finish_coupon, hold_coupon
from app.services.delivery import (
    ORDER_HOLD, QUOTE_TTL, CartStore, evaluate_delivery, lock_delivery_stores, quote_amounts, quote_digest, sign_quote, utc_now, verify_quote,
)
from app.services.live import order_live_sources
from app.services.order_followup import after_sale_count, after_sale_history, after_sale_options, logistics_history
from app.services.payment_flow import is_unattempted_payment, requires_manual_payment_review
from app.services.product_trace import packed_batches
from app.services.shipping_reports import ensure_reportable_checkout


def fingerprint(payload: CreateOrderIn) -> str:
    data = {
        "address_id": str(payload.address_id),
        "buyer_note": payload.buyer_note or "",
        "items": sorted((str(row.product_id), str(row.spec_id) if row.spec_id else None, row.quantity) for row in payload.items),
    }
    if payload.delivery_slots:
        data["delivery_slots"] = sorted((str(store), str(slot)) for store, slot in payload.delivery_slots.items())
    if payload.from_cart:
        data["from_cart"] = True
    if payload.points_to_use:
        data["points_to_use"] = payload.points_to_use
    if payload.coupon_id:
        data["coupon_id"] = str(payload.coupon_id)
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def _format_refund(row: RefundRecord | None, events: list[RefundEvent]) -> dict | None:
    if row is None:
        return None
    return {
        "id": row.id, "out_refund_no": row.out_refund_no,
        "amount": f"{row.refund_cents / 100:.2f}",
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
            for oid, total_cents in db.execute(select(
                RefundRecord.consumer_order_id, func.sum(RefundRecord.refund_cents),
            ).where(
                RefundRecord.consumer_order_id.in_(paid_ids), confirmed_refund(),
            ).group_by(RefundRecord.consumer_order_id)).all():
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
                    "notice": "仅微信支付已验证的退款 SUCCESS 才显示退款成功；售后审核与退款受理均不代表到账",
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
                        if not items and Decimal(rec.refund_cents) == case.requested_amount * 100:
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
        output.append({
            "id": order.id, "status": order.status, "total_amount": order.total_amount,
            "points_applied": order.points_applied,
            "coupon_discount": order.coupon_discount,
            "created_at": order.created_at, "expires_at": order.expires_at,
            "paid_at": order.wx_paid_at or order.paid_at,
            "payment_method": "wechat" if order.wx_transaction_id else None,
            "payment_pending_confirmation": order.status == "pending_payment" and not unattempted,
            "payment_requires_review": order.status == "pending_payment" and requires_manual_payment_review(order),
            "refund_amount": refund_amount,
            "recipient_name": order.recipient_name, "recipient_phone": order.recipient_phone,
            "address_text": " ".join([order.province, order.city, order.district, order.address_detail]),
            "buyer_note": order.buyer_note, "stores": result,
        })
    return output


def snapshot(db: Session, order: ConsumerOrder, *, history_limit: int = 10, include_refund_total: bool = False) -> dict:
    return snapshots(db, [order], history_limit=history_limit, include_refund_total=include_refund_total)[0]


def checkout_cart(db: Session, user_id: uuid.UUID, payload: CheckoutQuoteIn, *, lock: bool = False):
    address = db.scalar(select(ConsumerAddress).where(
        ConsumerAddress.id == payload.address_id, ConsumerAddress.user_id == user_id,
    ))
    if not address:
        raise CheckoutError(404, "address_unavailable", "请选择有效的收货地址")

    cart: dict[uuid.UUID, CartStore] = {}

    # All products lock in stable ascending order to prevent overselling and deadlocks.
    for line in sorted(payload.items, key=lambda item: item.product_id.int):
        statement = product_catalog(select(Product, Store)).where(Product.id == line.product_id, *public_product_conditions())
        if lock:
            statement = statement.with_for_update(of=Product)
        row = db.execute(statement).one_or_none()
        if row is None:
            raise CheckoutError(409, "product_unavailable", "部分商品已下架或暂不可购买，请返回选择商品",
                                product_id=line.product_id)
        product, store = row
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
            available_stock = product.stock_quantity
            unit_price = product.price
            display_label = product.name

        if available_stock == 0:
            raise CheckoutError(409, "product_sold_out", f"商品【{display_label}】已售罄",
                                product_id=product.id, store_id=store.id)
        if available_stock < line.quantity:
            raise CheckoutError(409, "insufficient_stock", f"商品【{display_label}】库存不足",
                                product_id=product.id, store_id=store.id)
        group = cart.setdefault(store.id, CartStore(store, []))
        group.lines.append((product, line.quantity))
        if chosen_spec is not None:
            group.specs[product.id] = chosen_spec
        group.subtotal += unit_price * line.quantity
    return address, cart


def create_quote(db: Session, user_id: uuid.UUID, payload: CheckoutQuoteIn, *,
                 include_delivery_issues: bool = False) -> CheckoutQuoteOut:
    address, cart = checkout_cart(db, user_id, payload)
    now = utc_now()
    quotes = evaluate_delivery(db, cart, address, payload.delivery_slots, now=now,
                               include_delivery_issues=include_delivery_issues)
    ensure_reportable_checkout(len(quotes), sum(quote.mode == "local" for quote in quotes))
    goods, fee, total = quote_amounts(quotes)
    points = payload.points_to_use
    _, coupon_lines = checkout_coupon(db, user_id, cart, payload.coupon_id, points, now)
    coupon_discount = sum(coupon_lines.values())
    cap, allocations, _ = checkout_points(db, user_id, cart, points, now, coupon_lines)
    for quote in quotes:
        quote.points_discount = sum(allocations.get(product.id, 0) for product, _ in cart[quote.store_id].lines)
        quote.coupon_discount = sum(coupon_lines.get(product.id, 0) for product, _ in cart[quote.store_id].lines)
    ready = all(not quote.delivery_issue and (quote.mode != "local" or quote.selected_slot_id) for quote in quotes)
    deliverable = all(quote.delivery_issue not in ("address_out_of_range", "delivery_paused") for quote in quotes)
    expires_at = now + QUOTE_TTL if ready else None
    token = sign_quote(user_id, quote_digest(address, cart, quotes, payload.coupon_id, coupon_lines, allocations), expires_at) if expires_at else None
    return CheckoutQuoteOut(stores=quotes, goods_amount=goods, delivery_amount=fee if deliverable else None,
                            total_amount=total - cash_for_points(points + coupon_discount) if deliverable else None,
                            coupon_points_stackable=coupon_points_stackable(),
                            points_limit=cap if not payload.coupon_id or coupon_points_stackable() else 0,
                            points_applied=points,
                            coupon_id=payload.coupon_id, coupon_discount=coupon_discount,
                            quote_token=token, expires_at=expires_at)


def create_order(db: Session, user_id: uuid.UUID, payload: CreateOrderIn) -> ConsumerOrder:
    digest = fingerprint(payload)
    # Lock the user row to serialize requests from one consumer before idempotency lookup.
    lock_wallet(db, user_id)
    existing = db.scalar(select(ConsumerOrder).where(
        ConsumerOrder.user_id == user_id, ConsumerOrder.client_request_id == payload.client_request_id,
    ))
    if existing:
        if existing.request_fingerprint != digest:
            raise CheckoutError(409, "request_conflict", "相同请求编号不能用于不同的订单内容")
        return existing

    address, cart = checkout_cart(db, user_id, payload, lock=True)
    lock_delivery_stores(db, cart.keys())
    now = utc_now()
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
    if payload.quote_token:
        verify_quote(payload.quote_token, user_id, quote_digest(address, cart, quotes, payload.coupon_id, coupon_lines, allocations))
    elif payload.delivery_slots or points or payload.coupon_id:
        raise CheckoutError(409, "quote_required", "请先获取最新结算报价")
    _, _, total = quote_amounts(quotes)

    promotions = eligible_attributions(db, user_id, payload.promotion_tokens,
                                       {item.product_id for item in payload.items})
    live_sources = order_live_sources(db, payload.live_tokens, {
        product.id: group.store.id for group in cart.values() for product, _ in group.lines
    })
    attributed_items = []
    order = ConsumerOrder(
        user_id=user_id, client_request_id=payload.client_request_id, request_fingerprint=digest,
        total_amount=total - cash_for_points(points + coupon_discount), points_applied=points,
        coupon_discount=coupon_discount, point_earning_eligible=earning,
        status="pending_payment", expires_at=now + ORDER_HOLD,
        recipient_name=address.recipient_name, recipient_phone=address.recipient_phone,
        province=address.province, city=address.city, district=address.district,
        address_detail=address.detail, buyer_note=payload.buyer_note,
    )
    db.add(order)
    db.flush()
    reserve_points(db, order, now)
    hold_coupon(claim, order)

    for quote in quotes:
        store_points = sum(allocations.get(product.id, 0) for product, _ in cart[quote.store_id].lines)
        store_coupon = sum(coupon_lines.get(product.id, 0) for product, _ in cart[quote.store_id].lines)
        child = MerchantOrder(
            consumer_order_id=order.id, store_id=quote.store_id,
            store_name_snapshot=quote.store_name, subtotal_amount=quote.subtotal_amount - cash_for_points(store_points + store_coupon),
            points_discount=store_points, coupon_discount=store_coupon,
            delivery_fee=quote.delivery_fee, delivery_slot_id=quote.selected_slot_id,
            status="pending_payment",
        )
        db.add(child)
        db.flush()
        group = cart[quote.store_id]
        for product, quantity in group.lines:
            line_points = allocations.get(product.id, 0)
            line_coupon = coupon_lines.get(product.id, 0)
            chosen_spec = group.specs.get(product.id)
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
            item = OrderItem(
                merchant_order_id=child.id, product_id=product.id,
                spec_id=chosen_spec.id if chosen_spec is not None else None,
                spec_label_snapshot=spec_label,
                product_name_snapshot=product.name, product_sku_snapshot=sku_snap,
                unit_snapshot=unit_snap, unit_price=unit_price, live_session_id=live_sources.get(product.id),
                quantity=quantity, line_total=unit_price * quantity - cash_for_points(line_points + line_coupon),
                points_discount=line_points, coupon_discount=line_coupon,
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
        quantities = {line.product_id: line.quantity for line in payload.items}
        for row in db.scalars(select(ConsumerCartLine).where(
            ConsumerCartLine.user_id == user_id, ConsumerCartLine.product_id.in_(quantities),
        )):
            if row.quantity <= quantities[row.product_id]:
                db.delete(row)
            else:
                row.quantity -= quantities[row.product_id]
    order_message(db, order, "placed", "订单已创建", "您可在订单详情查看订单并完成付款。")
    return order


def close_unpaid_order(db: Session, order: ConsumerOrder, *, expired: bool) -> bool:
    if order.status != "pending_payment":
        return False
    restore_points(db, order, order.points_applied, kind="release", reference=order.id)
    finish_coupon(db, order, paid=False)
    # Release exactly once; order row must be SELECT ... FOR UPDATE by caller.
    children = db.scalars(select(MerchantOrder).where(MerchantOrder.consumer_order_id == order.id)).all()
    quantities: dict[uuid.UUID, int] = defaultdict(int)
    spec_quantities: dict[uuid.UUID, int] = defaultdict(int)
    for child in children:
        for line in db.scalars(select(OrderItem).where(OrderItem.merchant_order_id == child.id)):
            quantities[line.product_id] += line.quantity
            if line.spec_id is not None:
                spec_quantities[line.spec_id] += line.quantity
    for spec_id in sorted(spec_quantities, key=lambda value: value.int):
        spec = db.scalar(select(ProductSpec).where(ProductSpec.id == spec_id).with_for_update())
        if spec is not None:
            spec.stock_quantity += spec_quantities[spec_id]
    for product_id in sorted(quantities, key=lambda value: value.int):
        product = db.scalar(select(Product).where(Product.id == product_id).with_for_update())
        if product is None:
            raise RuntimeError("预占库存关联商品不存在，订单无法安全关闭")
        before = product.stock_quantity
        after = before + quantities[product_id]
        product.stock_quantity = after
        db.add(InventoryMovement(
            product_id=product.id, actor_user_id=order.user_id, request_id=uuid.uuid4(),
            delta=quantities[product_id], quantity_before=before, quantity_after=after,
            reason=f"订单{'超时' if expired else '取消'}释放 {order.id}",
        ))
    order.status = "expired" if expired else "cancelled"
    order.closed_at = datetime.now(timezone.utc)
    for child in children:
        child.status = order.status
    if expired:
        order_message(db, order, "expired", "订单已超时关闭", "这笔订单超过付款期限，商品库存已释放。")
    return True

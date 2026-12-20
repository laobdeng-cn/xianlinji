"""Delivery rules, slot capacity and signed checkout pricing."""

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

import jwt
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import TOKEN_ISSUER, jwt_key
from app.models.consumer_address import ConsumerAddress
from app.models.delivery import DeliveryRule, DeliverySlot
from app.models.order import MerchantOrder
from app.models.product import Product, ProductSpec
from app.models.store import Store
from app.schemas.delivery import DeliverySlotOut, DeliveryWindowOut, QuoteLineOut, StoreQuoteOut
from app.services.checkout_errors import CheckoutError

ORDER_HOLD = timedelta(minutes=15)
QUOTE_TTL = timedelta(minutes=5)
QUOTE_AUDIENCE = "xianlinji-checkout-quote"
ZERO = Decimal("0.00")


CartLineKey = tuple[UUID, UUID | None]


def cart_line_key(product_id: UUID, spec_id: UUID | None = None) -> CartLineKey:
    return (product_id, spec_id)


@dataclass
class CartStore:
    store: Store
    lines: list[tuple[Product, int]]
    subtotal: Decimal = ZERO
    specs: dict[UUID, ProductSpec] = field(default_factory=dict)
    line_specs: list[ProductSpec | None] = field(default_factory=list)

    def iter_lines(self) -> list[tuple[Product, ProductSpec | None, int]]:
        if self.line_specs and len(self.line_specs) == len(self.lines):
            return [(product, spec, qty) for (product, qty), spec in zip(self.lines, self.line_specs)]
        return [(product, self.specs.get(product.id), qty) for product, qty in self.lines]

    def line_price(self, product: Product, spec: ProductSpec | None = None) -> Decimal:
        chosen = spec if spec is not None else self.specs.get(product.id)
        return chosen.price if chosen is not None else product.price


def slot_bookings(store_id: UUID):
    return (
        select(MerchantOrder.delivery_slot_id.label("id"), func.count().label("booked"))
        .where(MerchantOrder.store_id == store_id, MerchantOrder.delivery_slot_id.is_not(None),
               MerchantOrder.status.not_in(("cancelled", "expired")))
        .group_by(MerchantOrder.delivery_slot_id).subquery()
    )


def store_slots(db: Session, store_id: UUID, *, after: datetime, offerable: bool = False) -> list[DeliverySlotOut]:
    # Group only bookings for the requested store. Booking status changes
    # in the same transaction as stock release and never needs a second counter.
    bookings = slot_bookings(store_id)
    booked = func.coalesce(bookings.c.booked, 0)
    statement = (select(DeliverySlot, booked)
                 .outerjoin(bookings, DeliverySlot.id == bookings.c.id)
                 .where(DeliverySlot.store_id == store_id, DeliverySlot.ends_at > after)
                 .order_by(DeliverySlot.starts_at, DeliverySlot.id))
    if offerable:
        statement = statement.where(DeliverySlot.enabled.is_(True),
                                    DeliverySlot.starts_at >= after, booked < DeliverySlot.capacity)
    return [DeliverySlotOut(id=row.id, starts_at=row.starts_at, ends_at=row.ends_at,
                            capacity=row.capacity, enabled=row.enabled, booked=count)
            for row, count in db.execute(statement.limit(100 if not offerable else 30))]


def lock_delivery_stores(db: Session, store_ids: Iterable[UUID]) -> None:
    # Configuration writes and checkout serialize on the store row, even when no rule exists yet.
    db.scalars(select(Store.id).where(Store.id.in_(store_ids)).order_by(Store.id).with_for_update()).all()


def evaluate_delivery(
    db: Session, cart: dict[UUID, CartStore], address: ConsumerAddress,
    selections: dict[UUID, UUID], *, now: datetime, include_delivery_issues: bool = False,
) -> list[StoreQuoteOut]:
    store_ids = sorted(cart)
    unmatched = selections.keys() - cart.keys()
    if unmatched:
        raise CheckoutError(409, "delivery_changed", "配送时段与当前商品不匹配，请重新报价", store_id=min(unmatched))

    rules = {rule.store_id: rule for rule in db.scalars(
        select(DeliveryRule).where(DeliveryRule.store_id.in_(store_ids))
    )}
    quotes = []
    for store_id in store_ids:
        group = cart[store_id]
        rule = rules.get(store_id)
        selected = selections.get(store_id)
        issue = None
        free_threshold: Decimal | None = None
        free_applied = False
        if rule is None:
            if selected is not None and not include_delivery_issues:
                raise CheckoutError(409, "delivery_changed", "配送配置已变更，请重新报价", store_id=store_id)
            mode, fee, windows = "legacy", ZERO, []
            selected = None
        else:
            in_local_area = (
                address.province == rule.province
                and address.city == rule.city
                and address.district in rule.districts
            )
            if rule.enabled and in_local_area:
                mode, windows = "local", []
                free_threshold = rule.free_shipping_threshold
                if free_threshold is not None and group.subtotal >= free_threshold:
                    fee = ZERO
                    free_applied = True
                else:
                    fee = rule.fee
                available = store_slots(db, store_id, after=now + ORDER_HOLD, offerable=True)
                windows = [DeliveryWindowOut.model_validate(slot, from_attributes=True) for slot in available]
                if selected is not None and not any(window.id == selected for window in windows):
                    issue = "slot_unavailable" if windows else "no_slots"
                    if not include_delivery_issues:
                        message = (f"【{group.store.name}】的所选时段已满或不可用，请重新选择" if windows
                                   else f"【{group.store.name}】暂无可预约的配送时段")
                        raise CheckoutError(409, issue, message, store_id=store_id)
                elif include_delivery_issues and not windows:
                    issue = "no_slots"
            elif rule.express_enabled:
                # Nationwide cold-chain express mode: no local time slot needed
                if selected is not None and not include_delivery_issues:
                    raise CheckoutError(409, "delivery_changed", "配送方式已切换为全国冷链快递，请重新报价", store_id=store_id)
                mode, windows, selected = "express", [], None
                free_threshold = rule.express_free_threshold
                if free_threshold is not None and group.subtotal >= free_threshold:
                    fee = ZERO
                    free_applied = True
                else:
                    fee = rule.express_fee
            else:
                mode, fee, windows = "local", rule.fee, []
                free_threshold = rule.free_shipping_threshold
                if not rule.enabled:
                    if not include_delivery_issues:
                        raise CheckoutError(409, "delivery_paused", f"【{group.store.name}】已暂停接收本地配送订单", store_id=store_id)
                    issue = "delivery_paused"
                else:
                    if not include_delivery_issues:
                        raise CheckoutError(422, "address_out_of_range", f"收货地址超出【{group.store.name}】的配送范围", store_id=store_id)
                    issue = "address_out_of_range"
            if issue:
                selected = None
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
        quotes.append(StoreQuoteOut(store_id=store_id, store_name=group.store.name,
                                    mode=mode, subtotal_amount=group.subtotal, delivery_fee=fee,
                                    free_shipping_threshold=free_threshold, free_shipping_applied=free_applied,
                                    slots=windows, selected_slot_id=selected, delivery_issue=issue, lines=lines))
    return quotes


def quote_amounts(quotes: list[StoreQuoteOut]) -> tuple[Decimal, Decimal, Decimal]:
    goods = sum((quote.subtotal_amount for quote in quotes), ZERO)
    delivery = sum((quote.delivery_fee for quote in quotes), ZERO)
    if goods <= ZERO:
        raise CheckoutError(422, "invalid_amount", "订单商品金额须至少为 0.01 元")
    total = goods + delivery
    if total > Decimal("9999999999.99"):
        raise CheckoutError(422, "invalid_amount", "订单金额超出上限")
    return goods, delivery, total


def quote_digest(
    address: ConsumerAddress | None,
    cart: dict[UUID, CartStore],
    quotes: list[StoreQuoteOut],
    coupon_id: UUID | None,
    coupons: dict,
    points: dict,
    *,
    fulfillment_mode: str = "delivery",
    pickup_point_id: UUID | None = None,
    wallet_applied_cents: int = 0,
) -> str:
    if address is not None:
        destination = [str(address.id), address.recipient_name, address.recipient_phone,
                       address.province, address.city, address.district, address.detail]
    else:
        destination = ["pickup", str(pickup_point_id) if pickup_point_id else ""]
    stores = []
    for quote in quotes:
        slot = next((window for window in quote.slots if window.id == quote.selected_slot_id), None)
        group = cart[quote.store_id]
        stores.append([str(quote.store_id), quote.store_name, quote.mode, format(quote.delivery_fee, ".2f"),
                       [str(slot.id), slot.starts_at.timestamp(), slot.ends_at.timestamp()] if slot else None,
                       [(str(product.id), str(spec.id) if spec is not None else None,
                         quantity, format(group.line_price(product, spec), ".2f"))
                        for product, spec, quantity in group.iter_lines()]])
    parts = [destination, stores]
    if points or coupon_id:
        # Equal basket totals can still shift money between shops or refundable items.
        def _sort_key(k):
            return (str(k[0]), str(k[1] or "")) if isinstance(k, tuple) else (str(k), "")

        def _fmt_key(k):
            return f"{k[0]}:{k[1] or ''}" if isinstance(k, tuple) else str(k)

        parts.append([str(coupon_id) if coupon_id else None,
                      [(_fmt_key(key), coupons.get(key, 0), points.get(key, 0))
                       for key in sorted(coupons.keys() | points.keys(), key=_sort_key)]])
    if fulfillment_mode != "delivery" or wallet_applied_cents > 0:
        parts.append([fulfillment_mode, str(pickup_point_id) if pickup_point_id else None, int(wallet_applied_cents)])
    data = json.dumps(parts, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def sign_quote(user_id: UUID, digest: str, expires_at: datetime) -> str:
    return jwt.encode({"sub": str(user_id), "iss": TOKEN_ISSUER, "aud": QUOTE_AUDIENCE,
                       "exp": expires_at, "quote": digest}, jwt_key(), algorithm="HS256")


def verify_quote(token: str, user_id: UUID, digest: str) -> None:
    try:
        claims = jwt.decode(token, jwt_key(), algorithms=["HS256"], issuer=TOKEN_ISSUER, audience=QUOTE_AUDIENCE,
                            options={"require": ["sub", "iss", "aud", "exp", "quote"]})
    except jwt.ExpiredSignatureError as exc:
        raise CheckoutError(409, "quote_expired", "报价已过期，请重新报价") from exc
    except jwt.InvalidTokenError as exc:
        raise CheckoutError(409, "quote_invalid", "报价无效，请重新报价") from exc
    if claims["sub"] != str(user_id) or claims["quote"] != digest:
        raise CheckoutError(409, "quote_changed", "商品价格、地址或配送规则已变更，请重新报价")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)

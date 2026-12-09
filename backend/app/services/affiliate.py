"""Validate promotional visits, snapshot attribution and post payment evidence."""

from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

import jwt
from sqlalchemy import func, literal, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.security import TOKEN_ISSUER, jwt_key
from app.models.affiliate import AffiliateAttribution, AffiliateLedgerEntry, AffiliateLink, AffiliateProfile, AffiliateRate
from app.models.after_sales import AfterSaleItem, AfterSaleRequest
from app.models.order import MerchantOrder, OrderItem
from app.models.product import Product
from app.models.store import Store
from app.models.user import User
from app.services.after_sales import refunded_items
from app.services.catalog import product_catalog, public_product_conditions

PROMOTION_AUDIENCE = "xianlinji-affiliate-visit"
VISIT_TTL = timedelta(days=7)
BASIS_POINTS = 10_000


def promotional_products(statement):
    return (product_catalog(statement)
            .join(AffiliateRate, AffiliateRate.product_id == Product.id)
            .where(AffiliateRate.rate_bps > 0, Product.price > 0, *public_product_conditions()))


def active_links(statement):
    return (statement.join(AffiliateProfile, AffiliateProfile.user_id == AffiliateLink.promoter_id)
            .join(User, User.id == AffiliateProfile.user_id)
            .where(AffiliateProfile.status == "approved", User.is_active.is_(True)))


def visit_token(product_id: UUID, link_id: UUID, expires_at: datetime) -> str:
    return jwt.encode({"sub": str(link_id), "sku": str(product_id), "iss": TOKEN_ISSUER,
                       "aud": PROMOTION_AUDIENCE, "exp": expires_at}, jwt_key(), algorithm="HS256")


def visit_link(token: str, product_id: UUID) -> UUID | None:
    try:
        claims = jwt.decode(token, jwt_key(), algorithms=["HS256"], issuer=TOKEN_ISSUER,
                            audience=PROMOTION_AUDIENCE, options={"require": ["sub", "sku", "iss", "aud", "exp"]})
        return UUID(claims["sub"]) if claims["sku"] == str(product_id) else None
    except (jwt.InvalidTokenError, ValueError, TypeError):
        return None


def eligible_attributions(db: Session, buyer_id: UUID, tokens: dict[UUID, str],
                          product_ids: set[UUID]) -> dict[UUID, tuple[UUID, int]]:
    if not tokens:
        return {}
    decoded = {product_id: visit_link(tokens[product_id], product_id) for product_id in product_ids & tokens.keys()}
    candidates = [link_id for link_id in decoded.values() if link_id is not None]
    if not candidates:
        return {}
    rows = db.execute(active_links(
        select(AffiliateLink.id, AffiliateLink.product_id, AffiliateRate.rate_bps).select_from(AffiliateLink)
        .join(AffiliateRate, AffiliateRate.product_id == AffiliateLink.product_id)
    ).where(AffiliateLink.id.in_(candidates), AffiliateLink.promoter_id != buyer_id, AffiliateRate.rate_bps > 0))
    return {product_id: (link_id, rate) for link_id, product_id, rate in rows if decoded.get(product_id) == link_id}


def save_attribution(db: Session, item: OrderItem, link_id: UUID, rate: int) -> None:
    cents = int(item.line_total * 100) * rate // BASIS_POINTS
    db.add(AffiliateAttribution(order_item_id=item.id, link_id=link_id, rate_bps=rate, commission_cents=cents))


def accrue_order_commission(db: Session, parent_id: UUID) -> None:
    rows = (select(AffiliateAttribution.order_item_id, literal("earned"), AffiliateAttribution.commission_cents)
            .join(OrderItem, OrderItem.id == AffiliateAttribution.order_item_id)
            .join(MerchantOrder, MerchantOrder.id == OrderItem.merchant_order_id)
            .where(MerchantOrder.consumer_order_id == parent_id, AffiliateAttribution.commission_cents > 0))
    db.execute(insert(AffiliateLedgerEntry).from_select(["order_item_id", "kind", "amount_cents"], rows)
               .on_conflict_do_nothing(index_elements=["order_item_id", "kind"],
                                       index_where=AffiliateLedgerEntry.after_sale_request_id.is_(None)))


def reverse_refunded_commission(db: Session, parent_id: UUID, case_id: UUID, refund_cents: int) -> None:
    selected = dict(db.execute(select(AfterSaleItem.order_item_id, AfterSaleItem.amount)
                               .where(AfterSaleItem.request_id == case_id)).all())
    earned = AffiliateLedgerEntry
    rows = (select(OrderItem.id, OrderItem.line_total, AffiliateAttribution.rate_bps, earned.amount_cents)
            .select_from(earned)
            .join(OrderItem, OrderItem.id == earned.order_item_id)
            .join(AffiliateAttribution, AffiliateAttribution.order_item_id == OrderItem.id)
            .join(MerchantOrder, MerchantOrder.id == OrderItem.merchant_order_id)
            .join(AfterSaleRequest, AfterSaleRequest.merchant_order_id == MerchantOrder.id)
            .where(earned.kind == "earned", MerchantOrder.consumer_order_id == parent_id, AfterSaleRequest.id == case_id))
    if selected:
        rows = rows.where(OrderItem.id.in_(selected))
    else:
        rows = rows.where((MerchantOrder.subtotal_amount + MerchantOrder.delivery_fee) * 100 == refund_cents)
    prior = {row.order_item_id: row.amount for row in db.execute(
        refunded_items(selected, exclude_case=case_id),
    )} if selected else {}
    entries = []
    for item_id, line_total, rate_bps, earned_cents in db.execute(rows):
        reversal = earned_cents
        if selected:
            # Compare commission on the remaining paid amount before and after this refund.
            # Rounding once per remaining balance makes repeated refunds add up exactly.
            before = int((line_total - prior.get(item_id, 0)) * 100)
            after = before - int(selected[item_id] * 100)
            reversal = before * rate_bps // BASIS_POINTS - after * rate_bps // BASIS_POINTS
        if reversal > 0:
            entries.append({"order_item_id": item_id, "kind": "reversed", "amount_cents": -reversal,
                            "after_sale_request_id": case_id})
    if entries:
        db.execute(insert(earned).values(entries).on_conflict_do_nothing(constraint="uq_affiliate_ledger_refund"))


def yuan(cents: int) -> str:
    whole, fraction = divmod(abs(cents), 100)
    return f"{'-' if cents < 0 else ''}{whole}.{fraction:02d}"


def ledger_page(db: Session, *, scope: Literal["promoter", "merchant", "platform"],
                owner_id: UUID, limit: int, offset: int) -> dict:
    entry = AffiliateLedgerEntry
    filters = []
    if scope == "promoter":
        filters.append(AffiliateLink.promoter_id == owner_id)
    elif scope == "merchant":
        filters.append(Store.merchant_id == owner_id)
    rows = (select(entry.id, entry.kind, entry.amount_cents, entry.created_at,
                   OrderItem.product_name_snapshot.label("product_name"),
                   MerchantOrder.store_name_snapshot.label("store_name"),
                   MerchantOrder.id.label("merchant_order_id"), AffiliateAttribution.rate_bps)
            .select_from(entry)
            .join(AffiliateAttribution, AffiliateAttribution.order_item_id == entry.order_item_id)
            .join(AffiliateLink, AffiliateLink.id == AffiliateAttribution.link_id)
            .join(OrderItem, OrderItem.id == entry.order_item_id)
            .join(MerchantOrder, MerchantOrder.id == OrderItem.merchant_order_id)
            .join(Store, Store.id == MerchantOrder.store_id)
            .where(*filters))
    source = rows.subquery()
    total, net = db.execute(select(func.count(), func.sum(source.c.amount_cents))).one()
    items = []
    for row in db.execute(rows.order_by(entry.created_at.desc(), entry.id).offset(offset).limit(limit)).mappings():
        dto = dict(row)
        dto["amount"] = yuan(dto.pop("amount_cents"))
        if scope == "promoter":
            dto.pop("merchant_order_id")
        items.append(dto)
    return {"items": items, "total": total, "pending_amount": yuan(int(net or 0))}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)

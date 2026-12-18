"""Status, search and pagination rules for the consumer's whole orders."""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import String, Uuid, all_, and_, cast, func, literal, or_, select, true, tuple_
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Session

from app.models.after_sales import AfterSaleRequest
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.consumer_review import ConsumerReview
from app.schemas.consumer import OrderFeedIn
from app.services.after_sales import full_refund, has_remaining_items
from app.services.checkout import snapshots


def _matching_store(*conditions):
    return select(MerchantOrder.id).where(
        MerchantOrder.consumer_order_id == ConsumerOrder.id, *conditions,
    ).correlate(ConsumerOrder).exists()


def order_search(keyword: str, *store_conditions):
    if not keyword:
        return _matching_store(*store_conditions) if store_conditions else true()

    matching_item = select(OrderItem.id).where(
        OrderItem.merchant_order_id == MerchantOrder.id,
        OrderItem.product_name_snapshot.icontains(keyword, autoescape=True),
    ).correlate(MerchantOrder).exists()
    matching_order_id = cast(ConsumerOrder.id, String).icontains(keyword, autoescape=True)
    matching_store = or_(MerchantOrder.store_name_snapshot.icontains(keyword, autoescape=True), matching_item)
    if store_conditions:
        return _matching_store(*store_conditions, or_(matching_order_id, matching_store))
    return or_(matching_order_id, _matching_store(matching_store))


def _paid_store(keyword: str, status: str, *conditions):
    return and_(ConsumerOrder.status == "paid", order_search(keyword, MerchantOrder.status == status, *conditions))


def _pending_payment(keyword: str):
    return and_(ConsumerOrder.status == "pending_payment", order_search(keyword))


def _count_orders(db: Session, user_id: UUID, predicates: dict) -> dict[str, int]:
    row = db.execute(select(*[func.count().filter(rule).label(key) for key, rule in predicates.items()]).where(
        ConsumerOrder.user_id == user_id,
    )).mappings().one()
    return dict(row)


def order_shortcut_counts(db: Session, user_id: UUID) -> dict[str, int]:
    return _count_orders(db, user_id, {"pending_payment": _pending_payment(""), "shipped": _paid_store("", "shipped")})


def order_feed(db: Session, user_id: UUID, payload: OrderFeedIn, *, compact: bool = False) -> dict:
    keyword = payload.q
    non_refunded = ~full_refund(MerchantOrder.id)
    not_reviewed = (~select(ConsumerReview.order_item_id).where(ConsumerReview.order_item_id == OrderItem.id).correlate(OrderItem).exists()
                    & (OrderItem.id != all_(literal(list(payload.reviewed_item_ids), type_=ARRAY(Uuid())))))
    has_after_sale = select(AfterSaleRequest.id).where(
        AfterSaleRequest.merchant_order_id == MerchantOrder.id,
    ).correlate(MerchantOrder).exists()
    predicates = {
        "all": order_search(keyword),
        "pending_payment": _pending_payment(keyword),
        "awaiting_fulfillment": _paid_store(keyword, "awaiting_fulfillment", non_refunded, has_remaining_items(MerchantOrder.id)),
        "shipped": _paid_store(keyword, "shipped"),
        "completed": _paid_store(keyword, "completed"),
        "review": _paid_store(keyword, "completed", non_refunded, has_remaining_items(MerchantOrder.id, not_reviewed)),
        "after_sale": order_search(keyword, has_after_sale),
    }
    owned = ConsumerOrder.user_id == user_id
    query = select(ConsumerOrder).where(owned, predicates[payload.filter])
    if payload.before_order_id is not None:
        anchor = db.execute(select(ConsumerOrder.created_at, ConsumerOrder.id).where(
            owned, ConsumerOrder.id == payload.before_order_id,
        )).one_or_none()
        if anchor is None:
            raise HTTPException(404, "订单列表已变化，请重新加载")
        query = query.where(tuple_(ConsumerOrder.created_at, ConsumerOrder.id) < (anchor.created_at, anchor.id))

    orders = db.scalars(query.order_by(ConsumerOrder.created_at.desc(), ConsumerOrder.id.desc())
                       .limit(payload.limit + 1)).all()
    page = orders[:payload.limit]
    return {
        "items": snapshots(db, page, history_limit=1, compact=compact),
        "counts": _count_orders(db, user_id, predicates),
        "next_before_order_id": page[-1].id if len(orders) > payload.limit else None,
    }

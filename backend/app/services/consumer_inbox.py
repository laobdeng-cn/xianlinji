"""Record notifications atomically with the originating business transition."""

from typing import Literal
from uuid import UUID

from sqlalchemy import String, cast, literal, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.consumer_library import ConsumerLibraryEntry
from app.models.consumer_message import ConsumerMessage, ConsumerMessagePreference
from app.models.user import User
from app.services.wechat_subscribe import enqueue_subscribe_delivery

Category = Literal["order", "offers", "live", "system"]
CATEGORIES: tuple[Category, ...] = ("order", "offers", "live", "system")


def inbox_preference(db: Session, user_id: UUID) -> dict:
    current = db.get(ConsumerMessagePreference, user_id)
    return {key: getattr(current, key, True) for key in CATEGORIES}


def add_consumer_message(db: Session, *, user_id: UUID | None, event_key: str,
                         category: Category, title: str, body: str, target: str | None = None):
    db.execute(insert(ConsumerMessage).values(user_id=user_id, event_key=event_key, category=category,
               title=title, body=body, target=target).on_conflict_do_nothing(index_elements=[ConsumerMessage.event_key]))


def order_message(db: Session, order, event: str, title: str, body: str, target: str | None = None):
    page = target or f"/pages/orders/detail?id={order.id}"
    add_consumer_message(db, user_id=order.user_id, event_key=f"order:{order.id}:{event}",
                         category="order", title=title, body=body, target=page)
    if event.startswith("shipped:"):
        enqueue_subscribe_delivery(
            db, user_id=order.user_id, scene="order_shipped",
            event_key=f"wxsub:order:{order.id}:{event}", page=page,
            data={"thing1": {"value": title[:20]}, "thing2": {"value": body[:20]}},
        )


def sale_message(db: Session, order, ticket, event: str, title: str, body: str):
    target = f"/pages/after-sale/index?order={order.id}&shop={ticket.merchant_order_id}&case={ticket.id}"
    order_message(db, order, f"sale:{ticket.id}:{event}", title, body, target)
    if event in ("approved_pending_refund", "awaiting_return", "settled", "rejected"):
        enqueue_subscribe_delivery(
            db, user_id=order.user_id, scene="refund_updated",
            event_key=f"wxsub:sale:{ticket.id}:{event}", page=target,
            data={"thing1": {"value": title[:20]}, "thing2": {"value": body[:20]}},
        )


def live_start_message(db: Session, row, store_name: str):
    qualifying = select(
        ConsumerLibraryEntry.user_id, literal(f"live:{row.id}:") + cast(ConsumerLibraryEntry.user_id, String),
        literal("live"), literal("关注的店铺开播了"), literal(f"{store_name} · {row.title}"[:800]),
        literal(f"/pages/live/detail?id={row.id}"),
    ).join(User, User.id == ConsumerLibraryEntry.user_id).outerjoin(
        ConsumerMessagePreference, ConsumerMessagePreference.user_id == User.id,
    ).where(ConsumerLibraryEntry.kind.in_(("store_follow", "live_follow")),
            ConsumerLibraryEntry.target_id == row.store_id,
            User.is_active.is_(True), or_(ConsumerMessagePreference.live.is_(True), ConsumerMessagePreference.user_id.is_(None))).distinct()
    db.execute(insert(ConsumerMessage).from_select(
        ["user_id", "event_key", "category", "title", "body", "target"], qualifying,
    ).on_conflict_do_nothing(index_elements=[ConsumerMessage.event_key]))
    follower_ids = db.scalars(
        select(ConsumerLibraryEntry.user_id)
        .join(User, User.id == ConsumerLibraryEntry.user_id)
        .where(
            ConsumerLibraryEntry.kind.in_(("store_follow", "live_follow")),
            ConsumerLibraryEntry.target_id == row.store_id,
            User.is_active.is_(True),
        )
        .distinct()
    ).all()
    for uid in follower_ids:
        enqueue_subscribe_delivery(
            db, user_id=uid, scene="live_started",
            event_key=f"wxsub:live:{row.id}:{uid}",
            page=f"/pages/live/detail?id={row.id}",
            data={"thing1": {"value": store_name[:20]}, "thing2": {"value": row.title[:20]}},
        )

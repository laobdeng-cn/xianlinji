"""Saved storefront products, shop and live follows, and recent purchases browsing."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import case, delete, func, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.consumer_auth import get_current_consumer
from app.db.session import get_db
from app.models.consumer_library import ConsumerLibraryEntry as Entry
from app.models.live import LiveSession
from app.models.merchant import Merchant
from app.models.product import Product
from app.models.store import Store
from app.models.user import User
from app.schemas.catalog import ProductOut, StoreOut
from app.services.catalog import product_catalog, public_product_conditions, public_store_conditions
from app.services.wechat_shop_pilot import public_gate

router = APIRouter(prefix="/consumer/library", tags=["消费者收藏与关注"])
Db = Annotated[Session, Depends(get_db)]
Auth = Annotated[User, Depends(get_current_consumer)]
Kind = Literal["favorite", "store_follow", "live_follow", "history"]
PRODUCT_ENTRIES = ("favorite", "history")
HISTORY_LIMIT = 48


class SavedState(BaseModel):
    saved: bool


class LibraryItem(BaseModel):
    id: UUID
    label: str
    saved_at: datetime
    product: ProductOut | None = None
    store: StoreOut | None = None
    live_id: UUID | None = None
    live_status: str | None = None


class LibraryPage(BaseModel):
    items: list[LibraryItem]
    total: int
    next_cursor: str | None = None


def _products(ids):
    return product_catalog(select(Product)).where(Product.id.in_(ids), *public_product_conditions())


def _stores(ids):
    return select(Store).join(Merchant).where(Store.id.in_(ids), *public_store_conditions())


def _lock_history(db: Session, user_id: UUID, kind: Kind):
    if kind == "history":
        db.scalar(select(User.id).where(User.id == user_id).with_for_update())


@router.get("/{kind}", response_model=LibraryPage)
def list_saved(kind: Kind, db: Db, user: Auth, response: Response,
               limit: int = Query(default=20, ge=1, le=50), cursor: str | None = Query(default=None, max_length=96),
               category_id: UUID | None = None):
    response.headers["Cache-Control"] = "no-store"
    scope = (Entry.user_id == user.id, Entry.kind == kind)
    if kind == "favorite" and category_id is not None:
        scope += (Entry.target_id.in_(select(Product.id).where(Product.category_id == category_id)),)
    statement = select(Entry).where(*scope)
    if cursor:
        try:
            at, key = cursor.split("/", 1)
            stamp = datetime.fromisoformat(at)
            if stamp.tzinfo is None:
                raise ValueError("timezone required")
            anchor = (stamp, UUID(key))
        except ValueError as exc:
            raise HTTPException(422, "列表位置无效，请重新加载") from exc
        statement = statement.where(tuple_(Entry.saved_at, Entry.target_id) < anchor)
    entries = db.scalars(statement.order_by(Entry.saved_at.desc(), Entry.target_id.desc()).limit(limit + 1)).all()
    page = entries[:limit]
    ids = [item.target_id for item in page]
    products = {item.id: item for item in db.scalars(_products(ids))} if ids and kind in PRODUCT_ENTRIES else {}
    store_ids = [p.store_id for p in products.values()] if kind in PRODUCT_ENTRIES else ids
    stores = {item.id: item for item in db.scalars(_stores(store_ids))} if store_ids else {}
    broadcasts = {}
    if kind == "live_follow" and stores:
        gate, _ = public_gate(db)
        ranked = (select(LiveSession.id, LiveSession.store_id, LiveSession.status,
                         func.row_number().over(partition_by=LiveSession.store_id, order_by=(
                             case((LiveSession.status == "live", 0), else_=1),
                             LiveSession.scheduled_at.asc().nulls_last(), LiveSession.id)).label("rank"))
                  .where(LiveSession.store_id.in_(stores), LiveSession.status.in_(("scheduled", "live")), gate).subquery())
        broadcasts = {row.store_id: row for row in db.execute(select(ranked).where(ranked.c.rank == 1))}
    items = []
    for item in page:
        product = products.get(item.target_id)
        store = stores.get(product.store_id if product else item.target_id)
        live = broadcasts.get(item.target_id)
        items.append({"id": item.target_id, "label": item.label, "saved_at": item.saved_at, "product": product, "store": store,
                      "live_id": live.id if live else None, "live_status": live.status if live else None})
    return {"items": items, "total": db.scalar(select(func.count()).select_from(Entry).where(*scope)),
            "next_cursor": f"{page[-1].saved_at.isoformat()}/{page[-1].target_id}" if len(entries) > limit else None}


@router.get("/{kind}/{target_id}", response_model=SavedState)
def saved_state(kind: Kind, target_id: UUID, db: Db, user: Auth, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return {"saved": db.get(Entry, (user.id, kind, target_id)) is not None}


@router.put("/{kind}/{target_id}", response_model=SavedState)
def save_item(kind: Kind, target_id: UUID, db: Db, user: Auth):
    target = db.scalar(_products([target_id]) if kind in PRODUCT_ENTRIES else _stores([target_id]))
    if target is None:
        raise HTTPException(404, "内容已下架或暂不可见")
    _lock_history(db, user.id, kind)
    statement = insert(Entry).values(user_id=user.id, kind=kind, target_id=target_id, label=target.name)
    key = [Entry.user_id, Entry.kind, Entry.target_id]
    if kind == "history":
        statement = statement.values(saved_at=func.clock_timestamp()).on_conflict_do_update(
            index_elements=key, set_={"saved_at": statement.excluded.saved_at, "label": target.name},
        )
    else:
        statement = statement.on_conflict_do_nothing(index_elements=key)
    db.execute(statement)
    if kind == "history":
        scope = (Entry.user_id == user.id, Entry.kind == kind)
        older = select(Entry.target_id).where(*scope).order_by(Entry.saved_at.desc(), Entry.target_id.desc()).offset(HISTORY_LIMIT)
        db.execute(delete(Entry).where(*scope, Entry.target_id.in_(older)))
    db.commit()
    return {"saved": True}


@router.delete("/{kind}/{target_id}", status_code=204)
def remove_saved(kind: Kind, target_id: UUID, db: Db, user: Auth):
    _lock_history(db, user.id, kind)
    db.execute(delete(Entry).where(Entry.user_id == user.id, Entry.kind == kind, Entry.target_id == target_id))
    db.commit()


@router.delete("/history", status_code=204)
def clear_history(db: Db, user: Auth):
    _lock_history(db, user.id, "history")
    db.execute(delete(Entry).where(Entry.user_id == user.id, Entry.kind == "history"))
    db.commit()

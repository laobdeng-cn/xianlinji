"""Public storefront browsing; only approved merchant stores are visible."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.merchant import Merchant
from app.models.store import Store
from app.schemas.catalog import Page, StoreOut


router = APIRouter(prefix="/stores", tags=["店铺"])
DbSession = Annotated[Session, Depends(get_db)]


@router.get("", response_model=Page[StoreOut])
def list_stores(
    db: DbSession,
    city: str | None = Query(default=None, max_length=80),
    district: str | None = Query(default=None, max_length=80),
    q: str | None = Query(default=None, max_length=80),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    filters = [Store.status == "active", Merchant.status == "approved", Merchant.qualification_status == "approved"]
    if city:
        filters.append(Store.city == city)
    if district:
        filters.append(Store.district == district)
    if q and q.strip():
        filters.append(Store.name.ilike(f"%{q.strip()}%"))

    stmt = select(Store).join(Merchant, Store.merchant_id == Merchant.id).where(*filters)
    count_stmt = (
        select(func.count(Store.id))
        .select_from(Store)
        .join(Merchant, Store.merchant_id == Merchant.id)
        .where(*filters)
    )
    items = db.scalars(stmt.order_by(Store.name, Store.id).offset(offset).limit(limit)).all()
    return {"items": items, "total": db.scalar(count_stmt) or 0, "limit": limit, "offset": offset}


@router.get("/{store_id}", response_model=StoreOut)
def get_store(store_id: uuid.UUID, db: DbSession):
    stmt = (
        select(Store)
        .join(Merchant, Store.merchant_id == Merchant.id)
        .where(Store.id == store_id, Store.status == "active", Merchant.status == "approved", Merchant.qualification_status == "approved")
    )
    store = db.scalar(stmt)
    if store is None:
        raise HTTPException(status_code=404, detail="店铺不存在或尚未营业")
    return store

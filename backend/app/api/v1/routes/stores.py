"""Public storefront browsing; only approved merchant stores are visible."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import product_images
from app.core.security import MerchantIdentity, get_current_merchant, require_merchant_roles
from app.db.session import get_db
from app.models.delivery import DeliveryRule
from app.models.merchant import Merchant
from app.models.store import Store
from app.schemas.catalog import Page, StoreOut
from app.schemas.merchant import MerchantStoreOut, StoreProfileIn
from app.services.catalog import public_store_conditions
from app.services.market_region import RegionQuery, available_in_region


router = APIRouter(prefix="/stores", tags=["店铺"])
merchant_router = APIRouter(prefix="/merchant/stores", tags=["店铺装修"])
DbSession = Annotated[Session, Depends(get_db)]
MerchantAuth = Annotated[MerchantIdentity, Depends(get_current_merchant)]
ImageKind = Literal["cover", "logo"]


@router.get("", response_model=Page[StoreOut])
def list_stores(
    db: DbSession,
    region: Annotated[RegionQuery, Depends()],
    city: str | None = Query(default=None, max_length=80),
    district: str | None = Query(default=None, max_length=80),
    q: str | None = Query(default=None, max_length=80),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    filters = list(public_store_conditions())
    filters.append(available_in_region(db,region))
    if city:
        filters.append(Store.city == city)
    if district:
        filters.append(Store.district == district)
    if q and q.strip():
        filters.append(Store.name.icontains(q.strip(), autoescape=True))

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
        .where(Store.id == store_id, *public_store_conditions())
    )
    store = db.scalar(stmt)
    if store is None:
        raise HTTPException(status_code=404, detail="店铺不存在或尚未营业")
    return store


@router.get("/{store_id}/shipping-policy")
def get_store_shipping_policy(store_id: uuid.UUID, db: DbSession):
    get_store(store_id, db)
    rule = db.get(DeliveryRule, store_id)
    if rule is None:
        return {
            "store_id": str(store_id),
            "local_enabled": False,
            "local_province": None,
            "local_city": None,
            "local_districts": [],
            "local_fee": "0.00",
            "local_free_threshold": None,
            "express_enabled": True,
            "express_fee": "0.00",
            "express_free_threshold": None,
        }
    return {
        "store_id": str(store_id),
        "local_enabled": bool(rule.enabled),
        "local_province": rule.province,
        "local_city": rule.city,
        "local_districts": rule.districts,
        "local_fee": f"{rule.fee:.2f}",
        "local_free_threshold": f"{rule.free_shipping_threshold:.2f}" if rule.free_shipping_threshold is not None else None,
        "express_enabled": bool(rule.express_enabled),
        "express_fee": f"{rule.express_fee:.2f}",
        "express_free_threshold": f"{rule.express_free_threshold:.2f}" if rule.express_free_threshold is not None else None,
    }


@router.get("/{store_id}/images/{kind}")
def store_image(store_id: uuid.UUID, kind: ImageKind, db: DbSession, v: str | None = None):
    store = get_store(store_id, db)
    key = getattr(store, f"{kind}_storage_key")
    if not key or (v and v != key.removesuffix(".webp")):
        raise HTTPException(status_code=404, detail="店铺图片不存在")
    return product_images.jpeg_preview_response(key)


def owned_store(db: Session, store_id: uuid.UUID, auth: MerchantIdentity, *, lock: bool = False) -> Store:
    stmt = select(Store).where(Store.id == store_id, Store.merchant_id == auth.merchant.id)
    store = db.scalar(stmt.with_for_update() if lock else stmt)
    if store is None:
        raise HTTPException(status_code=404, detail="店铺不存在")
    return store


@merchant_router.patch("/{store_id}/profile", response_model=MerchantStoreOut)
def update_store_profile(store_id: uuid.UUID, payload: StoreProfileIn, db: DbSession, auth: MerchantAuth):
    require_merchant_roles(auth, "owner")
    store = owned_store(db, store_id, auth, lock=True)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(store, field, value or None)
    db.commit()
    db.refresh(store)
    return store


@merchant_router.get("/{store_id}/images/{kind}")
def merchant_store_image(store_id: uuid.UUID, kind: ImageKind, db: DbSession, auth: MerchantAuth):
    store = owned_store(db, store_id, auth)
    key = getattr(store, f"{kind}_storage_key")
    if not key:
        raise HTTPException(status_code=404, detail="店铺图片不存在")
    return product_images.image_response(key)


@merchant_router.put("/{store_id}/images/{kind}", response_model=MerchantStoreOut)
def upload_store_image(store_id: uuid.UUID, kind: ImageKind, db: DbSession, auth: MerchantAuth,
                       file: UploadFile = File(...)):
    require_merchant_roles(auth, "owner")
    store = owned_store(db, store_id, auth, lock=True)
    field = f"{kind}_storage_key"
    previous = getattr(store, field)
    key = product_images.save_product_image(file)
    setattr(store, field, key)
    setattr(store, f"{kind}_url", f"/api/v1/stores/{store.id}/images/{kind}?v={key.removesuffix('.webp')}")
    try:
        db.commit()
    except Exception:
        db.rollback()
        product_images.discard_image(key)
        raise
    if previous:
        product_images.discard_image(previous)
    db.refresh(store)
    return store

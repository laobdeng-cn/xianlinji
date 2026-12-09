"""Independent product moderation queue for verified platform reviewers."""

import uuid
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import product_images
from app.core.security import get_current_platform_admin
from app.db.session import get_db
from app.models.merchant import Merchant
from app.models.product import Product
from app.models.product_review_event import ProductReviewEvent
from app.models.store import Store
from app.models.user import User
from app.schemas.merchant import MerchantProductOut, ProductReviewDecisionIn, ProductReviewEventOut

router = APIRouter(prefix="/platform/products", tags=["平台商品审核"])
DbSession = Annotated[Session, Depends(get_db)]
PlatformAuth = Annotated[User, Depends(get_current_platform_admin)]


def _product(db: Session, product_id: uuid.UUID, *, lock: bool = False) -> Product:
    stmt = select(Product).where(Product.id == product_id, Product.deleted_at.is_(None))
    if lock:
        stmt = stmt.with_for_update()
    item = db.scalar(stmt)
    if not item:
        raise HTTPException(status_code=404, detail="商品不存在")
    return item


@router.get("")
def product_queue(
    db: DbSession, admin: PlatformAuth,
    status: str = Query(default="pending", pattern="^(pending|approved|rejected|unsubmitted|all)$"),
    limit: int = Query(default=30, ge=1, le=100), offset: int = Query(default=0, ge=0),
):
    filters = [Product.deleted_at.is_(None)]
    if status != "all":
        filters.append(Product.review_status == status)
    joined = select(Product, Store.name, Merchant.business_name).join(Store, Store.id == Product.store_id).join(
        Merchant, Merchant.id == Store.merchant_id,
    ).where(*filters)
    rows = db.execute(joined.order_by(Product.review_submitted_at.desc().nullslast(), Product.created_at.desc(), Product.id.desc()).offset(offset).limit(limit)).all()
    count = db.scalar(select(func.count(Product.id)).where(*filters)) or 0
    return {"items": [{"id": product.id, "name": product.name, "store_name": store_name,
                       "merchant_name": merchant_name, "review_status": product.review_status,
                       "submitted_at": product.review_submitted_at} for product, store_name, merchant_name in rows],
            "total": count, "limit": limit, "offset": offset}


@router.get("/{product_id}")
def product_detail(product_id: uuid.UUID, db: DbSession, admin: PlatformAuth):
    product = _product(db, product_id)
    store = db.get(Store, product.store_id)
    merchant = db.get(Merchant, store.merchant_id)
    return {"product": MerchantProductOut.model_validate(product).model_dump(mode="json"),
            "merchant_name": merchant.business_name, "store_name": store.name,
            "qualification_status": merchant.qualification_status}


@router.get("/{product_id}/image")
def review_image(product_id: uuid.UUID, db: DbSession, admin: PlatformAuth):
    product = _product(db, product_id)
    if not product.image_storage_key:
        raise HTTPException(status_code=404, detail="商品暂无图片")
    return product_images.image_response(product.image_storage_key)


@router.get("/{product_id}/gallery/{photo_id}")
def review_gallery_image(product_id: uuid.UUID, photo_id: str, db: DbSession, admin: PlatformAuth):
    product = _product(db, product_id)
    if photo_id not in product.image_ids:
        raise HTTPException(status_code=404, detail="商品图片不存在")
    return product_images.image_response(photo_id + ".webp")


@router.get("/{product_id}/events", response_model=list[ProductReviewEventOut])
def product_history(product_id: uuid.UUID, db: DbSession, admin: PlatformAuth):
    _product(db, product_id)
    return db.scalars(select(ProductReviewEvent).where(ProductReviewEvent.product_id == product_id).order_by(
        ProductReviewEvent.created_at.desc(), ProductReviewEvent.id.desc(),
    )).all()


@router.post("/{product_id}/review", response_model=MerchantProductOut)
def review_product(product_id: uuid.UUID, payload: ProductReviewDecisionIn, db: DbSession, admin: PlatformAuth):
    product = _product(db, product_id, lock=True)
    if product.review_status != "pending":
        raise HTTPException(status_code=409, detail="只能审核待审商品")
    store = db.get(Store, product.store_id)
    merchant = db.get(Merchant, store.merchant_id)
    if merchant.owner_user_id == admin.id:
        raise HTTPException(status_code=403, detail="审核员不能审核自己的商品")
    if payload.decision == "approved":
        if merchant.qualification_status != "approved":
            raise HTTPException(status_code=409, detail="商家资质未获批准，不能通过商品审核")
        if not product.image_storage_key:
            raise HTTPException(status_code=409, detail="商品图片缺失，不能通过审核")
    product.review_status = payload.decision
    product.review_note = payload.note or None
    product.reviewed_at = datetime.now(timezone.utc)
    product.reviewer_user_id = admin.id
    # Approval gives permission to list; merchant independently controls actual publication.
    product.status = "off_sale"
    db.add(ProductReviewEvent(product_id=product.id, actor_user_id=admin.id,
                              action=payload.decision, note=payload.note or None))
    db.commit()
    db.refresh(product)
    return product

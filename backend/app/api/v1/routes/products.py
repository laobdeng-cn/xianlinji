"""Public on-sale catalog; excludes hidden stores and unapproved merchants."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core import product_images
from app.models.category import Category
from app.models.merchant import Merchant
from app.models.product import Product
from app.models.store import Store
from app.schemas.catalog import Page, ProductOut


router = APIRouter(prefix="/products", tags=["商品"])
DbSession = Annotated[Session, Depends(get_db)]


@router.get("", response_model=Page[ProductOut])
def list_products(
    db: DbSession,
    store_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    q: str | None = Query(default=None, max_length=80),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    filters = [
        Product.status == "on_sale",
        Product.review_status == "approved",
        Product.deleted_at.is_(None),
        Store.status == "active",
        Merchant.status == "approved",
        Merchant.qualification_status == "approved",
        Category.is_active.is_(True),
    ]
    if store_id is not None:
        filters.append(Product.store_id == store_id)
    if category_id is not None:
        filters.append(Product.category_id == category_id)
    if q and q.strip():
        filters.append(Product.name.ilike(f"%{q.strip()}%"))

    stmt = (
        select(Product)
        .join(Store, Product.store_id == Store.id)
        .join(Merchant, Store.merchant_id == Merchant.id)
        .join(Category, Product.category_id == Category.id)
        .where(*filters)
    )
    count_stmt = (
        select(func.count(Product.id))
        .select_from(Product)
        .join(Store, Product.store_id == Store.id)
        .join(Merchant, Store.merchant_id == Merchant.id)
        .join(Category, Product.category_id == Category.id)
        .where(*filters)
    )
    items = db.scalars(
        stmt.order_by(Product.created_at.desc(), Product.id).offset(offset).limit(limit)
    ).all()
    return {"items": items, "total": db.scalar(count_stmt) or 0, "limit": limit, "offset": offset}


@router.get("/{product_id}", response_model=ProductOut)
def get_product(product_id: uuid.UUID, db: DbSession):
    stmt = (
        select(Product)
        .join(Store, Product.store_id == Store.id)
        .join(Merchant, Store.merchant_id == Merchant.id)
        .join(Category, Product.category_id == Category.id)
        .where(
            Product.id == product_id,
            Product.status == "on_sale",
            Product.review_status == "approved",
            Product.deleted_at.is_(None),
            Store.status == "active",
            Merchant.status == "approved",
            Merchant.qualification_status == "approved",
            Category.is_active.is_(True),
        )
    )
    product = db.scalar(stmt)
    if product is None:
        raise HTTPException(status_code=404, detail="商品不存在或已下架")
    return product


@router.get("/{product_id}/image")
def product_image(product_id: uuid.UUID, db: DbSession):
    product = db.scalar(select(Product).join(Store, Product.store_id == Store.id).join(
        Merchant, Store.merchant_id == Merchant.id,
    ).where(Product.id == product_id, Product.deleted_at.is_(None),
            Product.review_status == "approved", Product.status == "on_sale",
            Store.status == "active", Merchant.status == "approved", Merchant.qualification_status == "approved"))
    if product is None or not product.image_storage_key:
        raise HTTPException(status_code=404, detail="商品图片不存在或尚未公开")
    # Browser and mini-program public previews use JPEG for widest decoder support.
    # The merchant-management upload storage remains unchanged (WebP).
    return product_images.jpeg_preview_response(product.image_storage_key)

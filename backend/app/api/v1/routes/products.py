"""Public on-sale catalog; excludes hidden stores and unapproved merchants."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core import product_images
from app.models.product import Product
from app.schemas.catalog import Page, ProductOut
from app.services.catalog import product_catalog, public_product_conditions
from app.services.market_region import RegionQuery, available_in_region


router = APIRouter(prefix="/products", tags=["商品"])
DbSession = Annotated[Session, Depends(get_db)]


@router.get("", response_model=Page[ProductOut])
def list_products(
    db: DbSession,
    region: Annotated[RegionQuery, Depends()],
    store_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    q: str | None = Query(default=None, max_length=80),
    origin: str | None = Query(default=None, max_length=80),
    sort: Literal["price_asc", "price_desc"] | None = None,
    in_stock: bool = False,
    discounted: bool = False,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    filters = list(public_product_conditions())
    filters.append(available_in_region(db,region))
    if store_id is not None:
        filters.append(Product.store_id == store_id)
    if category_id is not None:
        filters.append(Product.category_id == category_id)
    if q and q.strip():
        filters.append(Product.name.icontains(q.strip(), autoescape=True))
    if origin and origin.strip():
        filters.append(Product.origin_place.contains(origin.strip(), autoescape=True))
    if in_stock:
        filters.append(Product.stock_quantity > 0)
    if discounted:
        filters.append(Product.list_price > Product.price)

    ordering = [Product.created_at.desc(), Product.id.asc()]
    if sort == "price_asc":
        ordering.insert(0, Product.price.asc())
    elif sort == "price_desc":
        ordering.insert(0, Product.price.desc())

    stmt = product_catalog(select(Product)).where(*filters)
    count_stmt = product_catalog(select(func.count(Product.id))).where(*filters)
    items = db.scalars(
        stmt.order_by(*ordering).offset(offset).limit(limit)
    ).all()
    return {"items": items, "total": db.scalar(count_stmt) or 0, "limit": limit, "offset": offset}


@router.get("/{product_id}", response_model=ProductOut)
def get_product(product_id: uuid.UUID, db: DbSession):
    stmt = product_catalog(select(Product)).where(Product.id == product_id, *public_product_conditions())
    product = db.scalar(stmt)
    if product is None:
        raise HTTPException(status_code=404, detail="商品不存在或已下架")
    return product


@router.get("/{product_id}/image")
def product_image(product_id: uuid.UUID, db: DbSession):
    product = db.scalar(product_catalog(select(Product)).where(Product.id == product_id, *public_product_conditions()))
    if product is None or not product.image_storage_key:
        raise HTTPException(status_code=404, detail="商品图片不存在或尚未公开")
    # Browser and mini-program public previews use JPEG for widest decoder support.
    # The merchant-management upload storage remains unchanged (WebP).
    return product_images.jpeg_preview_response(product.image_storage_key)


@router.get("/{product_id}/gallery/{photo_id}")
def gallery_image(product_id: uuid.UUID, photo_id: str, db: DbSession):
    product = db.scalar(product_catalog(select(Product)).where(Product.id == product_id, *public_product_conditions()))
    if product is None or photo_id not in product.image_ids:
        raise HTTPException(status_code=404, detail="商品图片不存在或尚未公开")
    return product_images.jpeg_preview_response(photo_id + ".webp")

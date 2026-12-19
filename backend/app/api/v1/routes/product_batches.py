"""Merchant provenance records, platform moderation, and public batch details."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import MerchantIdentity, get_current_merchant, get_current_platform_admin, require_merchant_roles
from app.db.session import get_db
from app.models.product import Product
from app.models.product_batch import ProductBatch, ProductBatchEvent
from app.models.store import Store
from app.models.user import User
from app.services.catalog import product_catalog, public_product_conditions
from app.services.product_trace import published_batches, trace_fields

router = APIRouter(tags=["产地与批次"])
Db = Annotated[Session, Depends(get_db)]
MerchantAuth = Annotated[MerchantIdentity, Depends(get_current_merchant)]
Admin = Annotated[User, Depends(get_current_platform_admin)]
MERCHANT = "/merchant/products/{product_id}/batches"
PLATFORM = "/platform/product-batches"


class BatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    code: str = Field(min_length=1, max_length=48, pattern=r"^[\w.-]+$")
    origin: str = Field(min_length=2, max_length=160)
    growing: str = Field(min_length=1, max_length=1800)
    harvested_on: date | None = None


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    decision: Literal["published", "rejected", "withdrawn"]
    note: str = Field(min_length=3, max_length=300)


class MerchantTransition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["submit", "withdraw"]


def owned_product(db: Session, product_id: UUID, auth: MerchantIdentity) -> Product:
    product = db.scalar(select(Product).join(Store).where(
        Store.merchant_id == auth.merchant.id, Product.id == product_id, Product.deleted_at.is_(None),
    ))
    if product is None:
        raise HTTPException(404, "商品不存在")
    return product


def batch_for_write(db: Session, batch_id: UUID, product_id: UUID | None = None) -> ProductBatch:
    statement = select(ProductBatch).where(ProductBatch.id == batch_id)
    if product_id is not None:
        statement = statement.where(ProductBatch.product_id == product_id)
    batch = db.scalar(statement.with_for_update())
    if batch is None:
        raise HTTPException(404, "批次不存在")
    return batch


def batch_view(batch: ProductBatch, product: Product):
    return {**trace_fields(batch), "product_id": product.id, "product_name": product.name, "status": batch.status,
            "review_note": batch.review_note, "updated_at": batch.updated_at}


def save_event(db: Session, batch: ProductBatch, actor: UUID, action: str, note: str | None = None):
    try:
        db.flush()
        db.add(ProductBatchEvent(batch_id=batch.id, actor_user_id=actor, action=action, note=note))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "同一商品的批次编号已存在") from exc


@router.get("/products/{product_id}/trace")
def public_trace(product_id: UUID, db: Db):
    product = db.scalar(product_catalog(select(Product)).where(Product.id == product_id, *public_product_conditions()))
    if product is None:
        raise HTTPException(404, "商品不存在或已下架")
    return {"origin": product.origin_place, "items": [trace_fields(row) for row in published_batches(db, [product_id])[product_id]]}


@router.get(MERCHANT)
def merchant_batches(product_id: UUID, db: Db, auth: MerchantAuth):
    product = owned_product(db, product_id, auth)
    rows = db.scalars(select(ProductBatch).where(ProductBatch.product_id == product_id)
                      .order_by(ProductBatch.updated_at.desc(), ProductBatch.id)).all()
    return {"product_name": product.name, "items": [batch_view(row, product) for row in rows]}


@router.post(MERCHANT, status_code=201)
def new_batch(product_id: UUID, payload: BatchIn, db: Db, auth: MerchantAuth):
    require_merchant_roles(auth, "owner")
    product = owned_product(db, product_id, auth)
    batch = ProductBatch(product_id=product.id, **payload.model_dump())
    db.add(batch)
    save_event(db, batch, auth.user.id, "created")
    return batch_view(batch, product)


@router.put(MERCHANT + "/{batch_id}")
def change_batch(product_id: UUID, batch_id: UUID, payload: BatchIn, db: Db, auth: MerchantAuth):
    require_merchant_roles(auth, "owner")
    product = owned_product(db, product_id, auth)
    batch = batch_for_write(db, batch_id, product_id)
    if batch.status not in ("draft", "rejected", "withdrawn"):
        raise HTTPException(409, "审核中或已发布的批次请先撤回")
    for key, value in payload.model_dump().items():
        setattr(batch, key, value)
    batch.status = "draft"
    batch.review_note = None
    save_event(db, batch, auth.user.id, "edited")
    return batch_view(batch, product)


@router.post(MERCHANT + "/{batch_id}/status")
def merchant_batch_status(product_id: UUID, batch_id: UUID, payload: MerchantTransition, db: Db, auth: MerchantAuth):
    require_merchant_roles(auth, "owner")
    product = owned_product(db, product_id, auth)
    batch = batch_for_write(db, batch_id, product_id)
    expected, target = (("draft", "rejected", "withdrawn"), "pending") if payload.action == "submit" else (("pending", "published"), "withdrawn")
    if batch.status == target:
        return batch_view(batch, product)
    if batch.status not in expected:
        raise HTTPException(409, "当前批次状态无法执行此操作")
    batch.status = target
    batch.review_note = None
    save_event(db, batch, auth.user.id, target)
    return batch_view(batch, product)


@router.get(PLATFORM)
def review_queue(db: Db, admin: Admin, status: Literal["pending", "published", "rejected", "withdrawn"] = "pending",
                 limit: int = Query(default=30, ge=1, le=100), offset: int = Query(default=0, ge=0)):
    scope = ProductBatch.status == status
    results = db.execute(select(ProductBatch, Product).join(Product).where(scope)
                         .order_by(ProductBatch.updated_at.desc(), ProductBatch.id).offset(offset).limit(limit))
    total = db.scalar(select(func.count()).select_from(ProductBatch).where(scope))
    return {"items": [batch_view(batch, product) for batch, product in results], "total": total}


@router.post(PLATFORM + "/{batch_id}/review")
def review_batch(batch_id: UUID, payload: ReviewIn, db: Db, admin: Admin):
    batch = batch_for_write(db, batch_id)
    expected = "published" if payload.decision == "withdrawn" else "pending"
    if batch.status != expected:
        raise HTTPException(409, "批次状态已变化，请刷新")
    product = db.get(Product, batch.product_id)
    if product.deleted_at and payload.decision == "published":
        raise HTTPException(409, "商品已删除，无法发布批次")
    batch.status = payload.decision
    batch.review_note = payload.note
    save_event(db, batch, admin.id, payload.decision, payload.note)
    return batch_view(batch, product)

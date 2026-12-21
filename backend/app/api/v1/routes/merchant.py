"""Authenticated merchant workspace; all objects are filtered by merchant ownership."""

import hashlib
import uuid
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from pydantic import ValidationError
from redis.exceptions import RedisError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.cache import redis_client
from app.core import product_images
from app.core.security import (
    MerchantIdentity, client_ip, create_access_token, get_current_merchant, hash_password, require_merchant_roles, verify_password,
)
from app.db.session import get_db
from app.models.category import Category
from app.models.inventory_movement import InventoryMovement
from app.models.merchant import Merchant
from app.models.product import Product, ProductSpec
from app.models.product_review_event import ProductReviewEvent
from app.models.store import Store
from app.models.user import User
from app.schemas.catalog import Page, ProductSpecOut
from app.schemas.merchant import (
    InventoryMovementOut, LoginIn, MerchantProductOut, MerchantProfileOut, ProductReviewEventOut,
    ProductCreateIn, ProductGalleryIn, ProductSpecCreateIn, ProductSpecUpdateIn, ProductUpdateIn, StockAdjustIn, TokenOut,
)


router = APIRouter(prefix="/merchant", tags=["商家管理"])
DbSession = Annotated[Session, Depends(get_db)]
MerchantAuth = Annotated[MerchantIdentity, Depends(get_current_merchant)]
# A dummy hash keeps negative login attempts closer in timing to a real user lookup.
_DUMMY_HASH = hash_password("no-such-merchant-login-user")


def _attempt_key(email: str, remote_ip: str) -> str:
    digest = hashlib.sha256(f"{email}|{remote_ip}".encode("utf-8")).hexdigest()
    return f"xianlinji:auth:fail:{digest}"


@router.post("/auth/login", response_model=TokenOut)
def login(payload: LoginIn, request: Request, db: DbSession):
    # Redis-backed lockout: 5 failed attempts in a 15-minute window per email/IP.
    email = payload.email.strip().lower()
    key = _attempt_key(email, client_ip(request))
    try:
        failures = int(redis_client.get(key) or 0)
    except RedisError as exc:
        raise HTTPException(status_code=503, detail="登录限流服务暂不可用") from exc
    if failures >= 5:
        raise HTTPException(status_code=429, detail="登录尝试过多，请 15 分钟后再试")

    user = db.scalar(select(User).where(func.lower(User.email) == email))
    merchant = db.scalars(select(Merchant).where(
        Merchant.owner_user_id == user.id, Merchant.status == "approved",
    ).order_by(Merchant.created_at, Merchant.id)).first() if user else None
    verified = verify_password(payload.password, user.password_hash if user and user.password_hash else _DUMMY_HASH)
    if not user or not verified or not user.is_active or not merchant or merchant.status != "approved":
        try:
            with redis_client.pipeline() as pipeline:
                pipeline.incr(key)
                pipeline.expire(key, 900, nx=True)
                pipeline.execute()
        except RedisError as exc:
            raise HTTPException(status_code=503, detail="登录限流服务暂不可用") from exc
        raise HTTPException(status_code=401, detail="账号或密码错误，或商家尚未通过审核")

    token, expires_in = create_access_token(user.id, merchant.id)
    try:
        redis_client.delete(key)
    except RedisError as exc:
        raise HTTPException(status_code=503, detail="登录限流服务暂不可用") from exc
    return {"access_token": token, "expires_in": expires_in}


@router.get("/me", response_model=MerchantProfileOut)
def my_profile(db: DbSession, auth: MerchantAuth):
    stores = db.scalars(select(Store).where(Store.merchant_id == auth.merchant.id).order_by(Store.name)).all()
    return {
        "user_id": auth.user.id,
        "email": auth.user.email or "",
        "merchant_id": auth.merchant.id,
        "business_name": auth.merchant.business_name,
        "qualification_status": auth.merchant.qualification_status,
        "stores": stores,
    }


def _my_product(db: Session, merchant_id: uuid.UUID, product_id: uuid.UUID, *, lock: bool = False) -> Product:
    stmt = (
        select(Product).join(Store, Store.id == Product.store_id)
        .where(Product.id == product_id, Store.merchant_id == merchant_id, Product.deleted_at.is_(None))
    )
    if lock:
        stmt = stmt.with_for_update(of=Product)
    product = db.scalar(stmt)
    if product is None:
        raise HTTPException(status_code=404, detail="商品不存在")
    return product


def _validate_category(db: Session, category_id: uuid.UUID) -> None:
    if not db.scalar(select(Category.id).where(Category.id == category_id, Category.is_active.is_(True))):
        raise HTTPException(status_code=422, detail="商品分类无效或未启用")


def _commit_or_conflict(db: Session):
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="SKU 已被该店铺的其他商品占用") from exc


@router.get("/products", response_model=Page[MerchantProductOut])
def list_my_products(
    db: DbSession, auth: MerchantAuth, store_id: uuid.UUID | None = None,
    status: str | None = Query(default=None, pattern="^(draft|on_sale|off_sale)$"),
    q: str | None = Query(default=None, max_length=80),
    limit: int = Query(default=20, ge=1, le=100), offset: int = Query(default=0, ge=0),
):
    filters = [Store.merchant_id == auth.merchant.id, Product.deleted_at.is_(None)]
    if store_id is not None:
        filters.append(Product.store_id == store_id)
    if status is not None:
        filters.append(Product.status == status)
    if q and q.strip():
        filters.append(Product.name.icontains(q.strip(), autoescape=True))
    source = select(Product).join(Store, Store.id == Product.store_id).where(*filters)
    count = select(func.count(Product.id)).join(Store, Store.id == Product.store_id).where(*filters)
    products = db.scalars(source.order_by(Product.created_at.desc(), Product.id).offset(offset).limit(limit)).all()
    return {"items": products, "total": db.scalar(count) or 0, "limit": limit, "offset": offset}


@router.post("/products", response_model=MerchantProductOut, status_code=201)
def create_product(payload: ProductCreateIn, db: DbSession, auth: MerchantAuth):
    require_merchant_roles(auth, "owner")
    store = db.scalar(select(Store).where(Store.id == payload.store_id, Store.merchant_id == auth.merchant.id))
    if store is None:
        raise HTTPException(status_code=404, detail="所属店铺不存在")
    _validate_category(db, payload.category_id)
    product = Product(**payload.model_dump())
    db.add(product)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="SKU 已被该店铺的其他商品占用") from exc
    if payload.stock_quantity:
        db.add(InventoryMovement(
            product_id=product.id, actor_user_id=auth.user.id,
            request_id=uuid.uuid4(), delta=payload.stock_quantity,
            quantity_before=0, quantity_after=payload.stock_quantity, reason="商品建档初始库存",
        ))
    _commit_or_conflict(db)
    db.refresh(product)
    return product


@router.get("/products/{product_id}", response_model=MerchantProductOut)
def get_my_product(product_id: uuid.UUID, db: DbSession, auth: MerchantAuth):
    return _my_product(db, auth.merchant.id, product_id)


@router.patch("/products/{product_id}", response_model=MerchantProductOut)
def update_product(product_id: uuid.UUID, payload: ProductUpdateIn, db: DbSession, auth: MerchantAuth):
    require_merchant_roles(auth, "owner")
    product = _my_product(db, auth.merchant.id, product_id, lock=True)
    if product.review_status == "pending":
        raise HTTPException(status_code=409, detail="商品审核中不能修改资料，如需修改请等待审核结果")
    changes = payload.model_dump(exclude_unset=True)
    required = {"category_id", "sku", "name", "unit", "price"}
    if any(key in changes and changes[key] is None for key in required):
        raise HTTPException(status_code=422, detail="商品必填字段不可设置为空")
    if "category_id" in changes:
        _validate_category(db, changes["category_id"])
    non_review_fields = {"is_presale", "solar_term", "presale_ship_date", "presale_limit"}
    materially_changed = any(
        key not in non_review_fields and getattr(product, key) != value
        for key, value in changes.items()
    )
    if materially_changed and product.review_status == "approved":
        _invalidate_approval(db, product, auth.user.id, "商家修改了已审核商品资料")
    for key, value in changes.items():
        setattr(product, key, value)
    _commit_or_conflict(db)
    db.refresh(product)
    return product


@router.delete("/products/{product_id}", status_code=204)
def delete_product(product_id: uuid.UUID, db: DbSession, auth: MerchantAuth):
    require_merchant_roles(auth, "owner")
    product = _my_product(db, auth.merchant.id, product_id, lock=True)
    if product.review_status == "pending":
        raise HTTPException(status_code=409, detail="审核中的商品不能删除")
    if product.status == "on_sale":
        raise HTTPException(status_code=409, detail="请先下架商品，再删除")
    product.status = "off_sale"
    product.deleted_at = datetime.now(timezone.utc)
    db.commit()


def _invalidate_approval(db: Session, product: Product, actor_id: uuid.UUID, note: str) -> None:
    product.status = "off_sale"
    product.review_status = "unsubmitted"
    product.review_note = None
    product.reviewed_at = None
    product.reviewer_user_id = None
    db.add(ProductReviewEvent(product_id=product.id, actor_user_id=actor_id, action="revised", note=note))


@router.post("/products/{product_id}/image", response_model=MerchantProductOut)
def upload_product_image(product_id: uuid.UUID, db: DbSession, auth: MerchantAuth, file: UploadFile = File(...)):
    require_merchant_roles(auth, "owner")
    product = _my_product(db, auth.merchant.id, product_id, lock=True)
    if product.review_status == "pending":
        raise HTTPException(status_code=409, detail="审核中的商品不能更换图片")
    key = product_images.save_product_image(file)
    previous = product.image_storage_key
    if product.review_status == "approved":
        _invalidate_approval(db, product, auth.user.id, "商家更换了已审核商品图片")
    product.image_storage_key = key
    product.image_url = f"/api/v1/products/{product.id}/image"
    try:
        db.commit()
    except Exception:
        db.rollback()
        product_images.discard_image(key)
        raise
    if previous:
        product_images.discard_image(previous)
    db.refresh(product)
    return product


@router.get("/products/{product_id}/image")
def my_product_image(product_id: uuid.UUID, db: DbSession, auth: MerchantAuth):
    product = _my_product(db, auth.merchant.id, product_id)
    if not product.image_storage_key:
        raise HTTPException(status_code=404, detail="商品没有已上传的图片")
    return product_images.image_response(product.image_storage_key)


@router.get("/products/{product_id}/gallery/{photo_id}")
def my_gallery_image(product_id: uuid.UUID, photo_id: str, db: DbSession, auth: MerchantAuth):
    product = _my_product(db, auth.merchant.id, product_id)
    if photo_id not in product.image_ids:
        raise HTTPException(status_code=404, detail="商品图片不存在")
    return product_images.image_response(photo_id + ".webp")


@router.put("/products/{product_id}/gallery", response_model=MerchantProductOut)
def save_product_gallery(
    product_id: uuid.UUID, db: DbSession, auth: MerchantAuth, layout: str = Form(..., max_length=2048),
    files: list[UploadFile] | None = File(None),
):
    require_merchant_roles(auth, "owner")
    product = _my_product(db, auth.merchant.id, product_id, lock=True)
    if product.review_status == "pending":
        raise HTTPException(status_code=409, detail="商品审核期间不能修改相册")
    try:
        payload = ProductGalleryIn.model_validate_json(layout)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="相册至少保留 1 张、最多 6 张图片") from exc
    current = product.image_ids
    if payload.expected != current:
        raise HTTPException(status_code=409, detail="相册已被修改，请刷新后重新编辑")
    retained = [photo_id for photo_id in payload.order if photo_id != "new"]
    uploads = files or []
    if (len(set(retained)) != len(retained) or not set(retained).issubset(current)
            or payload.order.count("new") != len(uploads)):
        raise HTTPException(status_code=422, detail="相册顺序与图片不匹配")
    if payload.order == current:
        return product

    new_keys = []
    try:
        for upload in uploads:
            new_keys.append(product_images.save_product_image(upload))
        keys = iter(new_keys)
        final = [next(keys) if photo_id == "new" else photo_id + ".webp" for photo_id in payload.order]
        if product.review_status == "approved":
            _invalidate_approval(db, product, auth.user.id, "商家修改了已审核商品相册")
        product.image_storage_key = final[0]
        product.gallery_storage_keys = final[1:]
        product.image_url = f"/api/v1/products/{product.id}/image"
        db.commit()
    except Exception:
        db.rollback()
        for key in new_keys:
            product_images.discard_image(key)
        raise
    for photo_id in set(current) - set(retained):
        product_images.discard_image(photo_id + ".webp")
    db.refresh(product)
    return product


@router.post("/products/{product_id}/submit-review", response_model=MerchantProductOut)
def submit_product_review(product_id: uuid.UUID, db: DbSession, auth: MerchantAuth):
    require_merchant_roles(auth, "owner")
    product = _my_product(db, auth.merchant.id, product_id, lock=True)
    if auth.merchant.qualification_status != "approved":
        raise HTTPException(status_code=403, detail="请先通过商家资质认证")
    if product.review_status in ("pending", "approved"):
        raise HTTPException(status_code=409, detail="商品已在审核中或已经审核通过")
    store = db.get(Store, product.store_id)
    if store.status != "active":
        raise HTTPException(status_code=409, detail="所属店铺非营业状态，无法提交审核")
    _validate_category(db, product.category_id)
    if not product.image_storage_key:
        raise HTTPException(status_code=422, detail="请先上传商品实拍图片后再提交审核")
    product.status = "off_sale"
    product.review_status = "pending"
    product.review_note = None
    product.review_submitted_at = datetime.now(timezone.utc)
    db.add(ProductReviewEvent(product_id=product.id, actor_user_id=auth.user.id, action="submitted"))
    db.commit()
    db.refresh(product)
    return product


@router.post("/products/{product_id}/publish", response_model=MerchantProductOut)
def publish_product(product_id: uuid.UUID, db: DbSession, auth: MerchantAuth):
    require_merchant_roles(auth, "owner")
    product = _my_product(db, auth.merchant.id, product_id, lock=True)
    if product.review_status != "approved" or auth.merchant.qualification_status != "approved":
        raise HTTPException(status_code=403, detail="商品与商家资质均审核通过后才能上架")
    store = db.get(Store, product.store_id)
    if store.status != "active":
        raise HTTPException(status_code=409, detail="店铺已停业，无法上架商品")
    _validate_category(db, product.category_id)
    if product.status == "on_sale":
        return product
    product.status = "on_sale"
    db.add(ProductReviewEvent(product_id=product.id, actor_user_id=auth.user.id, action="published"))
    db.commit()
    db.refresh(product)
    return product


@router.post("/products/{product_id}/unpublish", response_model=MerchantProductOut)
def unpublish_product(product_id: uuid.UUID, db: DbSession, auth: MerchantAuth):
    require_merchant_roles(auth, "owner")
    product = _my_product(db, auth.merchant.id, product_id, lock=True)
    if product.status == "on_sale":
        product.status = "off_sale"
        db.add(ProductReviewEvent(product_id=product.id, actor_user_id=auth.user.id, action="unpublished"))
        db.commit()
        db.refresh(product)
    return product


@router.get("/products/{product_id}/review-events", response_model=list[ProductReviewEventOut])
def review_events(product_id: uuid.UUID, db: DbSession, auth: MerchantAuth):
    _my_product(db, auth.merchant.id, product_id)
    return db.scalars(select(ProductReviewEvent).where(ProductReviewEvent.product_id == product_id).order_by(
        ProductReviewEvent.created_at.desc(), ProductReviewEvent.id.desc(),
    )).all()


@router.post("/products/{product_id}/inventory", response_model=InventoryMovementOut, status_code=201)
def adjust_inventory(product_id: uuid.UUID, payload: StockAdjustIn, db: DbSession, auth: MerchantAuth):
    require_merchant_roles(auth, "owner")
    product = _my_product(db, auth.merchant.id, product_id, lock=True)
    active_specs = db.scalars(
        select(ProductSpec)
        .where(ProductSpec.product_id == product.id, ProductSpec.is_active.is_(True))
        .order_by(ProductSpec.id)
        .with_for_update()
    ).all()
    target_spec: ProductSpec | None = None
    if active_specs:
        if payload.spec_id is None:
            raise HTTPException(status_code=409, detail="该商品已启用多规格，请选择具体规格后再调整库存")
        target_spec = next((s for s in active_specs if s.id == payload.spec_id), None)
        if target_spec is None:
            raise HTTPException(status_code=404, detail="所选商品规格不存在或已停用")
        effective_reason = f"[规格:{target_spec.label}] {payload.reason.strip()}"[:160]
    else:
        if payload.spec_id is not None:
            raise HTTPException(status_code=404, detail="该商品未启用多规格")
        effective_reason = payload.reason.strip()

    previous = db.scalar(select(InventoryMovement).where(
        InventoryMovement.product_id == product.id,
        InventoryMovement.request_id == payload.request_id,
    ))
    if previous:
        if previous.delta != payload.delta or previous.reason != effective_reason:
            raise HTTPException(status_code=409, detail="该请求编号已用于不同的库存调整")
        return previous

    before_total = product.stock_quantity
    if target_spec is not None:
        spec_after = target_spec.stock_quantity + payload.delta
        if spec_after < 0 or spec_after > 1_000_000_000:
            raise HTTPException(status_code=409, detail=f"规格【{target_spec.label}】库存调整超出允许范围")
        target_spec.stock_quantity = spec_after
        _sync_product_from_specs(db, product)
        after_total = product.stock_quantity
    else:
        after_total = product.stock_quantity + payload.delta
        if after_total < 0 or after_total > 1_000_000_000:
            raise HTTPException(status_code=409, detail="库存调整超出允许范围")
        product.stock_quantity = after_total

    movement = InventoryMovement(
        product_id=product.id, actor_user_id=auth.user.id, request_id=payload.request_id,
        delta=payload.delta, quantity_before=before_total,
        quantity_after=after_total, reason=effective_reason,
    )
    db.add(movement)
    db.commit()
    db.refresh(movement)
    return movement


@router.get("/products/{product_id}/inventory", response_model=Page[InventoryMovementOut])
def list_inventory_movements(
    product_id: uuid.UUID, db: DbSession, auth: MerchantAuth,
    limit: int = Query(default=20, ge=1, le=100), offset: int = Query(default=0, ge=0),
):
    _my_product(db, auth.merchant.id, product_id)
    filters = [InventoryMovement.product_id == product_id]
    movements = db.scalars(select(InventoryMovement).where(*filters).order_by(
        InventoryMovement.created_at.desc(), InventoryMovement.id.desc(),
    ).offset(offset).limit(limit)).all()
    total = db.scalar(select(func.count(InventoryMovement.id)).where(*filters)) or 0
    return {"items": movements, "total": total, "limit": limit, "offset": offset}


def _sync_product_from_specs(db: Session, product: Product) -> None:
    """Keep parent product price (min active spec) & total stock synchronized with its active SKU specs."""
    active_specs = db.scalars(
        select(ProductSpec)
        .where(ProductSpec.product_id == product.id, ProductSpec.is_active.is_(True))
        .order_by(ProductSpec.is_default.desc(), ProductSpec.sort_order, ProductSpec.created_at)
    ).all()
    if not active_specs:
        total_specs = db.scalar(select(func.count(ProductSpec.id)).where(ProductSpec.product_id == product.id)) or 0
        if total_specs > 0:
            product.stock_quantity = 0
            product.status = "off_sale"
        return
    product.price = min(s.price for s in active_specs)
    product.stock_quantity = sum(s.stock_quantity for s in active_specs)
    primary = active_specs[0]
    product.unit = primary.unit
    product.list_price = primary.list_price


@router.get("/products/{product_id}/specs", response_model=list[ProductSpecOut])
def list_product_specs(product_id: uuid.UUID, db: DbSession, auth: MerchantAuth):
    _my_product(db, auth.merchant.id, product_id)
    return db.scalars(
        select(ProductSpec)
        .where(ProductSpec.product_id == product_id)
        .order_by(ProductSpec.sort_order, ProductSpec.created_at, ProductSpec.id)
    ).all()


@router.post("/products/{product_id}/specs", response_model=ProductSpecOut, status_code=201)
def create_product_spec(product_id: uuid.UUID, payload: ProductSpecCreateIn, db: DbSession, auth: MerchantAuth):
    require_merchant_roles(auth, "owner")
    product = _my_product(db, auth.merchant.id, product_id, lock=True)
    if product.review_status == "pending":
        raise HTTPException(status_code=409, detail="商品审核中不能新增规格")
    if payload.list_price is not None and payload.list_price < payload.price:
        raise HTTPException(status_code=422, detail="划线价不能低于销售价")
    if payload.is_default:
        for existing in db.scalars(select(ProductSpec).where(ProductSpec.product_id == product.id)):
            existing.is_default = False
    spec = ProductSpec(product_id=product.id, **payload.model_dump())
    db.add(spec)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="该商品下已存在相同规格 SKU 编码") from exc
    _sync_product_from_specs(db, product)
    if product.review_status == "approved":
        _invalidate_approval(db, product, auth.user.id, f"商家新增了已审核商品规格（{spec.label}）")
    db.commit()
    db.refresh(spec)
    return spec


@router.patch("/products/{product_id}/specs/{spec_id}", response_model=ProductSpecOut)
def update_product_spec(
    product_id: uuid.UUID,
    spec_id: uuid.UUID,
    payload: ProductSpecUpdateIn,
    db: DbSession,
    auth: MerchantAuth,
):
    require_merchant_roles(auth, "owner")
    product = _my_product(db, auth.merchant.id, product_id, lock=True)
    if product.review_status == "pending":
        raise HTTPException(status_code=409, detail="商品审核中不能修改规格")
    spec = db.scalar(
        select(ProductSpec)
        .where(ProductSpec.id == spec_id, ProductSpec.product_id == product.id)
        .with_for_update()
    )
    if spec is None:
        raise HTTPException(status_code=404, detail="商品规格不存在")
    updates = payload.model_dump(exclude_unset=True)
    stock_delta = updates.pop("stock_delta", None)
    expected_stock = updates.pop("expected_stock_quantity", None)
    if stock_delta is not None and "stock_quantity" in updates:
        raise HTTPException(status_code=422, detail="库存增量（stock_delta）与绝对库存（stock_quantity）不能同时传入")
    if stock_delta is not None:
        if expected_stock is not None and spec.stock_quantity != expected_stock:
            raise HTTPException(
                status_code=409,
                detail=f"规格【{spec.label}】库存已变动（当前 {spec.stock_quantity}，编辑前 {expected_stock}），请刷新后再调整",
            )
        next_stock = spec.stock_quantity + stock_delta
        if next_stock < 0 or next_stock > 1_000_000_000:
            raise HTTPException(status_code=409, detail=f"规格【{spec.label}】调整后库存超出有效范围")
        updates["stock_quantity"] = next_stock
    elif "stock_quantity" in updates and updates["stock_quantity"] is not None:
        if expected_stock is None:
            raise HTTPException(
                status_code=422,
                detail=f"规格【{spec.label}】绝对库存修改必须携带编辑前库存版本（expected_stock_quantity），或改用 stock_delta",
            )
        if spec.stock_quantity != expected_stock:
            raise HTTPException(
                status_code=409,
                detail=f"规格【{spec.label}】库存已变动（当前 {spec.stock_quantity}，编辑前 {expected_stock}），请刷新后再确认",
            )
    next_price = updates.get("price", spec.price)
    next_list_price = updates.get("list_price", spec.list_price)
    if next_list_price is not None and next_list_price < next_price:
        raise HTTPException(status_code=422, detail="划线价不能低于销售价")
    major_fields = ("label", "sku", "unit", "price", "is_active")
    major_changed = any(key in updates and updates[key] != getattr(spec, key) for key in major_fields)
    if updates.get("is_default"):
        for existing in db.scalars(select(ProductSpec).where(ProductSpec.product_id == product.id, ProductSpec.id != spec.id)):
            existing.is_default = False
    for key, value in updates.items():
        setattr(spec, key, value)
    if major_changed and product.review_status == "approved":
        _invalidate_approval(db, product, auth.user.id, f"商家变更了已审核商品规格关键信息（{spec.label}）")
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="该商品下已存在相同规格 SKU 编码") from exc
    _sync_product_from_specs(db, product)
    db.commit()
    db.refresh(spec)
    return spec


@router.delete("/products/{product_id}/specs/{spec_id}", status_code=204)
def delete_product_spec(product_id: uuid.UUID, spec_id: uuid.UUID, db: DbSession, auth: MerchantAuth):
    require_merchant_roles(auth, "owner")
    product = _my_product(db, auth.merchant.id, product_id, lock=True)
    if product.review_status == "pending":
        raise HTTPException(status_code=409, detail="商品审核中不能删除规格")
    spec = db.scalar(
        select(ProductSpec)
        .where(ProductSpec.id == spec_id, ProductSpec.product_id == product.id)
        .with_for_update()
    )
    if spec is None:
        raise HTTPException(status_code=404, detail="商品规格不存在")
    from app.models.order import OrderItem
    from app.models.phase5_p1 import RedemptionCard
    from app.models.phase6_p2 import PickupReservation

    has_order_ref = db.scalar(select(OrderItem.id).where(OrderItem.spec_id == spec.id).limit(1)) is not None
    has_pickup_ref = db.scalar(
        select(PickupReservation.id).where(PickupReservation.product_spec_id == spec.id).limit(1)
    ) is not None
    has_card_ref = db.scalar(
        select(RedemptionCard.id).where(RedemptionCard.product_spec_id == spec.id).limit(1)
    ) is not None
    if has_order_ref or has_pickup_ref or has_card_ref:
        raise HTTPException(
            status_code=409,
            detail="该规格存在关联订单、自提预约或提货卡记录，禁止物理删除，请改为停用规格",
        )
    deleted_label = spec.label
    db.delete(spec)
    db.flush()
    remaining_specs = db.scalar(select(func.count(ProductSpec.id)).where(ProductSpec.product_id == product.id)) or 0
    if remaining_specs == 0:
        # Removing the last SKU clears deleted SKU inventory and takes the product off sale until restocked.
        product.stock_quantity = 0
        product.status = "off_sale"
    else:
        _sync_product_from_specs(db, product)
    if product.review_status == "approved":
        _invalidate_approval(db, product, auth.user.id, f"商家删除了已审核商品规格（{deleted_label}）")
    db.commit()

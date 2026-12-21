"""Mobile Merchant Miniapp Workbench API (Phase M1).

Provides strictly isolated consumer->merchant binding/token exchange, mobile
overview KPIs, tiered real-time product quick-update, and QR/code pickup
verification scoped strictly to the authenticated merchant's stores.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from redis.exceptions import RedisError
from sqlalchemy import and_, exists, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.api.v1.routes.merchant import _my_product, _sync_product_from_specs
from app.core.cache import redis_client
from app.core.consumer_auth import get_current_consumer
from app.core.security import (
    MerchantIdentity,
    client_ip,
    create_access_token,
    get_current_merchant,
    hash_password,
    merchant_role_capabilities,
    require_merchant_roles,
    verify_password,
)
from app.db.session import get_db
from app.models.after_sales import AfterSaleRequest
from app.models.inventory_movement import InventoryMovement
from app.models.live import LiveSession
from app.models.merchant import Merchant, MerchantStaffBinding
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.phase6_p2 import PickupPoint, PickupReservation
from app.models.product import Product, ProductSpec
from app.models.product_review_event import ProductQuickPriceLog, ProductReviewEvent
from app.models.store import Store
from app.models.user import User
from app.schemas.merchant import MerchantProductOut
from app.services.after_sales import shipment_blocked_by_after_sale
from app.services.live_room import live_room_broker, serialize_featured_product
from app.services.wallet_checkout import (
    mask_buyer_phone,
    pickup_order_fulfillable_summary,
    verify_order_pickup,
)

router = APIRouter(tags=["小程序商家工作台"])
Db = Annotated[Session, Depends(get_db)]
ConsumerAuth = Annotated[User, Depends(get_current_consumer)]
MerchantAuth = Annotated[MerchantIdentity, Depends(get_current_merchant)]

_DUMMY_HASH = hash_password("no-such-merchant-bind-user")
_MAX_QUICK_PRICE_INCREASE_RATIO = Decimal("1.20")
_QUICK_PRICE_WINDOW_SECONDS = 86_400


def _check_quick_price_cap(
    db: Session,
    entity_key: str,
    current_price: Decimal,
    next_price: Decimal,
    label: str,
) -> None:
    """Block single or compounded >20% price hikes within any persistent rolling 24-hour window."""
    if next_price <= current_price:
        return
    window_start = datetime.now(timezone.utc) - timedelta(seconds=_QUICK_PRICE_WINDOW_SECONDS)
    min_prior = db.scalar(
        select(func.min(ProductQuickPriceLog.price_before)).where(
            ProductQuickPriceLog.target_key == entity_key,
            ProductQuickPriceLog.created_at >= window_start,
        )
    )
    base_price = min(current_price, min_prior) if (min_prior is not None and min_prior > 0) else current_price
    if next_price > (base_price * _MAX_QUICK_PRICE_INCREASE_RATIO):
        raise HTTPException(
            409,
            f"{label}近 24 小时内累计涨价超过 20%（基线 ¥{base_price} -> 新 ¥{next_price}），请在 PC 完整编辑并重新提交审核",
        )


def _bind_attempt_key(email: str, remote_ip: str) -> str:
    digest = hashlib.sha256(f"bind|{email}|{remote_ip}".encode("utf-8")).hexdigest()
    return f"xianlinji:auth:fail:{digest}"


def _resolve_linked_merchant(db: Session, user_id: uuid.UUID) -> tuple[Merchant | None, str]:
    owned = db.scalars(
        select(Merchant)
        .where(Merchant.owner_user_id == user_id)
        .order_by((Merchant.status == "approved").desc(), Merchant.created_at, Merchant.id)
    ).first()
    if owned is not None and owned.status == "approved":
        return owned, "owner"
    row = db.execute(
        select(Merchant, MerchantStaffBinding.role)
        .join(MerchantStaffBinding, MerchantStaffBinding.merchant_id == Merchant.id)
        .where(
            MerchantStaffBinding.user_id == user_id,
            MerchantStaffBinding.is_active.is_(True),
        )
        .order_by((Merchant.status == "approved").desc(), MerchantStaffBinding.created_at)
    ).first()
    if row is not None and row[0].status == "approved":
        return row[0], str(row[1])
    if owned is not None:
        return owned, "owner"
    if row is not None:
        return row[0], str(row[1])
    return None, ""


class MerchantPortalBindIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=256)
    bind_current_wechat: bool = True


@router.get("/consumer/merchant-portal/status")
def consumer_merchant_portal_status(db: Db, user: ConsumerAuth, response: Response):
    response.headers["Cache-Control"] = "no-store"
    merchant, role = _resolve_linked_merchant(db, user.id)
    if merchant is None:
        return {
            "linked": False,
            "can_enter": False,
            "merchant_id": None,
            "business_name": None,
            "status": None,
            "qualification_status": None,
            "role": None,
        }
    return {
        "linked": True,
        "can_enter": merchant.status == "approved",
        "merchant_id": str(merchant.id),
        "business_name": merchant.business_name,
        "status": merchant.status,
        "qualification_status": merchant.qualification_status,
        "role": role,
    }


@router.post("/consumer/merchant-portal/enter")
def consumer_merchant_portal_enter(db: Db, user: ConsumerAuth, response: Response):
    """Exchange an authenticated consumer session for an isolated merchant JWT when linked."""
    response.headers["Cache-Control"] = "no-store"
    merchant, role = _resolve_linked_merchant(db, user.id)
    if merchant is None:
        raise HTTPException(404, "当前微信账号尚未绑定合作商家，请先登录并绑定商家账号")
    if merchant.status != "approved":
        raise HTTPException(403, "商家账号尚未通过审核或已被停用，暂不可进入工作台")
    token, expires_in = create_access_token(user.id, merchant.id)
    stores = db.scalars(select(Store).where(Store.merchant_id == merchant.id).order_by(Store.name)).all()
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": expires_in,
        "merchant_id": str(merchant.id),
        "business_name": merchant.business_name,
        "qualification_status": merchant.qualification_status,
        "role": role,
        "stores": [{"id": str(s.id), "name": s.name, "status": s.status} for s in stores],
    }


@router.post("/consumer/merchant-portal/bind")
def consumer_merchant_portal_bind(payload: MerchantPortalBindIn, request: Request, db: Db, user: ConsumerAuth):
    """Verify merchant credentials, optionally bind current consumer WeChat user, and issue isolated merchant JWT."""
    email = payload.email.strip().lower()
    key = _bind_attempt_key(email, client_ip(request))
    try:
        failures = int(redis_client.get(key) or 0)
    except RedisError as exc:
        raise HTTPException(503, "登录限流服务暂不可用") from exc
    if failures >= 5:
        raise HTTPException(429, "登录尝试过多，请 15 分钟后再试")

    owner = db.scalar(select(User).where(func.lower(User.email) == email))
    merchant = (
        db.scalars(
            select(Merchant)
            .where(Merchant.owner_user_id == owner.id, Merchant.status == "approved")
            .order_by(Merchant.created_at, Merchant.id)
        ).first()
        if owner is not None
        else None
    )
    verified = verify_password(payload.password, owner.password_hash if owner and owner.password_hash else _DUMMY_HASH)
    if owner is None or not verified or not owner.is_active or merchant is None:
        try:
            with redis_client.pipeline() as pipeline:
                pipeline.incr(key)
                pipeline.expire(key, 900, nx=True)
                pipeline.execute()
        except RedisError as exc:
            raise HTTPException(503, "登录限流服务暂不可用") from exc
        raise HTTPException(401, "商家账号或密码错误，或商家尚未通过审核")

    try:
        redis_client.delete(key)
    except RedisError:
        pass

    actor_user_id = owner.id
    bound = False
    if payload.bind_current_wechat and user.id != owner.id:
        stmt = (
            pg_insert(MerchantStaffBinding)
            .values(
                id=uuid.uuid4(),
                merchant_id=merchant.id,
                user_id=user.id,
                role="owner",
                label=(user.nickname or "微信店主")[:64],
                is_active=True,
            )
            .on_conflict_do_update(
                constraint="uq_merchant_staff_member",
                set_={"is_active": True, "role": "owner", "updated_at": datetime.now(timezone.utc)},
            )
        )
        db.execute(stmt)
        db.commit()
        actor_user_id = user.id
        bound = True
    elif user.id == owner.id:
        bound = True

    token, expires_in = create_access_token(actor_user_id, merchant.id)
    stores = db.scalars(select(Store).where(Store.merchant_id == merchant.id).order_by(Store.name)).all()
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": expires_in,
        "merchant_id": str(merchant.id),
        "business_name": merchant.business_name,
        "qualification_status": merchant.qualification_status,
        "role": "owner",
        "bound": bound,
        "stores": [{"id": str(s.id), "name": s.name, "status": s.status} for s in stores],
    }


@router.delete("/consumer/merchant-portal/bind", status_code=204)
def consumer_merchant_portal_unbind(db: Db, user: ConsumerAuth):
    rows = db.scalars(
        select(MerchantStaffBinding).where(
            MerchantStaffBinding.user_id == user.id,
            MerchantStaffBinding.is_active.is_(True),
        )
    ).all()
    for row in rows:
        row.is_active = False
    if rows:
        db.commit()
    return Response(status_code=204)


@router.get("/merchant/mobile/overview")
def merchant_mobile_overview(db: Db, auth: MerchantAuth, response: Response):
    """Single-call mobile workbench overview KPIs scoped to the authenticated merchant."""
    response.headers["Cache-Control"] = "no-store"
    stores = db.scalars(select(Store).where(Store.merchant_id == auth.merchant.id).order_by(Store.name)).all()
    store_ids = [s.id for s in stores]
    if not store_ids:
        return {
            "merchant_id": str(auth.merchant.id),
            "business_name": auth.merchant.business_name,
            "qualification_status": auth.merchant.qualification_status,
            "role": auth.role,
            "capabilities": merchant_role_capabilities(auth.role),
            "stores": [],
            "kpis": {
                "today_paid_orders": 0,
                "today_gmv_yuan": "0.00",
                "ready_to_ship": 0,
                "pending_pickup": 0,
                "after_sale_requested": 0,
                "low_stock_products": 0,
                "on_sale_products": 0,
                "total_products": 0,
            },
            "active_live_session": None,
        }

    # Beijing midnight start for "today" metrics
    now_utc = datetime.now(timezone.utc)
    cn_now = now_utc + timedelta(hours=8)
    today_start_utc = datetime(cn_now.year, cn_now.month, cn_now.day, tzinfo=timezone.utc) - timedelta(hours=8)

    today_count, today_gmv = db.execute(
        select(
            func.count(MerchantOrder.id),
            func.coalesce(func.sum(MerchantOrder.subtotal_amount + func.coalesce(MerchantOrder.delivery_fee, 0)), Decimal("0.00")),
        )
        .join(ConsumerOrder, ConsumerOrder.id == MerchantOrder.consumer_order_id)
        .where(
            MerchantOrder.store_id.in_(store_ids),
            ConsumerOrder.status == "paid",
            ConsumerOrder.paid_at >= today_start_utc,
        )
    ).one()

    ready_to_ship = db.scalar(
        select(func.count(MerchantOrder.id))
        .join(ConsumerOrder, ConsumerOrder.id == MerchantOrder.consumer_order_id)
        .where(
            MerchantOrder.store_id.in_(store_ids),
            MerchantOrder.status == "awaiting_fulfillment",
            ConsumerOrder.fulfillment_mode == "delivery",
            ~shipment_blocked_by_after_sale(MerchantOrder.id),
        )
    ) or 0

    pending_pickup = db.scalar(
        select(func.count(MerchantOrder.id))
        .join(ConsumerOrder, ConsumerOrder.id == MerchantOrder.consumer_order_id)
        .where(
            MerchantOrder.store_id.in_(store_ids),
            MerchantOrder.status == "awaiting_fulfillment",
            ConsumerOrder.status == "paid",
            ConsumerOrder.fulfillment_mode == "pickup",
            ConsumerOrder.pickup_verified_at.is_(None),
            ~shipment_blocked_by_after_sale(MerchantOrder.id),
        )
    ) or 0

    after_sale_requested = db.scalar(
        select(func.count(AfterSaleRequest.id))
        .join(MerchantOrder, MerchantOrder.id == AfterSaleRequest.merchant_order_id)
        .where(
            MerchantOrder.store_id.in_(store_ids),
            AfterSaleRequest.status.in_(("requested", "return_in_transit", "return_received")),
        )
    ) or 0

    live_row = db.scalar(
        select(LiveSession)
        .where(LiveSession.store_id.in_(store_ids), LiveSession.status == "live")
        .order_by(LiveSession.started_at.desc(), LiveSession.created_at.desc())
        .limit(1)
    )
    if live_row is None:
        live_row = db.scalar(
            select(LiveSession)
            .where(LiveSession.store_id.in_(store_ids), LiveSession.status == "scheduled")
            .order_by(LiveSession.scheduled_at.asc(), LiveSession.created_at.desc())
            .limit(1)
        )
    active_live_session = (
        {
            "id": str(live_row.id),
            "title": live_row.title,
            "status": live_row.status,
            "stream_mode": live_row.stream_mode,
            "stream_online": bool(live_row.stream_online),
            "started_at": live_row.started_at.isoformat() if live_row.started_at else None,
            "scheduled_at": live_row.scheduled_at.isoformat() if live_row.scheduled_at else None,
        }
        if live_row is not None
        else None
    )

    total_products, on_sale_products, low_stock_products = db.execute(
        select(
            func.count(Product.id),
            func.count(Product.id).filter(Product.status == "on_sale"),
            func.count(Product.id).filter(and_(Product.status == "on_sale", Product.stock_quantity <= 5)),
        ).where(Product.store_id.in_(store_ids), Product.deleted_at.is_(None))
    ).one()

    caps = merchant_role_capabilities(auth.role)
    return {
        "merchant_id": str(auth.merchant.id),
        "business_name": auth.merchant.business_name,
        "qualification_status": auth.merchant.qualification_status,
        "role": auth.role,
        "capabilities": caps,
        "stores": [{"id": str(s.id), "name": s.name, "status": s.status} for s in stores],
        "kpis": {
            "today_paid_orders": int(today_count or 0) if caps["view_analytics"] else 0,
            "today_gmv_yuan": f"{Decimal(today_gmv or 0):.2f}" if caps["view_analytics"] else "0.00",
            "ready_to_ship": int(ready_to_ship) if caps["ship_orders"] else 0,
            "pending_pickup": int(pending_pickup) if caps["verify_pickup"] else 0,
            "after_sale_requested": int(after_sale_requested) if caps["review_after_sales"] else 0,
            "low_stock_products": int(low_stock_products or 0) if caps["manage_products"] else 0,
            "on_sale_products": int(on_sale_products or 0) if caps["manage_products"] else 0,
            "total_products": int(total_products or 0) if caps["manage_products"] else 0,
        },
        "active_live_session": active_live_session if caps["manage_live"] else None,
    }


class QuickSpecPatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    spec_id: uuid.UUID
    price: Decimal | None = Field(default=None, gt=0, max_digits=10, decimal_places=2)
    stock_quantity: int | None = Field(default=None, ge=0, le=1_000_000)
    stock_delta: int | None = Field(default=None, ge=-1_000_000, le=1_000_000)
    expected_stock_quantity: int | None = Field(default=None, ge=0, le=1_000_000)
    is_active: bool | None = None

    @model_validator(mode="after")
    def validate_stock_mode(self):
        if self.stock_quantity is not None and self.stock_delta is not None:
            raise ValueError("不能同时提交绝对库存 stock_quantity 与增量 stock_delta")
        return self


class ProductQuickUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    price: Decimal | None = Field(default=None, gt=0, max_digits=10, decimal_places=2)
    list_price: Decimal | None = Field(default=None, gt=0, max_digits=10, decimal_places=2)
    stock_quantity: int | None = Field(default=None, ge=0, le=1_000_000)
    stock_delta: int | None = Field(default=None, ge=-1_000_000, le=1_000_000)
    expected_stock_quantity: int | None = Field(default=None, ge=0, le=1_000_000)
    status: Literal["on_sale", "off_sale"] | None = None
    specs: list[QuickSpecPatchIn] | None = Field(default=None, max_length=30)
    reason: str = Field(default="小程序商家端实时调整", min_length=1, max_length=120)

    @model_validator(mode="after")
    def validate_stock_mode(self):
        if self.stock_quantity is not None and self.stock_delta is not None:
            raise ValueError("不能同时提交绝对库存 stock_quantity 与增量 stock_delta")
        return self


@router.patch("/merchant/products/{product_id}/quick-update", response_model=MerchantProductOut)
@router.post("/merchant/products/{product_id}/quick-update", response_model=MerchantProductOut)
def quick_update_product(product_id: uuid.UUID, payload: ProductQuickUpdateIn, db: Db, auth: MerchantAuth):
    """Real-time mobile product adjustment for stock, status, and bounded price edits (<= +20%).

    Price decreases and increases within +20% apply immediately with an audit log entry.
    Increases above +20% on approved listings are rejected (409) to prevent accidental typos
    or abusive price hikes bypassing platform review.
    """
    require_merchant_roles(auth, "owner", "host")
    product = _my_product(db, auth.merchant.id, product_id, lock=True)
    if product.review_status == "pending":
        raise HTTPException(409, "商品审核中暂不可修改，请等待审核完成")

    audit_notes: list[str] = []

    # 1. Spec-level updates (locked in ascending spec_id order after Product lock)
    if payload.specs:
        seen_spec_ids: set[uuid.UUID] = set()
        for patch in sorted(payload.specs, key=lambda item: item.spec_id.int):
            if patch.spec_id in seen_spec_ids:
                raise HTTPException(422, "同一批次内不允许重复提交相同规格")
            seen_spec_ids.add(patch.spec_id)
            spec = db.scalar(
                select(ProductSpec)
                .where(ProductSpec.id == patch.spec_id, ProductSpec.product_id == product.id)
                .with_for_update()
            )
            if spec is None:
                raise HTTPException(404, "商品规格不存在")
            if patch.price is not None and patch.price != spec.price:
                if product.review_status == "approved":
                    _check_quick_price_cap(db, f"spec:{spec.id}", spec.price, patch.price, f"规格【{spec.label}】")
                old_spec_price = spec.price
                audit_notes.append(f"规格{spec.label}改价 ¥{old_spec_price}→¥{patch.price}")
                spec.price = patch.price
                if spec.list_price is not None and spec.list_price < spec.price:
                    spec.list_price = spec.price
                db.add(
                    ProductQuickPriceLog(
                        target_key=f"spec:{spec.id}",
                        product_id=product.id,
                        spec_id=spec.id,
                        actor_user_id=auth.user.id,
                        price_before=old_spec_price,
                        price_after=patch.price,
                    )
                )
                db.flush()
            if patch.stock_delta is not None:
                if patch.expected_stock_quantity is not None and spec.stock_quantity != patch.expected_stock_quantity:
                    raise HTTPException(
                        409,
                        f"规格【{spec.label}】库存已变动（当前 {spec.stock_quantity}，编辑前 {patch.expected_stock_quantity}），请刷新最新库存后再确认",
                    )
                next_stock = spec.stock_quantity + patch.stock_delta
                if next_stock < 0 or next_stock > 1_000_000:
                    raise HTTPException(409, f"规格【{spec.label}】库存调整后超出有效范围（当前 {spec.stock_quantity}）")
                if next_stock != spec.stock_quantity:
                    audit_notes.append(f"规格{spec.label}库存 {spec.stock_quantity}→{next_stock}")
                    spec.stock_quantity = next_stock
            elif patch.stock_quantity is not None:
                if patch.expected_stock_quantity is None:
                    raise HTTPException(
                        422,
                        f"规格【{spec.label}】绝对库存调整必须提供编辑前库存版本（expected_stock_quantity），或改用增量调整（stock_delta）",
                    )
                if spec.stock_quantity != patch.expected_stock_quantity:
                    raise HTTPException(
                        409,
                        f"规格【{spec.label}】库存已变动（当前 {spec.stock_quantity}，编辑前 {patch.expected_stock_quantity}），为防止覆盖新订单扣减，请刷新最新库存后重新确认",
                    )
                if patch.stock_quantity != spec.stock_quantity:
                    audit_notes.append(f"规格{spec.label}库存 {spec.stock_quantity}→{patch.stock_quantity}")
                    spec.stock_quantity = patch.stock_quantity
            if patch.is_active is not None and patch.is_active != spec.is_active:
                spec.is_active = patch.is_active
                audit_notes.append(f"规格{spec.label}{'启用' if patch.is_active else '停用'}")
                if product.review_status == "approved":
                    from app.api.v1.routes.merchant import _invalidate_approval
                    _invalidate_approval(db, product, auth.user.id, f"商家在手机端调整了已审核商品规格启停状态（{spec.label}）")
        # Flush spec stock & is_active updates before re-aggregating parent stock (session has autoflush=False).
        db.flush()
        before_stock = product.stock_quantity
        _sync_product_from_specs(db, product)
        if product.stock_quantity != before_stock:
            db.add(
                InventoryMovement(
                    product_id=product.id,
                    actor_user_id=auth.user.id,
                    request_id=uuid.uuid4(),
                    delta=product.stock_quantity - before_stock,
                    quantity_before=before_stock,
                    quantity_after=product.stock_quantity,
                    reason=payload.reason,
                )
            )
    else:
        # 2. Single-SKU product price/stock update
        has_active_specs = db.scalar(
            select(ProductSpec.id).where(ProductSpec.product_id == product.id, ProductSpec.is_active.is_(True)).limit(1)
        )
        if has_active_specs is not None and (
            payload.price is not None or payload.stock_quantity is not None or payload.stock_delta is not None
        ):
            raise HTTPException(409, "该商品已启用多规格，请按具体规格调整售价与库存")
        if payload.price is not None and payload.price != product.price:
            if product.review_status == "approved":
                _check_quick_price_cap(db, f"prod:{product.id}", product.price, payload.price, "商品")
            old_prod_price = product.price
            audit_notes.append(f"改价 ¥{old_prod_price}→¥{payload.price}")
            product.price = payload.price
            if product.list_price is not None and product.list_price < product.price:
                product.list_price = product.price
            db.add(
                ProductQuickPriceLog(
                    target_key=f"prod:{product.id}",
                    product_id=product.id,
                    spec_id=None,
                    actor_user_id=auth.user.id,
                    price_before=old_prod_price,
                    price_after=payload.price,
                )
            )
        if payload.list_price is not None:
            if payload.list_price < product.price:
                raise HTTPException(422, "划线价不能低于销售价")
            product.list_price = payload.list_price
        target_stock: int | None = None
        if payload.stock_delta is not None:
            if payload.expected_stock_quantity is not None and product.stock_quantity != payload.expected_stock_quantity:
                raise HTTPException(
                    409,
                    f"商品库存已变动（当前 {product.stock_quantity}，编辑前 {payload.expected_stock_quantity}），请刷新最新库存后再确认",
                )
            next_stock = product.stock_quantity + payload.stock_delta
            if next_stock < 0 or next_stock > 1_000_000:
                raise HTTPException(409, f"库存调整后超出有效范围（当前 {product.stock_quantity}）")
            target_stock = next_stock
        elif payload.stock_quantity is not None:
            if payload.expected_stock_quantity is None:
                raise HTTPException(
                    422,
                    "绝对库存调整必须提供编辑前库存版本（expected_stock_quantity），或改用增量调整（stock_delta）",
                )
            if product.stock_quantity != payload.expected_stock_quantity:
                raise HTTPException(
                    409,
                    f"商品库存已变动（当前 {product.stock_quantity}，编辑前 {payload.expected_stock_quantity}），为防止覆盖新订单扣减，请刷新最新库存后重新确认",
                )
            target_stock = payload.stock_quantity
        if target_stock is not None and target_stock != product.stock_quantity:
            before_stock = product.stock_quantity
            product.stock_quantity = target_stock
            audit_notes.append(f"库存 {before_stock}→{target_stock}")
            db.add(
                InventoryMovement(
                    product_id=product.id,
                    actor_user_id=auth.user.id,
                    request_id=uuid.uuid4(),
                    delta=target_stock - before_stock,
                    quantity_before=before_stock,
                    quantity_after=target_stock,
                    reason=payload.reason,
                )
            )

    # 3. Publish / Unpublish toggle
    if payload.status is not None and payload.status != product.status:
        if payload.status == "on_sale":
            if product.review_status != "approved" or auth.merchant.qualification_status != "approved":
                raise HTTPException(403, "商品与商家资质均审核通过后才能上架")
            store = db.get(Store, product.store_id)
            if store is None or store.status != "active":
                raise HTTPException(409, "店铺已停业，无法上架商品")
            product.status = "on_sale"
            audit_notes.append("快捷上架")
        else:
            product.status = "off_sale"
            audit_notes.append("快捷下架")

    if audit_notes:
        db.add(
            ProductReviewEvent(
                product_id=product.id,
                actor_user_id=auth.user.id,
                action="published" if payload.status == "on_sale" else ("unpublished" if payload.status == "off_sale" else "revised"),
                note=f"移动端快改：{'; '.join(audit_notes)}"[:240],
            )
        )

    db.commit()
    db.refresh(product)
    # Broadcast live featured product update if currently pinned in an active live room
    live_session_ids = db.scalars(
        select(LiveSession.id).where(
            LiveSession.store_id == product.store_id,
            LiveSession.status == "live",
            LiveSession.featured_product_id == product.id,
        )
    ).all()
    if live_session_ids:
        serialized = serialize_featured_product(product if product.status == "on_sale" else None)
        for sid in live_session_ids:
            live_room_broker.publish_sync(
                sid,
                {
                    "type": "featured_product",
                    "featured_product_id": str(product.id) if product.status == "on_sale" else None,
                    "product": serialized,
                },
            )
    return product


class MerchantPreviewPickupIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    pickup_code: str = Field(min_length=4, max_length=24)


class MerchantScanPickupIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    pickup_code: str = Field(min_length=4, max_length=24)
    confirm_offline_payment: bool = False


@router.post("/merchant/pickup/preview-code")
def merchant_preview_pickup_by_code(payload: MerchantPreviewPickupIn, db: Db, auth: MerchantAuth):
    """Read-only step 1 of pickup verification: inspect payment state & deliverable items before completing handoff."""
    require_merchant_roles(auth, "owner", "verifier")
    caps = merchant_role_capabilities(auth.role)
    allow_full_phone = bool(caps["view_buyer_pii"])
    code = payload.pickup_code.strip().upper()
    store_ids = set(db.scalars(select(Store.id).where(Store.merchant_id == auth.merchant.id)).all())
    if not store_ids:
        raise HTTPException(404, "当前商家暂无门店")

    order = db.scalar(select(ConsumerOrder).where(ConsumerOrder.pickup_code == code))
    if order is not None:
        children = db.scalars(
            select(MerchantOrder).where(
                MerchantOrder.consumer_order_id == order.id,
                MerchantOrder.store_id.in_(store_ids),
            )
        ).all()
        if not children:
            raise HTTPException(404, f"未找到自提核销码 {code} 对应的订单或预约记录")
        if order.status != "paid":
            raise HTTPException(409, "该自提订单尚未完成付款，无法核销提货")
        if order.pickup_verified_at is not None or all(c.status == "completed" for c in children):
            raise HTTPException(409, f"核销码 {code} 已完成提货核销，请勿重复核销")
        fulfillable = pickup_order_fulfillable_summary(db, children)
        if fulfillable["has_blocking_after_sale"] or fulfillable["deliverable_total_qty"] <= 0:
            raise HTTPException(409, "该自提订单存在处理中售后或已全额退款，禁止核销提货")
        refund_hint = (
            f"（原购 {fulfillable['ordered_total_qty']} 件，已退 {fulfillable['refunded_total_qty']} 件，本次实交 {fulfillable['deliverable_total_qty']} 件）"
            if fulfillable["refunded_total_qty"] > 0
            else ""
        )
        return {
            "kind": "order",
            "order_id": str(order.id),
            "pickup_code": order.pickup_code,
            "status": order.status,
            "is_paid_online": True,
            "requires_offline_payment_confirm": False,
            "pickup_point_name": order.pickup_point_name_snapshot or "本地自提点",
            "recipient_name": order.recipient_name,
            "recipient_phone": mask_buyer_phone(order.recipient_phone, allow_full=allow_full_phone),
            "total_amount": f"{order.total_amount:.2f}",
            "items_summary": fulfillable["items_summary"],
            "items_detail": fulfillable["items_detail"],
            "ordered_total_qty": fulfillable["ordered_total_qty"],
            "refunded_total_qty": fulfillable["refunded_total_qty"],
            "deliverable_total_qty": fulfillable["deliverable_total_qty"],
            "payment_notice": f"该单已完成线上实付，核对实际应交付商品数量后可直接交付。{refund_hint}",
        }

    res = db.scalar(
        select(PickupReservation)
        .join(PickupPoint, PickupPoint.id == PickupReservation.pickup_point_id)
        .where(PickupReservation.pickup_code == code, PickupPoint.store_id.in_(store_ids))
    )
    if res is None:
        raise HTTPException(404, f"未找到自提核销码 {code} 对应的订单或预约记录")
    if res.status != "reserved":
        raise HTTPException(409, f"预约核销码 {code} 当前状态不可核销（{res.status}）")
    if res.expires_at is not None and res.expires_at <= datetime.now(timezone.utc):
        raise HTTPException(409, f"预约核销码 {code} 已超过自提截止时间，无法核销")
    point = db.get(PickupPoint, res.pickup_point_id)
    prod = db.get(Product, res.product_id)
    amount_str = f"{res.total_cents / 100:.2f}"
    return {
        "kind": "reservation",
        "reservation_id": str(res.id),
        "pickup_code": res.pickup_code,
        "status": res.status,
        "is_paid_online": False,
        "requires_offline_payment_confirm": True,
        "pickup_point_name": point.name if point else "本地自提点",
        "recipient_name": res.contact_name,
        "recipient_phone": mask_buyer_phone(res.contact_phone, allow_full=allow_full_phone),
        "total_amount": amount_str,
        "items_summary": f"{res.product_name_snapshot or (prod.name if prod else '预约商品')}×{res.quantity}",
        "ordered_total_qty": res.quantity,
        "refunded_total_qty": 0,
        "deliverable_total_qty": res.quantity,
        "expires_at": res.expires_at.isoformat() if res.expires_at else None,
        "payment_notice": f"该单为线下预约自提（未线上付款），请先现场收取 ¥{amount_str} 后再确认交付！",
    }


@router.post("/merchant/pickup/verify-code")
def merchant_verify_pickup_by_code(payload: MerchantScanPickupIn, db: Db, auth: MerchantAuth):
    """Step 2 of pickup verification: complete handoff; offline reservations REQUIRE confirm_offline_payment=True."""
    require_merchant_roles(auth, "owner", "verifier")
    caps = merchant_role_capabilities(auth.role)
    allow_full_phone = bool(caps["view_buyer_pii"])
    code = payload.pickup_code.strip().upper()
    store_ids = set(db.scalars(select(Store.id).where(Store.merchant_id == auth.merchant.id)).all())
    if not store_ids:
        raise HTTPException(404, "当前商家暂无门店")
    order = db.scalar(select(ConsumerOrder).where(ConsumerOrder.pickup_code == code).with_for_update())
    if order is not None:
        result = verify_order_pickup(
            db,
            order,
            actor_user_id=auth.user.id,
            restrict_store_ids=store_ids,
            mask_buyer_pii=not allow_full_phone,
        )
        db.commit()
        return result
    res = db.scalar(
        select(PickupReservation)
        .join(PickupPoint, PickupPoint.id == PickupReservation.pickup_point_id)
        .where(PickupReservation.pickup_code == code, PickupPoint.store_id.in_(store_ids))
        .with_for_update()
    )
    if res is None:
        raise HTTPException(404, f"未找到自提核销码 {code} 对应的订单或预约记录")
    if res.status != "reserved":
        raise HTTPException(409, f"预约核销码 {code} 当前状态不可核销（{res.status}）")
    if res.expires_at is not None and res.expires_at <= datetime.now(timezone.utc):
        raise HTTPException(409, f"预约核销码 {code} 已超过自提截止时间，无法核销")
    if not payload.confirm_offline_payment:
        raise HTTPException(
            409,
            f"该单为线下预约自提单（未线上付款），应收 ¥{res.total_cents / 100:.2f}，请先核对现场收款并二次确认后再完成核销",
        )
    point = db.get(PickupPoint, res.pickup_point_id)
    now = datetime.now(timezone.utc)
    res.status = "picked_up"
    res.picked_up_at = now
    db.commit()
    return {
        "kind": "reservation",
        "reservation_id": str(res.id),
        "pickup_code": res.pickup_code,
        "pickup_point_name": point.name if point else "本地自提点",
        "recipient_name": res.contact_name,
        "recipient_phone": mask_buyer_phone(res.contact_phone, allow_full=allow_full_phone),
        "total_amount": f"{res.total_cents / 100:.2f}",
        "verified_at": now.isoformat(),
        "completed_store_count": 1,
        "offline_payment_confirmed": True,
        "payment_notice": "该单为线下预约自提单（未线上付款），已确认现场收款并完成交付",
    }

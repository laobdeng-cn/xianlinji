"""Phase 6 P2 routes: Local pickup points & reservations, group procurement + card issuance, and simple referral leaderboard (no paid/tiered memberships)."""

from __future__ import annotations

import secrets
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.api.v1.routes.p1_retention import _generate_card_code, _serialize_card
from app.core.consumer_auth import get_current_consumer
from app.core.security import get_current_platform_admin
from app.db.session import get_db
from app.models.consumer_membership import ConsumerMembership, MemberInviteRedemption
from app.models.order import ConsumerOrder, MerchantOrder
from app.models.phase5_p1 import RedemptionCard
from app.models.phase6_p2 import GroupProcurementInquiry, PickupPoint, PickupReservation
from app.models.product import Product, ProductSpec
from app.models.store import Store
from app.models.user import User
from app.services.private_membership import ensure_personal_invite_code, require_private_member_access
from app.services.wallet_checkout import pickup_order_fulfillable_summary, verify_order_pickup

router = APIRouter(tags=["P2本地自提与内部集采"])
Db = Annotated[Session, Depends(get_db)]
Consumer = Annotated[User, Depends(get_current_consumer)]
Admin = Annotated[User, Depends(get_current_platform_admin)]

_PICKUP_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _today_cn() -> date:
    return (_utc_now() + timedelta(hours=8)).date()


def _yuan_str(cents: int) -> str:
    return f"{cents / 100:.2f}"


def _price_to_cents(val: Decimal | float | int) -> int:
    return int((Decimal(str(val)) * Decimal("100")).quantize(Decimal("1")))


def _mask_name(name: str | None) -> str:
    text = (name or "").strip()
    if not text:
        return "邻里成员"
    if len(text) == 1:
        return f"{text}*"
    return f"{text[0]}{'*' * min(2, len(text) - 1)}"


def _generate_pickup_code(db: Session) -> str:
    for _ in range(30):
        code = "ZT-" + "".join(secrets.choice(_PICKUP_ALPHABET) for _ in range(6))
        if (
            db.scalar(select(PickupReservation.id).where(PickupReservation.pickup_code == code)) is None
            and db.scalar(select(ConsumerOrder.id).where(ConsumerOrder.pickup_code == code)) is None
        ):
            return code
    raise HTTPException(500, "自提核销码生成冲突，请重试")


def _serialize_point(pt: PickupPoint, store: Store | None = None) -> dict:
    return {
        "id": str(pt.id),
        "store_id": str(pt.store_id),
        "store_name": store.name if store else "自戎贡耕本地合作农场",
        "name": pt.name,
        "district": pt.district,
        "address": pt.address,
        "pickup_hours": pt.pickup_hours,
        "contact_name": pt.contact_name,
        "contact_phone": pt.contact_phone,
        "note": pt.note,
        "sort_order": pt.sort_order,
        "is_active": pt.is_active,
        "created_at": pt.created_at,
    }


def _serialize_reservation(
    res: PickupReservation,
    point: PickupPoint | None = None,
    product: Product | None = None,
    *,
    now: datetime | None = None,
) -> dict:
    cover = None
    if product is not None:
        urls = product.image_urls
        cover = urls[0] if urls else product.image_url
    current = now if now is not None else _utc_now()
    effective_status = (
        "expired"
        if (res.status == "reserved" and res.expires_at is not None and res.expires_at <= current)
        else res.status
    )
    return {
        "id": str(res.id),
        "client_request_id": str(res.client_request_id) if res.client_request_id else None,
        "pickup_code": res.pickup_code,
        "pickup_point_id": str(res.pickup_point_id),
        "pickup_point_name": point.name if point else "本地自提点",
        "pickup_point_address": point.address if point else "",
        "pickup_hours": point.pickup_hours if point else "",
        "product_id": str(res.product_id),
        "product_spec_id": str(res.product_spec_id) if res.product_spec_id else None,
        "product_name": res.product_name_snapshot,
        "product_image": cover,
        "unit_price_yuan": _yuan_str(res.unit_price_cents),
        "quantity": res.quantity,
        "presale_reserved_qty": int(res.presale_reserved_qty or 0),
        "total_yuan": _yuan_str(res.total_cents),
        "pickup_date": res.pickup_date.isoformat(),
        "expires_at": res.expires_at,
        "contact_name": res.contact_name,
        "contact_phone": res.contact_phone,
        "note": res.note,
        "status": effective_status,
        "stock_release_status": res.stock_release_status or "not_needed",
        "picked_up_at": res.picked_up_at,
        "created_at": res.created_at,
    }


def _serialize_inquiry(row: GroupProcurementInquiry) -> dict:
    return {
        "id": str(row.id),
        "org_name": row.org_name,
        "contact_name": row.contact_name,
        "contact_phone": row.contact_phone,
        "product_id": str(row.product_id) if row.product_id else None,
        "product_name": row.product_name_snapshot,
        "expected_quantity": row.expected_quantity,
        "budget_note": row.budget_note,
        "delivery_mode": row.delivery_mode,
        "note": row.note,
        "status": row.status,
        "admin_reply": row.admin_reply,
        "issued_batch_name": row.issued_batch_name,
        "issued_card_count": row.issued_card_count,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


# ==============================================================================
# P2-1: Local Pickup Points & Reservations (本地定点自提与免运费预约)
# ==============================================================================

class PickupPointCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    store_id: UUID
    name: str = Field(min_length=1, max_length=100)
    district: str = Field(default="", max_length=64)
    address: str = Field(min_length=2, max_length=255)
    pickup_hours: str = Field(default="每周三、周六 17:30-19:30", max_length=120)
    contact_name: str = Field(default="", max_length=64)
    contact_phone: str = Field(default="", max_length=32)
    note: str = Field(default="", max_length=200)
    sort_order: int = Field(default=0, ge=0, le=1000)
    is_active: bool = True


class PickupPointPatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str | None = Field(default=None, min_length=1, max_length=100)
    district: str | None = Field(default=None, max_length=64)
    address: str | None = Field(default=None, min_length=2, max_length=255)
    pickup_hours: str | None = Field(default=None, max_length=120)
    contact_name: str | None = Field(default=None, max_length=64)
    contact_phone: str | None = Field(default=None, max_length=32)
    note: str | None = Field(default=None, max_length=200)
    sort_order: int | None = Field(default=None, ge=0, le=1000)
    is_active: bool | None = None


class PickupReservationCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    pickup_point_id: UUID
    product_id: UUID
    product_spec_id: UUID | None = None
    client_request_id: UUID | None = None
    quantity: int = Field(default=1, ge=1, le=50)
    pickup_date: date | None = None
    contact_name: str = Field(min_length=1, max_length=64)
    contact_phone: str = Field(min_length=7, max_length=32)
    note: str = Field(default="", max_length=200)


def _release_reservation_presale_quota(product: Product, res: PickupReservation) -> None:
    """Release ONLY the exact presale quota actually reserved when this reservation was created."""
    reserved_ps = int(res.presale_reserved_qty or 0)
    if reserved_ps > 0:
        product.presale_sold_count = max(0, int(product.presale_sold_count or 0) - reserved_ps)
        res.presale_reserved_qty = 0


def _restore_reservation_stock(db: Session, res: PickupReservation) -> tuple[Product | None, bool]:
    """Restore reserved inventory strictly back to the original SKU (or single-SKU product).

    Returns (product, restored_ok). Never guesses another SKU when a multi-spec product has no
    recorded product_spec_id; disabled SKUs recover ledger stock without inflating sellable stock.
    Only releases presale quota actually recorded in res.presale_reserved_qty.
    """
    product = db.scalar(select(Product).where(Product.id == res.product_id).with_for_update())
    if product is None:
        return None, False
    all_specs = db.scalars(
        select(ProductSpec)
        .where(ProductSpec.product_id == product.id)
        .order_by(ProductSpec.id)
        .with_for_update()
    ).all()
    if res.product_spec_id is not None:
        target_spec = next((s for s in all_specs if s.id == res.product_spec_id), None)
        if target_spec is None:
            _release_reservation_presale_quota(product, res)
            return product, False
        target_spec.stock_quantity += res.quantity
        product.stock_quantity = sum(max(0, s.stock_quantity) for s in all_specs if s.is_active)
        _release_reservation_presale_quota(product, res)
        return product, True
    if not all_specs:
        product.stock_quantity += res.quantity
        _release_reservation_presale_quota(product, res)
        return product, True
    if len(all_specs) == 1:
        all_specs[0].stock_quantity += res.quantity
        product.stock_quantity = max(0, all_specs[0].stock_quantity) if all_specs[0].is_active else 0
        _release_reservation_presale_quota(product, res)
        return product, True
    # Ambiguous legacy multi-spec reservation without product_spec_id: never guess an arbitrary SKU.
    _release_reservation_presale_quota(product, res)
    return product, False


def expire_overdue_pickup_reservations_detailed(
    db: Session,
    *,
    now: datetime | None = None,
    batch_size: int = 100,
    max_batches: int = 20,
) -> dict[str, int]:
    """Expire overdue reserved offline pickup reservations with cursor progression.

    Unrecoverable legacy multi-spec rows transition to status='expired' with
    stock_release_status='manual_review' so they NEVER clog the expiry queue while
    preserving an auditable platform reconciliation backlog.
    """
    current = now or _utc_now()
    stats = {"expired": 0, "released": 0, "manual_review": 0}
    cursor_exp: datetime | None = None
    cursor_id: UUID | None = None
    for _ in range(max(1, max_batches)):
        stmt = (
            select(PickupReservation)
            .where(
                PickupReservation.status == "reserved",
                PickupReservation.expires_at.is_not(None),
                PickupReservation.expires_at <= current,
            )
            .order_by(PickupReservation.expires_at, PickupReservation.id)
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        )
        if cursor_exp is not None and cursor_id is not None:
            stmt = stmt.where(
                (PickupReservation.expires_at > cursor_exp)
                | ((PickupReservation.expires_at == cursor_exp) & (PickupReservation.id > cursor_id))
            )
        rows = db.scalars(stmt).all()
        if not rows:
            break
        for res in rows:
            _prod, restored = _restore_reservation_stock(db, res)
            res.status = "expired"
            if restored:
                res.stock_release_status = "released"
                stats["released"] += 1
            else:
                res.stock_release_status = "manual_review"
                stats["manual_review"] += 1
            stats["expired"] += 1
            cursor_exp = res.expires_at
            cursor_id = res.id
        if len(rows) < batch_size:
            break
    return stats


def expire_overdue_pickup_reservations(db: Session, *, now: datetime | None = None, limit: int = 100) -> int:
    """Expire overdue reserved offline pickup reservations and return total expired count."""
    stats = expire_overdue_pickup_reservations_detailed(db, now=now, batch_size=limit, max_batches=1)
    return stats["expired"]


@router.get("/storefront/pickup-points")
def list_public_pickup_points(db: Db, response: Response):
    response.headers["Cache-Control"] = "no-store"
    rows = db.scalars(
        select(PickupPoint)
        .where(PickupPoint.is_active.is_(True))
        .order_by(PickupPoint.sort_order, PickupPoint.created_at.desc())
    ).all()
    store_ids = {r.store_id for r in rows}
    stores = {s.id: s for s in db.scalars(select(Store).where(Store.id.in_(store_ids))).all()} if store_ids else {}
    return {"items": [_serialize_point(r, stores.get(r.store_id)) for r in rows]}


@router.get("/consumer/pickup-reservations")
def list_my_pickup_reservations(
    db: Db,
    user: Consumer,
    response: Response,
    client_request_id: UUID | None = Query(default=None),
):
    response.headers["Cache-Control"] = "no-store"
    now = _utc_now()
    stmt = select(PickupReservation).where(PickupReservation.user_id == user.id)
    if client_request_id is not None:
        stmt = stmt.where(PickupReservation.client_request_id == client_request_id)
    rows = db.scalars(
        stmt.order_by(PickupReservation.created_at.desc(), PickupReservation.id.desc()).limit(30)
    ).all()
    point_ids = {r.pickup_point_id for r in rows}
    prod_ids = {r.product_id for r in rows}
    points = {p.id: p for p in db.scalars(select(PickupPoint).where(PickupPoint.id.in_(point_ids))).all()} if point_ids else {}
    prods = {p.id: p for p in db.scalars(select(Product).where(Product.id.in_(prod_ids))).all()} if prod_ids else {}
    return {"items": [_serialize_reservation(r, points.get(r.pickup_point_id), prods.get(r.product_id), now=now) for r in rows]}


@router.post("/consumer/pickup-reservations", status_code=201)
def create_pickup_reservation(payload: PickupReservationCreateIn, db: Db, user: Consumer):
    require_private_member_access(db, user, action_label="预约本地定点自提")
    today = _today_cn()
    target_date = payload.pickup_date or (today + timedelta(days=1))
    if payload.client_request_id is not None:
        db.scalar(select(User.id).where(User.id == user.id).with_for_update())
        existing = db.scalar(
            select(PickupReservation).where(
                PickupReservation.user_id == user.id,
                PickupReservation.client_request_id == payload.client_request_id,
            )
        )
        if existing is not None:
            spec_mismatch = (
                (payload.product_spec_id is not None and existing.product_spec_id != payload.product_spec_id)
                or (
                    payload.product_spec_id is None
                    and existing.product_spec_id is not None
                    and (
                        db.scalar(
                            select(func.count(ProductSpec.id)).where(
                                ProductSpec.product_id == existing.product_id,
                                ProductSpec.is_active.is_(True),
                            )
                        )
                        or 0
                    )
                    > 1
                )
            )
            if (
                existing.pickup_point_id != payload.pickup_point_id
                or existing.product_id != payload.product_id
                or spec_mismatch
                or existing.quantity != payload.quantity
                or existing.pickup_date != target_date
                or existing.contact_name != payload.contact_name
                or existing.contact_phone != payload.contact_phone
                or existing.note != payload.note
            ):
                raise HTTPException(409, "相同请求编号对应的自提预约参数不一致，请重新提交")
            return _serialize_reservation(
                existing, db.get(PickupPoint, existing.pickup_point_id), db.get(Product, existing.product_id)
            )
    point = db.scalar(select(PickupPoint).where(PickupPoint.id == payload.pickup_point_id, PickupPoint.is_active.is_(True)))
    if point is None:
        raise HTTPException(404, "自提点不存在或已暂停开放")

    product = db.scalar(select(Product).where(Product.id == payload.product_id).with_for_update())
    if product is None or product.deleted_at is not None or product.status != "on_sale" or product.review_status != "approved":
        raise HTTPException(404, "所选商品不存在或暂不可预约")
    if product.store_id != point.store_id:
        raise HTTPException(409, "所选商品不属于该自提点对应门店，请核对自提点")
    store = db.get(Store, product.store_id)
    if store is None or store.status != "active":
        raise HTTPException(409, "该商品所属门店暂未营业")
    active_specs = db.scalars(
        select(ProductSpec)
        .where(ProductSpec.product_id == product.id, ProductSpec.is_active.is_(True))
        .order_by(ProductSpec.id)
        .with_for_update()
    ).all()
    chosen_spec: ProductSpec | None = None
    if payload.product_spec_id is not None:
        chosen_spec = next((s for s in active_specs if s.id == payload.product_spec_id), None)
        if chosen_spec is None:
            raise HTTPException(404, "所选商品规格不存在或已停用")
    elif len(active_specs) > 1:
        raise HTTPException(409, f"多规格商品【{product.name}】请选择具体规格后再预约或下单自提")
    elif len(active_specs) == 1:
        chosen_spec = active_specs[0]

    avail_stock = chosen_spec.stock_quantity if chosen_spec is not None else product.stock_quantity
    if avail_stock < payload.quantity:
        raise HTTPException(409, f"商品当前剩余库存 {avail_stock} 份，不足以预约 {payload.quantity} 份")
    if product.is_presale and product.presale_limit is not None:
        presale_rem = max(0, int(product.presale_limit) - int(product.presale_sold_count or 0))
        if presale_rem < payload.quantity:
            raise HTTPException(409, f"预售商品【{product.name}】剩余限量 {presale_rem} 份，不足以预约 {payload.quantity} 份")

    if target_date < today:
        raise HTTPException(400, "自提日期不能早于今天")
    if target_date > today + timedelta(days=1):
        raise HTTPException(400, "线下自提预约最长保留 48 小时，请选择今明两日内的自提日期")

    if chosen_spec is not None:
        chosen_spec.stock_quantity -= payload.quantity
        product.stock_quantity = sum(max(0, s.stock_quantity) for s in active_specs)
        unit_cents = _price_to_cents(chosen_spec.price)
    else:
        product.stock_quantity -= payload.quantity
        unit_cents = _price_to_cents(product.price)
    presale_reserved = 0
    if product.is_presale and product.presale_limit is not None:
        product.presale_sold_count = int(product.presale_sold_count or 0) + payload.quantity
        presale_reserved = payload.quantity
    now = _utc_now()
    res = PickupReservation(
        user_id=user.id,
        pickup_point_id=point.id,
        product_id=product.id,
        product_spec_id=chosen_spec.id if chosen_spec is not None else None,
        product_name_snapshot=f"{product.name}（{chosen_spec.label}）" if chosen_spec is not None else product.name,
        unit_price_cents=unit_cents,
        quantity=payload.quantity,
        presale_reserved_qty=presale_reserved,
        total_cents=unit_cents * payload.quantity,
        pickup_code=_generate_pickup_code(db),
        pickup_date=target_date,
        expires_at=now + timedelta(hours=48),
        client_request_id=payload.client_request_id,
        contact_name=payload.contact_name,
        contact_phone=payload.contact_phone,
        note=payload.note,
        status="reserved",
        stock_release_status="not_needed",
    )
    db.add(res)
    db.commit()
    db.refresh(res)
    return _serialize_reservation(res, point, product)


@router.post("/consumer/pickup-reservations/{res_id}/cancel")
def cancel_pickup_reservation(res_id: UUID, db: Db, user: Consumer):
    res = db.scalar(
        select(PickupReservation)
        .where(PickupReservation.id == res_id, PickupReservation.user_id == user.id)
        .with_for_update()
    )
    if res is None:
        raise HTTPException(404, "自提预约记录不存在")
    if res.status != "reserved":
        raise HTTPException(409, "仅待自提状态的预约可取消")

    product, restored = _restore_reservation_stock(db, res)
    if not restored:
        res.status = "cancelled"
        res.stock_release_status = "manual_review"
        db.commit()
        db.refresh(res)
        return _serialize_reservation(res, db.get(PickupPoint, res.pickup_point_id), product)
    res.status = "cancelled"
    res.stock_release_status = "released"
    db.commit()
    db.refresh(res)
    return _serialize_reservation(res, db.get(PickupPoint, res.pickup_point_id), product)


@router.get("/platform/pickup-points")
def platform_list_pickup_points(db: Db, _admin: Admin):
    rows = db.scalars(select(PickupPoint).order_by(PickupPoint.sort_order, PickupPoint.created_at.desc())).all()
    store_ids = {r.store_id for r in rows}
    stores = {s.id: s for s in db.scalars(select(Store).where(Store.id.in_(store_ids))).all()} if store_ids else {}
    return {"items": [_serialize_point(r, stores.get(r.store_id)) for r in rows]}


@router.post("/platform/pickup-points", status_code=201)
def platform_create_pickup_point(payload: PickupPointCreateIn, db: Db, _admin: Admin):
    store = db.get(Store, payload.store_id)
    if store is None:
        raise HTTPException(404, "所属店铺不存在")
    row = PickupPoint(**payload.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return _serialize_point(row, store)


@router.patch("/platform/pickup-points/{point_id}")
def platform_patch_pickup_point(point_id: UUID, payload: PickupPointPatchIn, db: Db, _admin: Admin):
    row = db.scalar(select(PickupPoint).where(PickupPoint.id == point_id).with_for_update())
    if row is None:
        raise HTTPException(404, "自提点不存在")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(row, k, v)
    db.commit()
    db.refresh(row)
    return _serialize_point(row, db.get(Store, row.store_id))


@router.get("/platform/pickup-reservations")
def platform_list_pickup_reservations(
    db: Db,
    _admin: Admin,
    status: str | None = None,
    stock_release_status: str | None = None,
    q: str | None = Query(default=None, max_length=80),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    # Use ONE shared timestamp & effective-status expression across SQL filtering, total count,
    # and serialization so overdue-but-unexpired rows never appear under 'reserved' or vanish from 'expired'.
    now = _utc_now()
    filters = []
    if status == "expired":
        filters.append(
            or_(
                PickupReservation.status == "expired",
                and_(
                    PickupReservation.status == "reserved",
                    PickupReservation.expires_at.is_not(None),
                    PickupReservation.expires_at <= now,
                ),
            )
        )
    elif status == "reserved":
        filters.append(
            and_(
                PickupReservation.status == "reserved",
                or_(
                    PickupReservation.expires_at.is_(None),
                    PickupReservation.expires_at > now,
                ),
            )
        )
    elif status in ("picked_up", "cancelled"):
        filters.append(PickupReservation.status == status)
    if stock_release_status in ("not_needed", "released", "manual_review"):
        filters.append(PickupReservation.stock_release_status == stock_release_status)
    kw = (q or "").strip()
    if kw:
        like = f"%{kw}%"
        filters.append(
            or_(
                PickupReservation.pickup_code.ilike(like),
                PickupReservation.contact_name.ilike(like),
                PickupReservation.contact_phone.ilike(like),
                PickupReservation.product_name_snapshot.ilike(like),
            )
        )
    total = db.scalar(select(func.count(PickupReservation.id)).where(*filters)) or 0
    manual_review_count = db.scalar(
        select(func.count(PickupReservation.id)).where(PickupReservation.stock_release_status == "manual_review")
    ) or 0
    rows = db.scalars(
        select(PickupReservation)
        .where(*filters)
        .order_by(PickupReservation.created_at.desc(), PickupReservation.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    point_ids = {r.pickup_point_id for r in rows}
    prod_ids = {r.product_id for r in rows}
    points = {p.id: p for p in db.scalars(select(PickupPoint).where(PickupPoint.id.in_(point_ids))).all()} if point_ids else {}
    prods = {p.id: p for p in db.scalars(select(Product).where(Product.id.in_(prod_ids))).all()} if prod_ids else {}
    return {
        "items": [_serialize_reservation(r, points.get(r.pickup_point_id), prods.get(r.product_id), now=now) for r in rows],
        "total": int(total),
        "manual_review_count": int(manual_review_count),
        "limit": limit,
        "offset": offset,
    }


class StockReviewResolveIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    note: str = Field(default="", max_length=120)


@router.post("/platform/pickup-reservations/{res_id}/resolve-stock-review")
def platform_resolve_reservation_stock_review(
    res_id: UUID,
    db: Db,
    _admin: Admin,
    payload: StockReviewResolveIn | None = None,
):
    """Mark an expired/cancelled legacy reservation as stock-reconciled after manual inventory check."""
    res = db.scalar(select(PickupReservation).where(PickupReservation.id == res_id).with_for_update())
    if res is None:
        raise HTTPException(404, "自提预约记录不存在")
    if res.stock_release_status != "manual_review":
        raise HTTPException(409, "该预约记录当前不在待人工核库状态")
    res.stock_release_status = "released"
    note_text = (payload.note if payload is not None else "").strip()
    if note_text:
        res.note = (f"{res.note} | 核库：{note_text}" if res.note else f"核库：{note_text}")[:200]
    db.commit()
    db.refresh(res)
    return _serialize_reservation(res, db.get(PickupPoint, res.pickup_point_id), db.get(Product, res.product_id))


class PickupReservationVerifyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm_offline_payment: bool = False


class PickupCodePreviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    pickup_code: str = Field(min_length=4, max_length=24)


class PickupCodeVerifyIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    pickup_code: str = Field(min_length=4, max_length=24)
    confirm_offline_payment: bool = False


def _verify_offline_reservation_tx(
    db: Session,
    res: PickupReservation,
    *,
    confirm_offline_payment: bool,
) -> dict:
    """Canonical transaction guard for offline pickup reservation handoff (shared across platform entries)."""
    if res.status != "reserved":
        raise HTTPException(409, f"核销码 {res.pickup_code} 当前状态不可核销（{res.status}）")
    now = _utc_now()
    if res.expires_at is not None and res.expires_at <= now:
        raise HTTPException(409, f"核销码 {res.pickup_code} 已超过自提截止时间，无法核销")
    if not confirm_offline_payment:
        raise HTTPException(
            409,
            f"该单为线下预约自提单（未线上付款），应收 ¥{res.total_cents / 100:.2f}，请先核对现场收款并二次确认后再完成核销",
        )
    res.status = "picked_up"
    res.picked_up_at = now
    return {
        "kind": "reservation",
        "paid": False,
        "offline_payment_confirmed": True,
        "pickup_code": res.pickup_code,
        "total_amount": f"{res.total_cents / 100:.2f}",
        "payment_notice": "该单为线下预约自提单（未线上付款），已确认现场收款并完成交付",
        "reservation": _serialize_reservation(res, db.get(PickupPoint, res.pickup_point_id), db.get(Product, res.product_id)),
    }


@router.post("/platform/pickup-reservations/{res_id}/verify")
def platform_verify_pickup_reservation(
    res_id: UUID,
    db: Db,
    _admin: Admin,
    payload: PickupReservationVerifyIn | None = None,
):
    res = db.scalar(select(PickupReservation).where(PickupReservation.id == res_id).with_for_update())
    if res is None:
        raise HTTPException(404, "自提预约记录不存在")
    confirmed = bool(payload.confirm_offline_payment) if payload is not None else False
    _verify_offline_reservation_tx(db, res, confirm_offline_payment=confirmed)
    db.commit()
    db.refresh(res)
    return _serialize_reservation(res, db.get(PickupPoint, res.pickup_point_id), db.get(Product, res.product_id))


@router.post("/platform/pickup-preview-code")
def platform_preview_pickup_by_code(payload: PickupCodePreviewIn, db: Db, _admin: Admin):
    """Step 1 of platform pickup verification: inspect code without mutating status."""
    from app.models.order import OrderItem

    code = payload.pickup_code.upper()
    now = _utc_now()
    res = db.scalar(select(PickupReservation).where(PickupReservation.pickup_code == code))
    if res is not None:
        if res.status != "reserved":
            raise HTTPException(409, f"核销码 {code} 当前状态不可核销（{res.status}）")
        if res.expires_at is not None and res.expires_at <= now:
            raise HTTPException(409, f"核销码 {code} 已超过自提截止时间，无法核销")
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
            "recipient_phone": res.contact_phone,
            "total_amount": amount_str,
            "items_summary": f"{res.product_name_snapshot or (prod.name if prod else '预约商品')}×{res.quantity}",
            "expires_at": res.expires_at.isoformat() if res.expires_at else None,
            "payment_notice": f"该单为线下预约自提（未线上付款），请先现场收取 ¥{amount_str} 后再确认交付！",
        }

    order = db.scalar(select(ConsumerOrder).where(ConsumerOrder.pickup_code == code))
    if order is None:
        raise HTTPException(404, f"未找到自提核销码 {code} 对应的自提单或预约记录")
    if order.status != "paid":
        raise HTTPException(409, "该自提订单尚未完成付款，无法核销提货")
    if order.pickup_verified_at is not None:
        raise HTTPException(409, f"核销码 {code} 已完成提货核销，请勿重复核销")
    children = db.scalars(select(MerchantOrder).where(MerchantOrder.consumer_order_id == order.id)).all()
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
        "recipient_phone": order.recipient_phone,
        "total_amount": f"{order.total_amount:.2f}",
        "items_summary": fulfillable["items_summary"],
        "items_detail": fulfillable["items_detail"],
        "ordered_total_qty": fulfillable["ordered_total_qty"],
        "refunded_total_qty": fulfillable["refunded_total_qty"],
        "deliverable_total_qty": fulfillable["deliverable_total_qty"],
        "payment_notice": f"该单已完成线上实付，核对实际应交付商品规格与数量后可直接交付。{refund_hint}",
    }


@router.get("/platform/pickup-orders")
def platform_list_pickup_orders(db: Db, _admin: Admin):
    orders = db.scalars(
        select(ConsumerOrder)
        .where(ConsumerOrder.fulfillment_mode == "pickup")
        .order_by(ConsumerOrder.created_at.desc())
        .limit(100)
    ).all()
    order_ids = [o.id for o in orders]
    children_by_order: dict[UUID, list[MerchantOrder]] = {}
    if order_ids:
        for ch in db.scalars(select(MerchantOrder).where(MerchantOrder.consumer_order_id.in_(order_ids))).all():
            children_by_order.setdefault(ch.consumer_order_id, []).append(ch)
    items = []
    for o in orders:
        stores = [ch.store_name_snapshot for ch in children_by_order.get(o.id, [])]
        items.append({
            "id": str(o.id),
            "pickup_code": o.pickup_code or "",
            "status": o.status,
            "pickup_verified_at": o.pickup_verified_at,
            "pickup_point_name": o.pickup_point_name_snapshot or "本地自提点",
            "pickup_point_address": o.pickup_point_address_snapshot or "",
            "pickup_hours": o.pickup_hours_snapshot or "",
            "recipient_name": o.recipient_name,
            "recipient_phone": o.recipient_phone,
            "total_amount": str(o.total_amount),
            "wallet_applied_yuan": _yuan_str(int(o.wallet_applied_cents or 0)),
            "stores": stores,
            "created_at": o.created_at,
        })
    return {"items": items}


@router.post("/platform/pickup-verify-code")
def platform_verify_pickup_by_code(payload: PickupCodeVerifyIn, db: Db, admin: Admin):
    code = payload.pickup_code.upper()
    res = db.scalar(select(PickupReservation).where(PickupReservation.pickup_code == code).with_for_update())
    if res is not None:
        result = _verify_offline_reservation_tx(
            db,
            res,
            confirm_offline_payment=payload.confirm_offline_payment,
        )
        db.commit()
        db.refresh(res)
        result["reservation"] = _serialize_reservation(
            res, db.get(PickupPoint, res.pickup_point_id), db.get(Product, res.product_id)
        )
        return result

    order = db.scalar(select(ConsumerOrder).where(ConsumerOrder.pickup_code == code).with_for_update())
    if order is None:
        raise HTTPException(404, f"未找到自提核销码 {code} 对应的自提单或预约记录")
    result = verify_order_pickup(db, order, actor_user_id=admin.id)
    db.commit()
    return result


# ==============================================================================
# P2-2: Group / Corporate Welfare Procurement Inquiries + 1-Click Card Issuance
# ==============================================================================

class GroupInquiryCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    org_name: str = Field(min_length=2, max_length=120)
    contact_name: str = Field(min_length=1, max_length=64)
    contact_phone: str = Field(min_length=7, max_length=32)
    product_id: UUID | None = None
    expected_quantity: int = Field(default=20, ge=1, le=10000)
    budget_note: str = Field(default="", max_length=80)
    delivery_mode: Literal["cards", "pickup", "delivery"] = "cards"
    note: str = Field(default="", max_length=300)


class GroupInquiryPatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    status: Literal["pending", "quoted", "issued", "closed"] | None = None
    admin_reply: str | None = Field(default=None, max_length=300)


class GroupInquiryIssueCardsIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    product_id: UUID | None = None
    product_spec_id: UUID | None = None
    batch_name: str | None = Field(default=None, max_length=100)
    count: int = Field(default=5, ge=1, le=50)
    quantity: int = Field(default=1, ge=1, le=20)
    expires_days: int = Field(default=180, ge=7, le=1095)


@router.get("/consumer/group-inquiries")
def list_my_group_inquiries(db: Db, user: Consumer, response: Response):
    response.headers["Cache-Control"] = "no-store"
    rows = db.scalars(
        select(GroupProcurementInquiry)
        .where(GroupProcurementInquiry.user_id == user.id)
        .order_by(GroupProcurementInquiry.created_at.desc())
        .limit(30)
    ).all()
    return {"items": [_serialize_inquiry(r) for r in rows]}


@router.post("/consumer/group-inquiries", status_code=201)
def create_group_inquiry(payload: GroupInquiryCreateIn, db: Db, user: Consumer):
    prod_name = ""
    if payload.product_id is not None:
        prod = db.get(Product, payload.product_id)
        if prod is None:
            raise HTTPException(404, "所选意向商品不存在")
        prod_name = prod.name
    row = GroupProcurementInquiry(
        user_id=user.id,
        org_name=payload.org_name,
        contact_name=payload.contact_name,
        contact_phone=payload.contact_phone,
        product_id=payload.product_id,
        product_name_snapshot=prod_name,
        expected_quantity=payload.expected_quantity,
        budget_note=payload.budget_note,
        delivery_mode=payload.delivery_mode,
        note=payload.note,
        status="pending",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _serialize_inquiry(row)


@router.get("/platform/group-inquiries")
def platform_list_group_inquiries(db: Db, _admin: Admin):
    rows = db.scalars(
        select(GroupProcurementInquiry)
        .order_by(GroupProcurementInquiry.created_at.desc())
        .limit(100)
    ).all()
    return {"items": [_serialize_inquiry(r) for r in rows]}


@router.patch("/platform/group-inquiries/{inquiry_id}")
def platform_patch_group_inquiry(inquiry_id: UUID, payload: GroupInquiryPatchIn, db: Db, _admin: Admin):
    row = db.scalar(select(GroupProcurementInquiry).where(GroupProcurementInquiry.id == inquiry_id).with_for_update())
    if row is None:
        raise HTTPException(404, "集采需求单不存在")
    if row.status in ("issued", "closed"):
        raise HTTPException(409, "该集采需求单已发卡或已关闭，请勿重复生成提货卡")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(row, k, v)
    db.commit()
    db.refresh(row)
    return _serialize_inquiry(row)


@router.post("/platform/group-inquiries/{inquiry_id}/issue-cards", status_code=201)
def platform_issue_cards_for_inquiry(inquiry_id: UUID, payload: GroupInquiryIssueCardsIn, db: Db, _admin: Admin):
    row = db.scalar(select(GroupProcurementInquiry).where(GroupProcurementInquiry.id == inquiry_id).with_for_update())
    if row is None:
        raise HTTPException(404, "集采需求单不存在")
    if row.status in ("issued", "closed"):
        raise HTTPException(409, "该集采需求单已发卡或已关闭，请勿重复生成提货卡")

    target_prod_id = payload.product_id or row.product_id
    if target_prod_id is None:
        raise HTTPException(400, "请先指定要绑定的提货商品")

    product = db.get(Product, target_prod_id)
    if product is None:
        raise HTTPException(404, "所选商品不存在")

    spec_label = product.unit or "标准装"
    if payload.product_spec_id is not None:
        spec = db.scalar(select(ProductSpec).where(ProductSpec.id == payload.product_spec_id, ProductSpec.product_id == product.id))
        if spec is None:
            raise HTTPException(404, "商品规格不存在")
        spec_label = spec.label

    batch_name = (payload.batch_name or "").strip() or f"{row.org_name} · 集采电子提货卡"
    expires_at = _utc_now() + timedelta(days=payload.expires_days)
    created_cards: list[RedemptionCard] = []
    for _ in range(payload.count):
        card = RedemptionCard(
            batch_name=batch_name,
            card_code=_generate_card_code(db),
            store_id=product.store_id,
            product_id=product.id,
            product_spec_id=payload.product_spec_id,
            product_name=product.name,
            spec_label=spec_label,
            quantity=payload.quantity,
            status="unused",
            expires_at=expires_at,
        )
        db.add(card)
        db.flush()
        created_cards.append(card)

    row.status = "issued"
    row.issued_batch_name = batch_name
    row.issued_card_count += len(created_cards)
    if not row.admin_reply:
        row.admin_reply = f"已生成批次「{batch_name}」共 {len(created_cards)} 张电子提货卡"
    db.commit()
    db.refresh(row)

    store = db.get(Store, product.store_id)
    return {
        "inquiry": _serialize_inquiry(row),
        "cards": [_serialize_card(c, product, store) for c in created_cards],
    }


# ==============================================================================
# P2-3: Simple Internal Referral Leaderboard & Stats (无等级、纯按人数与成单统计)
# ==============================================================================

def _build_leaderboard(db: Session, *, masked: bool = True, limit: int = 10) -> list[dict]:
    rows = db.execute(
        select(
            MemberInviteRedemption.inviter_user_id,
            func.count(MemberInviteRedemption.id).label("invited_count"),
            func.coalesce(func.sum(MemberInviteRedemption.inviter_points_granted), 0).label("points_earned"),
        )
        .where(MemberInviteRedemption.inviter_user_id.is_not(None))
        .group_by(MemberInviteRedemption.inviter_user_id)
        .order_by(func.count(MemberInviteRedemption.id).desc(), func.sum(MemberInviteRedemption.inviter_points_granted).desc())
        .limit(limit)
    ).all()

    user_ids = [r.inviter_user_id for r in rows if r.inviter_user_id is not None]
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(user_ids))).all()} if user_ids else {}

    out = []
    for idx, r in enumerate(rows, start=1):
        u = users.get(r.inviter_user_id)
        raw_name = (u.nickname or u.email or "内部邻里") if u else "内部邻里"
        entry = {
            "rank": idx,
            "display_name": _mask_name(raw_name) if masked else raw_name,
            "invited_count": int(r.invited_count),
            "points_earned": int(r.points_earned),
        }
        if not masked:
            entry["user_id"] = str(r.inviter_user_id)
        out.append(entry)
    return out


@router.get("/consumer/referrals/summary")
def consumer_referral_summary(db: Db, user: Consumer, response: Response):
    response.headers["Cache-Control"] = "no-store"
    my_code = ensure_personal_invite_code(db, user.id)
    if my_code is not None:
        db.commit()

    redemptions = db.scalars(
        select(MemberInviteRedemption)
        .where(MemberInviteRedemption.inviter_user_id == user.id)
        .order_by(MemberInviteRedemption.created_at.desc())
        .limit(30)
    ).all()

    invitee_ids = [r.invitee_user_id for r in redemptions]
    invitees = {u.id: u for u in db.scalars(select(User).where(User.id.in_(invitee_ids))).all()} if invitee_ids else {}
    ordered_set: set[UUID] = set()
    if invitee_ids:
        ordered_rows = db.scalars(
            select(ConsumerOrder.user_id)
            .where(ConsumerOrder.user_id.in_(invitee_ids), ConsumerOrder.status == "paid")
            .distinct()
        ).all()
        ordered_set = set(ordered_rows)

    earned_points = sum(r.inviter_points_granted for r in redemptions)
    recent_list = []
    for r in redemptions:
        u = invitees.get(r.invitee_user_id)
        raw_name = (u.nickname or u.email or "内部邻里") if u else "内部邻里"
        recent_list.append({
            "invitee_name": _mask_name(raw_name),
            "has_ordered": r.invitee_user_id in ordered_set,
            "reward_points": r.inviter_points_granted,
            "joined_at": r.created_at,
        })

    return {
        "my_invite_code": my_code.code if my_code else None,
        "invited_total": len(redemptions),
        "ordered_friends_count": len(ordered_set),
        "earned_points": earned_points,
        "free_membership_note": "自戎贡耕采用本地内部免费邀请制，永久免会费、不设等级；每邀 1 位邻里开通即可获赠积分与无门槛礼券。",
        "recent_invitees": recent_list,
        "leaderboard": _build_leaderboard(db, masked=True, limit=10),
    }


@router.get("/platform/referrals/overview")
def platform_referral_overview(db: Db, _admin: Admin):
    total_active_members = int(
        db.scalar(select(func.count(ConsumerMembership.user_id)).where(ConsumerMembership.status == "active")) or 0
    )
    total_redemptions = int(db.scalar(select(func.count(MemberInviteRedemption.id))) or 0)
    member_referred_count = int(
        db.scalar(select(func.count(MemberInviteRedemption.id)).where(MemberInviteRedemption.inviter_user_id.is_not(None))) or 0
    )
    total_inviter_points = int(
        db.scalar(select(func.coalesce(func.sum(MemberInviteRedemption.inviter_points_granted), 0))) or 0
    )
    return {
        "total_active_members": total_active_members,
        "total_redemptions": total_redemptions,
        "member_referred_count": member_referred_count,
        "total_inviter_points": total_inviter_points,
        "leaderboard": _build_leaderboard(db, masked=False, limit=15),
    }

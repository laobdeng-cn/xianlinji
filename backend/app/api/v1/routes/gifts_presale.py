"""Phase 4 P0 routes: Social Gifting (送给好友) & Seasonal Solar-Term Pre-Sale Calendar."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.consumer_auth import get_current_consumer, get_optional_consumer
from app.db.session import get_db
from app.models.consumer_membership import ConsumerMembership
from app.models.phase4_growth import GiftOrder, PresaleReminder
from app.models.product import Product, ProductSpec
from app.models.store import Store
from app.models.user import User
from app.services.consumer_points import award_bonus_points, lock_wallet
from app.services.private_membership import (
    ensure_personal_invite_code,
    membership_status,
    require_private_member_access,
)

router = APIRouter(tags=["私域送礼与节气预售"])
Db = Annotated[Session, Depends(get_db)]
Consumer = Annotated[User, Depends(get_current_consumer)]
OptionalConsumer = Annotated[User | None, Depends(get_optional_consumer)]

_GIFT_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _money_to_cents(value: Decimal) -> int:
    return int((Decimal(value) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _generate_gift_code(db: Session) -> str:
    for _ in range(20):
        suffix = "".join(secrets.choice(_GIFT_ALPHABET) for _ in range(6))
        code = f"GIFT-{suffix}"
        if db.scalar(select(GiftOrder.id).where(GiftOrder.gift_code == code)) is None:
            return code
    raise HTTPException(500, "生成礼券编号失败，请重试")


def _sync_parent_stock(db: Session, product: Product) -> None:
    specs = db.scalars(select(ProductSpec).where(ProductSpec.product_id == product.id)).all()
    if specs:
        product.stock_quantity = sum(max(0, s.stock_quantity) for s in specs if s.is_active)


def _product_cover_url(product: Product | None) -> str | None:
    if product is None:
        return None
    urls = product.image_urls
    return urls[0] if urls else product.image_url


def _serialize_gift(
    gift: GiftOrder,
    product: Product | None,
    store: Store | None,
    *,
    viewer: User | None = None,
    viewer_is_member: bool = False,
) -> dict:
    now = _utc_now()
    effective_status = gift.status
    if effective_status == "pending_claim" and gift.expires_at <= now:
        effective_status = "expired"
    is_sender = bool(viewer and viewer.id == gift.sender_user_id)
    is_claimer = bool(viewer and gift.claimed_by_user_id and viewer.id == gift.claimed_by_user_id)
    data = {
        "id": str(gift.id),
        "gift_code": gift.gift_code,
        "status": effective_status,
        "sender_name": gift.sender_name,
        "product_id": str(gift.product_id),
        "product_spec_id": str(gift.product_spec_id) if gift.product_spec_id else None,
        "store_id": str(gift.store_id),
        "store_name": store.name if store else "自戎贡耕严选农场",
        "product_name": gift.product_name,
        "product_image": _product_cover_url(product),
        "spec_label": gift.spec_label,
        "unit": gift.unit,
        "quantity": gift.quantity,
        "unit_price": f"{gift.unit_price_cents / 100:.2f}",
        "total_amount": f"{gift.total_cents / 100:.2f}",
        "blessing_text": gift.blessing_text,
        "expires_at": gift.expires_at,
        "claimed_at": gift.claimed_at,
        "created_at": gift.created_at,
        "is_sender": is_sender,
        "is_claimer": is_claimer,
        "viewer_is_member": viewer_is_member,
        "grants_membership_on_claim": not viewer_is_member,
        "membership_auto_granted": gift.membership_auto_granted,
        "share_path": f"/pages/gift/claim?code={gift.gift_code}",
    }
    if is_sender or is_claimer:
        data["recipient_summary"] = (
            {
                "name": gift.recipient_name,
                "phone_masked": (
                    f"{gift.recipient_phone[:3]}****{gift.recipient_phone[-4:]}"
                    if gift.recipient_phone and len(gift.recipient_phone) >= 7
                    else gift.recipient_phone
                ),
                "region": " ".join(
                    p for p in (gift.recipient_province, gift.recipient_city, gift.recipient_district) if p
                ),
                "address_line": gift.recipient_address_line if is_claimer else None,
            }
            if gift.recipient_name
            else None
        )
    return data


class GiftCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    product_id: UUID
    product_spec_id: UUID | None = None
    quantity: int = Field(default=1, ge=1, le=20)
    blessing_text: str = Field(default="山野好味，与君同享", min_length=1, max_length=200)


class GiftClaimIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    recipient_name: str = Field(min_length=1, max_length=64)
    recipient_phone: str = Field(min_length=7, max_length=32)
    recipient_province: str = Field(min_length=1, max_length=64)
    recipient_city: str = Field(min_length=1, max_length=64)
    recipient_district: str = Field(default="", max_length=64)
    recipient_address_line: str = Field(min_length=2, max_length=255)


@router.post("/consumer/gifts", status_code=201)
def create_gift_order(payload: GiftCreateIn, db: Db, user: Consumer):
    if not get_settings().social_gift_enabled:
        raise HTTPException(503, "好友赠礼功能正在升级实付流程，暂未开放")
    require_private_member_access(db, user, action_label="发起赠礼")

    product = db.scalar(
        select(Product)
        .where(
            Product.id == payload.product_id,
            Product.deleted_at.is_(None),
            Product.status == "on_sale",
            Product.review_status == "approved",
        )
        .with_for_update()
    )
    if product is None:
        raise HTTPException(404, "商品不存在或暂未上架")

    store = db.get(Store, product.store_id)
    if store is None or store.status != "active":
        raise HTTPException(404, "商品所属店铺暂不可赠礼")

    spec: ProductSpec | None = None
    if payload.product_spec_id is not None:
        spec = db.scalar(
            select(ProductSpec)
            .where(
                ProductSpec.id == payload.product_spec_id,
                ProductSpec.product_id == product.id,
                ProductSpec.is_active.is_(True),
            )
            .with_for_update()
        )
        if spec is None:
            raise HTTPException(404, "所选商品规格不存在或已停用")
        if spec.stock_quantity < payload.quantity:
            raise HTTPException(409, f"所选规格库存不足（剩余 {spec.stock_quantity}）")
        spec.stock_quantity -= payload.quantity
        _sync_parent_stock(db, product)
        unit_price_cents = _money_to_cents(spec.price)
        spec_label = spec.label
        unit = spec.unit
    else:
        has_active_spec = db.scalar(
            select(ProductSpec.id).where(ProductSpec.product_id == product.id, ProductSpec.is_active.is_(True)).limit(1)
        )
        if has_active_spec is not None:
            raise HTTPException(409, f"请选择商品【{product.name}】的具体规格后再发起赠礼")
        if product.stock_quantity < payload.quantity:
            raise HTTPException(409, f"商品库存不足（剩余 {product.stock_quantity}）")
        product.stock_quantity -= payload.quantity
        unit_price_cents = _money_to_cents(product.price)
        spec_label = None
        unit = product.unit

    gift_presale_reserved = 0
    if product.is_presale:
        if product.presale_limit and (product.presale_sold_count + payload.quantity) > product.presale_limit:
            raise HTTPException(409, "节气预售限量份数已满")
        product.presale_sold_count += payload.quantity
        gift_presale_reserved = payload.quantity

    now = _utc_now()
    gift = GiftOrder(
        gift_code=_generate_gift_code(db),
        sender_user_id=user.id,
        sender_name=(user.nickname or "自戎贡耕挚友").strip()[:64],
        store_id=store.id,
        product_id=product.id,
        product_spec_id=spec.id if spec else None,
        product_name=product.name,
        spec_label=spec_label,
        unit=unit,
        quantity=payload.quantity,
        presale_reserved_qty=gift_presale_reserved,
        unit_price_cents=unit_price_cents,
        total_cents=unit_price_cents * payload.quantity,
        blessing_text=payload.blessing_text,
        status="pending_claim",
        expires_at=now + timedelta(days=7),
    )
    db.add(gift)
    db.commit()
    db.refresh(gift)
    return _serialize_gift(gift, product, store, viewer=user, viewer_is_member=True)


@router.get("/consumer/gifts/mine")
def list_my_gifts(db: Db, user: Consumer, response: Response):
    response.headers["Cache-Control"] = "no-store"
    sent_rows = db.scalars(
        select(GiftOrder)
        .where(GiftOrder.sender_user_id == user.id)
        .order_by(GiftOrder.created_at.desc())
        .limit(30)
    ).all()
    received_rows = db.scalars(
        select(GiftOrder)
        .where(GiftOrder.claimed_by_user_id == user.id)
        .order_by(GiftOrder.claimed_at.desc())
        .limit(30)
    ).all()
    all_rows = list(sent_rows) + list(received_rows)
    product_ids = {g.product_id for g in all_rows}
    store_ids = {g.store_id for g in all_rows}
    products = {p.id: p for p in db.scalars(select(Product).where(Product.id.in_(product_ids))).all()} if product_ids else {}
    stores = {s.id: s for s in db.scalars(select(Store).where(Store.id.in_(store_ids))).all()} if store_ids else {}
    is_mem = membership_status(db.get(ConsumerMembership, user.id)) == "active"
    return {
        "sent": [_serialize_gift(g, products.get(g.product_id), stores.get(g.store_id), viewer=user, viewer_is_member=is_mem) for g in sent_rows],
        "received": [_serialize_gift(g, products.get(g.product_id), stores.get(g.store_id), viewer=user, viewer_is_member=is_mem) for g in received_rows],
    }


@router.get("/gifts/{gift_code}")
def get_public_gift_card(gift_code: str, db: Db, response: Response, viewer: OptionalConsumer = None):
    response.headers["Cache-Control"] = "no-store"
    cleaned = gift_code.strip().upper()
    gift = db.scalar(select(GiftOrder).where(GiftOrder.gift_code == cleaned))
    if gift is None:
        raise HTTPException(404, "未找到该赠礼卡片，请核对链接是否正确")
    product = db.get(Product, gift.product_id)
    store = db.get(Store, gift.store_id)
    viewer_is_member = bool(viewer and membership_status(db.get(ConsumerMembership, viewer.id)) == "active")
    return _serialize_gift(gift, product, store, viewer=viewer, viewer_is_member=viewer_is_member)


@router.post("/consumer/gifts/{gift_code}/claim")
def claim_gift_order(gift_code: str, payload: GiftClaimIn, db: Db, user: Consumer):
    """Recipient fills shipping address to claim the gift. Also auto-activates private membership if not yet a member."""
    cleaned = gift_code.strip().upper()
    gift = db.scalar(select(GiftOrder).where(GiftOrder.gift_code == cleaned).with_for_update())
    if gift is None:
        raise HTTPException(404, "未找到该赠礼卡片")
    now = _utc_now()
    if gift.status == "claimed":
        raise HTTPException(409, "这份好礼已被领取啦")
    if gift.status == "cancelled":
        raise HTTPException(409, "送礼人已撤回这份礼盒")
    if gift.status != "pending_claim" or gift.expires_at <= now:
        if gift.status == "pending_claim":
            _restore_gift_inventory(db, gift)
        gift.status = "expired"
        db.commit()
        raise HTTPException(409, "该赠礼卡片已超过 7 天领取有效期")

    gift.status = "claimed"
    gift.claimed_by_user_id = user.id
    gift.claimed_at = now
    gift.recipient_name = payload.recipient_name
    gift.recipient_phone = payload.recipient_phone
    gift.recipient_province = payload.recipient_province
    gift.recipient_city = payload.recipient_city
    gift.recipient_district = payload.recipient_district
    gift.recipient_address_line = payload.recipient_address_line

    # Auto-grant private-domain membership to non-member recipients ("送礼即邀约"),
    # respecting the sender's invite_quota to prevent unbounded quota bypass.
    settings = get_settings()
    sender_mem = (
        db.scalar(select(ConsumerMembership).where(ConsumerMembership.user_id == gift.sender_user_id).with_for_update())
        if gift.sender_user_id != user.id
        else None
    )
    sender_has_quota = (
        sender_mem is not None
        and sender_mem.status == "active"
        and sender_mem.invites_used < sender_mem.invite_quota
    )
    mem = db.scalar(select(ConsumerMembership).where(ConsumerMembership.user_id == user.id).with_for_update())
    auto_granted = False
    if (
        gift.sender_user_id != user.id
        and (mem is None or membership_status(mem, now) not in ("active", "suspended"))
        and sender_has_quota
    ):
        term = timedelta(days=max(30, settings.consumer_membership_days))
        if mem is None:
            mem = ConsumerMembership(
                user_id=user.id,
                status="active",
                activated_at=now,
                expires_at=now + term,
                invited_by_user_id=gift.sender_user_id,
                invite_quota=settings.private_invite_default_quota,
                invites_used=0,
            )
            db.add(mem)
        else:
            mem.status = "active"
            mem.activated_at = now
            mem.expires_at = now + term
            if mem.invited_by_user_id is None:
                mem.invited_by_user_id = gift.sender_user_id
        if sender_mem is not None and sender_has_quota:
            sender_mem.invites_used += 1
        db.flush()
        ensure_personal_invite_code(db, user.id, now)
        if settings.consumer_points_enabled and settings.private_invite_welcome_points > 0:
            award_bonus_points(
                db,
                user.id,
                settings.private_invite_welcome_points,
                source_kind="invite_welcome",
                reference_id=gift.id,
                now=now,
            )
        auto_granted = True
        gift.membership_auto_granted = True

    db.commit()
    db.refresh(gift)
    product = db.get(Product, gift.product_id)
    store = db.get(Store, gift.store_id)
    result = _serialize_gift(gift, product, store, viewer=user, viewer_is_member=True)
    result["membership_auto_granted"] = auto_granted
    return result


def _restore_gift_inventory(db: Session, gift: GiftOrder) -> Product | None:
    """Atomically return reserved inventory and presale counter for a cancelled or expired gift."""
    product = db.scalar(select(Product).where(Product.id == gift.product_id).with_for_update())
    if product is not None:
        if gift.product_spec_id:
            spec = db.scalar(select(ProductSpec).where(ProductSpec.id == gift.product_spec_id).with_for_update())
            if spec is not None:
                spec.stock_quantity += gift.quantity
            _sync_parent_stock(db, product)
        else:
            product.stock_quantity += gift.quantity
        reserved_ps = int(gift.presale_reserved_qty or 0)
        if reserved_ps > 0:
            product.presale_sold_count = max(0, int(product.presale_sold_count or 0) - reserved_ps)
            gift.presale_reserved_qty = 0
    return product


@router.post("/consumer/gifts/{gift_code}/cancel")
def cancel_gift_order(gift_code: str, db: Db, user: Consumer):
    cleaned = gift_code.strip().upper()
    gift = db.scalar(select(GiftOrder).where(GiftOrder.gift_code == cleaned).with_for_update())
    if gift is None:
        raise HTTPException(404, "未找到该赠礼卡片")
    if gift.sender_user_id != user.id:
        raise HTTPException(403, "仅送礼人本人可撤回未领取的礼盒")
    if gift.status != "pending_claim":
        raise HTTPException(409, "当前状态不可撤回")

    product = _restore_gift_inventory(db, gift)

    gift.status = "cancelled"
    db.commit()
    db.refresh(gift)
    store = db.get(Store, gift.store_id)
    return _serialize_gift(gift, product, store, viewer=user, viewer_is_member=True)


# ------------------------------------------------------------------------------
# P0-3: Seasonal Solar-Term Pre-Sale Calendar & Harvest Reminders
# ------------------------------------------------------------------------------

@router.get("/storefront/presale-calendar")
def public_presale_calendar(db: Db, response: Response, viewer: OptionalConsumer = None):
    response.headers["Cache-Control"] = "no-store"
    rows = db.scalars(
        select(Product)
        .join(Store, Store.id == Product.store_id)
        .where(
            Product.is_presale.is_(True),
            Product.deleted_at.is_(None),
            Product.status == "on_sale",
            Product.review_status == "approved",
            Store.status == "active",
        )
        .order_by(Product.presale_ship_date.asc().nulls_last(), Product.created_at.desc())
        .limit(12)
    ).all()

    product_ids = [p.id for p in rows]
    store_ids = {p.store_id for p in rows}
    stores = {s.id: s for s in db.scalars(select(Store).where(Store.id.in_(store_ids))).all()} if store_ids else {}

    counts_map: dict[UUID, int] = {}
    if product_ids:
        for pid, cnt in db.execute(
            select(PresaleReminder.product_id, func.count(PresaleReminder.id))
            .where(PresaleReminder.product_id.in_(product_ids))
            .group_by(PresaleReminder.product_id)
        ):
            counts_map[pid] = int(cnt)

    reminded_ids: set[UUID] = set()
    if viewer is not None and product_ids:
        reminded_ids = set(
            db.scalars(
                select(PresaleReminder.product_id).where(
                    PresaleReminder.user_id == viewer.id,
                    PresaleReminder.product_id.in_(product_ids),
                )
            ).all()
        )

    items = []
    for p in rows:
        limit = p.presale_limit or max(p.stock_quantity + p.presale_sold_count, 50)
        sold = min(limit, max(0, p.presale_sold_count))
        pct = min(100, int(round((sold / limit) * 100))) if limit > 0 else 0
        items.append({
            "id": str(p.id),
            "store_id": str(p.store_id),
            "store_name": stores[p.store_id].name if p.store_id in stores else "",
            "name": p.name,
            "unit": p.unit,
            "price": f"{p.price:.2f}",
            "list_price": f"{p.list_price:.2f}" if p.list_price is not None else None,
            "origin_place": p.origin_place,
            "image_url": _product_cover_url(p),
            "stock_quantity": p.stock_quantity,
            "solar_term": p.solar_term or "时令鲜采",
            "presale_ship_date": p.presale_ship_date.isoformat() if p.presale_ship_date else None,
            "presale_limit": limit,
            "presale_sold_count": sold,
            "progress_percent": pct,
            "reminder_count": counts_map.get(p.id, 0),
            "reminded": p.id in reminded_ids,
        })
    return {"items": items}


@router.post("/consumer/presale/{product_id}/remind")
def subscribe_presale_reminder(product_id: UUID, db: Db, user: Consumer):
    product = db.scalar(
        select(Product).where(Product.id == product_id, Product.deleted_at.is_(None), Product.is_presale.is_(True))
    )
    if product is None:
        raise HTTPException(404, "节气预售商品不存在")
    existing = db.scalar(
        select(PresaleReminder).where(
            PresaleReminder.user_id == user.id,
            PresaleReminder.product_id == product.id,
        )
    )
    if existing is None:
        db.add(PresaleReminder(user_id=user.id, product_id=product.id))
        db.commit()
    total = int(
        db.scalar(select(func.count(PresaleReminder.id)).where(PresaleReminder.product_id == product.id)) or 0
    )
    return {"product_id": str(product.id), "reminded": True, "reminder_count": total}


@router.delete("/consumer/presale/{product_id}/remind")
def cancel_presale_reminder(product_id: UUID, db: Db, user: Consumer):
    existing = db.scalar(
        select(PresaleReminder).where(
            PresaleReminder.user_id == user.id,
            PresaleReminder.product_id == product_id,
        )
    )
    if existing is not None:
        db.delete(existing)
        db.commit()
    total = int(
        db.scalar(select(func.count(PresaleReminder.id)).where(PresaleReminder.product_id == product_id)) or 0
    )
    return {"product_id": str(product_id), "reminded": False, "reminder_count": total}

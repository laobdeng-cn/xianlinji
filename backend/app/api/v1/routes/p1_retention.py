"""Phase 5 P1 routes: Stored-value Wallet, Seasonal Subscriptions (周期购), and Corporate Redemption Cards (提货卡)."""

from __future__ import annotations

import os
import secrets
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.consumer_auth import get_current_consumer, get_optional_consumer
from app.core.security import get_current_platform_admin
from app.db.session import get_db
from app.models.consumer_membership import ConsumerMembership
from app.models.inventory_movement import InventoryMovement
from app.models.phase5_p1 import (
    ConsumerSubscription,
    ConsumerWalletAccount,
    ConsumerWalletLedger,
    RedemptionCard,
    StoredValueTier,
    SubscriptionPlan,
)
from app.models.product import Product, ProductSpec
from app.models.store import Store
from app.models.user import User
from app.services.consumer_points import award_bonus_points, lock_wallet
from app.services.private_membership import (
    ensure_personal_invite_code,
    membership_status,
    require_private_member_access,
)

router = APIRouter(tags=["P1储值周期购与提货卡"])
Db = Annotated[Session, Depends(get_db)]
Consumer = Annotated[User, Depends(get_current_consumer)]
OptionalConsumer = Annotated[User | None, Depends(get_optional_consumer)]
Admin = Annotated[User, Depends(get_current_platform_admin)]

_CARD_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _today_cn() -> date:
    return (_utc_now() + timedelta(hours=8)).date()


def _yuan_str(cents: int) -> str:
    return f"{cents / 100:.2f}"


def _get_or_create_wallet(db: Session, user_id: UUID, *, lock: bool = False) -> ConsumerWalletAccount:
    if lock:
        lock_wallet(db, user_id)
    db.execute(
        pg_insert(ConsumerWalletAccount)
        .values(user_id=user_id, balance_cents=0, principal_cents=0, bonus_cents=0)
        .on_conflict_do_nothing(index_elements=[ConsumerWalletAccount.user_id])
    )
    stmt = select(ConsumerWalletAccount).where(ConsumerWalletAccount.user_id == user_id)
    if lock:
        stmt = stmt.with_for_update()
    acct = db.scalar(stmt)
    assert acct is not None
    return acct


def _serialize_tier(t: StoredValueTier) -> dict:
    return {
        "id": str(t.id),
        "title": t.title,
        "pay_cents": t.pay_cents,
        "bonus_cents": t.bonus_cents,
        "pay_yuan": _yuan_str(t.pay_cents),
        "bonus_yuan": _yuan_str(t.bonus_cents),
        "total_yuan": _yuan_str(t.pay_cents + t.bonus_cents),
        "perk_note": t.perk_note,
        "sort_order": t.sort_order,
        "is_active": t.is_active,
    }


def _serialize_plan(p: SubscriptionPlan, store: Store | None = None) -> dict:
    per_cycle = p.price_cents // max(1, p.total_cycles)
    return {
        "id": str(p.id),
        "store_id": str(p.store_id),
        "store_name": store.name if store else "自戎贡耕严选农场",
        "product_id": str(p.product_id) if p.product_id else None,
        "title": p.title,
        "subtitle": p.subtitle,
        "cadence_days": p.cadence_days,
        "total_cycles": p.total_cycles,
        "price_cents": p.price_cents,
        "price_yuan": _yuan_str(p.price_cents),
        "per_cycle_yuan": _yuan_str(per_cycle),
        "unit_desc": p.unit_desc,
        "image_url": p.image_url,
        "sort_order": p.sort_order,
        "is_active": p.is_active,
    }


def _serialize_sub(s: ConsumerSubscription) -> dict:
    remaining = max(0, s.total_cycles - s.delivered_cycles)
    return {
        "id": str(s.id),
        "plan_id": str(s.plan_id),
        "plan_title": s.plan_title,
        "cadence_days": s.cadence_days,
        "total_cycles": s.total_cycles,
        "delivered_cycles": s.delivered_cycles,
        "remaining_cycles": remaining,
        "skipped_cycles": s.skipped_cycles,
        "paid_yuan": _yuan_str(s.paid_cents),
        "status": s.status,
        "next_delivery_date": s.next_delivery_date.isoformat(),
        "recipient_name": s.recipient_name,
        "recipient_phone": s.recipient_phone,
        "recipient_address": s.recipient_address,
        "created_at": s.created_at,
    }


def _serialize_card(
    c: RedemptionCard,
    product: Product | None = None,
    store: Store | None = None,
    *,
    viewer_is_member: bool = False,
    include_recipient: bool = True,
) -> dict:
    now = _utc_now()
    eff_status = c.status
    if eff_status == "unused" and c.expires_at <= now:
        eff_status = "expired"
    cover = None
    if product is not None:
        urls = product.image_urls
        cover = urls[0] if urls else product.image_url
    return {
        "id": str(c.id),
        "batch_name": c.batch_name,
        "card_code": c.card_code,
        "store_id": str(c.store_id),
        "store_name": store.name if store else "自戎贡耕严选农场",
        "product_id": str(c.product_id),
        "product_spec_id": str(c.product_spec_id) if c.product_spec_id else None,
        "product_name": c.product_name,
        "product_image": cover,
        "spec_label": c.spec_label,
        "quantity": c.quantity,
        "status": eff_status,
        "expires_at": c.expires_at,
        "redeemed_at": c.redeemed_at,
        "recipient_name": c.recipient_name if include_recipient else None,
        "recipient_address": c.recipient_address if include_recipient else None,
        "grants_membership_on_redeem": not viewer_is_member,
        "membership_auto_granted": c.membership_auto_granted,
        "created_at": c.created_at,
    }


# ==============================================================================
# P1-1: Stored-Value Wallet (储值卡与充值赠金)
# ==============================================================================

class TierCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=80)
    pay_cents: int = Field(gt=0, le=100_000_000)
    bonus_cents: int = Field(default=0, ge=0, le=50_000_000)
    perk_note: str = Field(default="", max_length=160)
    sort_order: int = Field(default=0, ge=0, le=1000)
    is_active: bool = True


class TierPatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str | None = Field(default=None, min_length=1, max_length=80)
    pay_cents: int | None = Field(default=None, gt=0, le=100_000_000)
    bonus_cents: int | None = Field(default=None, ge=0, le=50_000_000)
    perk_note: str | None = Field(default=None, max_length=160)
    sort_order: int | None = Field(default=None, ge=0, le=1000)
    is_active: bool | None = None


class WalletTopupIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tier_id: UUID


@router.get("/storefront/wallet-tiers")
def list_public_wallet_tiers(db: Db, response: Response):
    response.headers["Cache-Control"] = "no-store"
    rows = db.scalars(
        select(StoredValueTier)
        .where(StoredValueTier.is_active.is_(True))
        .order_by(StoredValueTier.sort_order, StoredValueTier.pay_cents)
    ).all()
    return {"items": [_serialize_tier(r) for r in rows]}


@router.get("/consumer/wallet")
def get_my_wallet(db: Db, user: Consumer, response: Response):
    response.headers["Cache-Control"] = "no-store"
    acct = db.get(ConsumerWalletAccount, user.id)
    ledger = db.scalars(
        select(ConsumerWalletLedger)
        .where(ConsumerWalletLedger.user_id == user.id)
        .order_by(ConsumerWalletLedger.created_at.desc())
        .limit(30)
    ).all()
    tiers = db.scalars(
        select(StoredValueTier)
        .where(StoredValueTier.is_active.is_(True))
        .order_by(StoredValueTier.sort_order, StoredValueTier.pay_cents)
    ).all()
    bal = acct.balance_cents if acct else 0
    prin = acct.principal_cents if acct else 0
    bon = acct.bonus_cents if acct else 0
    return {
        "balance_cents": bal,
        "principal_cents": prin,
        "bonus_cents": bon,
        "balance_yuan": _yuan_str(bal),
        "principal_yuan": _yuan_str(prin),
        "bonus_yuan": _yuan_str(bon),
        "tiers": [_serialize_tier(t) for t in tiers],
        "ledger": [
            {
                "id": str(row.id),
                "kind": row.kind,
                "delta_cents": row.delta_cents,
                "delta_yuan": _yuan_str(abs(row.delta_cents)),
                "sign": "+" if row.delta_cents >= 0 else "-",
                "balance_after_yuan": _yuan_str(row.balance_after_cents),
                "note": row.note,
                "created_at": row.created_at,
            }
            for row in ledger
        ],
    }


@router.post("/consumer/wallet/topup", status_code=201)
def consumer_wallet_topup(payload: WalletTopupIn, db: Db, user: Consumer):
    from app.core.config import is_wallet_demo_topup_allowed

    require_private_member_access(db, user, action_label="储值充值")
    settings = get_settings()
    if not is_wallet_demo_topup_allowed(settings):
        raise HTTPException(409, "正式环境已关闭免支付储值入账，请联系平台客服或通过微信支付充值")

    tier = db.scalar(select(StoredValueTier).where(StoredValueTier.id == payload.tier_id, StoredValueTier.is_active.is_(True)))
    if tier is None:
        raise HTTPException(404, "储值档位不存在或已下线")

    acct = _get_or_create_wallet(db, user.id, lock=True)
    acct.principal_cents += tier.pay_cents
    acct.balance_cents += tier.pay_cents
    db.add(
        ConsumerWalletLedger(
            user_id=user.id,
            kind="topup",
            delta_cents=tier.pay_cents,
            balance_after_cents=acct.balance_cents,
            reference_id=str(tier.id),
            note=f"储值充值 · {tier.title}",
        )
    )
    if tier.bonus_cents > 0:
        acct.bonus_cents += tier.bonus_cents
        acct.balance_cents += tier.bonus_cents
        db.add(
            ConsumerWalletLedger(
                user_id=user.id,
                kind="topup_bonus",
                delta_cents=tier.bonus_cents,
                balance_after_cents=acct.balance_cents,
                reference_id=str(tier.id),
                note=f"储值赠金 · {tier.title}",
            )
        )
    db.commit()
    return {
        "balance_cents": acct.balance_cents,
        "balance_yuan": _yuan_str(acct.balance_cents),
        "credited_yuan": _yuan_str(tier.pay_cents + tier.bonus_cents),
        "bonus_yuan": _yuan_str(tier.bonus_cents),
    }


@router.get("/platform/wallet/tiers")
def platform_list_tiers(db: Db, _admin: Admin):
    rows = db.scalars(select(StoredValueTier).order_by(StoredValueTier.sort_order, StoredValueTier.pay_cents)).all()
    return {"items": [_serialize_tier(r) for r in rows]}


@router.post("/platform/wallet/tiers", status_code=201)
def platform_create_tier(payload: TierCreateIn, db: Db, _admin: Admin):
    row = StoredValueTier(**payload.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return _serialize_tier(row)


@router.patch("/platform/wallet/tiers/{tier_id}")
def platform_patch_tier(tier_id: UUID, payload: TierPatchIn, db: Db, _admin: Admin):
    row = db.scalar(select(StoredValueTier).where(StoredValueTier.id == tier_id).with_for_update())
    if row is None:
        raise HTTPException(404, "储值档位不存在")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(row, k, v)
    db.commit()
    db.refresh(row)
    return _serialize_tier(row)


# ==============================================================================
# P1-2: Seasonal Subscription Plans (贡耕周期购)
# ==============================================================================

class SubPlanCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    store_id: UUID
    product_id: UUID | None = None
    title: str = Field(min_length=1, max_length=100)
    subtitle: str = Field(default="", max_length=180)
    cadence_days: int = Field(default=7, ge=1, le=90)
    total_cycles: int = Field(default=4, ge=1, le=52)
    price_cents: int = Field(gt=0, le=100_000_000)
    unit_desc: str = Field(default="", max_length=120)
    image_url: str | None = Field(default=None, max_length=500)
    sort_order: int = Field(default=0, ge=0, le=1000)
    is_active: bool = True


class SubPlanPatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str | None = Field(default=None, min_length=1, max_length=100)
    subtitle: str | None = Field(default=None, max_length=180)
    price_cents: int | None = Field(default=None, gt=0, le=100_000_000)
    is_active: bool | None = None


class SubscribeIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    plan_id: UUID
    client_request_id: UUID
    recipient_name: str = Field(min_length=1, max_length=64)
    recipient_phone: str = Field(min_length=7, max_length=32)
    recipient_address: str = Field(min_length=2, max_length=255)
    use_wallet: bool = True


@router.get("/storefront/subscription-plans")
def list_public_sub_plans(db: Db, response: Response):
    response.headers["Cache-Control"] = "no-store"
    rows = db.scalars(
        select(SubscriptionPlan)
        .where(SubscriptionPlan.is_active.is_(True))
        .order_by(SubscriptionPlan.sort_order, SubscriptionPlan.created_at.desc())
    ).all()
    store_ids = {p.store_id for p in rows}
    stores = {s.id: s for s in db.scalars(select(Store).where(Store.id.in_(store_ids))).all()} if store_ids else {}
    return {"items": [_serialize_plan(p, stores.get(p.store_id)) for p in rows]}


@router.get("/consumer/subscriptions")
def list_my_subscriptions(db: Db, user: Consumer, response: Response):
    response.headers["Cache-Control"] = "no-store"
    rows = db.scalars(
        select(ConsumerSubscription)
        .where(ConsumerSubscription.user_id == user.id)
        .order_by(ConsumerSubscription.created_at.desc())
        .limit(30)
    ).all()
    return {"items": [_serialize_sub(r) for r in rows]}


@router.post("/consumer/subscriptions", status_code=201)
def create_subscription(payload: SubscribeIn, db: Db, user: Consumer):
    require_private_member_access(db, user, action_label="开通周期购")
    if not get_settings().subscription_box_enabled:
        raise HTTPException(503, "周期购新订阅通道暂未开放，敬请期待；已有订阅可正常查询管理")
    if not payload.use_wallet:
        raise HTTPException(409, "周期购当前仅支持储值余额全额开通，请先充值储值钱包")
    plan = db.scalar(select(SubscriptionPlan).where(SubscriptionPlan.id == payload.plan_id, SubscriptionPlan.is_active.is_(True)))
    if plan is None:
        raise HTTPException(404, "周期购套餐不存在或已下线")

    acct = _get_or_create_wallet(db, user.id, lock=True)
    if payload.client_request_id is not None:
        existing_sub = db.scalar(
            select(ConsumerSubscription).where(
                ConsumerSubscription.user_id == user.id,
                ConsumerSubscription.client_request_id == payload.client_request_id,
            )
        )
        if existing_sub is not None:
            if (
                existing_sub.plan_id != payload.plan_id
                or existing_sub.recipient_name != payload.recipient_name
                or existing_sub.recipient_phone != payload.recipient_phone
                or existing_sub.recipient_address != payload.recipient_address
            ):
                raise HTTPException(409, "相同请求编号对应的周期购套餐或收货信息不一致")
            return _serialize_sub(existing_sub)
    if acct.balance_cents < plan.price_cents:
        raise HTTPException(
            409,
            f"储值余额不足（当前 ¥{_yuan_str(acct.balance_cents)}，套餐需 ¥{_yuan_str(plan.price_cents)}），请先充值",
        )
    acct.balance_cents -= plan.price_cents
    prin_deduct = min(acct.principal_cents, plan.price_cents)
    acct.principal_cents -= prin_deduct
    acct.bonus_cents = max(0, acct.bonus_cents - (plan.price_cents - prin_deduct))
    db.add(
        ConsumerWalletLedger(
            user_id=user.id,
            kind="consume",
            delta_cents=-plan.price_cents,
            balance_after_cents=acct.balance_cents,
            reference_id=str(plan.id),
            note=f"开通周期购 · {plan.title}",
        )
    )

    sub = ConsumerSubscription(
        client_request_id=payload.client_request_id,
        user_id=user.id,
        plan_id=plan.id,
        plan_title=plan.title,
        cadence_days=plan.cadence_days,
        total_cycles=plan.total_cycles,
        delivered_cycles=0,
        skipped_cycles=0,
        paid_cents=plan.price_cents,
        status="active",
        next_delivery_date=_today_cn() + timedelta(days=2),
        recipient_name=payload.recipient_name,
        recipient_phone=payload.recipient_phone,
        recipient_address=payload.recipient_address,
    )
    db.add(sub)
    db.commit()
    db.refresh(sub)
    return _serialize_sub(sub)


@router.post("/consumer/subscriptions/{sub_id}/skip")
def skip_subscription_cycle(sub_id: UUID, db: Db, user: Consumer):
    sub = db.scalar(
        select(ConsumerSubscription)
        .where(ConsumerSubscription.id == sub_id, ConsumerSubscription.user_id == user.id)
        .with_for_update()
    )
    if sub is None:
        raise HTTPException(404, "周期购记录不存在")
    if sub.status != "active":
        raise HTTPException(409, "仅配送中的周期购可顺延一期")
    sub.next_delivery_date = sub.next_delivery_date + timedelta(days=sub.cadence_days)
    sub.skipped_cycles += 1
    db.commit()
    db.refresh(sub)
    return _serialize_sub(sub)


@router.post("/consumer/subscriptions/{sub_id}/toggle-pause")
def toggle_pause_subscription(sub_id: UUID, db: Db, user: Consumer):
    sub = db.scalar(
        select(ConsumerSubscription)
        .where(ConsumerSubscription.id == sub_id, ConsumerSubscription.user_id == user.id)
        .with_for_update()
    )
    if sub is None:
        raise HTTPException(404, "周期购记录不存在")
    if sub.status == "active":
        sub.status = "paused"
    elif sub.status == "paused":
        sub.status = "active"
        if sub.next_delivery_date <= _today_cn():
            sub.next_delivery_date = _today_cn() + timedelta(days=2)
    else:
        raise HTTPException(409, "当前状态不可切换暂停/恢复")
    db.commit()
    db.refresh(sub)
    return _serialize_sub(sub)


@router.get("/platform/subscriptions/plans")
def platform_list_sub_plans(db: Db, _admin: Admin):
    rows = db.scalars(select(SubscriptionPlan).order_by(SubscriptionPlan.sort_order, SubscriptionPlan.created_at.desc())).all()
    store_ids = {p.store_id for p in rows}
    stores = {s.id: s for s in db.scalars(select(Store).where(Store.id.in_(store_ids))).all()} if store_ids else {}
    return {"items": [_serialize_plan(p, stores.get(p.store_id)) for p in rows]}


@router.post("/platform/subscriptions/plans", status_code=201)
def platform_create_sub_plan(payload: SubPlanCreateIn, db: Db, _admin: Admin):
    store = db.get(Store, payload.store_id)
    if store is None:
        raise HTTPException(404, "所属店铺不存在")
    row = SubscriptionPlan(**payload.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return _serialize_plan(row, store)


@router.patch("/platform/subscriptions/plans/{plan_id}")
def platform_patch_sub_plan(plan_id: UUID, payload: SubPlanPatchIn, db: Db, _admin: Admin):
    row = db.scalar(select(SubscriptionPlan).where(SubscriptionPlan.id == plan_id).with_for_update())
    if row is None:
        raise HTTPException(404, "周期购套餐不存在")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(row, k, v)
    db.commit()
    db.refresh(row)
    return _serialize_plan(row, db.get(Store, row.store_id))


# ==============================================================================
# P1-3: Corporate B2B2C Electronic Redemption Cards (企业电子提货卡)
# ==============================================================================

class BatchCardsIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    batch_name: str = Field(min_length=1, max_length=100)
    product_id: UUID
    product_spec_id: UUID | None = None
    quantity: int = Field(default=1, ge=1, le=20)
    count: int = Field(default=5, ge=1, le=50)
    expires_days: int = Field(default=180, ge=7, le=1095)


class RedeemCardIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    recipient_name: str = Field(min_length=1, max_length=64)
    recipient_phone: str = Field(min_length=7, max_length=32)
    recipient_address: str = Field(min_length=4, max_length=255)


def _generate_card_code(db: Session) -> str:
    for _ in range(30):
        suffix = "".join(secrets.choice(_CARD_ALPHABET) for _ in range(6))
        code = f"CARD-{suffix}"
        if db.scalar(select(RedemptionCard.id).where(RedemptionCard.card_code == code)) is None:
            return code
    raise HTTPException(500, "生成提货卡编号失败")


@router.get("/platform/redemption-cards")
def platform_list_redemption_cards(db: Db, _admin: Admin):
    rows = db.scalars(select(RedemptionCard).order_by(RedemptionCard.created_at.desc()).limit(100)).all()
    pids = {r.product_id for r in rows}
    sids = {r.store_id for r in rows}
    products = {p.id: p for p in db.scalars(select(Product).where(Product.id.in_(pids))).all()} if pids else {}
    stores = {s.id: s for s in db.scalars(select(Store).where(Store.id.in_(sids))).all()} if sids else {}
    unused = sum(1 for r in rows if r.status == "unused")
    redeemed = sum(1 for r in rows if r.status == "redeemed")
    return {
        "summary": {"total": len(rows), "unused": unused, "redeemed": redeemed},
        "items": [_serialize_card(r, products.get(r.product_id), stores.get(r.store_id)) for r in rows],
    }


@router.post("/platform/redemption-cards/batch", status_code=201)
def platform_batch_generate_cards(payload: BatchCardsIn, db: Db, admin: Admin):
    product = db.scalar(select(Product).where(Product.id == payload.product_id, Product.deleted_at.is_(None)))
    if product is None:
        raise HTTPException(404, "商品不存在")
    active_specs = db.scalars(
        select(ProductSpec).where(ProductSpec.product_id == product.id, ProductSpec.is_active.is_(True))
    ).all()
    spec: ProductSpec | None = None
    if payload.product_spec_id is not None:
        spec = next((s for s in active_specs if s.id == payload.product_spec_id), None)
        if spec is None:
            raise HTTPException(404, "所选商品规格不存在或已停用")
    elif active_specs:
        raise HTTPException(409, "该商品已启用多规格，生成提货卡时必须选择具体规格")

    expires_at = _utc_now() + timedelta(days=payload.expires_days)
    created: list[RedemptionCard] = []
    for _ in range(payload.count):
        card = RedemptionCard(
            batch_name=payload.batch_name,
            card_code=_generate_card_code(db),
            store_id=product.store_id,
            product_id=product.id,
            product_spec_id=spec.id if spec else None,
            product_name=product.name,
            spec_label=spec.label if spec else product.unit,
            quantity=payload.quantity,
            status="unused",
            expires_at=expires_at,
            created_by_user_id=admin.id,
        )
        db.add(card)
        db.flush()
        created.append(card)
    db.commit()
    store = db.get(Store, product.store_id)
    return {"items": [_serialize_card(c, product, store) for c in created]}


@router.post("/platform/redemption-cards/{card_id}/void")
def platform_void_card(card_id: UUID, db: Db, _admin: Admin):
    card = db.scalar(select(RedemptionCard).where(RedemptionCard.id == card_id).with_for_update())
    if card is None:
        raise HTTPException(404, "提货卡不存在")
    if card.status != "unused":
        raise HTTPException(409, "仅未兑换的提货卡可作废")
    card.status = "voided"
    db.commit()
    db.refresh(card)
    return _serialize_card(card, db.get(Product, card.product_id), db.get(Store, card.store_id))


@router.get("/redemption-cards/{card_code}")
def preview_redemption_card(card_code: str, db: Db, response: Response, viewer: OptionalConsumer = None):
    response.headers["Cache-Control"] = "no-store"
    cleaned = card_code.strip().upper()
    card = db.scalar(select(RedemptionCard).where(RedemptionCard.card_code == cleaned))
    if card is None:
        raise HTTPException(404, "提货卡编号不存在，请核对后重试")
    is_mem = bool(viewer and membership_status(db.get(ConsumerMembership, viewer.id)) == "active")
    is_owner = bool(viewer and (viewer.is_platform_admin or (card.redeemed_by_user_id and viewer.id == card.redeemed_by_user_id)))
    return _serialize_card(
        card, db.get(Product, card.product_id), db.get(Store, card.store_id),
        viewer_is_member=is_mem, include_recipient=is_owner,
    )


@router.post("/consumer/redemption-cards/{card_code}/redeem")
def redeem_corporate_card(card_code: str, payload: RedeemCardIn, db: Db, user: Consumer):
    """B2B2C corporate card redemption: 0-yuan address fill + atomic stock deduction + auto private membership."""
    cleaned = card_code.strip().upper()
    card = db.scalar(select(RedemptionCard).where(RedemptionCard.card_code == cleaned).with_for_update())
    if card is None:
        raise HTTPException(404, "提货卡编号不存在")
    now = _utc_now()
    if card.status == "redeemed":
        raise HTTPException(409, "该提货卡已被兑换")
    if card.status == "voided":
        raise HTTPException(409, "该提货卡已作废")
    if card.expires_at <= now:
        raise HTTPException(409, "该提货卡已过期")

    product = db.scalar(select(Product).where(Product.id == card.product_id).with_for_update())
    if product is None or product.deleted_at is not None:
        raise HTTPException(409, "提货卡绑定商品已下架或不存在，请联系平台客服处理")
    qty_before = product.stock_quantity
    active_specs = db.scalars(
        select(ProductSpec)
        .where(ProductSpec.product_id == product.id, ProductSpec.is_active.is_(True))
        .order_by(ProductSpec.id)
        .with_for_update()
    ).all()
    if product.is_presale and product.presale_limit is not None:
        presale_rem = max(0, int(product.presale_limit) - int(product.presale_sold_count or 0))
        if presale_rem < card.quantity:
            raise HTTPException(409, "当前预售礼盒剩余配额不足，请联系平台客服优先调货")
    if card.product_spec_id:
        spec = next((s for s in active_specs if s.id == card.product_spec_id), None)
        if spec is None:
            raise HTTPException(409, "提货卡绑定商品规格已停用，请联系平台客服处理")
        if spec.stock_quantity < card.quantity:
            raise HTTPException(409, "当前礼盒库存暂时不足，请联系平台客服优先调货")
        spec.stock_quantity -= card.quantity
        product.stock_quantity = sum(max(0, s.stock_quantity) for s in active_specs)
    elif active_specs:
        if len(active_specs) == 1:
            sole_spec = active_specs[0]
            if sole_spec.stock_quantity < card.quantity:
                raise HTTPException(409, "当前礼盒库存暂时不足，请联系平台客服优先调货")
            sole_spec.stock_quantity -= card.quantity
            product.stock_quantity = max(0, sole_spec.stock_quantity)
        else:
            raise HTTPException(409, "该提货卡未绑定具体多规格 SKU，请联系平台客服核对后兑换")
    else:
        if product.stock_quantity < card.quantity:
            raise HTTPException(409, "当前礼盒库存暂时不足，请联系平台客服优先调货")
        product.stock_quantity -= card.quantity
    if product.is_presale and product.presale_limit is not None:
        product.presale_sold_count = int(product.presale_sold_count or 0) + card.quantity
        card.presale_reserved_qty = card.quantity
    db.add(
        InventoryMovement(
            product_id=product.id,
            actor_user_id=user.id,
            request_id=uuid.uuid4(),
            delta=-card.quantity,
            quantity_before=qty_before,
            quantity_after=product.stock_quantity,
            reason=f"提货卡兑换 {card.card_code}",
        )
    )

    card.status = "redeemed"
    card.redeemed_by_user_id = user.id
    card.redeemed_at = now
    card.recipient_name = payload.recipient_name
    card.recipient_phone = payload.recipient_phone
    card.recipient_address = payload.recipient_address

    settings = get_settings()
    mem = db.scalar(select(ConsumerMembership).where(ConsumerMembership.user_id == user.id).with_for_update())
    auto_granted = False
    if mem is None or membership_status(mem, now) not in ("active", "suspended"):
        term = timedelta(days=max(30, settings.consumer_membership_days))
        if mem is None:
            mem = ConsumerMembership(
                user_id=user.id,
                status="active",
                activated_at=now,
                expires_at=now + term,
                invite_quota=settings.private_invite_default_quota,
                invites_used=0,
            )
            db.add(mem)
        else:
            mem.status = "active"
            mem.activated_at = now
            mem.expires_at = now + term
        db.flush()
        ensure_personal_invite_code(db, user.id, now)
        if settings.private_invite_welcome_points > 0:
            award_bonus_points(
                db,
                user.id,
                settings.private_invite_welcome_points,
                source_kind="invite_welcome",
                reference_id=card.id,
                now=now,
            )
        auto_granted = True
        card.membership_auto_granted = True

    db.commit()
    db.refresh(card)
    out = _serialize_card(card, product, db.get(Store, card.store_id), viewer_is_member=True)
    out["membership_auto_granted"] = auto_granted
    return out

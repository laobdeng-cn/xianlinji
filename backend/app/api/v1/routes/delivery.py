"""Store-scoped local delivery configuration."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import MerchantIdentity, get_current_merchant, require_merchant_roles
from app.db.session import get_db
from app.models.delivery import DeliveryRule, DeliverySlot
from app.models.store import Store
from app.schemas.delivery import DeliveryRuleIn, DeliverySlotIn, DeliverySlotOut, DeliverySlotPatch, MerchantDeliveryOut
from app.services.delivery import ORDER_HOLD, slot_bookings, store_slots, utc_now

router = APIRouter(prefix="/merchant/stores", tags=["本地配送"])
Db = Annotated[Session, Depends(get_db)]
Auth = Annotated[MerchantIdentity, Depends(get_current_merchant)]


def require_store(db: Session, auth: MerchantIdentity, store_id: UUID, *, lock: bool = False) -> None:
    statement = select(Store.id).where(Store.id == store_id, Store.merchant_id == auth.merchant.id)
    if lock:
        statement = statement.with_for_update()
    if db.scalar(statement) is None:
        raise HTTPException(404, "店铺不存在")


def slot_output(db: Session, slot: DeliverySlot) -> DeliverySlotOut:
    bookings = slot_bookings(slot.store_id)
    booked = db.scalar(select(func.coalesce(bookings.c.booked, 0)).where(bookings.c.id == slot.id)) or 0
    return DeliverySlotOut(id=slot.id, starts_at=slot.starts_at, ends_at=slot.ends_at,
                           capacity=slot.capacity, enabled=slot.enabled, booked=booked)


@router.get("/{store_id}/delivery", response_model=MerchantDeliveryOut)
def get_delivery(store_id: UUID, db: Db, auth: Auth):
    require_store(db, auth, store_id)
    rule = db.get(DeliveryRule, store_id)
    return MerchantDeliveryOut(
        rule=DeliveryRuleIn.model_validate(rule, from_attributes=True) if rule else None,
        slots=store_slots(db, store_id, after=utc_now()),
    )


@router.put("/{store_id}/delivery", response_model=DeliveryRuleIn)
def save_delivery(store_id: UUID, payload: DeliveryRuleIn, db: Db, auth: Auth):
    require_merchant_roles(auth, "owner")
    require_store(db, auth, store_id, lock=True)
    rule = db.get(DeliveryRule, store_id)
    if rule is None:
        rule = DeliveryRule(store_id=store_id)
        db.add(rule)
    for name, value in payload.model_dump().items():
        setattr(rule, name, value)
    db.commit()
    return payload


@router.post("/{store_id}/delivery/slots", response_model=DeliverySlotOut, status_code=201)
def add_slot(store_id: UUID, payload: DeliverySlotIn, db: Db, auth: Auth):
    require_merchant_roles(auth, "owner")
    require_store(db, auth, store_id, lock=True)
    if db.get(DeliveryRule, store_id) is None:
        raise HTTPException(409, "请先保存配送规则")
    if payload.starts_at < utc_now() + ORDER_HOLD:
        raise HTTPException(422, "时段至少在 15 分钟后开始")
    overlaps = select(DeliverySlot.id).where(DeliverySlot.store_id == store_id,
        DeliverySlot.starts_at < payload.ends_at, DeliverySlot.ends_at > payload.starts_at).limit(1)
    if db.scalar(overlaps) is not None:
        raise HTTPException(409, "该配送时段与已有时段重叠")
    slot = DeliverySlot(store_id=store_id, enabled=True, **payload.model_dump())
    db.add(slot)
    db.commit()
    return slot_output(db, slot)


@router.patch("/{store_id}/delivery/slots/{slot_id}", response_model=DeliverySlotOut)
def update_slot(store_id: UUID, slot_id: UUID, payload: DeliverySlotPatch, db: Db, auth: Auth):
    require_merchant_roles(auth, "owner")
    require_store(db, auth, store_id, lock=True)
    slot = db.scalar(select(DeliverySlot).where(DeliverySlot.id == slot_id, DeliverySlot.store_id == store_id))
    if slot is None:
        raise HTTPException(404, "配送时段不存在")
    if payload.enabled and slot.starts_at < utc_now() + ORDER_HOLD:
        raise HTTPException(409, "该时段已过接单时间")
    slot.enabled = payload.enabled
    db.commit()
    return slot_output(db, slot)

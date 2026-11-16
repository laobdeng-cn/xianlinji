"""Merchant-order visibility and fulfillment, protected by shop ownership and paid state."""
import uuid
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import MerchantIdentity, get_current_merchant
from app.db.session import get_db
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.logistics import LogisticsEvent
from app.models.after_sales import AfterSaleRequest
from app.services.order_followup import logistics_history, after_sale_for_child
from app.models.store import Store

router = APIRouter(prefix="/merchant/orders", tags=["商家订单"])
Db = Annotated[Session, Depends(get_db)]
Auth = Annotated[MerchantIdentity, Depends(get_current_merchant)]


class ShipmentIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    carrier: str = Field(min_length=2, max_length=80)
    tracking_number: str = Field(min_length=4, max_length=100, pattern=r"^[A-Za-z0-9-]{4,100}$")


def authorized_order(db: Session, identity: MerchantIdentity, order_id: uuid.UUID) -> MerchantOrder:
    child = db.scalar(select(MerchantOrder).join(
        Store, MerchantOrder.store_id == Store.id,
    ).where(MerchantOrder.id == order_id, Store.merchant_id == identity.merchant.id))
    if child is None:
        raise HTTPException(404, "订单不存在")
    return child


def detail(db: Session, row: MerchantOrder):
    lines = db.scalars(select(OrderItem).where(OrderItem.merchant_order_id == row.id)).all()
    parent = db.get(ConsumerOrder, row.consumer_order_id)
    paid = parent is not None and parent.status == "paid"
    return {
        "id": row.id, "consumer_order_id": row.consumer_order_id,
        "store_id": row.store_id, "store_name": row.store_name_snapshot,
        "status": row.status, "subtotal_amount": row.subtotal_amount,
        "created_at": row.created_at,
        "shipping_carrier": row.shipping_carrier, "shipping_tracking": row.shipping_tracking,
        "shipped_at": row.shipped_at, "completed_at": row.completed_at,
        "logistics": logistics_history(db, row.id), "after_sale": after_sale_for_child(db, row.id),
        "recipient": ({
            "name": parent.recipient_name, "phone": parent.recipient_phone,
            "address": " ".join([parent.province,parent.city,parent.district,parent.address_detail]),
            "buyer_note": parent.buyer_note,
        } if paid else None),
        "items": [{"product_id": item.product_id, "name": item.product_name_snapshot,
                   "quantity": item.quantity, "unit": item.unit_snapshot,
                   "unit_price": item.unit_price, "line_total": item.line_total} for item in lines],
    }


@router.get("")
def list_orders(db: Db, auth: Auth, limit: int = Query(default=20, ge=1, le=100), offset: int = Query(default=0, ge=0)):
    query = select(MerchantOrder).join(Store, MerchantOrder.store_id == Store.id).where(
        Store.merchant_id == auth.merchant.id,
    )
    rows = db.scalars(query.order_by(MerchantOrder.created_at.desc(), MerchantOrder.id.desc()).offset(offset).limit(limit)).all()
    total = db.scalar(select(func.count(MerchantOrder.id)).join(Store, MerchantOrder.store_id == Store.id).where(
        Store.merchant_id == auth.merchant.id,
    )) or 0
    return {"items": [detail(db, row) for row in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/{merchant_order_id}")
def get_order(merchant_order_id: uuid.UUID, db: Db, auth: Auth):
    return detail(db, authorized_order(db, auth, merchant_order_id))


@router.post("/{merchant_order_id}/ship")
def ship_order(merchant_order_id: uuid.UUID, payload: ShipmentIn, db: Db, auth: Auth):
    visible = authorized_order(db, auth, merchant_order_id)
    # Always lock parent before child; callback also locks parent first.
    parent = db.scalar(select(ConsumerOrder).where(ConsumerOrder.id == visible.consumer_order_id).with_for_update())
    row = db.scalar(select(MerchantOrder).where(MerchantOrder.id == merchant_order_id).with_for_update())
    if parent is None or row is None or parent.status != "paid":
        raise HTTPException(409, "订单未验证支付成功，禁止发货")
    if row.status == "shipped" and row.shipping_carrier == payload.carrier and row.shipping_tracking == payload.tracking_number:
        return detail(db, row)
    if row.status != "awaiting_fulfillment":
        raise HTTPException(409, "当前订单状态不可发货或已使用其他运单发货")
    if db.scalar(select(AfterSaleRequest.id).where(
        AfterSaleRequest.merchant_order_id == row.id,
        AfterSaleRequest.status.in_(("requested", "approved_pending_refund")),
    )):
        raise HTTPException(409, "该订单存在待处理或已同意的售后申请，暂不可发货")
    row.status = "shipped"
    row.shipping_carrier = payload.carrier
    row.shipping_tracking = payload.tracking_number
    row.shipped_at = datetime.now(timezone.utc)
    db.add(LogisticsEvent(merchant_order_id=row.id, actor_user_id=auth.user.id,
        event_type="shipped", description="商家已交付承运人，物流单号由商家录入"))
    db.commit()
    return detail(db, row)

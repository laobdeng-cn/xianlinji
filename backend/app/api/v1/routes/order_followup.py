"""Scoped logistics, after-sales request and merchant review routes."""
import uuid
from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.consumer_auth import get_current_consumer
from app.core.security import MerchantIdentity, get_current_merchant
from app.db.session import get_db
from app.models.after_sales import AfterSaleEvent, AfterSaleRequest
from app.models.logistics import LogisticsEvent
from app.models.order import ConsumerOrder, MerchantOrder
from app.models.store import Store
from app.models.user import User
from app.services.order_followup import after_sale_for_child, after_sale_snapshot, logistics_history

consumer_router = APIRouter(prefix="/consumer", tags=["消费者售后与物流"])
merchant_router = APIRouter(prefix="/merchant", tags=["商家售后与物流"])
Db = Annotated[Session, Depends(get_db)]
Buyer = Annotated[User, Depends(get_current_consumer)]
MerchantAuth = Annotated[MerchantIdentity, Depends(get_current_merchant)]


class AfterSaleIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: str = Field(min_length=8, max_length=500)


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    decision: Literal["approved", "rejected"]
    note: str = Field(min_length=5, max_length=500)


class DeliveryProgressIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    event_type: Literal["picked_up", "in_transit", "out_for_delivery", "delivery_attempted"]
    description: str = Field(min_length=4, max_length=200)


def owned_by_buyer(db: Session, buyer_id: uuid.UUID, child_id: uuid.UUID) -> tuple[ConsumerOrder, MerchantOrder]:
    row = db.execute(select(ConsumerOrder, MerchantOrder).join(
        MerchantOrder, MerchantOrder.consumer_order_id == ConsumerOrder.id,
    ).where(ConsumerOrder.user_id == buyer_id, MerchantOrder.id == child_id)).one_or_none()
    if row is None:
        raise HTTPException(404, "店铺订单不存在")
    return row[0], row[1]


def owned_by_merchant(db: Session, merchant_id: uuid.UUID, child_id: uuid.UUID) -> tuple[ConsumerOrder, MerchantOrder]:
    row = db.execute(select(ConsumerOrder, MerchantOrder).join(
        MerchantOrder, MerchantOrder.consumer_order_id == ConsumerOrder.id,
    ).join(Store, Store.id == MerchantOrder.store_id).where(
        Store.merchant_id == merchant_id, MerchantOrder.id == child_id,
    )).one_or_none()
    if row is None:
        raise HTTPException(404, "店铺订单不存在")
    return row[0], row[1]


def lock_pair(db: Session, parent_id: uuid.UUID, child_id: uuid.UUID) -> tuple[ConsumerOrder, MerchantOrder]:
    # Lock order before suborder; consistent with payment + shipment state writes.
    parent = db.scalar(select(ConsumerOrder).where(ConsumerOrder.id == parent_id)
                       .with_for_update().execution_options(populate_existing=True))
    child = db.scalar(select(MerchantOrder).where(MerchantOrder.id == child_id)
                      .with_for_update().execution_options(populate_existing=True))
    if not parent or not child or child.consumer_order_id != parent_id:
        raise HTTPException(404, "订单不存在")
    return parent, child


@consumer_router.post("/merchant-orders/{child_id}/after-sale", status_code=201)
def request_after_sale(child_id: uuid.UUID, payload: AfterSaleIn, db: Db, buyer: Buyer):
    parent, visible = owned_by_buyer(db, buyer.id, child_id)
    parent, child = lock_pair(db, parent.id, visible.id)
    if parent.status != "paid" or child.status not in ("awaiting_fulfillment", "shipped", "completed"):
        raise HTTPException(409, "订单尚未完成可信支付或不支持售后")
    if child.subtotal_amount <= 0:
        raise HTTPException(409, "该店铺子订单没有可退金额")
    prior = db.scalar(select(AfterSaleRequest.id).where(AfterSaleRequest.merchant_order_id == child.id))
    if prior:
        raise HTTPException(409, "此店铺子订单已有售后申请，请在详情中查看")
    ticket = AfterSaleRequest(
        merchant_order_id=child.id, consumer_user_id=buyer.id,
        reason=payload.reason, requested_amount=child.subtotal_amount,
        status="requested",
    )
    db.add(ticket)
    try:
        db.flush()
        db.add(AfterSaleEvent(request_id=ticket.id, actor_user_id=buyer.id, action="requested", note=payload.reason))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "该订单售后申请已存在") from exc
    return after_sale_snapshot(db, ticket)


@consumer_router.get("/merchant-orders/{child_id}/after-sale")
def buyer_after_sale(child_id: uuid.UUID, db: Db, buyer: Buyer):
    owned_by_buyer(db, buyer.id, child_id)
    return {"request": after_sale_for_child(db, child_id)}


@consumer_router.get("/merchant-orders/{child_id}/logistics")
def buyer_logistics(child_id: uuid.UUID, db: Db, buyer: Buyer):
    owned_by_buyer(db, buyer.id, child_id)
    return {"items": logistics_history(db, child_id), "tracking_type": "merchant_reported_not_carrier_verified"}


@merchant_router.get("/orders/{child_id}/logistics")
def merchant_logistics(child_id: uuid.UUID, db: Db, auth: MerchantAuth):
    owned_by_merchant(db, auth.merchant.id, child_id)
    return {"items": logistics_history(db, child_id), "tracking_type": "merchant_reported_not_carrier_verified"}


@merchant_router.post("/orders/{child_id}/logistics")
def record_progress(child_id: uuid.UUID, payload: DeliveryProgressIn, db: Db, auth: MerchantAuth):
    parent, visible = owned_by_merchant(db, auth.merchant.id, child_id)
    parent, child = lock_pair(db, parent.id, visible.id)
    if parent.status != "paid" or child.status != "shipped":
        raise HTTPException(409, "只有已验证付款且已发货的订单才能补录物流节点")
    latest = db.scalar(select(LogisticsEvent).where(
        LogisticsEvent.merchant_order_id == child.id,
    ).order_by(LogisticsEvent.created_at.desc(), LogisticsEvent.id.desc()).limit(1))
    # Merchant events are append-only, and must not move backwards in transit.
    rank = {
        "shipped": 0, "picked_up": 1, "in_transit": 2,
        "out_for_delivery": 3, "delivery_attempted": 3, "received": 4,
    }
    if latest is not None:
        if latest.event_type == payload.event_type:
            if latest.description == payload.description:
                return {"items": logistics_history(db, child.id),
                        "tracking_type": "merchant_reported_not_carrier_verified"}
            raise HTTPException(409, "最近物流节点类型相同，请勿重复写入不同内容")
        if (rank[payload.event_type] < rank.get(latest.event_type, 0)
                and not (latest.event_type == "delivery_attempted"
                         and payload.event_type == "out_for_delivery")):
            raise HTTPException(409, "不允许将物流状态回退到较早阶段")
    count = db.scalar(select(func.count(LogisticsEvent.id)).where(LogisticsEvent.merchant_order_id == child.id)) or 0
    if count >= 100:
        raise HTTPException(409, "单个订单物流记录已达到上限")
    db.add(LogisticsEvent(
        merchant_order_id=child.id, actor_user_id=auth.user.id,
        event_type=payload.event_type, description=payload.description,
    ))
    db.commit()
    return {"items": logistics_history(db, child.id), "tracking_type": "merchant_reported_not_carrier_verified"}


@merchant_router.get("/after-sales")
def merchant_after_sales(db: Db, auth: MerchantAuth, limit: int = Query(default=30, ge=1, le=100), offset: int = Query(default=0, ge=0)):
    stmt = select(AfterSaleRequest).join(MerchantOrder, MerchantOrder.id == AfterSaleRequest.merchant_order_id).join(
        Store, Store.id == MerchantOrder.store_id,
    ).where(Store.merchant_id == auth.merchant.id)
    rows = db.scalars(stmt.order_by(AfterSaleRequest.created_at.desc(), AfterSaleRequest.id.desc()).limit(limit).offset(offset)).all()
    count = db.scalar(select(func.count(AfterSaleRequest.id)).join(
        MerchantOrder, MerchantOrder.id == AfterSaleRequest.merchant_order_id,
    ).join(Store, Store.id == MerchantOrder.store_id).where(Store.merchant_id == auth.merchant.id)) or 0
    return {"items": [after_sale_snapshot(db, row) for row in rows], "total": count, "limit": limit, "offset": offset}


@merchant_router.post("/after-sales/{request_id}/review")
def merchant_review(request_id: uuid.UUID, payload: ReviewIn, db: Db, auth: MerchantAuth):
    row = db.execute(select(ConsumerOrder.id, MerchantOrder.id).join(
        MerchantOrder, MerchantOrder.consumer_order_id == ConsumerOrder.id,
    ).join(AfterSaleRequest, AfterSaleRequest.merchant_order_id == MerchantOrder.id).join(
        Store, Store.id == MerchantOrder.store_id,
    ).where(AfterSaleRequest.id == request_id, Store.merchant_id == auth.merchant.id)).one_or_none()
    if row is None:
        raise HTTPException(404, "售后申请不存在")
    parent, child = lock_pair(db, row[0], row[1])
    ticket = db.scalar(select(AfterSaleRequest).where(
        AfterSaleRequest.id == request_id, AfterSaleRequest.merchant_order_id == child.id,
    ).with_for_update())
    if ticket is None:
        raise HTTPException(404, "售后申请不存在")
    if parent.status != "paid" or ticket.status != "requested":
        raise HTTPException(409, "订单或售后状态已发生变化，无法重复审核")
    ticket.status = "approved_pending_refund" if payload.decision == "approved" else "rejected"
    ticket.review_note = payload.note
    ticket.reviewed_at = datetime.now(timezone.utc)
    ticket.reviewer_user_id = auth.user.id
    db.add(AfterSaleEvent(
        request_id=ticket.id, actor_user_id=auth.user.id,
        action=ticket.status, note=payload.note,
    ))
    db.commit()
    return after_sale_snapshot(db, ticket)

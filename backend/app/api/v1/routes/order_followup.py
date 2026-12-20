"""Scoped logistics, after-sales request and merchant review routes."""
import uuid
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.consumer_auth import get_current_consumer
from app.core.security import MerchantIdentity, get_current_merchant, require_merchant_roles
from app.db.session import get_db
from app.models.after_sales import AfterSaleEvent, AfterSaleItem, AfterSaleRequest
from app.models.logistics import LogisticsEvent
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.refund import RefundRecord
from app.models.store import Store
from app.models.user import User
from app.services.affiliate_settlement import lock_child_promoters
from app.services.after_sales import MAX_REFUNDS_PER_PAYMENT, ZERO, confirmed_refund, full_refund, open_case, refunded_items, shipment_blocked_by_after_sale
from app.services.carrier_tracking import refresh_carrier, refresh_return_carrier
from app.services.consumer_inbox import sale_message
from app.services.consumer_points import cash_for_points, refund_line_discounts
from app.services.order_followup import (
    after_sale_count, after_sale_history, after_sale_snapshot, return_tracking_view, tracking_view,
)

consumer_router = APIRouter(prefix="/consumer", tags=["消费者售后与物流"])
merchant_router = APIRouter(prefix="/merchant", tags=["商家售后与物流"])
Db = Annotated[Session, Depends(get_db)]
Buyer = Annotated[User, Depends(get_current_consumer)]
MerchantAuth = Annotated[MerchantIdentity, Depends(get_current_merchant)]


class AfterSaleLineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_item_id: uuid.UUID
    quantity: int = Field(strict=True, ge=1, le=99)


class AfterSaleIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: str = Field(min_length=8, max_length=500)
    kind: Literal["refund_only", "return_refund"] = "refund_only"
    client_request_id: uuid.UUID | None = None
    items: list[AfterSaleLineIn] | None = Field(default=None, min_length=1, max_length=30)


class ReturnAddressIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    recipient: str = Field(min_length=2, max_length=40)
    phone: str = Field(min_length=7, max_length=24, pattern=r"^[0-9+() -]+$")
    detail: str = Field(min_length=8, max_length=240)


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    decision: Literal["approved", "rejected"]
    note: str = Field(min_length=5, max_length=500)
    return_address: ReturnAddressIn | None = None


class ReturnWaybillIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    carrier: str = Field(min_length=2, max_length=50)
    number: str = Field(min_length=6, max_length=50, pattern=r"^[A-Za-z0-9-]+$")


class ReturnActionIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal["receive", "accept", "reject"]
    note: str | None = Field(default=None, min_length=5, max_length=500)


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
    selected = {item.order_item_id: item.quantity for item in payload.items or []}
    if payload.items is not None and (len(selected) != len(payload.items) or payload.client_request_id is None):
        raise HTTPException(422, "请选择不同的订单商品并提供申请编号")
    if payload.client_request_id is not None:
        previous = db.scalar(select(AfterSaleRequest).where(
            AfterSaleRequest.merchant_order_id == child.id,
            AfterSaleRequest.client_request_id == payload.client_request_id,
        ))
        if previous is not None:
            saved = dict(db.execute(select(AfterSaleItem.order_item_id, AfterSaleItem.quantity)
                                    .where(AfterSaleItem.request_id == previous.id)).all())
            if previous.reason != payload.reason or previous.kind != payload.kind or saved != selected:
                raise HTTPException(409, "申请编号已用于另一份售后申请")
            return after_sale_snapshot(db, previous)

    if parent.status != "paid" or child.status not in ("awaiting_fulfillment", "shipped", "completed"):
        raise HTTPException(409, "订单尚未完成可信支付或不支持售后")
    if payload.kind == "return_refund" and child.status not in ("shipped", "completed"):
        raise HTTPException(409, "商品尚未发货，请申请仅退款")
    if child.charge_amount <= 0:
        raise HTTPException(409, "该店铺子订单没有可退金额")
    if db.scalar(select(AfterSaleRequest.id).where(
        AfterSaleRequest.merchant_order_id == child.id, open_case(),
    ).limit(1)):
        raise HTTPException(409, "此店铺子订单有一笔售后正在处理")
    if db.scalar(select(full_refund(child.id))):
        raise HTTPException(409, "此店铺子订单已全额退款")
    refund_count = db.scalar(select(func.count(RefundRecord.id)).where(RefundRecord.consumer_order_id == parent.id))
    if refund_count >= MAX_REFUNDS_PER_PAYMENT:
        raise HTTPException(409, "原支付订单已达到退款笔数上限，请联系平台")

    lines = []
    total = child.charge_amount
    points_return = child.points_discount
    if selected:
        purchased = {line.id: line for line in db.scalars(select(OrderItem).where(
            OrderItem.merchant_order_id == child.id, OrderItem.id.in_(selected),
        ))}
        if len(purchased) != len(selected):
            raise HTTPException(422, "所选商品不属于此店铺订单")
        refunded = {row.order_item_id: row.quantity for row in db.execute(refunded_items(selected))}
        points_return = 0
        for item_id, quantity in selected.items():
            item = purchased[item_id]
            prior = refunded.get(item_id, 0)
            if quantity > item.quantity - prior:
                raise HTTPException(409, "有商品超出剩余可退数量，请刷新订单")
            discount, points = refund_line_discounts(item, prior, quantity)
            points_return += points
            lines.append(AfterSaleItem(order_item_id=item_id, quantity=quantity, amount=item.unit_price * quantity - cash_for_points(discount)))
        total = sum((line.amount for line in lines), ZERO)
        if total <= 0 or total > child.subtotal_amount:
            raise HTTPException(409, "所选商品没有有效的可退金额")
    elif db.scalar(select(RefundRecord.id).join(
        AfterSaleRequest, AfterSaleRequest.id == RefundRecord.after_sale_request_id,
    ).where(AfterSaleRequest.merchant_order_id == child.id, confirmed_refund()).limit(1)):
        raise HTTPException(409, "此订单已有部分退款，请按剩余商品申请")

    lock_child_promoters(db, child.id)
    ticket = AfterSaleRequest(
        merchant_order_id=child.id, consumer_user_id=buyer.id,
        reason=payload.reason, kind=payload.kind, requested_amount=total,
        client_request_id=payload.client_request_id, points_return=points_return,
        status="requested",
    )
    db.add(ticket)
    db.flush()
    for line in lines:
        line.request_id = ticket.id
    db.add_all(lines)
    db.add(AfterSaleEvent(request_id=ticket.id, actor_user_id=buyer.id, action="requested", note=payload.reason))
    sale_message(db, parent, ticket, "requested", "售后申请已提交", "商家审核后可在售后记录查看结果。")
    db.commit()
    return after_sale_snapshot(db, ticket)


@consumer_router.get("/merchant-orders/{child_id}/after-sale")
def buyer_after_sale(child_id: uuid.UUID, db: Db, buyer: Buyer,
                     limit: int = Query(20, ge=1, le=50), offset: int = Query(0, ge=0)):
    owned_by_buyer(db, buyer.id, child_id)
    items = after_sale_history(db, child_id, limit=limit, offset=offset)
    return {"request": items[0] if items and offset == 0 else None, "items": items,
            "total": after_sale_count(db, child_id)}


def case_for_child(db: Session, child_id: uuid.UUID, case_id: uuid.UUID, *, locked: bool = False):
    statement = select(AfterSaleRequest).where(AfterSaleRequest.id == case_id, AfterSaleRequest.merchant_order_id == child_id)
    ticket = db.scalar(statement.with_for_update() if locked else statement)
    if ticket is None:
        raise HTTPException(404, "售后申请不存在")
    return ticket


@consumer_router.get("/merchant-orders/{child_id}/after-sale/{case_id}")
def buyer_after_sale_case(child_id: uuid.UUID, case_id: uuid.UUID, db: Db, buyer: Buyer):
    owned_by_buyer(db, buyer.id, child_id)
    return after_sale_snapshot(db, case_for_child(db, child_id, case_id))


@consumer_router.put("/merchant-orders/{child_id}/after-sale/{case_id}/return-waybill")
def submit_return_waybill(child_id: uuid.UUID, case_id: uuid.UUID, payload: ReturnWaybillIn, db: Db, buyer: Buyer):
    parent, child = owned_by_buyer(db, buyer.id, child_id)
    _, child = lock_pair(db, parent.id, child.id)
    ticket = case_for_child(db, child.id, case_id, locked=True)
    if ticket.return_carrier == payload.carrier and ticket.return_tracking_number == payload.number:
        return after_sale_snapshot(db, ticket)
    if ticket.kind != "return_refund" or ticket.status != "awaiting_return" or not ticket.return_address:
        raise HTTPException(409, "当前售后状态不能提交寄回运单，请联系商家")
    ticket.return_carrier, ticket.return_tracking_number = payload.carrier, payload.number
    ticket.status = "return_in_transit"
    db.add(AfterSaleEvent(request_id=ticket.id, actor_user_id=buyer.id, action=ticket.status))
    db.commit()
    return after_sale_snapshot(db, ticket)


@consumer_router.get("/merchant-orders/{child_id}/after-sale/{case_id}/return-tracking")
def buyer_return_tracking(child_id: uuid.UUID, case_id: uuid.UUID, db: Db, buyer: Buyer):
    owned_by_buyer(db, buyer.id, child_id)
    ticket = case_for_child(db, child_id, case_id)
    return return_tracking_view(db, ticket)


@consumer_router.post("/merchant-orders/{child_id}/after-sale/{case_id}/return-tracking/refresh")
def refresh_buyer_return_tracking(child_id: uuid.UUID, case_id: uuid.UUID, db: Db, buyer: Buyer):
    parent, child = owned_by_buyer(db, buyer.id, child_id)
    _, child = lock_pair(db, parent.id, child.id)
    ticket = case_for_child(db, child.id, case_id, locked=True)
    result = refresh_return_carrier(db, ticket)
    ticket = case_for_child(db, child.id, case_id)
    return {**return_tracking_view(db, ticket), "refresh": result}


@consumer_router.get("/merchant-orders/{child_id}/logistics")
def buyer_logistics(child_id: uuid.UUID, db: Db, buyer: Buyer):
    owned_by_buyer(db, buyer.id, child_id)
    return tracking_view(db, child_id)


@consumer_router.post("/merchant-orders/{child_id}/logistics/refresh")
def refresh_logistics(child_id: uuid.UUID, db: Db, buyer: Buyer):
    parent, visible = owned_by_buyer(db, buyer.id, child_id)
    _, child = lock_pair(db, parent.id, visible.id)
    result = refresh_carrier(db, child)
    return {**tracking_view(db, child_id), "refresh": result}


@consumer_router.post("/merchant-orders/{child_id}/remind-shipment")
def remind_shipment(child_id: uuid.UUID, db: Db, buyer: Buyer):
    parent, visible = owned_by_buyer(db, buyer.id, child_id)
    parent, child = lock_pair(db, parent.id, visible.id)
    if parent.status != "paid" or child.status != "awaiting_fulfillment" or db.scalar(select(shipment_blocked_by_after_sale(child.id))):
        raise HTTPException(409, "该包裹当前无法催发货")
    now = datetime.now(timezone.utc)
    if child.shipment_reminded_at and child.shipment_reminded_at > now - timedelta(days=1):
        return {"status": "already_reminded", "reminded_at": child.shipment_reminded_at}
    child.shipment_reminded_at = now
    db.commit()
    return {"status": "reminded", "reminded_at": now}


@consumer_router.post("/merchant-orders/{child_id}/extend-receipt")
def extend_receipt(child_id: uuid.UUID, db: Db, buyer: Buyer):
    parent, visible = owned_by_buyer(db, buyer.id, child_id)
    parent, child = lock_pair(db, parent.id, visible.id)
    if parent.status != "paid" or child.status != "shipped" or child.receipt_due_at is None:
        raise HTTPException(409, "当前没有可延长的自动收货时间")
    if child.receipt_extended_at:
        return {"receipt_due_at": child.receipt_due_at, "receipt_extended_at": child.receipt_extended_at}
    now = datetime.now(timezone.utc)
    if child.receipt_due_at <= now or db.scalar(select(shipment_blocked_by_after_sale(child.id))):
        raise HTTPException(409, "当前不能延长收货，请刷新订单或查看售后进度")
    child.receipt_extended_at = now
    child.receipt_due_at += timedelta(days=3)
    db.commit()
    return {"receipt_due_at": child.receipt_due_at, "receipt_extended_at": now}


@merchant_router.get("/orders/{child_id}/logistics")
def merchant_logistics(child_id: uuid.UUID, db: Db, auth: MerchantAuth):
    require_merchant_roles(auth, "owner", "verifier")
    owned_by_merchant(db, auth.merchant.id, child_id)
    return tracking_view(db, child_id)


@merchant_router.post("/orders/{child_id}/logistics")
def record_progress(child_id: uuid.UUID, payload: DeliveryProgressIn, db: Db, auth: MerchantAuth):
    require_merchant_roles(auth, "owner", "verifier")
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
                return tracking_view(db, child.id)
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
    return tracking_view(db, child.id)


@merchant_router.get("/after-sales")
def merchant_after_sales(
    db: Db,
    auth: MerchantAuth,
    status: Literal["all", "open"] = Query(default="all"),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    require_merchant_roles(auth, "owner", "verifier")
    filters = [Store.merchant_id == auth.merchant.id]
    if status == "open":
        filters.append(AfterSaleRequest.status.in_(("requested", "return_in_transit", "return_received")))
    stmt = (
        select(AfterSaleRequest)
        .join(MerchantOrder, MerchantOrder.id == AfterSaleRequest.merchant_order_id)
        .join(Store, Store.id == MerchantOrder.store_id)
        .where(*filters)
    )
    rows = db.scalars(stmt.order_by(AfterSaleRequest.created_at.desc(), AfterSaleRequest.id.desc()).limit(limit).offset(offset)).all()
    count = db.scalar(
        select(func.count(AfterSaleRequest.id))
        .join(MerchantOrder, MerchantOrder.id == AfterSaleRequest.merchant_order_id)
        .join(Store, Store.id == MerchantOrder.store_id)
        .where(*filters)
    ) or 0
    return {"items": [after_sale_snapshot(db, row) for row in rows], "total": count, "limit": limit, "offset": offset}


def merchant_locked_case(request_id: uuid.UUID, db: Session, auth: MerchantIdentity):
    row = db.execute(select(ConsumerOrder.id, MerchantOrder.id).join(
        MerchantOrder, MerchantOrder.consumer_order_id == ConsumerOrder.id,
    ).join(AfterSaleRequest, AfterSaleRequest.merchant_order_id == MerchantOrder.id).join(
        Store, Store.id == MerchantOrder.store_id,
    ).where(AfterSaleRequest.id == request_id, Store.merchant_id == auth.merchant.id)).one_or_none()
    if row is None:
        raise HTTPException(404, "售后申请不存在")
    parent, child = lock_pair(db, row[0], row[1])
    return parent, case_for_child(db, child.id, request_id, locked=True)


@merchant_router.post("/after-sales/{request_id}/review")
def merchant_review(request_id: uuid.UUID, payload: ReviewIn, db: Db, auth: MerchantAuth):
    require_merchant_roles(auth, "owner")
    parent, ticket = merchant_locked_case(request_id, db, auth)
    returning = ticket.kind == "return_refund" and payload.decision == "approved"
    address = payload.return_address.model_dump() if payload.return_address else None
    if returning and ticket.return_address == address and address and ticket.review_note == payload.note:
        return after_sale_snapshot(db, ticket)
    if parent.status != "paid" or ticket.status != "requested":
        raise HTTPException(409, "订单或售后状态已发生变化，无法重复审核")
    if returning != bool(address):
        raise HTTPException(422, "同意退货时必须填写退货地址")
    approved_status = "awaiting_return" if returning else "approved_pending_refund"
    ticket.status = approved_status if payload.decision == "approved" else "rejected"
    ticket.return_address = address
    ticket.review_note = payload.note
    ticket.reviewed_at = datetime.now(timezone.utc)
    ticket.reviewer_user_id = auth.user.id
    db.add(AfterSaleEvent(
        request_id=ticket.id, actor_user_id=auth.user.id,
        action=ticket.status, note=payload.note,
    ))
    body = "请查看售后记录核对寄回地址。" if returning else "请在售后记录查看审核结果和下一步操作。"
    sale_message(db, parent, ticket, ticket.status, "商家已审核售后申请", body)
    db.commit()
    return after_sale_snapshot(db, ticket)


@merchant_router.post("/after-sales/{request_id}/return-action")
def merchant_return_action(request_id: uuid.UUID, payload: ReturnActionIn, db: Db, auth: MerchantAuth):
    require_merchant_roles(auth, "owner")
    parent, ticket = merchant_locked_case(request_id, db, auth)
    expected, target = {
        "receive": ("return_in_transit", "return_received"),
        "accept": ("return_received", "approved_pending_refund"),
        "reject": ("return_received", "rejected"),
    }[payload.action]
    if payload.action != "receive" and not payload.note:
        raise HTTPException(422, "请填写验货结论")
    if parent.status != "paid" or ticket.kind != "return_refund":
        raise HTTPException(409, "该申请无法处理退货")
    if db.scalar(select(AfterSaleEvent.id).where(AfterSaleEvent.request_id == ticket.id,
                 AfterSaleEvent.action == target, AfterSaleEvent.note == payload.note).limit(1)):
        return after_sale_snapshot(db, ticket)
    if ticket.status != expected:
        raise HTTPException(409, "售后状态已变化，请刷新后再操作")
    ticket.status = target
    if payload.action == "reject":
        ticket.review_note = payload.note
    db.add(AfterSaleEvent(request_id=ticket.id, actor_user_id=auth.user.id, action=target, note=payload.note))
    descriptions = {"receive":"商家已签收包裹，等待验货。", "accept":"验货已通过，等待平台处理退款。",
                    "reject":"验货未通过，请查看售后记录中的原因。"}
    sale_message(db, parent, ticket, target, "退货进度已更新", descriptions[payload.action])
    db.commit()
    return after_sale_snapshot(db, ticket)


@merchant_router.get("/after-sales/{request_id}/return-tracking")
def merchant_return_tracking(request_id: uuid.UUID, db: Db, auth: MerchantAuth):
    _, ticket = merchant_locked_case(request_id, db, auth)
    return return_tracking_view(db, ticket)


@merchant_router.post("/after-sales/{request_id}/return-tracking/refresh")
def refresh_merchant_return_tracking(request_id: uuid.UUID, db: Db, auth: MerchantAuth):
    _, ticket = merchant_locked_case(request_id, db, auth)
    result = refresh_return_carrier(db, ticket)
    refreshed = db.get(AfterSaleRequest, request_id)
    if refreshed is None:
        raise HTTPException(404, "售后申请不存在")
    return {**return_tracking_view(db, refreshed), "refresh": result}

"""Merchant-order visibility and fulfillment, protected by shop ownership and paid state."""
import uuid
from datetime import datetime, timezone
from typing import Annotated, Literal, get_args

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import String, and_, cast, exists, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import MerchantIdentity, get_current_merchant, require_merchant_roles
from app.db.session import get_db
from app.models.after_sales import AfterSaleRequest
from app.models.live import LiveSession
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.logistics import LogisticsEvent
from app.models.product import Product
from app.services.after_sales import shipment_blocked_by_after_sale, shipped_or_remaining
from app.services.order_reconciliation import reconcile_shop_order
from app.services.consumer_inbox import order_message
from app.services.order_followup import after_sale_count, after_sale_history, logistics_history
from app.services.product_trace import pack_batches, packed_batches, published_batches, trace_fields
from app.models.store import Store
from app.schemas.delivery import DeliveryWindowOut
from app.services.shipping_reports import LOCAL_CARRIER, enqueue_shipping_report, masked_receiver, sync_view
from app.services.wallet_checkout import verify_order_pickup
from app.services.wechat_open_shipping import WechatShippingError, wechat_shipping_client

router = APIRouter(prefix="/merchant/orders", tags=["商家订单"])
Db = Annotated[Session, Depends(get_db)]
Auth = Annotated[MerchantIdentity, Depends(get_current_merchant)]
OrderStatus = Literal["pending_payment", "awaiting_fulfillment", "shipped", "completed", "cancelled", "expired"]
OrderFilter = OrderStatus | Literal["ready_to_ship", "pending_pickup", "after_sale_requested"]


class ShipmentIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    carrier: str = Field(min_length=2, max_length=80)
    tracking_number: str | None = Field(default=None, min_length=4, max_length=100, pattern=r"^[A-Za-z0-9-]{4,100}$")
    shipping_provider_code: str | None = Field(default=None, min_length=1, max_length=128,
                                               pattern=r"^[A-Za-z0-9_-]+$")
    batches: dict[uuid.UUID, Annotated[dict[uuid.UUID, Annotated[int, Field(ge=1, le=99, strict=True)]], Field(max_length=99)]] | None = Field(default=None, max_length=30)


def authorized_order(db: Session, identity: MerchantIdentity, order_id: uuid.UUID) -> MerchantOrder:
    child = db.scalar(select(MerchantOrder).join(
        Store, MerchantOrder.store_id == Store.id,
    ).where(MerchantOrder.id == order_id, Store.merchant_id == identity.merchant.id))
    if child is None:
        raise HTTPException(404, "订单不存在")
    return child


def _mask_phone(phone: str | None) -> str:
    raw = (phone or "").strip()
    if len(raw) >= 7:
        return f"{raw[:3]}****{raw[-4:]}"
    if len(raw) >= 4:
        return f"***{raw[-2:]}"
    return "****"


def _recipient_for_role(parent: ConsumerOrder | None, *, paid: bool, role: str) -> dict | None:
    if not (paid and parent):
        return None
    if role == "owner":
        return {
            "name": parent.recipient_name,
            "phone": parent.recipient_phone,
            "address": " ".join(p for p in [parent.province, parent.city, parent.district, parent.address_detail] if p),
            "buyer_note": parent.buyer_note,
        }
    if role == "verifier":
        # Least-privilege: verifiers handle pickup handoff only; hide full residential address and mask phone.
        return {
            "name": parent.recipient_name,
            "phone": _mask_phone(parent.recipient_phone),
            "address": (
                f"自提点：{parent.pickup_point_name_snapshot or '本地自提点'}"
                if parent.fulfillment_mode == "pickup"
                else "仅店主可见完整收货地址"
            ),
            "buyer_note": parent.buyer_note if parent.fulfillment_mode == "pickup" else None,
        }
    return None


def detail(
    db: Session,
    row: MerchantOrder,
    *,
    history_limit: int = 10,
    product_image_map: dict[uuid.UUID, str | None] | None = None,
    role: str = "owner",
):
    lines = db.scalars(select(OrderItem).where(OrderItem.merchant_order_id == row.id)).all()
    if product_image_map is None:
        pids = {line.product_id for line in lines if line.product_id is not None}
        product_image_map = dict(
            db.execute(select(Product.id, Product.image_url).where(Product.id.in_(pids))).all()
        ) if pids else {}
    source_ids = {line.live_session_id for line in lines if line.live_session_id is not None}
    sources = dict(db.execute(select(LiveSession.id, LiveSession.title).where(
        LiveSession.id.in_(source_ids), LiveSession.store_id == row.store_id,
    )).all()) if source_ids else {}
    parent = db.get(ConsumerOrder, row.consumer_order_id)
    paid = parent is not None and parent.status == "paid"
    history = after_sale_history(db, row.id, limit=history_limit)
    quantities = shipped_or_remaining(db, row, lines)
    packed = packed_batches(db, [line.id for line in lines]) if history_limit != 1 else {}
    options = published_batches(db, {line.product_id for line in lines}) if history_limit != 1 and row.status == "awaiting_fulfillment" else {}
    shipment_blocked = row.status == "awaiting_fulfillment" and db.scalar(select(shipment_blocked_by_after_sale(row.id)))
    return {
        "id": row.id, "consumer_order_id": row.consumer_order_id,
        "store_id": row.store_id, "store_name": row.store_name_snapshot,
        "status": row.status, "subtotal_amount": row.subtotal_amount,
        **({"reconciliation": reconcile_shop_order(db, parent, row, lines)} if (history_limit != 1 and role == "owner") else {}),
        "delivery_fee": row.delivery_fee, "charge_amount": row.charge_amount,
        "delivery_slot": DeliveryWindowOut.model_validate(row.delivery_slot) if row.delivery_slot else None,
        "created_at": row.created_at,
        "live_sources": [{"id": key, "title": sources[key]} for key in sorted(sources)],
        "shipping_carrier": row.shipping_carrier, "shipping_tracking": row.shipping_tracking,
        "wechat_shipping": sync_view(db, parent),
        "wechat_shipping_enabled": get_settings().wechat_shipping_enabled,
        "shipped_at": row.shipped_at, "completed_at": row.completed_at,
        "shipment_reminded_at": row.shipment_reminded_at, "receipt_due_at": row.receipt_due_at,
        "logistics": logistics_history(db, row.id), "after_sale": history[0] if history else None,
        "after_sales": history,
        "after_sale_count": after_sale_count(db, row.id) if len(history) == history_limit else len(history),
        "shipment_blocked": shipment_blocked,
        "fulfillment_mode": (parent.fulfillment_mode if parent else "delivery"),
        "pickup_point_name": (parent.pickup_point_name_snapshot if parent else None),
        "pickup_point_address": (parent.pickup_point_address_snapshot if parent else None),
        "pickup_hours": (parent.pickup_hours_snapshot if parent else None),
        "pickup_code": (
            (parent.pickup_code if parent.pickup_verified_at is not None else f"ZT-****{parent.pickup_code[-2:]}")
            if (parent and paid and parent.pickup_code) else None
        ),
        "pickup_verified_at": (parent.pickup_verified_at if parent else None),
        "wallet_applied_cents": int(parent.wallet_applied_cents or 0) if parent else 0,
        "payment_method": (
            ("wallet_wechat" if (parent.wx_transaction_id and parent.wallet_applied_cents > 0)
             else ("wechat" if parent.wx_transaction_id else ("wallet" if (paid and parent.wallet_applied_cents > 0) else None)))
            if parent else None
        ),
        "recipient": _recipient_for_role(parent, paid=paid, role=role),
        "items": [{"id": item.id, "product_id": item.product_id, "spec_id": item.spec_id,
                   "spec_label": item.spec_label_snapshot, "sku": item.product_sku_snapshot,
                   "name": item.product_name_snapshot,
                   "image_url": product_image_map.get(item.product_id),
                   "quantity": item.quantity, "unit": item.unit_snapshot,
                   "fulfillment_quantity": quantities[item.id],
                   "unit_price": item.unit_price, "line_total": item.line_total,
                   "trace_batches": packed.get(item.id, []),
                   "available_batches": [trace_fields(batch) for batch in options.get(item.product_id, [])],
                   "live_session_id": item.live_session_id} for item in lines],
    }


@router.get("")
def list_orders(db: Db, auth: Auth, limit: int = Query(default=20, ge=1, le=100),
                offset: int = Query(default=0, ge=0), status: OrderFilter | None = None,
                q: str | None = Query(default=None, max_length=80), live_session_id: uuid.UUID | None = None):
    require_merchant_roles(auth, "owner", "verifier")
    filters = [Store.merchant_id == auth.merchant.id]
    live_filter = None
    if live_session_id is not None:
        title = db.scalar(select(LiveSession.title).join(Store, Store.id == LiveSession.store_id)
                          .where(LiveSession.id == live_session_id, Store.merchant_id == auth.merchant.id))
        if title is None:
            raise HTTPException(404, "直播场次不存在")
        live_filter = {"id": live_session_id, "title": title}
        filters.append(exists(select(OrderItem.id).where(
            OrderItem.merchant_order_id == MerchantOrder.id, OrderItem.live_session_id == live_session_id,
        )))
    if q and q.strip():
        pattern = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        filters.append(or_(
            cast(MerchantOrder.id, String).ilike(pattern, escape="\\"),
            cast(MerchantOrder.consumer_order_id, String).ilike(pattern, escape="\\"),
            MerchantOrder.store_name_snapshot.ilike(pattern, escape="\\"),
            exists(select(OrderItem.id).where(
                OrderItem.merchant_order_id == MerchantOrder.id,
                OrderItem.product_name_snapshot.ilike(pattern, escape="\\"),
            )),
        ))
    states = {state: MerchantOrder.status == state for state in get_args(OrderStatus)}
    states["ready_to_ship"] = and_(
        states["awaiting_fulfillment"],
        ~shipment_blocked_by_after_sale(MerchantOrder.id),
        ConsumerOrder.fulfillment_mode != "pickup",
    )
    states["pending_pickup"] = and_(
        states["awaiting_fulfillment"],
        ~shipment_blocked_by_after_sale(MerchantOrder.id),
        ConsumerOrder.fulfillment_mode == "pickup",
    )
    states["after_sale_requested"] = exists(select(AfterSaleRequest.id).where(
        AfterSaleRequest.merchant_order_id == MerchantOrder.id, AfterSaleRequest.status == "requested",
    ))
    count = func.count(MerchantOrder.id)
    summary = db.execute(
        select(count.label("all"), *(count.filter(condition).label(key) for key, condition in states.items()))
        .select_from(MerchantOrder)
        .join(Store, MerchantOrder.store_id == Store.id)
        .join(ConsumerOrder, ConsumerOrder.id == MerchantOrder.consumer_order_id)
        .where(*filters)
    ).mappings().one()
    query = (
        select(MerchantOrder)
        .join(Store, MerchantOrder.store_id == Store.id)
        .join(ConsumerOrder, ConsumerOrder.id == MerchantOrder.consumer_order_id)
        .where(*filters)
    )
    if status:
        query = query.where(states[status])
    rows = db.scalars(query.order_by(MerchantOrder.created_at.desc(), MerchantOrder.id.desc()).offset(offset).limit(limit)).all()
    row_ids = [row.id for row in rows]
    product_image_map: dict[uuid.UUID, str | None] = {}
    if row_ids:
        product_image_map = dict(
            db.execute(
                select(Product.id, Product.image_url)
                .join(OrderItem, OrderItem.product_id == Product.id)
                .where(OrderItem.merchant_order_id.in_(row_ids))
                .distinct()
            ).all()
        )
    return {"items": [detail(db, row, history_limit=1, product_image_map=product_image_map, role=auth.role) for row in rows], "total": summary[status or "all"],
            "status_counts": dict(summary), "limit": limit, "offset": offset, "live_filter": live_filter}


@router.get("/{merchant_order_id}")
def get_order(merchant_order_id: uuid.UUID, db: Db, auth: Auth):
    require_merchant_roles(auth, "owner", "verifier")
    return detail(db, authorized_order(db, auth, merchant_order_id), role=auth.role)


@router.get("/{merchant_order_id}/after-sales")
def order_after_sales(merchant_order_id: uuid.UUID, db: Db, auth: Auth,
                      limit: int = Query(20, ge=1, le=50), offset: int = Query(0, ge=0)):
    require_merchant_roles(auth, "owner", "verifier")
    row = authorized_order(db, auth, merchant_order_id)
    return {"items": after_sale_history(db, row.id, limit=limit, offset=offset),
            "total": after_sale_count(db, row.id)}


@router.post("/{merchant_order_id}/ship")
def ship_order(merchant_order_id: uuid.UUID, payload: ShipmentIn, db: Db, auth: Auth):
    require_merchant_roles(auth, "owner")
    visible = authorized_order(db, auth, merchant_order_id)
    reporting = get_settings().wechat_shipping_enabled
    provider = None
    if (reporting and payload.shipping_provider_code and visible.delivery_slot_id is None
            and visible.status == "awaiting_fulfillment"):
        # The provider directory is fetched before taking order locks.
        try:
            provider = wechat_shipping_client().providers().get(payload.shipping_provider_code)
        except WechatShippingError:
            raise HTTPException(503, "微信快递公司列表暂不可用，请稍后重试") from None
    # Always lock parent before child; callback also locks parent first.
    parent = db.scalar(select(ConsumerOrder).where(ConsumerOrder.id == visible.consumer_order_id).with_for_update())
    row = db.scalar(select(MerchantOrder).where(MerchantOrder.id == merchant_order_id)
                    .with_for_update().execution_options(populate_existing=True))
    if parent is None or row is None or parent.status != "paid":
        raise HTTPException(409, "订单未验证支付成功，禁止发货")
    if parent.fulfillment_mode == "pickup":
        raise HTTPException(409, "本地自提订单请使用核销码核销，不可走快递发货")
    same_carrier = (row.shipping_provider_code == payload.shipping_provider_code if row.shipping_provider_code
                    else row.shipping_carrier == payload.carrier)
    if row.status == "shipped" and same_carrier and row.shipping_tracking == payload.tracking_number:
        if payload.batches is not None:
            saved = packed_batches(db, list(db.scalars(select(OrderItem.id).where(OrderItem.merchant_order_id == row.id))))
            recorded = {line_id: {uuid.UUID(part["id"]): part["quantity"] for part in parts} for line_id, parts in saved.items()}
            if recorded != {line_id: parts for line_id, parts in payload.batches.items() if parts}:
                raise HTTPException(409, "已发货的批次不能修改，请核对原发货记录")
        return detail(db, row)
    if row.status != "awaiting_fulfillment":
        raise HTTPException(409, "当前订单状态不可发货或已使用其他运单发货")
    if db.scalar(select(shipment_blocked_by_after_sale(row.id))):
        raise HTTPException(409, "该订单有售后正在处理，或所有商品都已退款")
    local_delivery = row.delivery_slot_id is not None and payload.carrier == LOCAL_CARRIER
    if reporting and row.delivery_slot_id is not None and (not local_delivery or payload.tracking_number):
        raise HTTPException(422, "预约本地配送订单须使用商家配送")
    if reporting and not local_delivery:
        if provider is None:
            raise HTTPException(422, "请选择微信支持的快递公司")
        if payload.shipping_provider_code == "SF" and not masked_receiver(parent.recipient_phone):
            raise HTTPException(422, "收货电话缺少后四位，无法上报顺丰运单")
    if payload.tracking_number is None and not local_delivery:
        raise HTTPException(422, "请填写有效物流单号")
    lines = db.scalars(select(OrderItem).where(OrderItem.merchant_order_id == row.id)).all()
    quantities = shipped_or_remaining(db, row, lines)
    pack_batches(db, lines, quantities, payload.batches or {})
    for line in lines:
        line.shipped_quantity = quantities[line.id]
    row.status = "shipped"
    row.shipping_carrier = provider or payload.carrier
    row.shipping_provider_code = payload.shipping_provider_code if provider else None
    row.shipping_tracking = payload.tracking_number
    row.shipped_at = datetime.now(timezone.utc)
    db.add(LogisticsEvent(merchant_order_id=row.id, actor_user_id=auth.user.id,
        event_type="shipped", description="商家开始本地配送" if local_delivery else "商家已交付承运人，物流单号由商家录入"))
    enqueue_shipping_report(db, parent)
    order_message(db, parent, f"shipped:{row.id}", "订单已发货", f"{row.store_name_snapshot}已发货，可查看物流进度。",
                  f"/pages/orders/logistics?id={parent.id}&store={row.id}")
    db.commit()
    return detail(db, row)


class MerchantPickupVerifyIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    pickup_code: str = Field(min_length=4, max_length=24)


@router.post("/{merchant_order_id}/verify-pickup")
def verify_pickup_order(merchant_order_id: uuid.UUID, payload: MerchantPickupVerifyIn, db: Db, auth: Auth):
    require_merchant_roles(auth, "owner", "verifier")
    visible = authorized_order(db, auth, merchant_order_id)
    parent = db.scalar(select(ConsumerOrder).where(ConsumerOrder.id == visible.consumer_order_id).with_for_update())
    row = db.scalar(select(MerchantOrder).where(MerchantOrder.id == merchant_order_id)
                    .with_for_update().execution_options(populate_existing=True))
    if parent is None or row is None:
        raise HTTPException(404, "订单不存在")
    if not parent.pickup_code or payload.pickup_code.upper() != parent.pickup_code.upper():
        raise HTTPException(409, "输入的自提核销码与本订单不匹配，请向会员核对完整核销码")
    verify_order_pickup(db, parent, actor_user_id=auth.user.id, restrict_store_ids={row.store_id})
    db.commit()
    db.refresh(row)
    return detail(db, row, role=auth.role)

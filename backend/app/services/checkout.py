"""Atomic checkout and stock release; no fake paid state is ever produced."""

import hashlib
import json
import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.category import Category
from app.models.consumer_address import ConsumerAddress
from app.models.inventory_movement import InventoryMovement
from app.models.merchant import Merchant
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.product import Product
from app.models.store import Store
from app.services.order_followup import logistics_history, after_sale_for_child
from app.schemas.consumer import CreateOrderIn


PENDING_MINUTES = 15


def fingerprint(payload: CreateOrderIn) -> str:
    data = {
        "address_id": str(payload.address_id),
        "buyer_note": payload.buyer_note or "",
        "items": sorted((str(row.product_id), row.quantity) for row in payload.items),
    }
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def snapshot(db: Session, order: ConsumerOrder) -> dict:
    children = db.scalars(select(MerchantOrder).where(
        MerchantOrder.consumer_order_id == order.id,
    ).order_by(MerchantOrder.created_at, MerchantOrder.id)).all()
    result = []
    for child in children:
        lines = db.scalars(select(OrderItem).where(OrderItem.merchant_order_id == child.id).order_by(OrderItem.id)).all()
        result.append({
            "id": child.id, "store_id": child.store_id, "store_name": child.store_name_snapshot,
            "status": child.status, "subtotal_amount": child.subtotal_amount,
            "shipping_carrier": child.shipping_carrier, "shipping_tracking": child.shipping_tracking,
            "shipped_at": child.shipped_at, "completed_at": child.completed_at,
            "logistics": logistics_history(db, child.id), "after_sale": after_sale_for_child(db, child.id),
            "items": [{
                "id": line.id, "product_id": line.product_id,
                "name": line.product_name_snapshot, "unit": line.unit_snapshot,
                "unit_price": line.unit_price, "quantity": line.quantity,
                "line_total": line.line_total,
            } for line in lines],
        })
    return {
        "id": order.id, "status": order.status, "total_amount": order.total_amount,
        "created_at": order.created_at, "expires_at": order.expires_at,
        "recipient_name": order.recipient_name, "recipient_phone": order.recipient_phone,
        "address_text": " ".join([order.province, order.city, order.district, order.address_detail]),
        "buyer_note": order.buyer_note, "stores": result,
    }


def create_order(db: Session, user_id: uuid.UUID, payload: CreateOrderIn) -> ConsumerOrder:
    digest = fingerprint(payload)
    # Lock the user row to serialize requests from one consumer before idempotency lookup.
    from app.models.user import User
    db.scalar(select(User).where(User.id == user_id).with_for_update())
    existing = db.scalar(select(ConsumerOrder).where(
        ConsumerOrder.user_id == user_id, ConsumerOrder.client_request_id == payload.client_request_id,
    ))
    if existing:
        if existing.request_fingerprint != digest:
            raise HTTPException(409, "相同请求编号不能用于不同的订单内容")
        return existing

    address = db.scalar(select(ConsumerAddress).where(
        ConsumerAddress.id == payload.address_id, ConsumerAddress.user_id == user_id,
    ))
    if not address:
        raise HTTPException(404, "请选择有效的收货地址")

    group: dict[uuid.UUID, list[tuple[Product, int]]] = defaultdict(list)
    subtotal: dict[uuid.UUID, Decimal] = defaultdict(lambda: Decimal("0.00"))
    stores: dict[uuid.UUID, Store] = {}

    # All products lock in stable ascending order to prevent overselling and deadlocks.
    for line in sorted(payload.items, key=lambda item: item.product_id.int):
        product = db.scalar(select(Product).where(Product.id == line.product_id).with_for_update())
        if product is None or product.deleted_at is not None:
            raise HTTPException(409, "部分商品已下架，请刷新购物车")
        store = db.scalar(select(Store).where(Store.id == product.store_id).join(
            Merchant, Store.merchant_id == Merchant.id,
        ).where(Store.status == "active", Merchant.status == "approved",
                Merchant.qualification_status == "approved"))
        category = db.scalar(select(Category).where(
            Category.id == product.category_id, Category.is_active.is_(True),
        ))
        if product.status != "on_sale" or product.review_status != "approved" or store is None or category is None:
            raise HTTPException(409, "部分商品暂不可购买，请刷新购物车")
        if product.stock_quantity < line.quantity:
            raise HTTPException(409, f"商品【{product.name}】库存不足")
        product.stock_quantity -= line.quantity
        group[product.store_id].append((product, line.quantity))
        subtotal[product.store_id] += product.price * line.quantity
        stores[product.store_id] = store

    total = sum(subtotal.values(), Decimal("0.00"))
    if total > Decimal("9999999999.99"):
        raise HTTPException(422, "订单金额超出上限")
    now = datetime.now(timezone.utc)
    order = ConsumerOrder(
        user_id=user_id, client_request_id=payload.client_request_id, request_fingerprint=digest,
        total_amount=total, status="pending_payment", expires_at=now + timedelta(minutes=PENDING_MINUTES),
        recipient_name=address.recipient_name, recipient_phone=address.recipient_phone,
        province=address.province, city=address.city, district=address.district,
        address_detail=address.detail, buyer_note=payload.buyer_note,
    )
    db.add(order)
    db.flush()

    for store_id in sorted(group, key=lambda value: value.int):
        child = MerchantOrder(
            consumer_order_id=order.id, store_id=store_id,
            store_name_snapshot=stores[store_id].name, subtotal_amount=subtotal[store_id],
            status="pending_payment",
        )
        db.add(child)
        db.flush()
        for product, quantity in group[store_id]:
            db.add(OrderItem(
                merchant_order_id=child.id, product_id=product.id,
                product_name_snapshot=product.name, product_sku_snapshot=product.sku,
                unit_snapshot=product.unit, unit_price=product.price,
                quantity=quantity, line_total=product.price * quantity,
            ))
            db.add(InventoryMovement(
                product_id=product.id, actor_user_id=user_id, request_id=uuid.uuid4(),
                delta=-quantity, quantity_before=product.stock_quantity + quantity,
                quantity_after=product.stock_quantity, reason=f"订单预占 {order.id}",
            ))
    db.flush()
    return order


def close_unpaid_order(db: Session, order: ConsumerOrder, *, expired: bool) -> bool:
    if order.status != "pending_payment":
        return False
    # Release exactly once; order row must be SELECT ... FOR UPDATE by caller.
    children = db.scalars(select(MerchantOrder).where(MerchantOrder.consumer_order_id == order.id)).all()
    quantities: dict[uuid.UUID, int] = defaultdict(int)
    for child in children:
        for line in db.scalars(select(OrderItem).where(OrderItem.merchant_order_id == child.id)):
            quantities[line.product_id] += line.quantity
    for product_id in sorted(quantities, key=lambda value: value.int):
        product = db.scalar(select(Product).where(Product.id == product_id).with_for_update())
        if product is None:
            raise RuntimeError("预占库存关联商品不存在，订单无法安全关闭")
        before = product.stock_quantity
        after = before + quantities[product_id]
        product.stock_quantity = after
        db.add(InventoryMovement(
            product_id=product.id, actor_user_id=order.user_id, request_id=uuid.uuid4(),
            delta=quantities[product_id], quantity_before=before, quantity_after=after,
            reason=f"订单{'超时' if expired else '取消'}释放 {order.id}",
        ))
    order.status = "expired" if expired else "cancelled"
    order.closed_at = datetime.now(timezone.utc)
    for child in children:
        child.status = order.status
    return True

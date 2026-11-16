"""Merchant visibility into split orders; no fulfillment before verified payment."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import MerchantIdentity, get_current_merchant
from app.db.session import get_db
from app.models.order import MerchantOrder, OrderItem
from app.models.store import Store


router = APIRouter(prefix="/merchant/orders", tags=["商家订单"])
Db = Annotated[Session, Depends(get_db)]
Auth = Annotated[MerchantIdentity, Depends(get_current_merchant)]


def detail(db: Session, row: MerchantOrder):
    lines = db.scalars(select(OrderItem).where(OrderItem.merchant_order_id == row.id)).all()
    return {
        "id": row.id, "consumer_order_id": row.consumer_order_id,
        "store_id": row.store_id, "store_name": row.store_name_snapshot,
        "status": row.status, "subtotal_amount": row.subtotal_amount,
        "created_at": row.created_at,
        "items": [{"product_id": item.product_id, "name": item.product_name_snapshot,
                   "quantity": item.quantity, "unit": item.unit_snapshot,
                   "unit_price": item.unit_price, "line_total": item.line_total} for item in lines],
        "note": "仅供查看；未完成支付核验的订单不可发货",
    }


@router.get("")
def list_orders(db: Db, auth: Auth, limit: int = Query(default=20, ge=1, le=100), offset: int = Query(default=0, ge=0)):
    base = select(MerchantOrder).join(Store, MerchantOrder.store_id == Store.id).where(
        Store.merchant_id == auth.merchant.id,
    )
    rows = db.scalars(base.order_by(MerchantOrder.created_at.desc()).offset(offset).limit(limit)).all()
    total = db.scalar(select(func.count(MerchantOrder.id)).join(Store, MerchantOrder.store_id == Store.id).where(
        Store.merchant_id == auth.merchant.id,
    )) or 0
    return {"items": [detail(db, row) for row in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/{merchant_order_id}")
def get_order(merchant_order_id: uuid.UUID, db: Db, auth: Auth):
    row = db.scalar(select(MerchantOrder).join(Store, MerchantOrder.store_id == Store.id).where(
        MerchantOrder.id == merchant_order_id, Store.merchant_id == auth.merchant.id,
    ))
    if row is None:
        raise HTTPException(404, "订单不存在")
    return detail(db, row)

"""Account cart operations, using the current catalog for display and availability."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.consumer_auth import get_current_consumer
from app.db.session import get_db
from app.models.consumer_cart import ConsumerCartLine, ConsumerCartMerge
from app.models.product import Product
from app.models.user import User
from app.schemas.catalog import ProductOut
from app.services.catalog import product_catalog, public_product_conditions

router = APIRouter(prefix="/consumer/cart", tags=["消费者购物车"])
Db = Annotated[Session, Depends(get_db)]
Auth = Annotated[User, Depends(get_current_consumer)]


class LineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: UUID
    spec_id: UUID | None = None
    quantity: int = Field(default=1, ge=1, le=99, strict=True)
    selected: bool = True


class CartChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation: Literal["merge", "add", "quantity", "select", "remove"]
    request_id: UUID
    lines: list[LineIn] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def distinct_lines(self):
        if len({line.product_id for line in self.lines}) != len(self.lines):
            raise ValueError("购物车商品不能重复")
        return self


class CartLineOut(BaseModel):
    product_id: UUID
    spec_id: UUID | None = None
    label: str
    quantity: int
    selected: bool
    product: ProductOut | None


class CartOut(BaseModel):
    items: list[CartLineOut]
    added: int = 0


def _public_items(db: Session, ids):
    if not ids:
        return {}
    statement = product_catalog(select(Product)).where(Product.id.in_(ids), *public_product_conditions())
    return {product.id: product for product in db.scalars(statement)}


def _cart(db: Session, user_id: UUID, added: int = 0):
    lines = db.scalars(select(ConsumerCartLine).where(ConsumerCartLine.user_id == user_id)
                       .order_by(ConsumerCartLine.updated_at, ConsumerCartLine.product_id)).all()
    products = _public_items(db, [line.product_id for line in lines])
    return {"items": [{"product_id": line.product_id, "spec_id": line.spec_id, "label": line.label, "quantity": line.quantity,
                       "selected": line.selected, "product": products.get(line.product_id)} for line in lines], "added": added}


@router.get("", response_model=CartOut)
def get_cart(db: Db, user: Auth, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return _cart(db, user.id)


@router.post("/changes", response_model=CartOut)
def change_cart(payload: CartChange, db: Db, user: Auth, response: Response):
    response.headers["Cache-Control"] = "no-store"
    db.scalar(select(User.id).where(User.id == user.id).with_for_update())
    if db.get(ConsumerCartMerge, (user.id, payload.request_id)) is not None:
        return _cart(db, user.id)
    ids = [line.product_id for line in payload.lines]
    existing = {line.product_id: line for line in db.scalars(select(ConsumerCartLine).where(
        ConsumerCartLine.user_id == user.id, ConsumerCartLine.product_id.in_(ids),
    ))}
    operation = payload.operation
    products = _public_items(db, ids) if operation in ("merge", "add", "quantity") else {}
    added = 0
    for line in payload.lines:
        current = existing.get(line.product_id)
        product = products.get(line.product_id)
        if operation == "merge":
            if current is None:
                db.add(ConsumerCartLine(user_id=user.id, product_id=line.product_id, spec_id=line.spec_id, quantity=line.quantity,
                                        label=product.name if product else "已下架商品", selected=line.selected))
            else:
                current.quantity = max(current.quantity, line.quantity)
                if line.spec_id is not None:
                    current.spec_id = line.spec_id
        elif operation == "add" and product:
            before = current.quantity if current else 0
            next_qty = min(99, product.stock_quantity, before + line.quantity)
            if next_qty <= before:
                continue
            added += next_qty - before
            if current:
                current.quantity, current.label = next_qty, product.name
                if line.spec_id is not None:
                    current.spec_id = line.spec_id
            else:
                db.add(ConsumerCartLine(user_id=user.id, product_id=product.id, spec_id=line.spec_id, label=product.name,
                                        quantity=next_qty, selected=True))
        elif current is not None and operation == "quantity" and product and product.stock_quantity > 0:
            current.quantity = min(product.stock_quantity, line.quantity)
        elif current is not None and operation == "select":
            current.selected = line.selected
        elif current is not None and operation == "remove":
            db.delete(current)
    if operation in ("merge", "add"):
        db.add(ConsumerCartMerge(user_id=user.id, request_id=payload.request_id))
    db.commit()
    return _cart(db, user.id, added)

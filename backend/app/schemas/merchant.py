"""Private merchant API contracts."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.catalog import StoreOut


Money = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]
ProductStatus = Literal["draft", "on_sale", "off_sale"]


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=1024)


class TokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


class MerchantStoreOut(StoreOut):
    status: Literal["draft", "active", "inactive"]


class MerchantProfileOut(BaseModel):
    user_id: uuid.UUID
    email: str
    merchant_id: uuid.UUID
    business_name: str
    qualification_status: Literal['unverified', 'pending', 'approved', 'rejected']
    stores: list[MerchantStoreOut]


class MerchantProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    store_id: uuid.UUID
    category_id: uuid.UUID
    sku: str
    name: str
    description: str | None
    unit: str
    price: Decimal
    list_price: Decimal | None
    stock_quantity: int
    origin_place: str | None
    image_url: str | None
    status: ProductStatus


class ProductCreateIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    store_id: uuid.UUID
    category_id: uuid.UUID
    sku: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=150)
    description: str | None = Field(default=None, max_length=5000)
    unit: str = Field(min_length=1, max_length=32)
    price: Money
    list_price: Money | None = None
    stock_quantity: int = Field(default=0, ge=0, le=1_000_000_000)
    origin_place: str | None = Field(default=None, max_length=150)
    image_url: str | None = Field(default=None, max_length=2048)
    status: ProductStatus = "draft"


class ProductUpdateIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    category_id: uuid.UUID | None = None
    sku: str | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=150)
    description: str | None = Field(default=None, max_length=5000)
    unit: str | None = Field(default=None, min_length=1, max_length=32)
    price: Money | None = None
    list_price: Money | None = None
    origin_place: str | None = Field(default=None, max_length=150)
    image_url: str | None = Field(default=None, max_length=2048)
    status: ProductStatus | None = None


class StockAdjustIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    request_id: uuid.UUID
    delta: int = Field(ge=-1_000_000_000, le=1_000_000_000)
    reason: str = Field(min_length=3, max_length=160)

    @field_validator("delta")
    @classmethod
    def delta_not_zero(cls, value: int) -> int:
        if value == 0:
            raise ValueError("库存变化量不能为 0")
        return value


class InventoryMovementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    request_id: uuid.UUID
    delta: int
    quantity_before: int
    quantity_after: int
    reason: str
    created_at: datetime

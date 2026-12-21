"""Private merchant API contracts."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.catalog import ProductSpecOut, StoreOut


Money = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]
ProductStatus = Literal["draft", "on_sale", "off_sale"]
ProductReviewStatus = Literal["unsubmitted", "pending", "approved", "rejected"]


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=1024)


class TokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


class MerchantStoreOut(StoreOut):
    status: Literal["draft", "active", "inactive"]
    uploaded_logo: bool = False
    uploaded_cover: bool = False


class StoreProfileIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    description: str | None = Field(default=None, max_length=5000)
    province: str | None = Field(default=None, max_length=80)
    city: str | None = Field(default=None, max_length=80)
    district: str | None = Field(default=None, max_length=80)
    address_line: str | None = Field(default=None, max_length=255)
    concierge_name: str | None = Field(default=None, max_length=60)
    concierge_wechat: str | None = Field(default=None, max_length=64)
    concierge_phone: str | None = Field(default=None, max_length=32)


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
    review_status: ProductReviewStatus
    review_note: str | None
    review_submitted_at: datetime | None
    reviewed_at: datetime | None
    has_image: bool = False
    image_ids: list[str] = Field(default_factory=list)
    specs: list[ProductSpecOut] = Field(default_factory=list)
    is_presale: bool = False
    solar_term: str | None = None
    presale_ship_date: date | None = None
    presale_limit: int | None = None
    presale_sold_count: int = 0


class ProductSpecCreateIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    label: str = Field(min_length=1, max_length=60)
    sku: str = Field(min_length=1, max_length=64)
    unit: str = Field(min_length=1, max_length=32)
    price: Money
    list_price: Money | None = None
    stock_quantity: int = Field(default=0, ge=0, le=1_000_000_000)
    sort_order: int = Field(default=0, ge=0, le=10000)
    is_default: bool = False
    is_active: bool = True


class ProductSpecUpdateIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    label: str | None = Field(default=None, min_length=1, max_length=60)
    sku: str | None = Field(default=None, min_length=1, max_length=64)
    unit: str | None = Field(default=None, min_length=1, max_length=32)
    price: Money | None = None
    list_price: Money | None = None
    stock_quantity: int | None = Field(default=None, ge=0, le=1_000_000_000)
    stock_delta: int | None = Field(default=None, ge=-1_000_000, le=1_000_000)
    expected_stock_quantity: int | None = Field(default=None, ge=0, le=1_000_000_000)
    sort_order: int | None = Field(default=None, ge=0, le=10000)
    is_default: bool | None = None
    is_active: bool | None = None


class ProductGalleryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected: list[str] = Field(max_length=6)
    order: list[str] = Field(min_length=1, max_length=6)


class ProductCreateIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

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
    is_presale: bool = False
    solar_term: str | None = Field(default=None, max_length=32)
    presale_ship_date: date | None = None
    presale_limit: int | None = Field(default=None, gt=0, le=100000)


class ProductUpdateIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    category_id: uuid.UUID | None = None
    sku: str | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=150)
    description: str | None = Field(default=None, max_length=5000)
    unit: str | None = Field(default=None, min_length=1, max_length=32)
    price: Money | None = None
    list_price: Money | None = None
    origin_place: str | None = Field(default=None, max_length=150)
    is_presale: bool | None = None
    solar_term: str | None = Field(default=None, max_length=32)
    presale_ship_date: date | None = None
    presale_limit: int | None = Field(default=None, gt=0, le=100000)


class ProductReviewDecisionIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    decision: Literal["approved", "rejected"]
    note: str = Field(default="", max_length=1000)

    @field_validator("note")
    @classmethod
    def rejection_reason(cls, value: str, info):
        if info.data.get("decision") == "rejected" and len(value.strip()) < 5:
            raise ValueError("驳回原因至少填写 5 个字符")
        return value


class ProductReviewEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    actor_user_id: uuid.UUID
    action: str
    note: str | None
    created_at: datetime


class StockAdjustIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    request_id: uuid.UUID
    spec_id: uuid.UUID | None = None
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

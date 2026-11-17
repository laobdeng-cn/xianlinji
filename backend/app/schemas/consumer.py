"""Validated consumer identity, address, and checkout contracts."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class WechatCodeIn(BaseModel):
    code: str = Field(min_length=4, max_length=256)


class DevLoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=1024)


class ConsumerTokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


class ConsumerProfileOut(BaseModel):
    id: uuid.UUID
    nickname: str


class AddressIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    recipient_name: str = Field(min_length=1, max_length=80)
    recipient_phone: str = Field(min_length=7, max_length=32, pattern=r"^\+?[0-9][0-9 -]{6,30}$")
    province: str = Field(min_length=1, max_length=80)
    city: str = Field(min_length=1, max_length=80)
    district: str = Field(min_length=1, max_length=80)
    detail: str = Field(min_length=3, max_length=255)
    is_default: bool = False


class AddressOut(AddressIn):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID


class OrderLineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: uuid.UUID
    quantity: int = Field(ge=1, le=99)


class CreateOrderIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    client_request_id: uuid.UUID
    address_id: uuid.UUID
    items: list[OrderLineIn] = Field(min_length=1, max_length=30)
    buyer_note: str | None = Field(default=None, max_length=200)

    @field_validator("items")
    @classmethod
    def no_repeated_items(cls, value: list[OrderLineIn]):
        ids = [line.product_id for line in value]
        if len(ids) != len(set(ids)):
            raise ValueError("同一商品不得重复提交，请先合并购物车数量")
        return value


class OrderItemOut(BaseModel):
    id: uuid.UUID
    product_id: uuid.UUID
    name: str
    unit: str
    unit_price: Decimal
    quantity: int
    line_total: Decimal


class LogisticsEventOut(BaseModel):
    id: uuid.UUID
    event_type: str
    description: str
    created_at: datetime
    source: str


class AfterSaleHistoryOut(BaseModel):
    id: uuid.UUID
    action: str
    note: str | None
    created_at: datetime


class RefundAuditOut(BaseModel):
    id: uuid.UUID
    source: str
    action: str
    created_at: datetime


class RefundOut(BaseModel):
    id: uuid.UUID
    out_refund_no: str
    amount: str
    status: str
    exception_code: str | None
    requested_at: datetime | None
    verified_at: datetime | None
    events: list[RefundAuditOut]
    funds_settled: bool


class AfterSaleOut(BaseModel):
    id: uuid.UUID
    merchant_order_id: uuid.UUID
    status: str
    reason: str
    requested_amount: Decimal
    created_at: datetime
    review_note: str | None
    reviewed_at: datetime | None
    events: list[AfterSaleHistoryOut]
    refund: RefundOut | None = None
    funds_settled: bool
    notice: str


class StoreOrderOut(BaseModel):
    id: uuid.UUID
    store_id: uuid.UUID
    store_name: str
    status: str
    subtotal_amount: Decimal
    shipping_carrier: str | None = None
    shipping_tracking: str | None = None
    shipped_at: datetime | None = None
    completed_at: datetime | None = None
    logistics: list[LogisticsEventOut] = []
    after_sale: AfterSaleOut | None = None
    items: list[OrderItemOut]


class OrderOut(BaseModel):
    id: uuid.UUID
    status: str
    total_amount: Decimal
    created_at: datetime
    expires_at: datetime
    recipient_name: str
    recipient_phone: str
    address_text: str
    buyer_note: str | None
    stores: list[StoreOrderOut]

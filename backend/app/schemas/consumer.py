"""Validated consumer identity, address, and checkout contracts."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from app.schemas.delivery import DeliveryWindowOut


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
    gender: str | None = None
    birthday: date | None = None
    region: str | None = None
    bio: str | None = None
    avatar_url: str | None = None


ConsumerPolicyKind = Literal["terms", "privacy"]


class PolicyDocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    kind: ConsumerPolicyKind
    version: str
    title: str
    body: str
    effective_at: datetime


class PolicyConsentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    versions: dict[ConsumerPolicyKind, Annotated[str, Field(min_length=1, max_length=64)]] = Field(
        min_length=1, max_length=2,
    )


class PolicyConsentRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    kind: ConsumerPolicyKind
    version: str
    accepted_at: datetime


class PolicyConsentStatusOut(BaseModel):
    documents: list[PolicyDocumentOut]
    records: list[PolicyConsentRecordOut]
    required: bool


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
    spec_id: uuid.UUID | None = None
    quantity: int = Field(ge=1, le=99)


class CheckoutQuoteIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    address_id: uuid.UUID | None = None
    fulfillment_mode: Literal["delivery", "pickup"] = "delivery"
    pickup_point_id: uuid.UUID | None = None
    pickup_contact_name: str | None = Field(default=None, min_length=1, max_length=80)
    pickup_contact_phone: str | None = Field(default=None, min_length=7, max_length=32, pattern=r"^\+?[0-9][0-9 -]{6,30}$")
    use_wallet: bool = False
    points_to_use: int = Field(default=0, ge=0, le=100000, strict=True)
    coupon_id: uuid.UUID | None = None
    items: list[OrderLineIn] = Field(min_length=1, max_length=30)
    delivery_slots: dict[uuid.UUID, uuid.UUID] = Field(default_factory=dict, max_length=30)

    @field_validator("items")
    @classmethod
    def no_repeated_items(cls, value: list[OrderLineIn]):
        keys = [(line.product_id, line.spec_id) for line in value]
        if len(keys) != len(set(keys)):
            raise ValueError("同一商品的相同规格不得重复提交，请先合并购物车数量")
        return value

    @model_validator(mode="after")
    def validate_fulfillment_destination(self):
        if self.fulfillment_mode == "delivery" and self.address_id is None:
            raise ValueError("快递或同城配送必须选择收货地址")
        if self.fulfillment_mode == "pickup" and self.pickup_point_id is None:
            raise ValueError("本地自提必须选择自提点")
        return self


class CreateOrderIn(CheckoutQuoteIn):
    client_request_id: uuid.UUID
    buyer_note: str | None = Field(default=None, max_length=200)
    quote_token: str | None = Field(default=None, min_length=1, max_length=1024)
    from_cart: bool = False
    promotion_tokens: dict[uuid.UUID, Annotated[str, Field(max_length=1024)]] = Field(default_factory=dict, max_length=30)
    live_tokens: dict[uuid.UUID, Annotated[str, Field(max_length=1024)]] = Field(default_factory=dict, max_length=30)


class PackedBatchOut(BaseModel):
    id: uuid.UUID
    code: str
    origin: str
    growing: str
    harvested_on: date | None
    quantity: int


class OrderItemOut(BaseModel):
    id: uuid.UUID
    points_discount: int = 0
    coupon_discount: int = 0
    trace_batches: list[PackedBatchOut] = Field(default_factory=list)
    product_id: uuid.UUID
    spec_id: uuid.UUID | None = None
    spec_label: str | None = None
    name: str
    unit: str
    unit_price: Decimal
    quantity: int
    line_total: Decimal
    refundable_quantity: int
    review_submitted: bool = False
    shipped_quantity: int | None = None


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
    total_refund_cents: int = 0
    wechat_refund_cents: int = 0
    wallet_refund_cents: int = 0
    wallet_principal_refund_cents: int = 0
    wallet_bonus_refund_cents: int = 0
    wechat_refund_amount: str = "0.00"
    wallet_refund_amount: str = "0.00"
    wallet_principal_refund_amount: str = "0.00"
    wallet_bonus_refund_amount: str = "0.00"
    status: str
    exception_code: str | None
    requested_at: datetime | None
    verified_at: datetime | None
    events: list[RefundAuditOut]
    funds_settled: bool


class AfterSaleItemOut(BaseModel):
    order_item_id: uuid.UUID
    name: str
    unit: str
    quantity: int
    amount: str


class AfterSaleOptionsOut(BaseModel):
    in_progress: bool
    whole_order_available: bool
    items_available: bool
    fulfillment_skipped: bool


class AfterSaleReturnAddressOut(BaseModel):
    recipient: str
    phone: str
    detail: str


class AfterSaleWaybillOut(BaseModel):
    carrier: str
    number: str


class AfterSaleOut(BaseModel):
    id: uuid.UUID
    points_return: int = 0
    merchant_order_id: uuid.UUID
    status: str
    kind: Literal["refund_only", "return_refund"] = "refund_only"
    return_address: AfterSaleReturnAddressOut | None = None
    return_waybill: AfterSaleWaybillOut | None = None
    return_tracking: list[LogisticsEventOut] = Field(default_factory=list)
    reason: str
    requested_amount: Decimal
    scope: Literal["items", "whole_order"]
    items: list[AfterSaleItemOut]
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
    points_discount: int = 0
    coupon_discount: int = 0
    delivery_fee: Decimal = Decimal("0.00")
    delivery_slot: DeliveryWindowOut | None = None
    shipping_carrier: str | None = None
    shipping_tracking: str | None = None
    shipped_at: datetime | None = None
    completed_at: datetime | None = None
    shipment_reminded_at: datetime | None = None
    receipt_due_at: datetime | None = None
    receipt_extended_at: datetime | None = None
    logistics: list[LogisticsEventOut] = []
    after_sale: AfterSaleOut | None = None
    after_sales: list[AfterSaleOut]
    after_sale_options: AfterSaleOptionsOut
    after_sale_count: int
    items: list[OrderItemOut]


class OrderOut(BaseModel):
    id: uuid.UUID
    status: str
    total_amount: Decimal
    points_applied: int = 0
    coupon_discount: int = 0
    wallet_applied_cents: int = 0
    cash_payable_amount: Decimal | None = None
    created_at: datetime
    expires_at: datetime
    paid_at: datetime | None = None
    payment_method: Literal["wechat", "wallet", "wallet_wechat"] | None = None
    payment_pending_confirmation: bool = False
    payment_requires_review: bool = False
    refund_amount: Decimal | None = None
    fulfillment_mode: Literal["delivery", "pickup"] = "delivery"
    pickup_point_name: str | None = None
    pickup_point_address: str | None = None
    pickup_hours: str | None = None
    pickup_code: str | None = None
    pickup_verified_at: datetime | None = None
    recipient_name: str
    recipient_phone: str
    address_text: str
    buyer_note: str | None
    stores: list[StoreOrderOut]


class PaymentStatusRefreshOut(BaseModel):
    order: OrderOut
    retry_after_seconds: int


OrderFeedFilter = Literal["all", "pending_payment", "awaiting_fulfillment", "shipped", "completed", "review", "after_sale"]


class OrderFeedIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    filter: OrderFeedFilter = "all"
    q: str = Field(default="", max_length=150)
    limit: int = Field(default=20, ge=1, le=50)
    before_order_id: uuid.UUID | None = None
    reviewed_item_ids: set[uuid.UUID] = Field(default_factory=set)


class OrderFeedOut(BaseModel):
    items: list[OrderOut]
    counts: dict[OrderFeedFilter, int]
    next_before_order_id: uuid.UUID | None


class OrderCountsOut(BaseModel):
    pending_payment: int
    shipped: int

"""Contracts for local delivery and read-only checkout quotes."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

RegionName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class DeliveryRuleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    province: RegionName
    city: RegionName
    districts: list[RegionName] = Field(min_length=1, max_length=30)
    fee: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    free_shipping_threshold: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    express_enabled: bool = False
    express_fee: Decimal = Field(default=Decimal("0.00"), ge=0, max_digits=10, decimal_places=2)
    express_free_threshold: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)

    @field_validator("districts")
    @classmethod
    def unique_districts(cls, districts):
        return list(dict.fromkeys(districts))


class DeliverySlotIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    capacity: int = Field(ge=1, le=10000)

    @model_validator(mode="after")
    def end_follows_start(self):
        if self.ends_at <= self.starts_at:
            raise ValueError("结束时间必须晚于开始时间")
        return self


class DeliverySlotPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


class DeliveryWindowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    starts_at: datetime
    ends_at: datetime


class DeliverySlotOut(DeliveryWindowOut):
    capacity: int
    enabled: bool
    booked: int


class MerchantDeliveryOut(BaseModel):
    rule: DeliveryRuleIn | None
    slots: list[DeliverySlotOut]


class QuoteLineOut(BaseModel):
    product_id: UUID
    spec_id: UUID | None = None
    spec_label: str | None = None
    name: str
    unit_price: Decimal


class PickupPointBriefOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    district: str
    address: str
    pickup_hours: str
    contact_name: str
    contact_phone: str


class StoreQuoteOut(BaseModel):
    store_id: UUID
    store_name: str
    mode: Literal["legacy", "local", "express", "pickup"]
    subtotal_amount: Decimal
    points_discount: int = 0
    coupon_discount: int = 0
    delivery_fee: Decimal
    free_shipping_threshold: Decimal | None = None
    free_shipping_applied: bool = False
    slots: list[DeliveryWindowOut]
    selected_slot_id: UUID | None = None
    delivery_issue: Literal["address_out_of_range", "slot_unavailable", "no_slots", "delivery_paused"] | None = None
    lines: list[QuoteLineOut] = Field(default_factory=list)


class CheckoutQuoteOut(BaseModel):
    stores: list[StoreQuoteOut]
    goods_amount: Decimal
    delivery_amount: Decimal | None
    total_amount: Decimal | None
    coupon_points_stackable: bool = False
    points_limit: int = 0
    points_applied: int = 0
    coupon_discount: int = 0
    coupon_id: UUID | None = None
    wallet_balance_cents: int = 0
    wallet_applied_cents: int = 0
    cash_payable_amount: Decimal | None = None
    fulfillment_mode: Literal["delivery", "pickup"] = "delivery"
    pickup_point: PickupPointBriefOut | None = None
    quote_token: str | None = None
    expires_at: datetime | None = None

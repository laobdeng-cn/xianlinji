"""Public response DTOs; never expose merchant credentials or user records."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    parent_id: uuid.UUID | None
    name: str
    slug: str
    sort_order: int


class StoreOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    merchant_id: uuid.UUID
    name: str
    slug: str
    description: str | None
    logo_url: str | None
    cover_url: str | None
    province: str | None
    city: str | None
    district: str | None
    address_line: str | None
    latitude: Decimal | None
    longitude: Decimal | None
    concierge_name: str | None = None
    concierge_wechat: str | None = None
    concierge_phone: str | None = None


class ProductSpecOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    label: str
    sku: str
    unit: str
    price: Decimal
    list_price: Decimal | None = None
    stock_quantity: int
    sort_order: int = 0
    is_default: bool = False
    is_active: bool = True


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    store_id: uuid.UUID
    category_id: uuid.UUID
    name: str
    description: str | None
    unit: str
    price: Decimal
    list_price: Decimal | None
    stock_quantity: int
    origin_place: str | None
    image_url: str | None
    image_urls: list[str] = Field(default_factory=list)
    specs: list[ProductSpecOut] = Field(default_factory=list, validation_alias="active_specs")
    is_presale: bool = False
    solar_term: str | None = None
    presale_ship_date: date | None = None
    presale_limit: int | None = None
    presale_sold_count: int = 0


T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int

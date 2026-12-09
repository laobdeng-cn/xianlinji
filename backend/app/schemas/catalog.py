"""Public response DTOs; never expose merchant credentials or user records."""

import uuid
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


T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int

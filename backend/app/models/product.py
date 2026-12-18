"""Merchant store inventory item with independent pricing and stock."""

import uuid
from decimal import Decimal

from datetime import date, datetime

from sqlalchemy import Boolean, JSON, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class Product(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("store_id", "sku", name="uq_products_store_sku"),
        CheckConstraint("price >= 0", name="ck_products_price"),
        CheckConstraint("list_price IS NULL OR list_price >= 0", name="ck_products_list_price"),
        CheckConstraint("stock_quantity >= 0", name="ck_products_stock_quantity"),
        CheckConstraint("status IN ('draft', 'on_sale', 'off_sale')", name="ck_products_status"),
        CheckConstraint("review_status IN ('unsubmitted', 'pending', 'approved', 'rejected')", name="ck_products_review_status"),
        CheckConstraint("jsonb_typeof(gallery_storage_keys) = 'array' AND jsonb_array_length(gallery_storage_keys) <= 5",
                        name="ck_products_gallery_size").ddl_if(dialect="postgresql"),
        Index("ix_products_store_status", "store_id", "status"),
        Index("ix_products_review_status_submitted", "review_status", "review_submitted_at"),
        Index("ix_products_category_id", "category_id"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stores.id", ondelete="RESTRICT"), nullable=False
    )
    category_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False
    )
    sku: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    list_price: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    stock_quantity: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    origin_place: Mapped[str | None] = mapped_column(String(150), nullable=True)
    image_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="draft")
    review_status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="unsubmitted")
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewer_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    image_storage_key: Mapped[str | None] = mapped_column(String(90), nullable=True)
    gallery_storage_keys: Mapped[list[str]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=False, server_default=text("'[]'"),
    )
    # Soft deletion keeps historical inventory data intact.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Phase 4 P0: Seasonal solar-term pre-sale configuration.
    is_presale: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    solar_term: Mapped[str | None] = mapped_column(String(32), nullable=True)
    presale_ship_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    presale_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    presale_sold_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    specs: Mapped[list["ProductSpec"]] = relationship(
        "ProductSpec",
        back_populates="product",
        order_by="ProductSpec.sort_order, ProductSpec.created_at",
        lazy="selectin",
        cascade="all, delete-orphan",
    )

    @property
    def active_specs(self) -> list["ProductSpec"]:
        return [spec for spec in (self.specs or []) if spec.is_active]

    @property
    def has_image(self) -> bool:
        return bool(self.image_storage_key or self.image_url)

    @property
    def image_ids(self) -> list[str]:
        keys = ([self.image_storage_key] if self.image_storage_key else []) + (self.gallery_storage_keys or [])
        return [key.removesuffix(".webp") for key in keys]

    @property
    def image_urls(self) -> list[str]:
        if self.image_storage_key:
            return [f"/api/v1/products/{self.id}/gallery/{photo_id}" for photo_id in self.image_ids]
        return [self.image_url] if self.image_url else []


class ProductSpec(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "product_specs"
    __table_args__ = (
        UniqueConstraint("product_id", "sku", name="uq_product_specs_product_sku"),
        CheckConstraint("price >= 0", name="ck_product_specs_price"),
        CheckConstraint("list_price IS NULL OR list_price >= 0", name="ck_product_specs_list_price"),
        CheckConstraint("stock_quantity >= 0", name="ck_product_specs_stock"),
        Index("ix_product_specs_product_sort", "product_id", "sort_order", "created_at"),
    )

    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"), nullable=False,
    )
    label: Mapped[str] = mapped_column(String(60), nullable=False)
    sku: Mapped[str] = mapped_column(String(64), nullable=False)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    list_price: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    stock_quantity: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))

    product: Mapped[Product] = relationship("Product", back_populates="specs")

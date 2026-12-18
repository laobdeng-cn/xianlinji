"""Platform-managed Home CMS banners and storefront operational settings."""

from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, DateTime, Index, Integer, JSON, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class StorefrontBanner(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "storefront_banners"
    __table_args__ = (
        CheckConstraint("link_type IN ('category','product','live','membership','none')", name="ck_storefront_banners_link_type"),
        Index("ix_storefront_banners_active_sort", "is_active", "sort_order", "created_at"),
    )

    kicker: Mapped[str] = mapped_column(String(32), nullable=False, server_default="时令鲜采")
    title: Mapped[str] = mapped_column(String(60), nullable=False)
    headline: Mapped[str] = mapped_column(String(80), nullable=False, server_default="")
    caption: Mapped[str] = mapped_column(String(160), nullable=False, server_default="")
    image_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    image_storage_key: Mapped[str | None] = mapped_column(String(90), nullable=True)
    link_type: Mapped[str] = mapped_column(String(24), nullable=False, server_default="category")
    link_target: Mapped[str] = mapped_column(String(120), nullable=False, server_default="")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))


class StorefrontConfig(Base):
    __tablename__ = "storefront_configs"

    key: Mapped[str] = mapped_column(String(48), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON().with_variant(JSONB(), "postgresql"), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now(),
    )

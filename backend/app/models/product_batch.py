from datetime import date
from uuid import UUID

from sqlalchemy import CheckConstraint, Date, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class ProductBatch(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "product_batches"
    __table_args__ = (
        UniqueConstraint("product_id", "code", name="uq_product_batch_code"),
        CheckConstraint("status IN ('draft','pending','published','rejected','withdrawn')", name="ck_product_batch_status"),
        Index("ix_product_batches_status_updated", "status", "updated_at"),
    )

    product_id: Mapped[UUID] = mapped_column(ForeignKey("products.id", ondelete="RESTRICT"))
    code: Mapped[str] = mapped_column(String(48))
    origin: Mapped[str] = mapped_column(String(160))
    growing: Mapped[str] = mapped_column(Text)
    harvested_on: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), server_default="draft")
    review_note: Mapped[str | None] = mapped_column(String(300))


class ProductBatchEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "product_batch_events"
    __table_args__ = (Index("ix_batch_events_batch_created", "batch_id", "created_at"),)

    batch_id: Mapped[UUID] = mapped_column(ForeignKey("product_batches.id", ondelete="RESTRICT"))
    actor_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    action: Mapped[str] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(String(300))


class PackedBatch(Base):
    __tablename__ = "order_item_batches"
    __table_args__ = (CheckConstraint("quantity BETWEEN 1 AND 99", name="ck_order_item_batch_quantity"),)

    order_item_id: Mapped[UUID] = mapped_column(ForeignKey("order_items.id", ondelete="RESTRICT"), primary_key=True)
    batch_id: Mapped[UUID] = mapped_column(ForeignKey("product_batches.id", ondelete="RESTRICT"), primary_key=True)
    quantity: Mapped[int] = mapped_column()
    trace: Mapped[dict] = mapped_column(JSONB)

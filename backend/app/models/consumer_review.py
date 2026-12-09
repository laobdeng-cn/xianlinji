"""A moderated review belongs to one paid order line."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ConsumerReview(Base):
    __tablename__ = "consumer_reviews"
    __table_args__ = (
        CheckConstraint("score BETWEEN 1 AND 5 AND status IN ('pending','published','hidden')", name="ck_consumer_review_status"),
        Index("ix_consumer_reviews_status_created", "status", "created_at"),
    )
    order_item_id: Mapped[UUID] = mapped_column(ForeignKey("order_items.id", ondelete="RESTRICT"), primary_key=True)
    score: Mapped[int] = mapped_column(Integer)
    service: Mapped[dict] = mapped_column(JSONB)
    comment: Mapped[str] = mapped_column(String(500))
    tags: Mapped[list[str]] = mapped_column(JSONB)
    image_slots: Mapped[list[int]] = mapped_column(JSONB)
    anonymous: Mapped[bool] = mapped_column(Boolean)
    status: Mapped[str] = mapped_column(String(12), server_default="pending")
    moderation_note: Mapped[str | None] = mapped_column(String(300))
    moderated_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    reply: Mapped[str | None] = mapped_column(String(500))
    version: Mapped[int] = mapped_column(Integer, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ConsumerReviewImage(Base):
    __tablename__ = "consumer_review_images"
    __table_args__ = (CheckConstraint("slot BETWEEN 0 AND 3", name="ck_consumer_review_image_slot"),)
    order_item_id: Mapped[UUID] = mapped_column(ForeignKey("order_items.id", ondelete="RESTRICT"), primary_key=True)
    slot: Mapped[int] = mapped_column(primary_key=True)
    storage_key: Mapped[str] = mapped_column(String(60))

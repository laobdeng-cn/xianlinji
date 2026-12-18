"""Platform and store coupon campaigns and one claim per consumer."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import UUIDPrimaryKeyMixin


class CouponCampaign(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "coupon_campaigns"
    __table_args__ = (
        CheckConstraint(
            "quantity_limit > 0 AND minimum_cents >= 0 AND ends_at > starts_at AND ("
            "(discount_bps IS NULL AND discount_cents > 0 AND max_discount_cents IS NULL AND (minimum_cents = 0 OR (minimum_cents > 1 AND minimum_cents > discount_cents))) OR "
            "(discount_bps BETWEEN 100 AND 9900 AND discount_cents = 0 AND max_discount_cents > 0 AND minimum_cents > 1))",
            name="ck_coupon_campaign_rules",
        ),
        CheckConstraint("coupon_kind IN ('reduction','discount','new','shop')", name="ck_coupon_campaign_kind"),
        CheckConstraint(
            "(scope_type = 'all' AND store_id IS NULL AND category_id IS NULL) OR "
            "(scope_type = 'store' AND store_id IS NOT NULL AND category_id IS NULL) OR "
            "(scope_type = 'category' AND category_id IS NOT NULL AND store_id IS NULL)",
            name="ck_coupon_campaign_scope",
        ),
        Index("ix_coupon_campaigns_store_id", "store_id"),
        Index("ix_coupon_campaigns_category_id", "category_id"),
    )
    request_id: Mapped[UUID] = mapped_column(unique=True)
    title: Mapped[str] = mapped_column(String(80))
    coupon_kind: Mapped[str] = mapped_column(String(16), nullable=False, server_default="reduction")
    scope_type: Mapped[str] = mapped_column(String(16), nullable=False, server_default="all")
    store_id: Mapped[UUID | None] = mapped_column(ForeignKey("stores.id", ondelete="RESTRICT"), nullable=True)
    category_id: Mapped[UUID | None] = mapped_column(ForeignKey("categories.id", ondelete="RESTRICT"), nullable=True)
    minimum_cents: Mapped[int] = mapped_column(Integer)
    discount_cents: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    discount_bps: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_discount_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    new_user_only: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    quantity_limit: Mapped[int] = mapped_column(Integer)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CouponClaim(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "coupon_claims"
    __table_args__ = (
        UniqueConstraint("campaign_id", "user_id", name="uq_coupon_campaign_user"),
        Index("ix_coupon_claim_user_created", "user_id", "created_at"),
        CheckConstraint("(status = 'available' AND order_id IS NULL) OR (status IN ('held','used') AND order_id IS NOT NULL)",
                        name="ck_coupon_claim_state"),
    )
    campaign_id: Mapped[UUID] = mapped_column(ForeignKey("coupon_campaigns.id", ondelete="RESTRICT"))
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    status: Mapped[str] = mapped_column(String(12), server_default="available")
    order_id: Mapped[UUID | None] = mapped_column(ForeignKey("consumer_orders.id", ondelete="RESTRICT"), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

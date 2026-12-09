"""Single-level product referrals and the append-only commission ledger."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class AffiliateProfile(TimestampMixin, Base):
    __tablename__ = "affiliate_profiles"
    __table_args__ = (
        CheckConstraint("status IN ('pending','approved','rejected','disabled')", name="ck_affiliate_profile_status"),
        Index("ix_affiliate_profiles_status_created", "status", "created_at"),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="pending")
    review_note: Mapped[str | None] = mapped_column(String(500))
    reviewed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AffiliateRate(TimestampMixin, Base):
    __tablename__ = "affiliate_rates"
    __table_args__ = (CheckConstraint("rate_bps BETWEEN 0 AND 10000", name="ck_affiliate_rate_bounds"),)

    product_id: Mapped[UUID] = mapped_column(ForeignKey("products.id", ondelete="RESTRICT"), primary_key=True)
    rate_bps: Mapped[int] = mapped_column(Integer, nullable=False)


class AffiliateLink(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "affiliate_links"
    __table_args__ = (UniqueConstraint("promoter_id", "product_id", name="uq_affiliate_link_promoter_product"),)

    promoter_id: Mapped[UUID] = mapped_column(ForeignKey("affiliate_profiles.user_id", ondelete="RESTRICT"), nullable=False)
    product_id: Mapped[UUID] = mapped_column(ForeignKey("products.id", ondelete="RESTRICT"), nullable=False)


class AffiliateAttribution(TimestampMixin, Base):
    __tablename__ = "affiliate_attributions"
    __table_args__ = (
        CheckConstraint("rate_bps BETWEEN 1 AND 10000", name="ck_affiliate_attribution_rate"),
        CheckConstraint("commission_cents >= 0", name="ck_affiliate_attribution_amount"),
        Index("ix_affiliate_attributions_link", "link_id"),
    )

    order_item_id: Mapped[UUID] = mapped_column(ForeignKey("order_items.id", ondelete="RESTRICT"), primary_key=True)
    link_id: Mapped[UUID] = mapped_column(ForeignKey("affiliate_links.id", ondelete="RESTRICT"), nullable=False)
    rate_bps: Mapped[int] = mapped_column(Integer, nullable=False)
    commission_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)


class AffiliateLedgerEntry(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "affiliate_ledger_entries"
    __table_args__ = (
        Index("uq_affiliate_ledger_item_kind", "order_item_id", "kind", unique=True,
              postgresql_where=text("after_sale_request_id IS NULL")),
        UniqueConstraint("order_item_id", "after_sale_request_id", name="uq_affiliate_ledger_refund"),
        CheckConstraint("(kind = 'earned' AND amount_cents > 0 AND after_sale_request_id IS NULL) "
                        "OR (kind = 'reversed' AND amount_cents < 0)",
                        name="ck_affiliate_ledger_kind_amount"),
    )

    order_item_id: Mapped[UUID] = mapped_column(
        ForeignKey("affiliate_attributions.order_item_id", ondelete="RESTRICT"), nullable=False,
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    after_sale_request_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("after_sale_requests.id", name="fk_affiliate_ledger_after_sale", ondelete="RESTRICT"),
    )

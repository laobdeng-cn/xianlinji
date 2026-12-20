"""Payment-provider refund cases are independent from merchant after-sale approvals."""
import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class RefundRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "refund_records"
    __table_args__ = (
        UniqueConstraint("after_sale_request_id", name="uq_refund_after_sale"),
        UniqueConstraint("out_refund_no", name="uq_refund_out_refund_no"),
        CheckConstraint("refund_cents > 0 AND total_cents >= refund_cents", name="ck_refund_amount"),
        CheckConstraint(
            "state IN ('submitting','processing','succeeded','closed','abnormal','verification_required')",
            name="ck_refund_state",
        ),
        Index("ix_refund_records_state_created", "state", "created_at"),
        Index("ix_refund_records_consumer_order", "consumer_order_id"),
        Index("ix_refund_records_wechat_accepted", "wx_accepted_at"),
    )
    after_sale_request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("after_sale_requests.id", ondelete="RESTRICT"), nullable=False,
    )
    consumer_order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("consumer_orders.id", ondelete="RESTRICT"), nullable=False,
    )
    out_refund_no: Mapped[str] = mapped_column(String(64), nullable=False)
    original_transaction_id: Mapped[str] = mapped_column(String(64), nullable=False)
    refund_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    total_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    wechat_refund_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    wallet_refund_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    wallet_principal_refund_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    wallet_bonus_refund_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    state: Mapped[str] = mapped_column(String(32), nullable=False, server_default="submitting")
    wx_refund_id: Mapped[str | None] = mapped_column(String(64))
    exception_code: Mapped[str | None] = mapped_column(String(120))
    requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    wx_accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RefundEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "refund_events"
    __table_args__ = (
        UniqueConstraint("provider_event_id", name="uq_refund_event_provider_id"),
        Index("ix_refund_events_refund_created", "refund_id", "created_at"),
    )
    refund_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("refund_records.id", ondelete="RESTRICT"), nullable=False,
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"),
    )
    source: Mapped[str] = mapped_column(String(24), nullable=False)
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    note: Mapped[str | None] = mapped_column(String(250))
    provider_event_id: Mapped[str | None] = mapped_column(String(100))

"""Invoice application, issuance artifact and saved account title."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, LargeBinary, String, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import UUIDPrimaryKeyMixin


class InvoiceTitle(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "consumer_invoice_titles"
    __table_args__ = (UniqueConstraint("user_id", "name", "tax_id", name="uq_consumer_invoice_title"),)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(12))
    name: Mapped[str] = mapped_column(String(100))
    tax_id: Mapped[str] = mapped_column(String(32))


class InvoiceRequest(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "invoice_requests"
    __table_args__ = (
        CheckConstraint("amount_cents > 0 AND status IN ('pending','issued','failed')", name="ck_invoice_request_state"),
        UniqueConstraint("merchant_order_id", "client_request_id", name="uq_invoice_request_retry"),
        Index("uq_invoice_active_store_order", "merchant_order_id", unique=True,
              postgresql_where=text("status IN ('pending','issued')")),
        Index("ix_invoice_status_requested", "status", "requested_at"),
    )
    merchant_order_id: Mapped[UUID] = mapped_column(ForeignKey("merchant_orders.id", ondelete="RESTRICT"))
    client_request_id: Mapped[UUID]
    kind: Mapped[str] = mapped_column(String(12))
    title_kind: Mapped[str] = mapped_column(String(12))
    title_name: Mapped[str] = mapped_column(String(100))
    tax_id: Mapped[str] = mapped_column(String(32))
    content: Mapped[str] = mapped_column(String(12))
    amount_cents: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(12), server_default="pending")
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    invoice_number: Mapped[str | None] = mapped_column(String(60), unique=True)
    reviewer_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    failure: Mapped[str | None] = mapped_column(String(300))
    pdf_data: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)

"""One durable WeChat shipment report per verified payment order."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin

REPORT_STATES = ("queued", "processing", "retry_wait", "synced", "needs_review")


class WechatShippingReport(TimestampMixin, Base):
    __tablename__ = "wechat_shipping_reports"
    __table_args__ = (
        CheckConstraint("status IN ('queued','processing','retry_wait','synced','needs_review')",
                        name="ck_wechat_shipping_report_status"),
        CheckConstraint("attempts >= 0", name="ck_wechat_shipping_report_attempts"),
        Index("ix_wechat_shipping_reports_due", "status", "available_at"),
    )

    order_id: Mapped[UUID] = mapped_column(ForeignKey("consumer_orders.id", ondelete="RESTRICT"), primary_key=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="queued")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rechecked_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    rechecked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_code: Mapped[str | None] = mapped_column(String(80))

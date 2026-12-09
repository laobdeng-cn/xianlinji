"""Offline imports of WeChat Pay daily transaction bills."""

import uuid
from datetime import date, datetime

from sqlalchemy import JSON, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import UUIDPrimaryKeyMixin


class WechatTradeBill(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "wechat_trade_bills"
    __table_args__ = (
        UniqueConstraint("merchant_no", "appid", "file_sha256", name="uq_wechat_trade_bill_file"),
        Index("ix_wechat_trade_bill_scope_day", "merchant_no", "appid", "bill_date", "created_at"),
    )

    bill_date: Mapped[date] = mapped_column(Date, nullable=False)
    merchant_no: Mapped[str] = mapped_column(String(10), nullable=False)
    appid: Mapped[str] = mapped_column(String(64), nullable=False)
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    imported_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    line_count: Mapped[int] = mapped_column(Integer, nullable=False)
    ignored_count: Mapped[int] = mapped_column(Integer, nullable=False)
    rows: Mapped[list[dict]] = mapped_column(JSON, nullable=False)


class WechatTradeBillReviewEvent(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "wechat_trade_bill_review_events"
    __table_args__ = (
        UniqueConstraint("merchant_no", "appid", "bill_date", "record_key", "revision",
                         name="uq_trade_bill_review_revision"),
        CheckConstraint("revision > 0", name="ck_trade_bill_review_revision"),
        CheckConstraint("action IN ('start','close','accept','reopen')", name="ck_trade_bill_review_action"),
    )

    merchant_no: Mapped[str] = mapped_column(String(10), nullable=False)
    appid: Mapped[str] = mapped_column(String(64), nullable=False)
    bill_date: Mapped[date] = mapped_column(Date, nullable=False)
    record_key: Mapped[str] = mapped_column(String(80), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    bill_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("wechat_trade_bills.id", ondelete="RESTRICT"), nullable=False)
    actor_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    action: Mapped[str] = mapped_column(String(10), nullable=False)
    note: Mapped[str] = mapped_column(String(500), nullable=False)
    evidence_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

"""Recorded manual acceptance outcomes for a WeChat Shop pilot."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import UUIDPrimaryKeyMixin


class WechatShopAcceptanceResult(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "wechat_shop_acceptance_results"
    __table_args__ = (
        CheckConstraint("status IN ('manual','passed','blocked')", name="ck_wechat_shop_acceptance_status"),
        Index("ix_wechat_shop_acceptance_scope", "store_id", "kind", "scope_key", "recorded_at"),
    )

    store_id: Mapped[UUID] = mapped_column(ForeignKey("stores.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(24))
    scope_key: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(12))
    note: Mapped[str] = mapped_column(Text)
    actor_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

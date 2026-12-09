"""Operational incidents and their audit history for WeChat Shop."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import UUIDPrimaryKeyMixin


class WechatShopAlert(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "wechat_shop_alerts"
    __table_args__ = (
        CheckConstraint(
            "(status IN ('open','handling') AND ended_at IS NULL) OR "
            "(status IN ('recovered','inactive') AND ended_at IS NOT NULL)",
            name="ck_wechat_shop_alert_lifecycle",
        ),
        Index("uq_wechat_shop_alert_active_scope", "store_id", "shop_appid", "kind", "subject",
              unique=True, postgresql_where=text("ended_at IS NULL")),
        Index("ix_wechat_shop_alert_store_time", "store_id", "opened_at"),
    )

    store_id: Mapped[UUID] = mapped_column(ForeignKey("stores.id", ondelete="CASCADE"))
    shop_appid: Mapped[str] = mapped_column(String(18))
    kind: Mapped[str] = mapped_column(String(16))
    subject: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(16), default="open")
    owner_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    revision: Mapped[int] = mapped_column(Integer, default=0)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_failure_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    evidence: Mapped[dict] = mapped_column(JSONB, default=dict)


class WechatShopAlertEvent(Base):
    __tablename__ = "wechat_shop_alert_events"

    alert_id: Mapped[UUID] = mapped_column(ForeignKey("wechat_shop_alerts.id", ondelete="CASCADE"), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(String(40))
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

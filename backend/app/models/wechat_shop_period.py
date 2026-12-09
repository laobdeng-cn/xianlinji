"""Published account days, their staged flows, and reverse review history."""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import BigInteger, Boolean, Date, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, JSON, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import UUIDPrimaryKeyMixin


class WechatShopPeriod(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "wechat_shop_periods"
    __table_args__ = (UniqueConstraint("store_id", "shop_appid", "day", name="uq_wechat_shop_period_day"),
                      Index("ix_wechat_shop_period_work", "store_id", "shop_appid", "due_at"))

    store_id: Mapped[UUID] = mapped_column(ForeignKey("stores.id", ondelete="CASCADE"))
    shop_appid: Mapped[str] = mapped_column(String(18))
    day: Mapped[date] = mapped_column(Date)
    generation: Mapped[int] = mapped_column(Integer, default=1)
    published_generation: Mapped[int | None] = mapped_column(Integer)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_page: Mapped[int] = mapped_column(Integer, default=1)
    cursor: Mapped[str | None] = mapped_column(Text)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease: Mapped[UUID | None] = mapped_column()
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failures: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(String(40))
    last_failure_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WechatShopPeriodFlow(Base):
    __tablename__ = "wechat_shop_period_flows"
    __table_args__ = (
        Index("ix_wechat_shop_period_flows_dirty", "period_id", "generation", postgresql_where=text("dirty")),
        Index("ix_wechat_shop_period_flows_order_refs", "order_refs", postgresql_using="gin"),
        Index("ix_wechat_shop_period_flows_refund_refs", "refund_refs", postgresql_using="gin"),
        Index("ix_wechat_shop_period_flows_order", "resolved_order"),
    )

    period_id: Mapped[UUID] = mapped_column(ForeignKey("wechat_shop_periods.id", ondelete="CASCADE"), primary_key=True)
    generation: Mapped[int] = mapped_column(Integer, primary_key=True)
    flow_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    kind: Mapped[int | None] = mapped_column(Integer)
    direction: Mapped[int | None] = mapped_column(Integer)
    cents: Mapped[int | None] = mapped_column(BigInteger)
    booked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    order_refs: Mapped[list[str]] = mapped_column(ARRAY(String(64)).with_variant(JSON(), "sqlite"))
    refund_refs: Mapped[list[str]] = mapped_column(ARRAY(String(64)).with_variant(JSON(), "sqlite"))
    issue: Mapped[str | None] = mapped_column(String(32))
    outcome: Mapped[str] = mapped_column(String(32))
    resolved_order: Mapped[str | None] = mapped_column(String(64))
    order_snapshot_id: Mapped[UUID | None] = mapped_column(ForeignKey("wechat_shop_orders.id", ondelete="SET NULL"))
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    dirty: Mapped[bool] = mapped_column(Boolean, default=True)


class WechatShopPeriodCase(Base):
    __tablename__ = "wechat_shop_period_cases"

    period_id: Mapped[UUID] = mapped_column(ForeignKey("wechat_shop_periods.id", ondelete="CASCADE"), primary_key=True)
    flow_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    status: Mapped[str] = mapped_column(String(16))
    outcome: Mapped[str] = mapped_column(String(32))
    revision: Mapped[int] = mapped_column(Integer)
    evidence_hash: Mapped[str] = mapped_column(String(64))
    owner_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class WechatShopPeriodEvent(Base):
    __tablename__ = "wechat_shop_period_events"
    __table_args__ = (
        # Cases can outlive the flows in an amended statement.
        ForeignKeyConstraint(
            ["period_id", "flow_id"], ["wechat_shop_period_cases.period_id", "wechat_shop_period_cases.flow_id"],
            ondelete="CASCADE",
        ),
    )

    period_id: Mapped[UUID] = mapped_column(primary_key=True)
    flow_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(16))
    outcome: Mapped[str] = mapped_column(String(32))
    note: Mapped[str | None] = mapped_column(Text)
    evidence_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

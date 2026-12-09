"""Read-only WeChat Shop snapshots, isolated from marketplace orders and refunds."""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import BigInteger, Boolean, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class WechatShopOrder(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "wechat_shop_orders"
    __table_args__ = (
        UniqueConstraint("store_id", "shop_appid", "order_id", name="uq_wechat_shop_order_external"),
        Index("ix_wechat_shop_order_store_updated", "store_id", "wechat_updated_at", "id"),
        Index("ix_wechat_shop_order_store_paid", "store_id", "shop_appid", "paid_at", postgresql_where=text("cash_paid")),
        Index("ix_wechat_shop_order_live_source", "store_id", "shop_appid", "source_finder_id", "source_live_id",
              postgresql_where=text("source_scene = 2")),
    )

    store_id: Mapped[UUID] = mapped_column(ForeignKey("stores.id", ondelete="RESTRICT"))
    shop_appid: Mapped[str] = mapped_column(String(18))
    order_id: Mapped[str] = mapped_column(String(64))
    status: Mapped[int] = mapped_column(Integer)
    order_amount_cents: Mapped[int | None] = mapped_column(BigInteger)
    freight_cents: Mapped[int | None] = mapped_column(BigInteger)
    wechat_created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    wechat_updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cash_paid: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    source_scene: Mapped[int | None] = mapped_column(Integer)
    source_finder_id: Mapped[str | None] = mapped_column(String(64))
    source_live_id: Mapped[str | None] = mapped_column(String(512))
    items: Mapped[list[dict]] = mapped_column(JSONB)
    unmatched_items: Mapped[int] = mapped_column(Integer)


class WechatShopSettlement(Base):
    __tablename__ = "wechat_shop_settlements"

    order_snapshot_id: Mapped[UUID] = mapped_column(ForeignKey("wechat_shop_orders.id", ondelete="CASCADE"), primary_key=True)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(32), index=True)
    settlement_day: Mapped[date | None] = mapped_column(Date, index=True)
    evidence: Mapped[dict] = mapped_column(JSONB)


class WechatShopSettlementJob(Base):
    __tablename__ = "wechat_shop_settlement_jobs"
    __table_args__ = (Index("ix_wechat_shop_settlement_jobs_due", "due_at", "order_snapshot_id",
                            postgresql_where=text("due_at IS NOT NULL")),)

    order_snapshot_id: Mapped[UUID] = mapped_column(ForeignKey("wechat_shop_orders.id", ondelete="CASCADE"), primary_key=True)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    request_version: Mapped[UUID] = mapped_column()
    lease: Mapped[UUID | None] = mapped_column()
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consecutive_failures: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    last_error: Mapped[str | None] = mapped_column(String(40))


class WechatShopSettlementReview(Base):
    __tablename__ = "wechat_shop_settlement_reviews"

    order_snapshot_id: Mapped[UUID] = mapped_column(ForeignKey("wechat_shop_settlements.order_snapshot_id", ondelete="CASCADE"),
                                                   primary_key=True)
    status: Mapped[str] = mapped_column(String(16), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    evidence_hash: Mapped[str] = mapped_column(String(64))
    owner_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class WechatShopSettlementReviewEvent(Base):
    __tablename__ = "wechat_shop_settlement_review_events"

    order_snapshot_id: Mapped[UUID] = mapped_column(ForeignKey("wechat_shop_settlement_reviews.order_snapshot_id", ondelete="CASCADE"),
                                                   primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(16))
    note: Mapped[str | None] = mapped_column(Text)
    evidence_hash: Mapped[str] = mapped_column(String(64))
    outcome: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class WechatShopRefund(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "wechat_shop_refunds"
    __table_args__ = (
        UniqueConstraint("store_id", "shop_appid", "refund_id", name="uq_wechat_shop_refund_external"),
        Index("ix_wechat_shop_refund_shop_order", "store_id", "shop_appid", "order_id"),
        Index("ix_wechat_shop_refund_store_updated", "store_id", "wechat_updated_at", "id"),
    )

    store_id: Mapped[UUID] = mapped_column(ForeignKey("stores.id", ondelete="RESTRICT"))
    shop_appid: Mapped[str] = mapped_column(String(18))
    refund_id: Mapped[str] = mapped_column(String(64))
    order_id: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(80))
    refund_type: Mapped[str | None] = mapped_column(String(40))
    amount_cents: Mapped[int | None] = mapped_column(BigInteger)
    product_id: Mapped[str | None] = mapped_column(String(64))
    sku_id: Mapped[str | None] = mapped_column(String(64))
    quantity: Mapped[int | None] = mapped_column(Integer)
    local_product_id: Mapped[UUID | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"))
    wechat_created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    wechat_updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class WechatShopSync(Base):
    __tablename__ = "wechat_shop_sync"

    store_id: Mapped[UUID] = mapped_column(ForeignKey("stores.id", ondelete="CASCADE"), primary_key=True)
    shop_appid: Mapped[str] = mapped_column(String(18), primary_key=True)
    kind: Mapped[str] = mapped_column(String(10), primary_key=True)
    checkpoint: Mapped[int | None] = mapped_column(BigInteger)
    run_start: Mapped[int | None] = mapped_column(BigInteger)
    run_end: Mapped[int | None] = mapped_column(BigInteger)
    window_start: Mapped[int | None] = mapped_column(BigInteger)
    window_end: Mapped[int | None] = mapped_column(BigInteger)
    manual: Mapped[bool] = mapped_column(default=False)
    cursor: Mapped[str | None] = mapped_column(Text)
    pending_ids: Mapped[list[str]] = mapped_column(JSONB, default=list)
    next_cursor: Mapped[str | None] = mapped_column(Text)
    lease: Mapped[UUID | None] = mapped_column()
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processed: Mapped[int] = mapped_column(Integer, default=0)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_failure_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_incremental_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_automatic_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_automatic_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consecutive_failures: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    authorization_blocked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(String(40))


class WechatShopLiveBinding(Base):
    __tablename__ = "wechat_shop_live_bindings"
    __table_args__ = (
        UniqueConstraint("store_id", "shop_appid", "finder_id", "live_id", name="uq_wechat_shop_live_source"),
    )

    session_id: Mapped[UUID] = mapped_column(ForeignKey("live_sessions.id", ondelete="CASCADE"), primary_key=True)
    store_id: Mapped[UUID] = mapped_column(ForeignKey("stores.id", ondelete="CASCADE"))
    shop_appid: Mapped[str] = mapped_column(String(18))
    finder_id: Mapped[str] = mapped_column(String(64))
    live_id: Mapped[str] = mapped_column(String(512))
    title: Mapped[str | None] = mapped_column(String(160))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    evidence_order_id: Mapped[str | None] = mapped_column(String(64))
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

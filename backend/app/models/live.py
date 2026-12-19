"""Store-owned live sales sessions and their ordered product selections."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class LiveSession(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "live_sessions"
    __table_args__ = (
        CheckConstraint("status IN ('draft','scheduled','live','ended')", name="ck_live_session_status"),
        CheckConstraint("stream_mode IN ('self_hosted','cloud_cdn','wechat_channels')", name="ck_live_session_stream_mode"),
        CheckConstraint("like_count >= 0", name="ck_live_session_like_count"),
        CheckConstraint("(wechat_feed_id IS NULL AND wechat_nonce_id IS NULL) OR "
                        "(wechat_finder_id IS NOT NULL AND wechat_feed_id IS NOT NULL AND wechat_nonce_id IS NOT NULL)",
                        name="ck_live_session_wechat_context"),
        Index("ix_live_sessions_store_created", "store_id", "created_at"),
        Index("ix_live_sessions_status_schedule", "status", "scheduled_at"),
        Index("uq_live_sessions_stream_key", "stream_key", unique=True),
    )
    store_id: Mapped[UUID] = mapped_column(ForeignKey("stores.id", ondelete="RESTRICT"), nullable=False)
    title: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="draft")
    stream_mode: Mapped[str] = mapped_column(String(24), nullable=False, server_default="self_hosted")
    stream_key: Mapped[str | None] = mapped_column(String(64))
    playback_hls_url: Mapped[str | None] = mapped_column(String(512))
    playback_flv_url: Mapped[str | None] = mapped_column(String(512))
    stream_online: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
    active_coupon_id: Mapped[UUID | None] = mapped_column(ForeignKey("coupon_campaigns.id", ondelete="SET NULL"))
    like_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    peak_viewer_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    total_view_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    featured_product_id: Mapped[UUID | None] = mapped_column(ForeignKey("products.id", ondelete="RESTRICT"))
    wechat_finder_id: Mapped[str | None] = mapped_column(String(64))
    wechat_feed_id: Mapped[str | None] = mapped_column(String(256))
    wechat_nonce_id: Mapped[str | None] = mapped_column(String(256))


class LiveComment(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "live_comments"
    __table_args__ = (
        CheckConstraint("sender_role IN ('consumer','merchant','system')", name="ck_live_comment_role"),
        Index("ix_live_comments_session_created", "session_id", "created_at"),
    )
    session_id: Mapped[UUID] = mapped_column(ForeignKey("live_sessions.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    sender_role: Mapped[str] = mapped_column(String(16), nullable=False, server_default="consumer")
    sender_name: Mapped[str] = mapped_column(String(64), nullable=False)
    content: Mapped[str] = mapped_column(String(300), nullable=False)
    is_pinned: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
    is_deleted: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class LiveRoomMute(Base):
    __tablename__ = "live_room_mutes"
    session_id: Mapped[UUID] = mapped_column(ForeignKey("live_sessions.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    muted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class LiveSessionProduct(Base):
    __tablename__ = "live_session_products"
    __table_args__ = (
        UniqueConstraint("session_id", "position", name="uq_live_session_product_position"),
        CheckConstraint("position >= 0", name="ck_live_session_product_position"),
    )
    session_id: Mapped[UUID] = mapped_column(ForeignKey("live_sessions.id", ondelete="CASCADE"), primary_key=True)
    product_id: Mapped[UUID] = mapped_column(ForeignKey("products.id", ondelete="RESTRICT"), primary_key=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False)


class WechatShopProductBinding(TimestampMixin, Base):
    __tablename__ = "wechat_shop_product_bindings"
    __table_args__ = (
        Index("ix_wechat_shop_binding_external_product", "shop_appid", "shop_product_id"),
    )

    product_id: Mapped[UUID] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), primary_key=True)
    shop_appid: Mapped[str] = mapped_column(String(18), nullable=False)
    shop_product_id: Mapped[str] = mapped_column(String(64), nullable=False)
    shop_sku_id: Mapped[str | None] = mapped_column(String(64))
    verification_status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="unchecked")
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verification_generation: Mapped[UUID | None] = mapped_column()


class WechatShopConnection(Base):
    __tablename__ = "wechat_shop_connections"

    store_id: Mapped[UUID] = mapped_column(ForeignKey("stores.id", ondelete="CASCADE"), primary_key=True)
    appid: Mapped[str] = mapped_column(String(18), nullable=False)
    shop_name: Mapped[str | None] = mapped_column(String(160))
    credential_version: Mapped[str] = mapped_column(String(64), nullable=False)
    generation: Mapped[UUID] = mapped_column(nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

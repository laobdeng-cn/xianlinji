"""Private recordings attached to completed live sessions."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, false, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin


class LiveReplay(TimestampMixin, Base):
    __tablename__ = "live_replays"
    __table_args__ = (
        CheckConstraint("status IN ('draft','published','withdrawn')", name="ck_live_replay_status"),
        CheckConstraint("duration_seconds BETWEEN 1 AND 43200", name="ck_live_replay_duration"),
        CheckConstraint("topic IN ('农产直供','产地溯源','种养科普','活动专场')", name="ck_live_replay_topic"),
        CheckConstraint(
            "status <> 'published' OR (video_key IS NOT NULL AND cover_key IS NOT NULL "
            "AND publication_id IS NOT NULL AND published_at IS NOT NULL AND expires_at > published_at)",
            name="ck_live_replay_publication",
        ),
        Index("ix_live_replays_status_expiry", "status", "expires_at"),
    )

    session_id: Mapped[UUID] = mapped_column(ForeignKey("live_sessions.id", ondelete="RESTRICT"), primary_key=True)
    status: Mapped[str] = mapped_column(String(12), nullable=False, server_default="draft")
    duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    topic: Mapped[str] = mapped_column(String(16), nullable=False, server_default="农产直供")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    recording_id: Mapped[UUID] = mapped_column(nullable=False, server_default=text("gen_random_uuid()"))
    video_key: Mapped[str | None] = mapped_column(String(60))
    cover_key: Mapped[str | None] = mapped_column(String(60))
    publication_id: Mapped[UUID | None] = mapped_column()
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ConsumerReplayWatch(Base):
    __tablename__ = "consumer_replay_watches"
    __table_args__ = (
        CheckConstraint("seconds BETWEEN 0 AND 43200 AND revision > 0", name="ck_replay_watch_progress"),
        Index("ix_replay_watch_user_time", "user_id", "watched_at", "replay_id"),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    replay_id: Mapped[UUID] = mapped_column(ForeignKey("live_replays.session_id", ondelete="CASCADE"), primary_key=True)
    recording_id: Mapped[UUID] = mapped_column(nullable=False)
    seconds: Mapped[int] = mapped_column(nullable=False)
    finished: Mapped[bool] = mapped_column(nullable=False)
    revision: Mapped[int] = mapped_column(nullable=False)
    operation_id: Mapped[UUID] = mapped_column(nullable=False)
    title: Mapped[str] = mapped_column(String(100), nullable=False)
    store_name: Mapped[str] = mapped_column(String(150), nullable=False)
    topic: Mapped[str] = mapped_column(String(16), nullable=False)
    watched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class LiveReplayViewing(Base):
    __tablename__ = "live_replay_viewings"
    __table_args__ = (
        CheckConstraint("duration_ms BETWEEN 1000 AND 43200000 AND played_ms BETWEEN 0 AND duration_ms",
                        name="ck_replay_viewing_duration"),
        Index("ix_replay_viewing_replay_start", "replay_id", "started_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    replay_id: Mapped[UUID] = mapped_column(ForeignKey("live_replays.session_id", ondelete="CASCADE"), nullable=False)
    recording_id: Mapped[UUID] = mapped_column(nullable=False)
    viewer_key: Mapped[str] = mapped_column(String(64), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    played_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    ended: Mapped[bool] = mapped_column(nullable=False, server_default=false())

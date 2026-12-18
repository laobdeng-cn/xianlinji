"""Account-scoped storefront saves with labels retained for unavailable entries."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ConsumerLibraryEntry(Base):
    __tablename__ = "consumer_library_entries"
    __table_args__ = (
        CheckConstraint("kind IN ('favorite','store_follow','live_follow','history')", name="ck_consumer_library_kind"),
        Index("ix_consumer_library_recent", "user_id", "kind", "saved_at", "target_id"),
        Index("ix_library_target_user_kind", "target_id", "user_id", "kind"),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    target_id: Mapped[UUID] = mapped_column(primary_key=True)
    label: Mapped[str] = mapped_column(String(160))
    saved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

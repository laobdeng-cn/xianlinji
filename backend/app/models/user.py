"""Customer, merchant-owner and future platform identities."""

from datetime import date, datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("phone", name="uq_users_phone"),
        UniqueConstraint("email", name="uq_users_email"),
        UniqueConstraint("wechat_openid", name="uq_users_wechat_openid"),
    )

    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    consumer_phone_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consumer_session_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    wechat_openid: Mapped[str | None] = mapped_column(String(128), nullable=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    nickname: Mapped[str] = mapped_column(String(80), nullable=False, server_default="微信用户")
    avatar_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    profile_gender: Mapped[str | None] = mapped_column(String(4))
    profile_birthday: Mapped[date | None]
    profile_region: Mapped[str | None] = mapped_column(String(100))
    profile_bio: Mapped[str | None] = mapped_column(String(120))
    profile_avatar_key: Mapped[str | None] = mapped_column(String(60))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    is_platform_admin: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))

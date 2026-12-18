"""Private-domain membership, limited invitation codes, and invite redemption ledger."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class ConsumerMembership(Base):
    __tablename__ = "consumer_memberships"
    __table_args__ = (
        CheckConstraint("expires_at > activated_at", name="ck_membership_period"),
        CheckConstraint("status IN ('active','suspended')", name="ck_consumer_memberships_status"),
        CheckConstraint("invite_quota >= 0 AND invites_used >= 0", name="ck_consumer_memberships_quota"),
        Index("ix_consumer_memberships_invited_by", "invited_by_user_id"),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    activated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")
    invited_by_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    invite_code_id: Mapped[UUID | None] = mapped_column(ForeignKey("member_invite_codes.id", ondelete="SET NULL"), nullable=True)
    invite_quota: Mapped[int] = mapped_column(Integer, nullable=False, server_default="5")
    invites_used: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")


class MemberInviteCode(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "member_invite_codes"
    __table_args__ = (
        UniqueConstraint("code", name="uq_member_invite_codes_code"),
        CheckConstraint("kind IN ('platform','member')", name="ck_member_invite_codes_kind"),
        CheckConstraint("max_uses >= 1 AND used_count >= 0", name="ck_member_invite_codes_uses"),
        CheckConstraint("reward_points >= 0 AND inviter_reward_points >= 0", name="ck_member_invite_codes_points"),
        Index("ix_member_invite_codes_kind_created", "kind", "created_at"),
        Index(
            "uq_member_invite_codes_personal_owner",
            "owner_user_id",
            unique=True,
            postgresql_where=text("kind = 'member' AND owner_user_id IS NOT NULL"),
        ),
    )

    code: Mapped[str] = mapped_column(String(24), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False, server_default="platform")
    owner_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=True)
    label: Mapped[str] = mapped_column(String(80), nullable=False, server_default="")
    max_uses: Mapped[int] = mapped_column(Integer, nullable=False, server_default="5")
    used_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    reward_points: Mapped[int] = mapped_column(Integer, nullable=False, server_default="200")
    inviter_reward_points: Mapped[int] = mapped_column(Integer, nullable=False, server_default="300")
    welcome_coupon_campaign_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("coupon_campaigns.id", ondelete="SET NULL"), nullable=True,
    )
    inviter_coupon_campaign_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("coupon_campaigns.id", ondelete="SET NULL"), nullable=True,
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_by_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class MemberInviteRedemption(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "member_invite_redemptions"
    __table_args__ = (
        UniqueConstraint("invitee_user_id", name="uq_member_invite_redemptions_invitee"),
        Index("ix_member_invite_redemptions_inviter", "inviter_user_id", "created_at"),
        Index("ix_member_invite_redemptions_code", "invite_code_id", "created_at"),
    )

    invite_code_id: Mapped[UUID] = mapped_column(ForeignKey("member_invite_codes.id", ondelete="RESTRICT"), nullable=False)
    inviter_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    invitee_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    invitee_points_granted: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    inviter_points_granted: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    invitee_coupon_claim_id: Mapped[UUID | None] = mapped_column(nullable=True)
    inviter_coupon_claim_id: Mapped[UUID | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

"""Commission withdrawal reservations and their operator audit history."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class CommissionWithdrawal(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "commission_withdrawals"
    __table_args__ = (
        UniqueConstraint("promoter_id", "client_request_id", name="uq_withdrawal_promoter_request"),
        UniqueConstraint("payout_reference", name="uq_withdrawal_payout_reference"),
        CheckConstraint("amount_cents > 0", name="ck_withdrawal_positive_amount"),
        CheckConstraint("status IN ('requested','approved','processing','payout_pending','paid','rejected','cancelled')",
                        name="ck_withdrawal_status"),
        CheckConstraint("payout_mode IS NULL OR (payout_mode IN ('sandbox','wechat_transfer') AND status = 'paid')",
                        name="ck_withdrawal_payout_mode"),
        CheckConstraint("(status = 'paid' AND payout_reference IS NOT NULL AND paid_at IS NOT NULL) OR (status <> 'paid' AND payout_reference IS NULL AND paid_at IS NULL)",
                        name="ck_withdrawal_paid_evidence"),
        Index("ix_withdrawals_status_created", "status", "created_at"),
    )

    promoter_id: Mapped[UUID] = mapped_column(ForeignKey("affiliate_profiles.user_id", ondelete="RESTRICT"), nullable=False)
    client_request_id: Mapped[UUID] = mapped_column(nullable=False)
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="requested")
    revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    payout_reference: Mapped[str | None] = mapped_column(String(80))
    payout_mode: Mapped[str | None] = mapped_column(String(16))
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CommissionPayoutAttempt(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "commission_payout_attempts"
    __table_args__ = (
        CheckConstraint("amount_cents > 0", name="ck_payout_attempt_amount"),
        CheckConstraint("(status IN ('processing','unknown') AND resolved_at IS NULL) OR "
                        "(status IN ('succeeded','failed') AND resolved_at IS NOT NULL)",
                        name="ck_payout_attempt_resolution"),
        CheckConstraint(
            "(channel IS NULL AND channel_account IS NULL AND recipient_ref IS NULL AND channel_reference IS NULL) OR "
            "(channel IS NOT NULL AND channel_account IS NOT NULL AND recipient_ref IS NOT NULL)",
            name="ck_payout_attempt_channel_binding",
        ),
        CheckConstraint(
            "(channel IS NOT DISTINCT FROM 'wechat_transfer' AND mode = 'wechat_transfer' AND channel_appid IS NOT NULL) OR "
            "(channel IS DISTINCT FROM 'wechat_transfer' AND mode <> 'wechat_transfer' AND channel_appid IS NULL)",
            name="ck_payout_attempt_wechat_binding",
        ),
        UniqueConstraint("channel", "channel_account", "channel_reference", name="uq_payout_channel_reference"),
        Index("ix_payout_attempt_withdrawal_time", "withdrawal_id", "created_at"),
        Index("uq_payout_attempt_open", "withdrawal_id", unique=True, postgresql_where=text("status IN ('processing','unknown')")),
        Index("uq_payout_attempt_success", "withdrawal_id", unique=True, postgresql_where=text("status = 'succeeded'")),
    )

    withdrawal_id: Mapped[UUID] = mapped_column(
        ForeignKey("commission_withdrawals.id", ondelete="RESTRICT"), nullable=False,
    )
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    channel: Mapped[str | None] = mapped_column(String(16))
    channel_account: Mapped[str | None] = mapped_column(String(64))
    channel_appid: Mapped[str | None] = mapped_column(String(64))
    recipient_ref: Mapped[str | None] = mapped_column(String(128))
    channel_reference: Mapped[str | None] = mapped_column(String(80))


class CommissionPayoutEvidence(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "commission_payout_evidence"
    __table_args__ = (
        UniqueConstraint("attempt_id", "source", "event_id", name="uq_payout_evidence_event"),
        Index("ix_payout_evidence_attempt_time", "attempt_id", "created_at"),
    )

    attempt_id: Mapped[UUID] = mapped_column(ForeignKey("commission_payout_attempts.id", ondelete="RESTRICT"), nullable=False)
    source: Mapped[str] = mapped_column(String(12), nullable=False)
    event_id: Mapped[str] = mapped_column(String(100), nullable=False)
    digest: Mapped[str] = mapped_column(String(64), nullable=False)
    result: Mapped[str] = mapped_column(String(16), nullable=False)
    channel_state: Mapped[str | None] = mapped_column(String(32))
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    channel_reference: Mapped[str | None] = mapped_column(String(80))
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class WithdrawalEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "withdrawal_events"
    __table_args__ = (
        UniqueConstraint("withdrawal_id", "revision", name="uq_withdrawal_event_revision"),
        UniqueConstraint("withdrawal_id", "operation_id", name="uq_withdrawal_event_operation"),
    )

    withdrawal_id: Mapped[UUID] = mapped_column(
        ForeignKey("commission_withdrawals.id", ondelete="RESTRICT"), nullable=False,
    )
    actor_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[str] = mapped_column(String(24), nullable=False)
    note: Mapped[str | None] = mapped_column(String(500))
    operation_id: Mapped[UUID | None] = mapped_column()
    payout_attempt_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("commission_payout_attempts.id", ondelete="RESTRICT", name="fk_withdrawal_event_payout_attempt"),
    )

"""Isolated commission payout execution and reconciliation."""

import os
from hashlib import sha256
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from app.core.config import get_settings
from app.models.withdrawal import CommissionPayoutAttempt, CommissionPayoutEvidence, CommissionWithdrawal, WithdrawalEvent
from app.services.affiliate import utc_now, yuan
from app.services.affiliate_settlement import balance, record_event

OPEN_ATTEMPT = ("processing", "unknown")
SANDBOX_CHANNEL = "sandbox"
WECHAT_CHANNEL = "wechat_transfer"
SANDBOX_ACCOUNT = "sandbox-commission"
CHANNEL_ISSUES = ("account_mismatch", "amount_mismatch", "recipient_mismatch", "reference_mismatch",
                  "reference_in_use", "timestamp_mismatch", "terminal_conflict", "appid_mismatch")
PayoutAction = Literal["payout_start", "payout_timeout", "payout_paid", "payout_failed"]


class PayoutDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: PayoutAction
    request_id: UUID
    expected_revision: StrictInt = Field(ge=0)
    attempt_id: UUID | None = None
    note: str = Field(min_length=2, max_length=500)

    @model_validator(mode="after")
    def correct_attempt(self):
        if (self.action == "payout_start") != (self.attempt_id is None):
            raise ValueError("核查出款结果时须指定原出款单")
        return self


def sandbox_enabled() -> bool:
    settings = get_settings()
    return (settings.affiliate_sandbox_payout_enabled and os.environ.get("XIANLINJI_PREPROD_SIMULATED") == "1"
            and not settings.wechat_pay_enabled and not settings.affiliate_manual_payout_enabled)


def sandbox_channel_key() -> bytes | None:
    secret = get_settings().affiliate_sandbox_channel_secret
    key = secret.get_secret_value().encode() if secret else b""
    return key if sandbox_enabled() and len(key) >= 32 else None


def active_attempt(db: Session, withdrawal_id: UUID) -> CommissionPayoutAttempt | None:
    return db.scalar(select(CommissionPayoutAttempt).where(
        CommissionPayoutAttempt.withdrawal_id == withdrawal_id, CommissionPayoutAttempt.status.in_(OPEN_ATTEMPT),
    ))


def require_clear_channel_history(db: Session, withdrawal_id: UUID) -> None:
    evidence = CommissionPayoutEvidence
    query = aliased(CommissionPayoutEvidence)
    resolved = select(query.id).where(
        query.attempt_id == evidence.attempt_id, query.source == "query",
        query.outcome.in_(("applied", "already_applied")), query.updated_at > evidence.created_at,
    ).correlate(evidence).exists()
    blocked = db.scalar(select(evidence.id).join(CommissionPayoutAttempt).where(
        CommissionPayoutAttempt.withdrawal_id == withdrawal_id, evidence.outcome.in_(CHANNEL_ISSUES), ~resolved,
    ).limit(1))
    if blocked:
        raise HTTPException(409, "原出款单有未核实的渠道差异，请先按原单查单")


def payout_attempt_view(row: CommissionPayoutAttempt) -> dict:
    return {"id": row.id, "amount": yuan(row.amount_cents), "status": row.status, "mode": row.mode,
            "channel": row.channel, "channel_reference": row.channel_reference,
            "created_at": row.created_at, "resolved_at": row.resolved_at}


def settle_attempt(row: CommissionWithdrawal, attempt: CommissionPayoutAttempt, *, paid: bool, occurred_at) -> None:
    attempt.resolved_at = occurred_at
    if paid:
        attempt.status, row.status = "succeeded", "paid"
        prefix = "WX" if attempt.mode == WECHAT_CHANNEL else "SIM"
        row.payout_reference = f"{prefix}-{attempt.id.hex.upper()}"
        row.payout_mode = attempt.mode
        row.paid_at = occurred_at
    else:
        attempt.status, row.status = "failed", "approved"


def execute_sandbox(db: Session, row: CommissionWithdrawal, decision: PayoutDecision, actor: UUID) -> None:
    previous = db.scalar(select(WithdrawalEvent).where(
        WithdrawalEvent.withdrawal_id == row.id, WithdrawalEvent.operation_id == decision.request_id,
    ))
    if previous is not None:
        if (previous.action != decision.action or previous.note != decision.note
                or previous.revision - 1 != decision.expected_revision
                or (decision.attempt_id is not None and previous.payout_attempt_id != decision.attempt_id)):
            raise HTTPException(409, "相同操作编号不能用于不同的出款请求")
        return
    if row.revision != decision.expected_revision:
        raise HTTPException(409, "申请状态已更新，请刷新详情后重试")
    attempt = active_attempt(db, row.id)
    if decision.action == "payout_start":
        if row.status != "approved" or attempt is not None:
            raise HTTPException(409, "仅待打款且没有待核实出款单的申请可以发起")
        require_clear_channel_history(db, row.id)
        if balance(db, row.promoter_id).free < 0:
            raise HTTPException(409, "可结算佣金因售后或退款发生变化，请核查后再处理")
        attempt = CommissionPayoutAttempt(withdrawal_id=row.id, mode="sandbox",
                                         amount_cents=row.amount_cents, status="processing")
        if sandbox_channel_key():
            attempt.channel, attempt.channel_account = SANDBOX_CHANNEL, SANDBOX_ACCOUNT
            attempt.recipient_ref = sha256(f"sandbox-payout:{row.promoter_id}".encode()).hexdigest()
        db.add(attempt)
        db.flush()
        row.status = "processing"
    else:
        if (attempt is None or attempt.id != decision.attempt_id or attempt.mode != "sandbox"
                or row.status not in ("processing", "payout_pending")):
            raise HTTPException(409, "该出款单已结束或不是当前待处理的出款单")
        if attempt.channel is not None:
            raise HTTPException(409, "请通过已验签的回执或查单处理此出款单")
        if decision.action == "payout_timeout":
            if attempt.status != "processing":
                raise HTTPException(409, "当前出款结果已在核查中")
            attempt.status, row.status = "unknown", "payout_pending"
        else:
            settle_attempt(row, attempt, paid=decision.action == "payout_paid", occurred_at=utc_now())
    row.revision += 1
    record_event(db, row, actor, decision.action, decision.note,
                 operation_id=decision.request_id, payout_attempt_id=attempt.id)
    db.commit()

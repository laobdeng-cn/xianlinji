"""Signed sandbox transport and shared verification of payout evidence."""

import hmac
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Literal
from urllib.parse import urlparse
from uuid import UUID

import httpx
from fastapi import HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictInt, ValidationError, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.withdrawal import CommissionPayoutAttempt as Attempt, CommissionPayoutEvidence as Evidence, CommissionWithdrawal
from app.services.affiliate import utc_now, yuan
from app.services.affiliate_settlement import record_event
from app.services.commission_payout import CHANNEL_ISSUES, OPEN_ATTEMPT, SANDBOX_CHANNEL, WECHAT_CHANNEL, sandbox_channel_key, settle_attempt

Source = Literal["callback", "query"]
MAX_RESPONSE_BYTES = 16 * 1024
CHANNEL_ID = r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$"


class StatementRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    attempt_id: UUID
    account: str = Field(max_length=64, pattern=CHANNEL_ID)
    recipient_ref: str = Field(max_length=128, pattern=CHANNEL_ID)
    amount_cents: StrictInt = Field(gt=0, le=999999999999)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    reference: str | None = Field(default=None, min_length=6, max_length=80, pattern=CHANNEL_ID)


class ChannelResult(StatementRow):
    event_id: str = Field(max_length=100, pattern=CHANNEL_ID)
    status: Literal["pending", "succeeded", "failed"]
    occurred_at: AwareDatetime
    channel_appid: str | None = Field(default=None, max_length=64, pattern=CHANNEL_ID)
    channel_state: str | None = Field(default=None, max_length=32, pattern=CHANNEL_ID)

    @model_validator(mode="after")
    def success_reference(self):
        if self.status == "succeeded" and not self.reference:
            raise ValueError("出款成功须有渠道凭证号")
        return self


def require_sandbox_channel() -> bytes:
    key = sandbox_channel_key()
    if key is None:
        raise HTTPException(404, "当前环境未开放模拟渠道")
    return key


def sandbox_query_origin() -> str | None:
    origin = get_settings().affiliate_sandbox_channel_url
    if not origin or not sandbox_channel_key():
        return None
    try:
        url = urlparse(origin)
        if (url.scheme == "http" and url.hostname == "127.0.0.1" and url.port
                and not (url.username or url.password or url.query or url.fragment or url.path not in ("", "/"))):
            return f"http://127.0.0.1:{url.port}"
    except ValueError:
        pass
    return None


def verify_sandbox_envelope(raw: bytes, timestamp: str, signature: str, key: bytes) -> ChannelResult:
    if len(raw) > MAX_RESPONSE_BYTES:
        raise HTTPException(413, "模拟回执超出长度限制")
    if len(timestamp) != 10 or not timestamp.isascii() or not timestamp.isdigit() or len(signature) != 64:
        raise HTTPException(403, "模拟回执签名无效")
    expected = hmac.new(key, timestamp.encode() + b"\n" + raw, sha256).hexdigest()
    if abs(utc_now().timestamp() - int(timestamp)) > 300 or not hmac.compare_digest(expected.encode(), signature.encode()):
        raise HTTPException(403, "模拟回执签名无效或已过期")
    try:
        return ChannelResult.model_validate_json(raw)
    except ValidationError as exc:
        raise HTTPException(422, "模拟回执字段无效") from exc


def query_sandbox(attempt_id: UUID) -> ChannelResult:
    key = require_sandbox_channel()
    origin = sandbox_query_origin()
    if origin is None:
        raise HTTPException(409, "未配置本机模拟查单服务")
    try:
        with httpx.Client(timeout=3.0, trust_env=False) as client:
            with client.stream("GET", f"{origin}/payouts/{attempt_id}") as response:
                response.raise_for_status()
                raw = bytearray()
                for chunk in response.iter_bytes():
                    raw.extend(chunk)
                    if len(raw) > MAX_RESPONSE_BYTES:
                        raise HTTPException(502, "模拟查单回执超出长度限制")
                try:
                    result = verify_sandbox_envelope(bytes(raw), response.headers.get("x-payout-timestamp", ""),
                                                     response.headers.get("x-payout-signature", ""), key)
                except HTTPException as exc:
                    raise HTTPException(502, "模拟查单回执无法验证，仍需核查原出款单") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(502, "模拟查单暂不可用，仍需核查原出款单") from exc
    if result.attempt_id != attempt_id:
        raise HTTPException(502, "模拟查单返回了其他出款单")
    return result


def mismatched_binding(row: Attempt, result: StatementRow) -> str | None:
    if result.account != row.channel_account:
        return "account_mismatch"
    if result.amount_cents != row.amount_cents or result.currency != "CNY":
        return "amount_mismatch"
    if result.recipient_ref != row.recipient_ref:
        return "recipient_mismatch"
    if row.channel_reference and result.reference and result.reference != row.channel_reference:
        return "reference_mismatch"
    return None


def apply_evidence(db: Session, row: CommissionWithdrawal, attempt: Attempt, result: ChannelResult,
                   source: Source, actor: UUID | None = None, *, channel: str = SANDBOX_CHANNEL) -> str:
    if (attempt.id != result.attempt_id or attempt.withdrawal_id != row.id
            or attempt.channel != channel or attempt.mode != channel):
        raise HTTPException(404, "渠道出款单不存在")
    optional = {name for name in ("channel_appid", "channel_state") if getattr(result, name) is None}
    digest = sha256(result.model_dump_json(exclude=optional).encode()).hexdigest()
    prior = db.scalar(select(Evidence).where(
        Evidence.attempt_id == attempt.id, Evidence.source == source, Evidence.event_id == result.event_id,
    ))
    if prior:
        if prior.digest != digest:
            raise HTTPException(409, "相同回执编号对应不同结果")
        if source == "query" and prior.outcome in ("applied", "already_applied") and result.status == attempt.status:
            prior.updated_at = utc_now()
            db.commit()
        return prior.outcome

    issue = ("appid_mismatch" if channel == WECHAT_CHANNEL and result.channel_appid != attempt.channel_appid
             else mismatched_binding(attempt, result))
    if not issue and not attempt.created_at - timedelta(minutes=1) <= result.occurred_at <= utc_now() + timedelta(minutes=1):
        issue = "timestamp_mismatch"
    if not issue and result.reference:
        ref_scope = f"commission:{attempt.channel}:{attempt.channel_account}:{result.reference}"
        db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(ref_scope, 0))))
        if db.scalar(select(Attempt.id).where(Attempt.channel == attempt.channel, Attempt.channel_account == attempt.channel_account,
                                             Attempt.channel_reference == result.reference, Attempt.id != attempt.id)):
            issue = "reference_in_use"
    action = None
    if attempt.status not in OPEN_ATTEMPT:
        if not issue and result.status not in ("pending", attempt.status):
            issue = "terminal_conflict"
        outcome = issue or ("terminal_unchanged" if result.status == "pending" else "already_applied")
    elif issue or result.status == "pending" or (channel == WECHAT_CHANNEL and source == "callback"):
        if not issue and (source == "query" or channel == SANDBOX_CHANNEL):
            attempt.channel_reference = attempt.channel_reference or result.reference
        if attempt.status == "processing":
            attempt.status, row.status = "unknown", "payout_pending"
            action = "payout_timeout"
        outcome = issue or ("pending" if result.status == "pending" else "review_required")
    else:
        needs_review = source == "callback" and db.scalar(select(Evidence.id).where(
            Evidence.attempt_id == attempt.id, Evidence.outcome.in_(CHANNEL_ISSUES),
        ).limit(1))
        if needs_review:
            outcome = "review_required"
        else:
            attempt.channel_reference = attempt.channel_reference or result.reference
            paid = result.status == "succeeded"
            settle_attempt(row, attempt, paid=paid, occurred_at=result.occurred_at)
            action = "payout_paid" if paid else "payout_failed"
            outcome = "applied"
    recorded_at = utc_now()
    db.add(Evidence(attempt_id=attempt.id, source=source, event_id=result.event_id, digest=digest, result=result.status,
                    amount_cents=result.amount_cents, channel_reference=result.reference, outcome=outcome,
                    channel_state=result.channel_state,
                    occurred_at=result.occurred_at, created_at=recorded_at, updated_at=recorded_at))
    if action:
        row.revision += 1
        record_event(db, row, actor, action, payout_attempt_id=attempt.id)
    db.commit()
    return outcome


def evidence_view(item: Evidence) -> dict:
    return {"id": item.id, "attempt_id": item.attempt_id, "source": item.source, "result": item.result,
            "amount": yuan(item.amount_cents), "channel_reference": item.channel_reference, "outcome": item.outcome,
            "channel_state": item.channel_state, "occurred_at": item.occurred_at, "recorded_at": item.created_at}

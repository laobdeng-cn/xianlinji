"""Role-scoped withdrawal requests, review and manual payout recording."""

from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.consumer_auth import get_current_consumer
from app.core.security import get_current_platform_admin
from app.db.session import get_db
from app.models.user import User
from app.models.withdrawal import CommissionPayoutAttempt, CommissionPayoutEvidence, CommissionWithdrawal, WithdrawalEvent
from app.services.affiliate import utc_now, yuan
from app.services.affiliate_settlement import balance, lock_profile, record_event
from app.services.commission_channel import (
    MAX_RESPONSE_BYTES, ChannelResult, apply_evidence, evidence_view, query_sandbox, require_sandbox_channel,
    sandbox_query_origin, verify_sandbox_envelope,
)
from app.services.commission_payout import (
    SANDBOX_CHANNEL, WECHAT_CHANNEL, PayoutDecision, active_attempt, execute_sandbox, payout_attempt_view, require_clear_channel_history,
    sandbox_channel_key, sandbox_enabled,
)
from app.services.commission_statement import StatementIn, reconcile
from app.services.wechat_commission_channel import query_wechat, verification_enabled, verification_gateway, verify_notification
from app.services.wechatpay import GatewayError

router = APIRouter(tags=["佣金结算与提现"])
Db = Annotated[Session, Depends(get_db)]
Buyer = Annotated[User, Depends(get_current_consumer)]
Admin = Annotated[User, Depends(get_current_platform_admin)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]
Status = Literal["requested", "approved", "processing", "payout_pending", "paid", "rejected", "cancelled"]
Action = Literal["approve", "reject", "begin", "return_approved", "record_paid"]
CONSUMER = "/consumer/affiliate"
PLATFORM = "/platform/affiliate/withdrawals"
TRANSITIONS = {
    "approve": (("requested",), "approved"), "reject": (("requested", "approved"), "rejected"),
    "begin": (("approved",), "processing"), "return_approved": (("processing",), "approved"),
    "record_paid": (("processing",), "paid"),
}


class WithdrawalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    client_request_id: UUID


class ActionIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Action
    expected_revision: StrictInt = Field(ge=0)
    note: str = Field(min_length=2, max_length=500)
    payout_reference: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{5,79}$")

    @model_validator(mode="after")
    def reference_only_for_payment(self):
        if (self.action == "record_paid") != (self.payout_reference is not None):
            raise ValueError("登记打款时须填写外部交易凭证号")
        return self


def withdrawal_view(row: CommissionWithdrawal) -> dict:
    return {
        "id": row.id, "amount": yuan(row.amount_cents), "status": row.status, "revision": row.revision,
        "payout_reference": row.payout_reference, "payout_mode": row.payout_mode, "paid_at": row.paid_at, "created_at": row.created_at,
    }


def full_view(db: Session, row: CommissionWithdrawal, *, platform: bool = False) -> dict:
    history = db.scalars(select(WithdrawalEvent).where(WithdrawalEvent.withdrawal_id == row.id, WithdrawalEvent.revision <= row.revision)
                         .order_by(WithdrawalEvent.revision))
    events = []
    for event in history:
        dto = {"id": event.id, "action": event.action, "created_at": event.created_at,
               "note": event.note if platform or event.action == "reject" else None}
        if platform:
            dto["actor_user_id"] = event.actor_user_id
            dto["payout_attempt_id"] = event.payout_attempt_id
        events.append(dto)
    view = {**withdrawal_view(row), "events": events, "balance": balance(db, row.promoter_id).snapshot()}
    if platform:
        attempts = db.scalars(select(CommissionPayoutAttempt).where(CommissionPayoutAttempt.withdrawal_id == row.id)
                              .order_by(CommissionPayoutAttempt.created_at, CommissionPayoutAttempt.id))
        view["payout_attempts"] = [payout_attempt_view(attempt) for attempt in attempts]
        evidence = db.scalars(select(CommissionPayoutEvidence)
                              .join(CommissionPayoutAttempt, CommissionPayoutAttempt.id == CommissionPayoutEvidence.attempt_id)
                              .where(CommissionPayoutAttempt.withdrawal_id == row.id)
                              .order_by(CommissionPayoutEvidence.created_at.desc(), CommissionPayoutEvidence.id).limit(50))
        view["payout_evidence"] = [evidence_view(item) for item in evidence]
    return view


def locked_withdrawal(db: Session, withdrawal_id: UUID, owner: UUID | None = None) -> CommissionWithdrawal:
    query = select(CommissionWithdrawal).where(CommissionWithdrawal.id == withdrawal_id)
    if owner is not None:
        query = query.where(CommissionWithdrawal.promoter_id == owner)
    promoter_id = db.scalar(query.with_only_columns(CommissionWithdrawal.promoter_id))
    if promoter_id is None:
        raise HTTPException(404, "提现申请不存在")
    # Cross-request and refund synchronization share the same promoter lock.
    lock_profile(db, promoter_id)
    return db.scalars(query.with_for_update()).one()


@router.get(CONSUMER + "/balance")
def my_balance(db: Db, user: Buyer):
    return balance(db, user.id).snapshot()


@router.get(CONSUMER + "/withdrawals")
def list_mine(db: Db, user: Buyer, limit: Limit = 20, offset: Offset = 0):
    query = select(CommissionWithdrawal).where(CommissionWithdrawal.promoter_id == user.id)
    rows = db.scalars(query.order_by(CommissionWithdrawal.created_at.desc(), CommissionWithdrawal.id)
                      .offset(offset).limit(limit))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    return {"items": [withdrawal_view(row) for row in rows], "total": total}


@router.post(CONSUMER + "/withdrawals", status_code=201)
def apply(payload: WithdrawalIn, db: Db, user: Buyer):
    profile = lock_profile(db, user.id)
    amount = int(payload.amount * 100)
    existing = db.scalar(select(CommissionWithdrawal).where(
        CommissionWithdrawal.promoter_id == user.id, CommissionWithdrawal.client_request_id == payload.client_request_id,
    ))
    if existing is not None:
        if existing.amount_cents != amount:
            raise HTTPException(409, "相同申请编号不能用于不同提现金额")
        return withdrawal_view(existing)
    if profile.status not in ("approved", "disabled"):
        raise HTTPException(403, "推广资格审核通过后可以申请提现")
    if balance(db, user.id).free < amount:
        raise HTTPException(409, "可提现余额不足，请刷新后重试")
    row = CommissionWithdrawal(promoter_id=user.id, client_request_id=payload.client_request_id, amount_cents=amount)
    db.add(row)
    db.flush()
    record_event(db, row, user.id, "apply")
    db.commit()
    return withdrawal_view(row)


@router.get(CONSUMER + "/withdrawals/{withdrawal_id}")
def my_detail(withdrawal_id: UUID, db: Db, user: Buyer):
    row = db.scalar(select(CommissionWithdrawal).where(
        CommissionWithdrawal.id == withdrawal_id, CommissionWithdrawal.promoter_id == user.id,
    ))
    if row is None:
        raise HTTPException(404, "提现申请不存在")
    return full_view(db, row)


@router.post(CONSUMER + "/withdrawals/{withdrawal_id}/cancel")
def cancel(withdrawal_id: UUID, db: Db, user: Buyer):
    row = locked_withdrawal(db, withdrawal_id, user.id)
    if row.status == "cancelled":
        return withdrawal_view(row)
    if row.status != "requested":
        raise HTTPException(409, "仅待审核的申请可以撤销")
    row.status = "cancelled"
    row.revision += 1
    record_event(db, row, user.id, "cancel")
    db.commit()
    return withdrawal_view(row)


@router.get(PLATFORM)
def queue(db: Db, admin: Admin, status: Status | None = "requested", limit: Limit = 20, offset: Offset = 0):
    query = select(CommissionWithdrawal, User.nickname).join(User, User.id == CommissionWithdrawal.promoter_id)
    if status:
        query = query.where(CommissionWithdrawal.status == status)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.execute(query.order_by(CommissionWithdrawal.created_at.desc(), CommissionWithdrawal.id)
                      .offset(offset).limit(limit))
    return {"items": [{**withdrawal_view(row), "promoter_id": row.promoter_id, "nickname": nickname}
                      for row, nickname in rows], "total": total,
            "manual_payout_enabled": get_settings().affiliate_manual_payout_enabled,
            "sandbox_payout_enabled": sandbox_enabled(),
            "sandbox_channel_ready": sandbox_channel_key() is not None,
            "sandbox_channel_query_enabled": sandbox_query_origin() is not None,
            "wechat_payout_verify_enabled": verification_enabled()}


@router.get(PLATFORM + "/{withdrawal_id}")
def platform_detail(withdrawal_id: UUID, db: Db, admin: Admin):
    row = db.get(CommissionWithdrawal, withdrawal_id)
    if row is None:
        raise HTTPException(404, "提现申请不存在")
    return full_view(db, row, platform=True)


@router.post(PLATFORM + "/{withdrawal_id}/action")
def platform_action(withdrawal_id: UUID, payload: ActionIn, db: Db, admin: Admin):
    row = locked_withdrawal(db, withdrawal_id)
    ref = payload.payout_reference.upper() if payload.payout_reference else None
    if payload.action == "record_paid" and row.status == "paid" and row.payout_mode is None and row.payout_reference == ref:
        return full_view(db, row, platform=True)
    if row.revision != payload.expected_revision:
        raise HTTPException(409, "申请状态已更新，请刷新详情后重试")
    allowed, target = TRANSITIONS[payload.action]
    if row.status not in allowed:
        raise HTTPException(409, "当前提现状态不支持该操作")
    if payload.action in ("reject", "record_paid", "return_approved") and active_attempt(db, row.id) is not None:
        raise HTTPException(409, "请通过原出款单核查结果")
    if payload.action in ("reject", "begin"):
        require_clear_channel_history(db, row.id)
    if payload.action == "begin" and not get_settings().affiliate_manual_payout_enabled:
        raise HTTPException(409, "当前环境未开放人工打款")
    if payload.action in ("approve", "begin") and balance(db, row.promoter_id).free < 0:
        raise HTTPException(409, "可结算佣金因售后或退款发生变化，请核查后再处理")
    if payload.action == "record_paid":
        if ref.startswith("WX-"):
            raise HTTPException(422, "微信转账凭证须通过原单查单登记")
        row.payout_reference = ref
        row.paid_at = utc_now()
    row.status = target
    row.revision += 1
    record_event(db, row, admin.id, payload.action, payload.note)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if exc.orig.diag.constraint_name == "uq_withdrawal_payout_reference":
            raise HTTPException(409, "该外部交易凭证号已使用") from exc
        raise
    return full_view(db, row, platform=True)


@router.post(PLATFORM + "/{withdrawal_id}/payout")
def platform_sandbox_payout(withdrawal_id: UUID, payload: PayoutDecision, db: Db, admin: Admin):
    if not sandbox_enabled():
        raise HTTPException(409, "当前环境未开放模拟出款")
    row = locked_withdrawal(db, withdrawal_id)
    execute_sandbox(db, row, payload, admin.id)
    return full_view(db, row, platform=True)


@router.post("/payments/affiliate/sandbox/notify", status_code=204)
async def sandbox_notify(request: Request, db: Db):
    key = require_sandbox_channel()
    raw = await callback_body(request)
    result = verify_sandbox_envelope(raw, request.headers.get("x-payout-timestamp", ""),
                                     request.headers.get("x-payout-signature", ""), key)
    await run_in_threadpool(record_channel_callback, db, result, SANDBOX_CHANNEL)


async def callback_body(request: Request) -> bytes:
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > MAX_RESPONSE_BYTES:
            raise HTTPException(413, "渠道回执超出长度限制")
        raw.extend(chunk)
    return bytes(raw)


def record_channel_callback(db: Session, result: ChannelResult, channel: str) -> None:
    owner = db.scalar(select(CommissionPayoutAttempt.withdrawal_id).where(
        CommissionPayoutAttempt.id == result.attempt_id, CommissionPayoutAttempt.channel == channel,
    ))
    if owner is None:
        # A shared merchant can receive transfers from other applications.
        if channel == WECHAT_CHANNEL:
            return
        raise HTTPException(404, "模拟出款单不存在")
    row = locked_withdrawal(db, owner)
    attempt = db.get(CommissionPayoutAttempt, result.attempt_id)
    apply_evidence(db, row, attempt, result, "callback", channel=channel)


@router.post("/payments/affiliate/wechat/notify", status_code=204)
async def wechat_transfer_notify(request: Request, db: Db):
    gateway = await run_in_threadpool(verification_gateway)
    try:
        raw = await callback_body(request)
        result = verify_notification(gateway, request.headers, raw)
        await run_in_threadpool(record_channel_callback, db, result, WECHAT_CHANNEL)
    except GatewayError:
        return JSONResponse({"code": "FAIL", "message": "转账回执验签或解密失败"}, status_code=400)
    except HTTPException as exc:
        return JSONResponse({"code": "FAIL", "message": exc.detail}, status_code=exc.status_code)
    return Response(status_code=204)


@router.post(PLATFORM + "/{withdrawal_id}/payout/{attempt_id}/query")
def platform_query_sandbox(withdrawal_id: UUID, attempt_id: UUID, db: Db, admin: Admin, response: Response):
    require_sandbox_channel()
    actor = admin.id
    if not db.scalar(select(CommissionPayoutAttempt.id).where(
        CommissionPayoutAttempt.id == attempt_id, CommissionPayoutAttempt.withdrawal_id == withdrawal_id,
        CommissionPayoutAttempt.channel == SANDBOX_CHANNEL,
    )):
        raise HTTPException(404, "模拟出款单不存在")
    db.rollback()
    response.headers["Cache-Control"] = "private, no-store"
    try:
        result = query_sandbox(attempt_id)
    except HTTPException as exc:
        if exc.status_code == 502:
            keep_query_pending(db, withdrawal_id, attempt_id, actor)
        raise
    row = locked_withdrawal(db, withdrawal_id)
    attempt = db.get(CommissionPayoutAttempt, attempt_id)
    outcome = apply_evidence(db, row, attempt, result, "query", actor)
    return {**full_view(db, row, platform=True), "query_outcome": outcome}


@router.post("/platform/affiliate/payout-reconciliation")
def platform_reconcile_sandbox(payload: StatementIn, db: Db, admin: Admin, response: Response):
    require_sandbox_channel()
    response.headers["Cache-Control"] = "private, no-store"
    return reconcile(db, payload)


def keep_query_pending(db: Session, withdrawal_id: UUID, attempt_id: UUID, actor: UUID) -> None:
    row = locked_withdrawal(db, withdrawal_id)
    attempt = db.get(CommissionPayoutAttempt, attempt_id)
    if attempt.status == "processing" and row.status == "processing":
        attempt.status, row.status = "unknown", "payout_pending"
        row.revision += 1
        record_event(db, row, actor, "payout_timeout", "渠道查单无可用回执", payout_attempt_id=attempt.id)
        db.commit()


@router.post(PLATFORM + "/{withdrawal_id}/payout/{attempt_id}/wechat-query")
def platform_query_wechat(withdrawal_id: UUID, attempt_id: UUID, db: Db, admin: Admin, response: Response):
    gateway = verification_gateway()
    actor = admin.id
    if not db.scalar(select(CommissionPayoutAttempt.id).where(
        CommissionPayoutAttempt.id == attempt_id, CommissionPayoutAttempt.withdrawal_id == withdrawal_id,
        CommissionPayoutAttempt.channel == WECHAT_CHANNEL, CommissionPayoutAttempt.channel_account == gateway.mchid,
        CommissionPayoutAttempt.channel_appid == gateway.appid,
    )):
        raise HTTPException(404, "微信转账单不存在")
    db.rollback()
    try:
        result = query_wechat(gateway, attempt_id)
    except GatewayError as exc:
        keep_query_pending(db, withdrawal_id, attempt_id, actor)
        raise HTTPException(502, "暂未取得可核验的微信转账结果，请按原单重新查询") from exc
    row = locked_withdrawal(db, withdrawal_id)
    attempt = db.get(CommissionPayoutAttempt, attempt_id)
    outcome = apply_evidence(db, row, attempt, result, "query", actor, channel=WECHAT_CHANNEL)
    response.headers["Cache-Control"] = "private, no-store"
    return {**full_view(db, row, platform=True), "query_outcome": outcome}


@router.post("/platform/affiliate/wechat-payout-reconciliation")
def platform_reconcile_wechat(payload: StatementIn, db: Db, admin: Admin, response: Response):
    gateway = verification_gateway()
    response.headers["Cache-Control"] = "private, no-store"
    return reconcile(db, payload, channel=WECHAT_CHANNEL, account=gateway.mchid, appid=gateway.appid)

"""Phase 6C: platform-controlled real refund submission and verified settlement.

Never expose arbitrary refund status writes. WeChat refund submission is not
settlement; only authenticated provider query or signed callback may settle.
"""
import uuid
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import get_current_platform_admin
from app.db.session import get_db
from app.models.after_sales import AfterSaleRequest
from app.models.order import ConsumerOrder, MerchantOrder
from app.models.refund import RefundEvent, RefundRecord
from app.models.user import User
from app.services.after_sales import (
    MAX_REFUNDS_PER_PAYMENT,
    record_total_refund_cents_expr,
    record_wallet_refund_cents,
    record_wechat_refund_cents,
)
from app.services.affiliate import reverse_refunded_commission
from app.services.affiliate_settlement import lock_child_promoters
from app.services.consumer_inbox import sale_message
from app.services.consumer_points import reconcile_refund_points
from app.services.order_followup import after_sale_items, after_sale_snapshot
from app.services.payment_flow import amount_cents
from app.services.refund_flow import add_refund_event, apply_refund_evidence, refund_snapshot
from app.services.shipping_reports import enqueue_shipping_report
from app.services.wallet_checkout import (
    cash_payable_cents,
    restore_wallet_for_order_detailed,
    wallet_transaction_ref,
)
from app.services.wechatpay import GatewayError, WechatPay
from app.services.wechat_time import provider_time

platform_router = APIRouter(prefix="/platform/refunds", tags=["平台退款处理"])
callback_router = APIRouter(prefix="/payments/wechat", tags=["微信退款结果通知"])
Db = Annotated[Session, Depends(get_db)]
Admin = Annotated[User, Depends(get_current_platform_admin)]


def _ids_for_case(db: Session, request_id: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID]:
    row = db.execute(select(ConsumerOrder.id, MerchantOrder.id).join(
        MerchantOrder, MerchantOrder.consumer_order_id == ConsumerOrder.id,
    ).join(
        AfterSaleRequest, AfterSaleRequest.merchant_order_id == MerchantOrder.id,
    ).where(AfterSaleRequest.id == request_id)).one_or_none()
    if row is None:
        raise HTTPException(404, "售后申请不存在")
    return row[0], row[1]


def _locked_case(db: Session, request_id: uuid.UUID) -> tuple[ConsumerOrder, AfterSaleRequest]:
    parent_id, child_id = _ids_for_case(db, request_id)
    # Lock order -> child -> application -> refund in identical order.
    parent = db.scalar(select(ConsumerOrder).where(ConsumerOrder.id == parent_id).with_for_update().execution_options(populate_existing=True))
    child = db.scalar(select(MerchantOrder).where(MerchantOrder.id == child_id).with_for_update().execution_options(populate_existing=True))
    ticket = db.scalar(select(AfterSaleRequest).where(
        AfterSaleRequest.id == request_id,
    ).with_for_update().execution_options(populate_existing=True))
    if parent is None or child is None or ticket is None or ticket.merchant_order_id != child.id:
        raise HTTPException(404, "售后申请不存在")
    return parent, ticket


def _locked_refund(db: Session, case_id: uuid.UUID) -> tuple[ConsumerOrder, RefundRecord]:
    parent, ticket = _locked_case(db, case_id)
    record = db.scalar(select(RefundRecord).where(
        RefundRecord.after_sale_request_id == ticket.id,
    ).with_for_update().execution_options(populate_existing=True))
    if record is None:
        raise HTTPException(404, "退款单尚未生成")
    return parent, record


def _ensure_refund_ready(parent: ConsumerOrder, ticket: AfterSaleRequest, *, allow_wallet: bool = False):
    wallet_paid = allow_wallet and parent.wallet_applied_cents > 0 and cash_payable_cents(parent) == 0
    if parent.status != "paid" or not parent.paid_at or (not parent.wx_transaction_id and not wallet_paid):
        raise HTTPException(409, "未确认支付成功，无法发起退款")
    if ticket.status != "approved_pending_refund":
        raise HTTPException(409, "售后申请尚未审核同意")
    if parent.paid_at < datetime.now(timezone.utc) - timedelta(days=365):
        raise HTTPException(409, "订单已超出允许退款的期限")


def _accepted_response(record: RefundRecord, parent: ConsumerOrder, result: dict) -> bool:
    amount = result.get("amount") if isinstance(result, dict) else None
    wx_id = result.get("refund_id") if isinstance(result, dict) else None
    return (
        isinstance(result, dict)
        and result.get("out_refund_no") == record.out_refund_no
        and result.get("transaction_id") == record.original_transaction_id
        and result.get("out_trade_no") == parent.id.hex
        and isinstance(wx_id, str) and 6 <= len(wx_id) <= 64
        and isinstance(amount, dict)
        and type(amount.get("refund")) is int and amount["refund"] == record.refund_cents
        and type(amount.get("total")) is int and amount["total"] == record.total_cents
        and amount.get("currency") == "CNY"
    )


def _payment_method_tag(parent: ConsumerOrder) -> str | None:
    if parent.wx_transaction_id and int(parent.wallet_applied_cents or 0) > 0:
        return "wallet_wechat"
    if parent.wx_transaction_id:
        return "wechat"
    if int(parent.wallet_applied_cents or 0) > 0:
        return "wallet"
    return None


def _estimate_refund_channels(
    db: Session,
    parent: ConsumerOrder,
    ticket: AfterSaleRequest,
    existing: RefundRecord | None,
) -> tuple[int, int]:
    """Return exact (wechat_cents, wallet_cents) for an existing refund or estimated split before submission."""
    if existing is not None:
        return record_wechat_refund_cents(existing), record_wallet_refund_cents(existing)
    try:
        req_cents = amount_cents(ticket.requested_amount)
    except ValueError:
        return 0, 0
    wallet_rem = max(0, int(parent.wallet_applied_cents or 0) - int(parent.wallet_refunded_cents or 0))
    wx_total = cash_payable_cents(parent)
    wx_reserved = db.scalar(
        select(func.coalesce(func.sum(RefundRecord.refund_cents), 0)).where(
            RefundRecord.consumer_order_id == parent.id,
            RefundRecord.state != "closed",
            RefundRecord.original_transaction_id == parent.wx_transaction_id,
        )
    ) if parent.wx_transaction_id else 0
    wx_rem = max(0, wx_total - int(wx_reserved or 0))
    wallet_only = (int(parent.wallet_applied_cents or 0) > 0 and wx_total == 0 and not parent.wx_transaction_id) or (
        int(parent.wallet_applied_cents or 0) > 0 and wx_rem == 0 and wallet_rem > 0
    )
    if wallet_only:
        return 0, min(req_cents, wallet_rem)
    wx_part = min(req_cents, wx_rem)
    wallet_part = min(max(0, req_cents - wx_part), wallet_rem)
    return wx_part, wallet_part


@platform_router.get("")
def refund_queue(db: Db, admin: Admin, limit: int = Query(default=50, ge=1, le=100),
                 offset: int = Query(default=0, ge=0)):
    where = AfterSaleRequest.status == "approved_pending_refund"
    rows = db.execute(select(AfterSaleRequest, MerchantOrder, ConsumerOrder).join(
        MerchantOrder, MerchantOrder.id == AfterSaleRequest.merchant_order_id,
    ).join(
        ConsumerOrder, ConsumerOrder.id == MerchantOrder.consumer_order_id,
    ).where(where).order_by(
        AfterSaleRequest.created_at.desc(), AfterSaleRequest.id.desc(),
    ).offset(offset).limit(limit)).all()
    count = db.scalar(select(func.count(AfterSaleRequest.id)).where(where)) or 0
    items = []
    for ticket, child, parent in rows:
        record = db.scalar(select(RefundRecord).where(
            RefundRecord.after_sale_request_id == ticket.id,
        ))
        est_wx, est_wal = _estimate_refund_channels(db, parent, ticket, record)
        items.append({
            "request_id": ticket.id,
            "merchant_order_id": ticket.merchant_order_id,
            "store_name": child.store_name_snapshot,
            "requested_amount": str(ticket.requested_amount),
            "payment_method": _payment_method_tag(parent),
            "wallet_applied_cents": int(parent.wallet_applied_cents or 0),
            "estimated_wechat_refund_cents": est_wx,
            "estimated_wallet_refund_cents": est_wal,
            "items": after_sale_items(db, ticket.id),
            "reviewed_at": ticket.reviewed_at,
            "refund": refund_snapshot(db, record),
        })
    return {
        "items": items,
        "total": count, "limit": limit, "offset": offset,
    }


@platform_router.get("/{request_id}")
def refund_detail(request_id: uuid.UUID, db: Db, admin: Admin):
    parent_id, child_id = _ids_for_case(db, request_id)
    parent = db.get(ConsumerOrder, parent_id)
    ticket = db.get(AfterSaleRequest, request_id)
    child = db.get(MerchantOrder, child_id)
    record = db.scalar(select(RefundRecord).where(RefundRecord.after_sale_request_id == ticket.id))
    est_wx, est_wal = _estimate_refund_channels(db, parent, ticket, record)
    return {
        **after_sale_snapshot(db, ticket),
        "store_name": child.store_name_snapshot,
        "payment_method": _payment_method_tag(parent),
        "wallet_applied_cents": int(parent.wallet_applied_cents or 0),
        "estimated_wechat_refund_cents": est_wx,
        "estimated_wallet_refund_cents": est_wal,
    }


@platform_router.post("/{request_id}/submit")
def submit_refund(request_id: uuid.UUID, db: Db, admin: Admin):
    """One irreversible provider submission intent per after-sale request.

    Wallet-only paid orders settle atomically back to ConsumerWalletAccount without
    requiring WeChat Pay credentials; WeChat Pay orders remain strictly fail-closed.
    """
    parent, ticket = _locked_case(db, request_id)
    existing = db.scalar(select(RefundRecord).where(
        RefundRecord.after_sale_request_id == ticket.id,
    ).with_for_update().execution_options(populate_existing=True))
    if existing is not None:
        return {"refund": refund_snapshot(db, existing), "note": "原退款单已存在，不允许重新生成或再次提交"}

    wallet_rem = int(parent.wallet_applied_cents or 0) - int(parent.wallet_refunded_cents or 0)
    wx_total = cash_payable_cents(parent)
    wx_reserved = db.scalar(
        select(func.coalesce(func.sum(RefundRecord.refund_cents), 0)).where(
            RefundRecord.consumer_order_id == parent.id,
            RefundRecord.state != "closed",
            RefundRecord.original_transaction_id == parent.wx_transaction_id,
        )
    ) if parent.wx_transaction_id else 0
    wx_rem = max(0, wx_total - int(wx_reserved or 0))
    wallet_only = (parent.wallet_applied_cents > 0 and wx_total == 0 and not parent.wx_transaction_id) or (
        parent.wallet_applied_cents > 0 and wx_rem == 0 and wallet_rem > 0
    )
    if wallet_only:
        _ensure_refund_ready(parent, ticket, allow_wallet=True)
        try:
            cents = amount_cents(ticket.requested_amount)
            total = amount_cents(parent.total_amount)
        except ValueError as exc:
            raise HTTPException(409, "退款金额无效") from exc
        now = datetime.now(timezone.utc)
        total_refund_expr = record_total_refund_cents_expr()
        count, reserved, child_reserved = db.execute(select(
            func.count(RefundRecord.id),
            func.sum(total_refund_expr).filter(RefundRecord.state != "closed"),
            func.sum(total_refund_expr).filter(
                RefundRecord.state != "closed", AfterSaleRequest.merchant_order_id == ticket.merchant_order_id,
            ),
        ).join(AfterSaleRequest, AfterSaleRequest.id == RefundRecord.after_sale_request_id)
          .where(RefundRecord.consumer_order_id == parent.id)).one()
        if count >= MAX_REFUNDS_PER_PAYMENT:
            raise HTTPException(409, "原支付订单已达到退款笔数上限")
        if cents + (reserved or 0) > total:
            raise HTTPException(409, "累计已退和待确认的金额将超过原交易金额")
        child = db.get(MerchantOrder, ticket.merchant_order_id)
        if cents + (child_reserved or 0) > child.charge_amount * 100:
            raise HTTPException(409, "累计已退和待确认的金额将超过本店订单金额")

        restored, principal_restored, bonus_restored = restore_wallet_for_order_detailed(
            db,
            parent,
            cents,
            note=f"售后退款原路退回储值余额 #{ticket.id.hex[:8].upper()}",
            reference_id=str(ticket.id),
        )
        if restored != cents:
            raise HTTPException(409, "可退回的储值余额不足，请核查历史退款记录")
        record = RefundRecord(
            after_sale_request_id=ticket.id,
            consumer_order_id=parent.id,
            out_refund_no="XLJ" + ticket.id.hex,
            original_transaction_id=wallet_transaction_ref(parent.id),
            wx_refund_id=f"WRF-{ticket.id.hex[:20]}",
            refund_cents=cents,
            total_cents=total,
            wechat_refund_cents=0,
            wallet_refund_cents=cents,
            wallet_principal_refund_cents=principal_restored,
            wallet_bonus_refund_cents=bonus_restored,
            state="succeeded",
            requested_at=now,
            wx_accepted_at=now,
            verified_at=now,
        )
        db.add(record)
        db.flush()
        add_refund_event(db, record, "platform", "succeeded", admin.id, note="wallet_refund_settled")
        lock_child_promoters(db, ticket.merchant_order_id)
        reverse_refunded_commission(db, parent.id, ticket.id, cents)
        db.flush()
        reconcile_refund_points(db, parent, ticket)
        sale_message(db, parent, ticket, "settled", "储值退款已到账", f"已原路退回 ¥{ticket.requested_amount} 至您的储值钱包余额。")
        enqueue_shipping_report(db, parent)
        db.commit()
        return {"refund": refund_snapshot(db, record), "note": "储值支付订单已原路退回至会员储值钱包余额"}

    settings = get_settings()
    notify_url = settings.wechat_pay_refund_notify_url
    if not notify_url:
        raise HTTPException(503, "请先配置微信退款专用 HTTPS 回调地址，禁止在演示环境发起真实退款")
    gateway = WechatPay()  # requires signed real merchant credentials; fail closed
    # Validate callback URL and refund amount before creating an irreversible intent.
    from urllib.parse import urlparse
    parsed = urlparse(notify_url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.query or parsed.fragment
            or parsed.username or parsed.password or parsed.port
            or parsed.path != "/api/v1/payments/wechat/refund-notify"
            or parsed.hostname in ("localhost", "127.0.0.1", "::1")
            or parsed.hostname.endswith(".local")):
        raise HTTPException(503, "请设置公网 HTTPS /api/v1/payments/wechat/refund-notify")

    _ensure_refund_ready(parent, ticket)
    try:
        cents = amount_cents(ticket.requested_amount)
        total = wx_total
        if total < 1:
            raise ValueError("微信实付金额无效")
    except ValueError as exc:
        raise HTTPException(409, "退款金额无效") from exc
    now = datetime.now(timezone.utc)
    # The parent lock serializes submissions across all stores sharing the payment.
    total_refund_expr = record_total_refund_cents_expr()
    count, reserved, child_reserved, latest = db.execute(select(
        func.count(RefundRecord.id),
        func.sum(total_refund_expr).filter(RefundRecord.state != "closed"),
        func.sum(total_refund_expr).filter(
            RefundRecord.state != "closed", AfterSaleRequest.merchant_order_id == ticket.merchant_order_id,
        ),
        func.max(RefundRecord.requested_at),
    ).join(AfterSaleRequest, AfterSaleRequest.id == RefundRecord.after_sale_request_id)
      .where(RefundRecord.consumer_order_id == parent.id)).one()
    if count >= MAX_REFUNDS_PER_PAYMENT:
        raise HTTPException(409, "原支付订单已达到退款笔数上限")
    wx_part = min(cents, wx_rem)
    wallet_part = cents - wx_part
    if wx_part < 1 or wx_part + int(wx_reserved or 0) > total or wallet_part > wallet_rem:
        raise HTTPException(409, "累计已退和待确认的金额将超过原交易金额")
    if cents + int(reserved or 0) > amount_cents(parent.total_amount):
        raise HTTPException(409, "累计已退和待确认的金额将超过原订单总额")
    child = db.get(MerchantOrder, ticket.merchant_order_id)
    if cents + (child_reserved or 0) > child.charge_amount * 100:
        raise HTTPException(409, "累计已退和待确认的金额将超过本店订单金额")
    if latest and latest > now - timedelta(minutes=1):
        raise HTTPException(409, "同一笔支付的两次退款需间隔 1 分钟，请稍后再发起")
    record = RefundRecord(
        after_sale_request_id=ticket.id, consumer_order_id=parent.id,
        out_refund_no="XLJ" + ticket.id.hex,
        original_transaction_id=parent.wx_transaction_id,
        refund_cents=wx_part, total_cents=total,
        wechat_refund_cents=wx_part,
        wallet_refund_cents=wallet_part,
        state="submitting", requested_at=now,
    )
    db.add(record)
    db.flush()
    add_refund_event(db, record, "platform", "submitting", admin.id)
    db.commit()

    try:
        result = gateway.refund(
            record.out_refund_no, record.original_transaction_id,
            record.refund_cents, record.total_cents, notify_url,
        )
    except (GatewayError, HTTPException) as exc:
        # A timeout may mean WeChat accepted the refund: do not retry with
        # a different number and do not mark it failed/successful.
        with db.begin():
            locked_parent, locked = _locked_refund(db, request_id)
            if locked.state == "submitting":
                locked.state = "verification_required"
                locked.exception_code = "submission_outcome_unknown"
                add_refund_event(db, locked, "platform", "verification_required", admin.id)
        return {"refund": refund_snapshot(db, record),
                "note": "退款申请结果不确定：必须用原商户退款单号进行官方查单，禁止重复生成退款"}

    with db.begin():
        locked_parent, locked = _locked_refund(db, request_id)
        if not _accepted_response(locked, locked_parent, result):
            if locked.state == "submitting":
                locked.state = "verification_required"
                locked.exception_code = "submission_response_mismatch"
                add_refund_event(db, locked, "platform", "verification_required", admin.id)
        elif locked.wx_refund_id is None or locked.wx_refund_id == result["refund_id"]:
            if locked.wx_accepted_at is None:
                locked.wx_accepted_at = provider_time(result.get("create_time"))
            if locked.state in ("submitting", "verification_required"):
                locked.state = "processing"
                locked.wx_refund_id = result["refund_id"]
                locked.exception_code = None
                add_refund_event(db, locked, "platform", "processing", admin.id, note="accepted_not_settled")
    return {"refund": refund_snapshot(db, record),
            "note": "申请受理不代表退款成功，请等待微信回调或通过官方查单确认"}


@platform_router.post("/{request_id}/recheck")
def query_refund(request_id: uuid.UUID, db: Db, admin: Admin):
    gateway = WechatPay()
    parent, record = _locked_refund(db, request_id)
    try:
        result = gateway.query_refund(record.out_refund_no)
    except GatewayError as exc:
        record.exception_code = "refund_query_unavailable"
        add_refund_event(db, record, "query", "verification_required", admin.id)
        db.commit()
        raise HTTPException(502, "退款查询失败，资金状态保持不变") from exc
    valid = apply_refund_evidence(db, record, parent, result, source="query", actor=admin.id)
    db.commit()
    if not valid:
        raise HTTPException(409, "微信退款查询结果与原交易不符，拒绝更新退款状态")
    return refund_snapshot(db, record)


@callback_router.post("/refund-notify")
async def refund_notify(request: Request, db: Db):
    gateway = WechatPay()
    raw = await request.body()
    try:
        event_id, resource = gateway.decode_refund_callback(request.headers, raw)
    except GatewayError as exc:
        raise HTTPException(400, "退款通知签名或密文无效") from exc
    refund_no = resource.get("out_refund_no")
    if not isinstance(refund_no, str) or len(refund_no) > 64:
        raise HTTPException(400, "退款通知关联单号无效")
    row = db.scalar(select(RefundRecord).where(RefundRecord.out_refund_no == refund_no))
    if row is None:
        raise HTTPException(404, "退款单不存在")
    # Lock parent first, then ticket and refund.
    parent, record = _locked_refund(db, row.after_sale_request_id)
    if db.scalar(select(RefundEvent.id).where(RefundEvent.provider_event_id == event_id)):
        return Response(status_code=204)
    valid = apply_refund_evidence(
        db, record, parent, resource, source="callback",
        event_id=event_id, mchid=gateway.mchid,
    )
    if not valid:
        db.commit()  # Preserve authenticated mismatch anomaly audit.
        raise HTTPException(409, "退款通知关联数据不一致")
    db.commit()
    return Response(status_code=204)

"""Merchant courier choices and the platform's shipping report queue."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import MerchantIdentity, get_current_merchant, get_current_platform_admin
from app.db.session import get_db
from app.models.order import ConsumerOrder
from app.models.user import User
from app.models.wechat_shipping import REPORT_STATES, WechatShippingReport
from app.services.shipping_reports import dispatched_children, has_wechat_cash_payment, utc_now
from app.services.wechat_open_shipping import WechatShippingError, wechat_shipping_client

router = APIRouter(tags=["微信发货同步"])
Db = Annotated[Session, Depends(get_db)]
MerchantAuth = Annotated[MerchantIdentity, Depends(get_current_merchant)]
PlatformAuth = Annotated[User, Depends(get_current_platform_admin)]
ReportStatus = Literal["queued", "processing", "retry_wait", "synced", "needs_review"]


@router.get("/merchant/shipping/providers")
def providers(auth: MerchantAuth):
    if not get_settings().wechat_shipping_enabled:
        return {"enabled": False, "items": []}
    try:
        rows = wechat_shipping_client().providers()
    except WechatShippingError:
        raise HTTPException(503, "微信快递公司列表暂不可用，请稍后重试") from None
    return {"enabled": True, "items": [{"code": code, "name": name} for code, name in sorted(rows.items())]}


def report_view(report: WechatShippingReport) -> dict:
    return {"order_id": report.order_id, "status": report.status, "attempts": report.attempts,
            "last_code": report.last_code, "submitted_at": report.submitted_at, "synced_at": report.synced_at,
            "updated_at": report.updated_at}


@router.get("/platform/wechat-shipping")
def queue(db: Db, admin: PlatformAuth, status: ReportStatus | None = None,
          limit: int = Query(default=25, ge=1, le=100), offset: int = Query(default=0, ge=0)):
    counts = dict(db.execute(select(WechatShippingReport.status, func.count()).group_by(WechatShippingReport.status)).all())
    statement = select(WechatShippingReport)
    if status:
        statement = statement.where(WechatShippingReport.status == status)
    reports = db.scalars(statement.order_by(WechatShippingReport.updated_at.desc(), WechatShippingReport.order_id)
                         .offset(offset).limit(limit)).all()
    return {"enabled": get_settings().wechat_shipping_enabled, "items": [report_view(report) for report in reports],
            "total": counts.get(status, 0) if status else sum(counts.values()),
            "status_counts": {state: counts.get(state, 0) for state in REPORT_STATES}}


@router.post("/platform/wechat-shipping/{order_id}/recheck")
def recheck(order_id: UUID, db: Db, admin: PlatformAuth):
    if not get_settings().wechat_shipping_enabled:
        raise HTTPException(409, "微信发货同步已暂停")
    report = db.scalar(select(WechatShippingReport).where(WechatShippingReport.order_id == order_id).with_for_update())
    if report is None:
        raise HTTPException(404, "发货同步记录不存在")
    if report.status not in ("needs_review", "retry_wait", "queued"):
        raise HTTPException(409, "只有待处理或待核查的记录可以重新排队")
    parent = db.get(ConsumerOrder, order_id)
    if report.last_code == "missing_wx_transaction_id":
        if not has_wechat_cash_payment(parent):
            raise HTTPException(409, "订单仍缺少微信交易单号，请先补录交易单号后再重新排队")
        if not dispatched_children(db, order_id):
            raise HTTPException(409, "该多店订单尚有未发货子单，全部店铺发货后将自动入队上报")
        report.last_code = None
    report.status = "queued"
    report.rechecked_by = admin.id
    report.rechecked_at = report.available_at = utc_now()
    db.commit()
    return report_view(report)

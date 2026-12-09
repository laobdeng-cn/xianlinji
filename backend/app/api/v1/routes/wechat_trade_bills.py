"""Platform-only import and reconciliation of ordinary-merchant trade bills."""

import csv
import hashlib
import io
import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Path, Query, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, defer

from app.core.config import get_settings
from app.core.security import get_current_platform_admin
from app.db.session import get_db
from app.models.user import User
from app.models.wechat_trade_bill import WechatTradeBill, WechatTradeBillReviewEvent
from app.services.wechat_time import SHANGHAI
from app.services.wechat_trade_bill_reviews import (
    audit_events, event_view, latest_bill_id, lock_bill_day, needs_attention, reviewed_rows,
)
from app.services.wechat_trade_bills import ACCOUNT, MAX_BYTES, MERCHANT_NO, compare_bill, display_amount, parse_bill

router = APIRouter(prefix="/platform/wechat-trade-bills", tags=["平台交易账单对账"])
Db = Annotated[Session, Depends(get_db)]
Admin = Annotated[User, Depends(get_current_platform_admin)]
BillFilter = Literal["all", "attention", "matched", "pending", "discrepancy", "missing", "reviewed"]
ReviewKey = Annotated[str, Path(pattern=r"^(SUCCESS|REFUND|REVOKED):[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")]


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal["start", "close", "accept", "reopen"]
    note: str = Field(min_length=5, max_length=500)
    revision: int = Field(ge=0, strict=True)
    evidence_hash: str = Field(pattern=r"^[a-f0-9]{64}$")


def configured_scope() -> tuple[str, str] | None:
    settings = get_settings()
    merchant_no = settings.wechat_pay_mchid or ""
    appid = settings.wechat_appid or ""
    if MERCHANT_NO.fullmatch(merchant_no) and ACCOUNT.fullmatch(appid):
        return merchant_no, appid
    return None


def scope_conditions(scope: tuple[str, str]):
    return WechatTradeBill.merchant_no == scope[0], WechatTradeBill.appid == scope[1]


def require_scope() -> tuple[str, str]:
    scope = configured_scope()
    if scope is None:
        raise HTTPException(503, "请先配置 WECHAT_PAY_MCHID 和 WECHAT_APPID")
    return scope


def metadata(bill: WechatTradeBill):
    return {
        "id": bill.id,
        "bill_date": bill.bill_date,
        "file_sha256": bill.file_sha256,
        "imported_by": bill.imported_by,
        "created_at": bill.created_at,
        "line_count": bill.line_count,
        "ignored_count": bill.ignored_count,
    }


def get_bill(db: Session, bill_id: uuid.UUID):
    bill = db.scalar(select(WechatTradeBill).where(
        WechatTradeBill.id == bill_id, *scope_conditions(require_scope()),
    ))
    if bill is None:
        raise HTTPException(404, "账单导入记录不存在")
    return bill


@router.get("")
def bill_history(db: Db, admin: Admin, response: Response, bill_date: date | None = None,
                 limit: int = Query(20, ge=1, le=50), offset: int = Query(0, ge=0)):
    response.headers["Cache-Control"] = "no-store"
    scope = configured_scope()
    if scope is None:
        return {"configured": False, "items": [], "total": 0}
    conditions = list(scope_conditions(scope))
    if bill_date is not None:
        conditions.append(WechatTradeBill.bill_date == bill_date)
    bills = db.scalars(select(WechatTradeBill).options(defer(WechatTradeBill.rows)).where(*conditions).order_by(
        WechatTradeBill.bill_date.desc(), WechatTradeBill.created_at.desc(), WechatTradeBill.id.desc(),
    ).limit(limit).offset(offset))
    total = db.scalar(select(func.count(WechatTradeBill.id)).where(*conditions)) or 0
    return {"configured": True, "items": [metadata(bill) for bill in bills], "total": total}


@router.post("", status_code=201)
def import_bill(db: Db, admin: Admin, response: Response, file: Annotated[UploadFile, File()],
                bill_date: Annotated[date, Form()]):
    response.headers["Cache-Control"] = "no-store"
    scope = require_scope()
    if bill_date >= datetime.now(SHANGHAI).date():
        raise HTTPException(422, "请选择北京时间今天之前的账单日")
    raw = file.file.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, "账单文件不能超过 8 MB")
    digest = hashlib.sha256(raw).hexdigest()
    lock_bill_day(db, *scope, bill_date)
    existing = select(WechatTradeBill).options(defer(WechatTradeBill.rows)).where(
        *scope_conditions(scope), WechatTradeBill.file_sha256 == digest,
    )
    bill = db.scalar(existing)
    if bill is None:
        try:
            rows, ignored_count = parse_bill(raw, bill_date, *scope)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        bill = WechatTradeBill(
            bill_date=bill_date, merchant_no=scope[0], appid=scope[1], file_sha256=digest,
            imported_by=admin.id, line_count=len(rows), ignored_count=ignored_count, rows=rows,
            created_at=datetime.now(SHANGHAI),
        )
        db.add(bill)
        try:
            db.commit()
            return {"bill": metadata(bill), "duplicate": False}
        except IntegrityError:
            db.rollback()
            bill = db.scalar(existing)
            if bill is None:
                raise

    if bill.bill_date != bill_date:
        raise HTTPException(409, "此文件已按另一账单日导入")
    if bill.line_count and not any("fee_cents" in row for row in bill.rows):
        try:
            enriched, _ = parse_bill(raw, bill_date, *scope)
        except ValueError:
            enriched = []
        if any("fee_cents" in row for row in enriched):
            bill.rows = enriched
            db.commit()
    response.status_code = 200
    return {"bill": metadata(bill), "duplicate": True}


@router.get("/{bill_id}")
def bill_detail(bill_id: uuid.UUID, db: Db, admin: Admin, response: Response,
                outcome: BillFilter = "attention", limit: int = Query(30, ge=1, le=100), offset: int = Query(0, ge=0)):
    response.headers["Cache-Control"] = "no-store"
    bill = get_bill(db, bill_id)
    summary, results = compare_bill(db, bill)
    missing = sum(row["missing"] for row in results)
    local_pending = sum(row["source"] == "local" and row["outcome"] == "pending" for row in results)
    results = reviewed_rows(db, bill, results)
    if outcome == "attention":
        results = [row for row in results if needs_attention(row)]
    elif outcome == "missing":
        results = [row for row in results if row["missing"]]
    elif outcome == "reviewed":
        results = [row for row in results if row["review"]["revision"]]
    elif outcome != "all":
        results = [row for row in results if row["outcome"] == outcome]
    return {
        "bill": metadata(bill), "summary": summary, "checked_at": datetime.now(SHANGHAI),
        "is_current": latest_bill_id(db, bill) == bill.id, "missing": missing, "local_pending": local_pending,
        "items": results[offset:offset + limit], "total": len(results),
    }


@router.get("/{bill_id}/reviews/{record_key}")
def review_history(bill_id: uuid.UUID, record_key: ReviewKey, db: Db, admin: Admin, response: Response,
                   limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)):
    response.headers["Cache-Control"] = "no-store"
    bill = get_bill(db, bill_id)
    return {"items": audit_events(db, bill, record_key, limit, offset)}


@router.post("/{bill_id}/reviews/{record_key}", status_code=201)
def record_review(bill_id: uuid.UUID, record_key: ReviewKey, payload: ReviewIn, db: Db, admin: Admin, response: Response):
    response.headers["Cache-Control"] = "no-store"
    bill = get_bill(db, bill_id)
    lock_bill_day(db, bill.merchant_no, bill.appid, bill.bill_date)
    if latest_bill_id(db, bill) != bill.id:
        raise HTTPException(409, "已有同日新版账单，请切换至最新导入记录后处理")
    _, results = compare_bill(db, bill)
    target = next((row for row in reviewed_rows(db, bill, results) if row["record_key"] == record_key), None)
    if target is None:
        raise HTTPException(404, "当前账单未找到这笔核对记录")
    current = target.pop("review")
    if payload.revision != current["revision"] or payload.evidence_hash != current["evidence_hash"]:
        raise HTTPException(409, "核查结果或处理记录已更新，请重新核对后再提交")
    if payload.action not in current["actions"]:
        raise HTTPException(409, "当前核查状态不支持该操作")
    event = WechatTradeBillReviewEvent(
        merchant_no=bill.merchant_no, appid=bill.appid, bill_date=bill.bill_date, record_key=record_key,
        bill_id=bill.id, actor_id=admin.id, revision=payload.revision + 1, action=payload.action, note=payload.note,
        evidence_hash=payload.evidence_hash, snapshot=target,
    )
    db.add(event)
    db.commit()
    return event_view(event, admin.nickname)


@router.get("/{bill_id}/differences.csv")
def export_differences(bill_id: uuid.UUID, db: Db, admin: Admin):
    bill = get_bill(db, bill_id)
    _, results = compare_bill(db, bill)
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["账单行", "账单类型", "账单时间（北京时间）", "商户订单号", "微信订单号", "商户退款单号",
                     "微信退款单号", "账单退款状态", "本地状态", "账单金额（元）", "本地金额（元）", "核对结果",
                     "方向", "是否漏单", "处理状态"])
    sources = {"bill": "账单查本地", "local": "本地查账单", "history": "历史核查记录"}
    statuses = {"none": "无需处理", "unhandled": "未处理", "reviewing": "核查中", "reopened": "重新待核查",
                "resolved": "已核对关闭", "accepted": "差异已确认"}
    for row in reviewed_rows(db, bill, results):
        if row["outcome"] == "matched" and not needs_attention(row):
            continue
        # Use the same text prefix as the provider to keep long IDs intact in Excel.
        ids = ["`" + row[field] if row[field] else "" for field in
               ("trade_number", "transaction_id", "refund_number", "refund_id")]
        writer.writerow([
            row["line"], row["kind"], row["trade_time"], *ids, row["refund_state"] or "",
            row["local_status"] or "", "" if row["cents"] is None else display_amount(row["cents"]),
            "" if row["local_cents"] is None else display_amount(row["local_cents"]),
            "；".join(row["issues"]), sources[row["source"]], "是" if row["missing"] else "否",
            statuses[row["review"]["status"]],
        ])
    return Response(
        content="\ufeff" + output.getvalue(), media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="wechat-bill-{bill.bill_date}-differences.csv"',
                 "Cache-Control": "no-store"},
    )

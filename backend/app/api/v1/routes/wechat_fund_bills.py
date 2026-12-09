"""Platform-only BASIC account statement import and reconciliation."""

import csv
import hashlib
import io
from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, Path, Query, Response, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import defer

from app.api.v1.routes.wechat_trade_bills import Admin, Db, ReviewIn, configured_scope, require_scope
from app.models.wechat_fund_bill import WechatFundBill, WechatFundBillReviewEvent
from app.services.wechat_fund_bills import fund_evidence, parse_fund_bill, reconcile_fund_bill
from app.services.wechat_time import SHANGHAI
from app.services.wechat_trade_bill_reviews import (
    audit_events, event_scope, event_view, latest_bill_id, lock_bill_day, needs_attention, reviewed_rows,
)
from app.services.wechat_trade_bills import MAX_BYTES, display_amount

router = APIRouter(prefix="/platform/wechat-fund-bills", tags=["平台资金账单对账"])
Filter = Literal["all", "attention", "matched", "pending", "discrepancy", "missing", "reviewed", "other"]
FundKey = Annotated[str, Path(pattern=r"^(payment|refund|flow|balance):[A-Za-z0-9][A-Za-z0-9_.:@|*-]{0,127}$")]
ReviewEvent = WechatFundBillReviewEvent
NO_STORE = {"Cache-Control": "no-store"}


def conditions(scope):
    return WechatFundBill.merchant_no == scope[0], WechatFundBill.appid == scope[1]


def info(bill):
    return {"id": bill.id, "bill_date": bill.bill_date, "merchant_no": bill.merchant_no, "account_type": "BASIC",
            "file_sha256": bill.file_sha256, "created_at": bill.created_at,
            "imported_by": bill.imported_by, "totals": bill.totals}


def get_bill(db, bill_id):
    bill = db.scalar(select(WechatFundBill).where(WechatFundBill.id == bill_id, *conditions(require_scope())))
    if bill is None:
        raise HTTPException(404, "资金账单导入记录不存在")
    return bill


def result_rows(db, bill):
    tracked = set(db.scalars(select(ReviewEvent.record_key).where(*event_scope(bill, ReviewEvent)).distinct()))
    totals, rows = reconcile_fund_bill(db, bill, tracked=tracked)
    return totals, reviewed_rows(db, bill, rows, event=ReviewEvent, fingerprint=fund_evidence)


@router.get("")
def history(db: Db, admin: Admin, response: Response, limit: int = Query(15, ge=1, le=50), offset: int = Query(0, ge=0)):
    response.headers.update(NO_STORE)
    scope = configured_scope()
    if scope is None:
        return {"configured": False, "items": [], "total": 0}
    rows = db.scalars(select(WechatFundBill).options(defer(WechatFundBill.rows)).where(*conditions(scope))
                      .order_by(WechatFundBill.bill_date.desc(), WechatFundBill.created_at.desc(), WechatFundBill.id.desc())
                      .limit(limit).offset(offset))
    return {"configured": True, "merchant_no": scope[0], "items": [info(row) for row in rows],
            "total": db.scalar(select(func.count(WechatFundBill.id)).where(*conditions(scope))) or 0}


@router.post("", status_code=201)
def import_fund(db: Db, admin: Admin, response: Response, file: Annotated[UploadFile, File()],
                bill_date: Annotated[date, Form()], merchant_no: Annotated[str, Form()],
                account_type: Annotated[Literal["BASIC"], Form()]):
    response.headers.update(NO_STORE)
    scope = require_scope()
    if merchant_no.strip() != scope[0]:
        raise HTTPException(422, "请核对导出账单的微信商户号")
    if bill_date >= datetime.now(SHANGHAI).date():
        raise HTTPException(422, "请选择北京时间今天之前的账单日")
    raw = file.file.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, "账单文件不能超过 8 MB")
    digest = hashlib.sha256(raw).hexdigest()
    try:
        rows, totals = parse_fund_bill(raw, bill_date)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    lock_bill_day(db, *scope, bill_date)
    bill = db.scalar(select(WechatFundBill).options(defer(WechatFundBill.rows)).where(
        *conditions(scope), WechatFundBill.file_sha256 == digest,
    ))
    if bill is not None:
        response.status_code = 200
        return {"bill": info(bill), "duplicate": True}
    bill = WechatFundBill(
        bill_date=bill_date, merchant_no=scope[0], appid=scope[1], file_sha256=digest,
        imported_by=admin.id, rows=rows, totals=totals, created_at=datetime.now(SHANGHAI),
    )
    db.add(bill)
    db.commit()
    return {"bill": info(bill), "duplicate": False}


@router.get("/{bill_id}")
def detail(bill_id: UUID, db: Db, admin: Admin, response: Response, outcome: Filter = "attention",
           limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0)):
    response.headers.update(NO_STORE)
    bill = get_bill(db, bill_id)
    totals, rows = result_rows(db, bill)
    if outcome == "attention":
        rows = [row for row in rows if needs_attention(row)]
    elif outcome == "missing":
        rows = [row for row in rows if row["missing"]]
    elif outcome == "reviewed":
        rows = [row for row in rows if row["review"]["revision"]]
    elif outcome != "all":
        rows = [row for row in rows if row["outcome"] == outcome]
    return {"bill": info(bill), "totals": totals, "items": rows[offset:offset + limit], "total": len(rows),
            "is_current": latest_bill_id(db, bill) == bill.id}


@router.get("/{bill_id}/reviews/{record_key}")
def review_history(bill_id: UUID, record_key: FundKey, db: Db, admin: Admin, response: Response,
                   limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)):
    response.headers.update(NO_STORE)
    return {"items": audit_events(db, get_bill(db, bill_id), record_key, limit, offset, event=ReviewEvent)}


@router.post("/{bill_id}/reviews/{record_key}", status_code=201)
def review(bill_id: UUID, record_key: FundKey, payload: ReviewIn, db: Db, admin: Admin, response: Response):
    response.headers.update(NO_STORE)
    bill = get_bill(db, bill_id)
    lock_bill_day(db, bill.merchant_no, bill.appid, bill.bill_date)
    if latest_bill_id(db, bill) != bill.id:
        raise HTTPException(409, "已有同日新版资金账单，请切换后处理")
    _, rows = result_rows(db, bill)
    row = next((item for item in rows if item["record_key"] == record_key), None)
    if row is None:
        raise HTTPException(404, "未找到资金核对记录")
    state = row.pop("review")
    if state["revision"] != payload.revision or state["evidence_hash"] != payload.evidence_hash:
        raise HTTPException(409, "资金证据或处理记录已变化，请重新核对")
    if payload.action not in state["actions"]:
        raise HTTPException(409, "当前核查状态不支持此操作")
    event = ReviewEvent(merchant_no=bill.merchant_no, appid=bill.appid, bill_date=bill.bill_date,
                        record_key=record_key, bill_id=bill.id, actor_id=admin.id, action=payload.action,
                        revision=payload.revision + 1, note=payload.note, evidence_hash=payload.evidence_hash, snapshot=row)
    db.add(event)
    db.commit()
    return event_view(event, admin.nickname)


@router.get("/{bill_id}/differences.csv")
def export_fund(bill_id: UUID, db: Db, admin: Admin):
    bill = get_bill(db, bill_id)
    _, rows = result_rows(db, bill)
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["核对类型", "微信业务单号", "商户订单号", "商户退款单号", "应结款（元）", "已记账（元）",
                     "预期手续费（元）", "实际手续费（元）", "缺失流水", "处理状态", "核查结果"])
    labels = {"payment": "收款", "refund": "退款", "balance": "结余衔接", "other": "其他流水"}
    statuses = {"none": "无需处理", "unhandled": "未处理", "reviewing": "核查中", "reopened": "待复核",
                "resolved": "已关闭", "accepted": "差异已确认"}
    for row in rows:
        if row["outcome"] in ("matched", "other") and not needs_attention(row):
            continue
        numbers = ["`" + row[field] if row[field] else "" for field in ("business_id", "trade_number", "refund_number")]
        amounts = [display_amount(row[field]) if row[field] is not None else "" for field in
                   ("expected_principal", "posted_principal", "expected_fee", "posted_fee")]
        writer.writerow([labels[row["kind"]], *numbers, *amounts, "是" if row["missing"] else "否",
                         statuses[row["review"]["status"]], "；".join(row["issues"])])
    return Response("\ufeff" + output.getvalue(), media_type="text/csv",
                    headers={**NO_STORE, "Content-Disposition": f'attachment; filename="wechat-fund-{bill.bill_date}.csv"'})

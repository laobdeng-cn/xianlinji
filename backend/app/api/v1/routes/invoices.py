"""Paid-order invoice applications and private delivery of issued documents."""

import re
from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import exists, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.routes.order_followup import lock_pair, owned_by_buyer, owned_by_merchant
from app.core.consumer_auth import get_current_consumer
from app.core.security import MerchantIdentity, get_current_merchant
from app.db.session import get_db
from app.models.after_sales import AfterSaleRequest
from app.models.invoice import InvoiceRequest, InvoiceTitle
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.refund import RefundRecord
from app.models.store import Store
from app.models.user import User
from app.services.after_sales import confirmed_refund, open_case

router = APIRouter(tags=["订单发票"])
Db = Annotated[Session, Depends(get_db)]
Buyer = Annotated[User, Depends(get_current_consumer)]
Seller = Annotated[MerchantIdentity, Depends(get_current_merchant)]
CONSUMER = "/consumer/invoices"
MERCHANT = "/merchant/invoices"
MAX_PDF = 4 * 1024 * 1024


class TitleIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: Literal["person", "company"]
    name: str = Field(min_length=2, max_length=100)
    taxId: str = Field(default="", max_length=32)

    @model_validator(mode="after")
    def inspect_tax_id(self):
        self.taxId = self.taxId.upper()
        if self.kind == "company" and not re.fullmatch(r"[0-9A-Z]{15,20}", self.taxId):
            raise ValueError("请填写有效的企业纳税人识别号")
        if self.kind == "person" and self.taxId:
            raise ValueError("个人抬头不需要提交纳税人识别号")
        return self


class InvoiceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    merchant_order_id: UUID
    request_id: UUID
    type: Literal["ordinary", "special"]
    content: Literal["items", "category"]
    title: TitleIn


class FailureIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: str = Field(min_length=5, max_length=300)


def title_view(row):
    return {"id":row.id, "kind":row.kind, "name":row.name, "taxId":row.tax_id}


def free_of_sales(child_id):
    return ~exists(select(AfterSaleRequest.id).where(AfterSaleRequest.merchant_order_id == child_id, open_case()))


def invoice_amount(db: Session, child: MerchantOrder) -> int:
    refunded = db.scalar(select(func.coalesce(func.sum(RefundRecord.refund_cents),0))
        .join(AfterSaleRequest, AfterSaleRequest.id == RefundRecord.after_sale_request_id)
        .where(AfterSaleRequest.merchant_order_id == child.id, confirmed_refund()))
    return max(0, int(child.charge_amount * 100) - int(refunded))


def invoice_order(db: Session, parent: ConsumerOrder, child: MerchantOrder, cents: int):
    items = db.scalars(select(OrderItem).where(OrderItem.merchant_order_id == child.id).order_by(OrderItem.id)).all()
    return {"id":child.id, "parentId":parent.id, "number":parent.id, "name":child.store_name_snapshot,
            "quantity":sum(item.quantity for item in items), "amount":f"{cents // 100}.{cents % 100:02d}",
            "unit":items[0].unit_snapshot if len(items) == 1 else None}


def snapshot(db: Session, row: InvoiceRequest, parent: ConsumerOrder, child: MerchantOrder):
    return {"id":row.id, "order":invoice_order(db,parent,child,row.amount_cents), "type":row.kind,
            "title":{"kind":row.title_kind,"name":row.title_name,"taxId":row.tax_id}, "content":row.content,
            "delivery":"miniapp", "email":"", "status":row.status, "submittedAt":row.requested_at,
            "issuedAt":row.issued_at, "invoiceNumber":row.invoice_number, "failure":row.failure}


def invoice_rows():
    return select(InvoiceRequest, ConsumerOrder, MerchantOrder).join(
        MerchantOrder, MerchantOrder.id == InvoiceRequest.merchant_order_id,
    ).join(ConsumerOrder, ConsumerOrder.id == MerchantOrder.consumer_order_id)


def my_invoice(db: Session, user_id: UUID, request_id: UUID):
    record = db.execute(invoice_rows().where(InvoiceRequest.id == request_id, ConsumerOrder.user_id == user_id)).one_or_none()
    if not record:
        raise HTTPException(404,"开票记录不存在")
    return record


@router.get(CONSUMER + "/titles")
def titles(db: Db, buyer: Buyer):
    rows = db.scalars(select(InvoiceTitle).where(InvoiceTitle.user_id == buyer.id).order_by(InvoiceTitle.name, InvoiceTitle.id)).all()
    return [title_view(row) for row in rows]


@router.post(CONSUMER + "/titles", status_code=201)
def save_title(payload: TitleIn, db: Db, buyer: Buyer):
    db.scalar(select(User.id).where(User.id == buyer.id).with_for_update())
    scope = (InvoiceTitle.user_id == buyer.id, InvoiceTitle.name == payload.name, InvoiceTitle.tax_id == payload.taxId)
    existing = db.scalar(select(InvoiceTitle).where(*scope))
    if existing:
        return title_view(existing)
    count = db.scalar(select(func.count()).select_from(InvoiceTitle).where(InvoiceTitle.user_id == buyer.id))
    if count >= 20:
        raise HTTPException(409, "最多保存 20 条常用抬头")
    key = db.scalar(insert(InvoiceTitle).values(user_id=buyer.id,kind=payload.kind,name=payload.name,tax_id=payload.taxId)
                    .returning(InvoiceTitle.id))
    db.commit()
    return title_view(db.get(InvoiceTitle,key))


@router.delete(CONSUMER + "/titles/{title_id}", status_code=204)
def remove_title(title_id: UUID, db: Db, buyer: Buyer):
    row = db.scalar(select(InvoiceTitle).where(InvoiceTitle.id == title_id,InvoiceTitle.user_id == buyer.id).with_for_update())
    if row:
        db.delete(row)
        db.commit()


@router.put(CONSUMER + "/titles/{title_id}")
def update_title(title_id: UUID, payload: TitleIn, db: Db, buyer: Buyer):
    row = db.scalar(select(InvoiceTitle).where(InvoiceTitle.id == title_id,InvoiceTitle.user_id == buyer.id).with_for_update())
    if row is None:
        raise HTTPException(404,"常用抬头不存在")
    row.kind,row.name,row.tax_id = payload.kind,payload.name,payload.taxId
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409,"相同抬头已存在") from exc
    return title_view(row)


@router.get(CONSUMER + "/eligible")
def eligible(db: Db, buyer: Buyer, order_id: UUID | None = None, offset: int = Query(0,ge=0)):
    criteria = [ConsumerOrder.user_id == buyer.id, ConsumerOrder.status == "paid", MerchantOrder.status == "completed",
                ~exists(select(InvoiceRequest.id).where(InvoiceRequest.merchant_order_id == MerchantOrder.id,
                                                      InvoiceRequest.status.in_(("pending","issued")))), free_of_sales(MerchantOrder.id)]
    if order_id:
        criteria.append(ConsumerOrder.id == order_id)
    rows = db.execute(select(ConsumerOrder,MerchantOrder).join(MerchantOrder).where(*criteria)
                      .order_by(MerchantOrder.completed_at.desc(),MerchantOrder.id).offset(offset).limit(31)).all()
    items = [invoice_order(db,parent,child,cents) for parent,child in rows[:30] if (cents := invoice_amount(db,child)) > 0]
    return {"items":items,"has_more":len(rows) > 30,"next_offset":offset + min(len(rows),30)}


@router.post(CONSUMER, status_code=201)
def apply_invoice(payload: InvoiceIn, db: Db, buyer: Buyer):
    parent, child = owned_by_buyer(db,buyer.id,payload.merchant_order_id)
    parent, child = lock_pair(db,parent.id,child.id)
    values = {"kind":payload.type,"title_kind":payload.title.kind,"title_name":payload.title.name,
              "tax_id":payload.title.taxId,"content":payload.content}
    previous = db.scalar(select(InvoiceRequest).where(InvoiceRequest.merchant_order_id == child.id,
                         InvoiceRequest.client_request_id == payload.request_id))
    if previous:
        if any(getattr(previous,key) != value for key,value in values.items()):
            raise HTTPException(409,"申请编号已用于其他发票信息")
        return snapshot(db,previous,parent,child)
    if payload.type == "special" and payload.title.kind != "company":
        raise HTTPException(422,"专用发票须填写企业抬头")
    cents = invoice_amount(db,child)
    if parent.status != "paid" or child.status != "completed" or not cents or not db.scalar(select(free_of_sales(child.id))):
        raise HTTPException(409,"该订单暂不可开票，请确认收货及售后状态")
    if db.scalar(select(InvoiceRequest.id).where(InvoiceRequest.merchant_order_id == child.id,
                 InvoiceRequest.status.in_(("pending","issued"))).limit(1)):
        raise HTTPException(409,"该店铺订单已有开票记录")
    row = InvoiceRequest(merchant_order_id=child.id,client_request_id=payload.request_id,amount_cents=cents,**values)
    db.add(row)
    db.commit()
    return snapshot(db,row,parent,child)


@router.get(CONSUMER)
def my_invoices(db: Db, buyer: Buyer, response: Response, order_id: UUID | None = None, offset: int = Query(0,ge=0)):
    response.headers["Cache-Control"] = "no-store"
    query = invoice_rows().where(ConsumerOrder.user_id == buyer.id)
    if order_id:
        query = query.where(ConsumerOrder.id == order_id)
    rows = db.execute(query
                      .order_by(InvoiceRequest.requested_at.desc(),InvoiceRequest.id.desc()).offset(offset).limit(31)).all()
    return {"items":[snapshot(db,*row) for row in rows[:30]],"has_more":len(rows) > 30}


@router.get(CONSUMER + "/{request_id}")
def get_invoice(request_id: UUID, db: Db, buyer: Buyer, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return snapshot(db,*my_invoice(db,buyer.id,request_id))


@router.get(CONSUMER + "/{request_id}/pdf")
def get_pdf(request_id: UUID, db: Db, buyer: Buyer):
    row, _, _ = my_invoice(db,buyer.id,request_id)
    if row.status != "issued" or not row.pdf_data:
        raise HTTPException(404,"电子发票尚不可下载")
    return Response(row.pdf_data,media_type="application/pdf",headers={"Cache-Control":"no-store",
                    "X-Content-Type-Options":"nosniff","Content-Disposition":"attachment; filename=invoice.pdf"})


@router.get(MERCHANT)
def merchant_invoices(db: Db, auth: Seller, offset: int = Query(0,ge=0)):
    rows = db.execute(invoice_rows().join(Store,Store.id == MerchantOrder.store_id).where(Store.merchant_id == auth.merchant.id)
                      .order_by(InvoiceRequest.requested_at.desc(),InvoiceRequest.id.desc()).offset(offset).limit(31)).all()
    return {"items":[snapshot(db,*row) for row in rows[:30]],"has_more":len(rows) > 30}


def locked_issuer(db: Session, request_id: UUID, seller: Seller):
    child_id = db.scalar(select(InvoiceRequest.merchant_order_id).where(InvoiceRequest.id == request_id))
    if child_id is None:
        raise HTTPException(404,"开票记录不存在")
    parent, child = owned_by_merchant(db,seller.merchant.id,child_id)
    parent, child = lock_pair(db,parent.id,child.id)
    return db.get(InvoiceRequest,request_id,with_for_update=True),parent,child


@router.post(MERCHANT + "/{request_id}/issue")
def issue_invoice(request_id: UUID, db: Db, auth: Seller, invoice_number: str = Form(...,min_length=6,max_length=60),
                  amount_cents: int = Form(..., gt=0), file: UploadFile = File(...)):
    number = invoice_number.strip().upper()
    if not re.fullmatch(r"[0-9A-Z-]{6,60}",number):
        raise HTTPException(422,"发票号码格式不正确")
    row,parent,child = locked_issuer(db,request_id,auth)
    if row.status == "issued" and row.invoice_number == number and row.amount_cents == amount_cents:
        return snapshot(db,row,parent,child)
    if row.status != "pending" or parent.status != "paid" or row.amount_cents != amount_cents or invoice_amount(db,child) != amount_cents:
        raise HTTPException(409,"开票状态或金额已变化，请核对退款记录")
    if not db.scalar(select(free_of_sales(child.id))):
        raise HTTPException(409,"订单售后处理中，暂不能交付发票")
    data = file.file.read(MAX_PDF + 1)
    if len(data) > MAX_PDF:
        raise HTTPException(413,"电子发票文件不能超过 4 MB")
    if not data.startswith(b"%PDF-") or not data.rstrip().endswith(b"%%EOF"):
        raise HTTPException(422,"请上传开票系统提供的 PDF 文件")
    row.pdf_data, row.invoice_number = data, number
    row.status, row.issued_at, row.reviewer_id = "issued", datetime.now(timezone.utc), auth.user.id
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409,"该发票号码已用于其他记录") from exc
    return snapshot(db,row,parent,child)


@router.put(MERCHANT + "/{request_id}/fail")
def reject_invoice(request_id: UUID, payload: FailureIn, db: Db, auth: Seller):
    row,parent,child = locked_issuer(db,request_id,auth)
    if row.status == "failed" and row.failure == payload.reason:
        return snapshot(db,row,parent,child)
    if row.status != "pending":
        raise HTTPException(409,"当前开票记录状态无法退回")
    row.status,row.failure,row.reviewer_id = "failed",payload.reason,auth.user.id
    db.commit()
    return snapshot(db,row,parent,child)

"""Platform and store coupon publishing, claim limits and account wallet."""

from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.consumer_auth import get_current_consumer
from app.core.security import MerchantIdentity, get_current_merchant, get_current_platform_admin
from app.db.session import get_db
from app.models.category import Category
from app.models.coupon import CouponCampaign, CouponClaim
from app.models.store import Store
from app.models.user import User
from app.services.coupons import has_prior_paid_order

router = APIRouter(tags=["平台优惠券"])
Db = Annotated[Session, Depends(get_db)]
Consumer = Annotated[User, Depends(get_current_consumer)]
Admin = Annotated[User, Depends(get_current_platform_admin)]
MerchantAuth = Annotated[MerchantIdentity, Depends(get_current_merchant)]
CAMPAIGNS = "/coupon-campaigns"
PLATFORM = "/platform/coupon-campaigns"
MERCHANT = "/merchant/coupon-campaigns"
CouponKind = Literal["reduction", "discount", "new", "shop"]
ScopeType = Literal["all", "store", "category"]


class CampaignIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    request_id: UUID
    title: str = Field(min_length=2, max_length=80)
    coupon_kind: CouponKind = "reduction"
    scope_type: ScopeType = "all"
    store_id: UUID | None = None
    category_id: UUID | None = None
    minimum_cents: int = Field(gt=1, le=10_000_000, strict=True)
    discount_cents: int = Field(default=0, ge=0, le=1_000_000, strict=True)
    discount_bps: int | None = Field(default=None, ge=100, le=9900, strict=True)
    max_discount_cents: int | None = Field(default=None, gt=0, le=1_000_000, strict=True)
    new_user_only: bool = False
    quantity_limit: int = Field(gt=0, le=100_000, strict=True)
    starts_at: AwareDatetime
    ends_at: AwareDatetime

    @model_validator(mode="after")
    def validate_window_and_rules(self):
        if self.starts_at >= self.ends_at:
            raise ValueError("请核对活动时间及满减金额")
        if self.discount_bps is not None:
            if self.discount_cents != 0 or self.max_discount_cents is None:
                raise ValueError("折扣券请填写折扣比例和最高减免上限，且满减金额须为 0")
        else:
            if self.discount_cents <= 0 or self.minimum_cents <= self.discount_cents or self.max_discount_cents is not None:
                raise ValueError("请核对活动时间及满减金额")
        if self.coupon_kind == "discount" and self.discount_bps is None:
            raise ValueError("折扣券必须指定折扣比例")
        if self.coupon_kind == "shop" and (self.scope_type != "store" or self.store_id is None):
            raise ValueError("店铺券必须绑定指定店铺")
        if self.coupon_kind == "new":
            self.new_user_only = True
        if self.scope_type == "all" and (self.store_id is not None or self.category_id is not None):
            raise ValueError("全场券不能指定店铺或品类")
        if self.scope_type == "store" and (self.store_id is None or self.category_id is not None):
            raise ValueError("店铺范围必须指定 store_id")
        if self.scope_type == "category" and (self.category_id is None or self.store_id is not None):
            raise ValueError("品类范围必须指定 category_id")
        return self


class MerchantCampaignIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    request_id: UUID
    store_id: UUID
    title: str = Field(min_length=2, max_length=80)
    minimum_cents: int = Field(gt=1, le=10_000_000, strict=True)
    discount_cents: int = Field(default=0, ge=0, le=1_000_000, strict=True)
    discount_bps: int | None = Field(default=None, ge=100, le=9900, strict=True)
    max_discount_cents: int | None = Field(default=None, gt=0, le=1_000_000, strict=True)
    new_user_only: bool = False
    quantity_limit: int = Field(gt=0, le=100_000, strict=True)
    starts_at: AwareDatetime
    ends_at: AwareDatetime


def _scope_names(db: Session, rows: list[CouponCampaign]) -> tuple[dict[UUID, str], dict[UUID, str]]:
    store_ids = {row.store_id for row in rows if row.store_id is not None}
    category_ids = {row.category_id for row in rows if row.category_id is not None}
    stores = dict(db.execute(select(Store.id, Store.name).where(Store.id.in_(store_ids))).all()) if store_ids else {}
    categories = dict(db.execute(select(Category.id, Category.name).where(Category.id.in_(category_ids))).all()) if category_ids else {}
    return stores, categories


def campaign_data(row: CouponCampaign, claimed: int, *, store_name: str | None = None, category_name: str | None = None):
    return {
        "id": row.id,
        "title": row.title,
        "coupon_kind": row.coupon_kind,
        "scope_type": row.scope_type,
        "store_id": row.store_id,
        "store_name": store_name,
        "category_id": row.category_id,
        "category_name": category_name,
        "minimum_cents": row.minimum_cents,
        "discount_cents": row.discount_cents,
        "discount_bps": row.discount_bps,
        "max_discount_cents": row.max_discount_cents,
        "new_user_only": row.new_user_only,
        "starts_at": row.starts_at,
        "ends_at": row.ends_at,
        "remaining": max(0, row.quantity_limit - claimed),
    }


def claim_data(claim: CouponClaim, row: CouponCampaign, now: datetime, *,
               store_name: str | None = None, category_name: str | None = None):
    status = "expired" if claim.status == "available" and row.ends_at <= now else claim.status
    return {
        **campaign_data(row, 0, store_name=store_name, category_name=category_name),
        "campaign_id": row.id,
        "id": claim.id,
        "status": status,
        "order_id": claim.order_id,
    }


def campaign_list(db: Session, offset: int, *, active: bool = False, kind: CouponKind | None = None,
                  store_id: UUID | None = None, store_ids: list[UUID] | None = None):
    counts = select(CouponClaim.campaign_id, func.count().label("claimed")).group_by(CouponClaim.campaign_id).subquery()
    statement = select(CouponCampaign, func.coalesce(counts.c.claimed, 0)).outerjoin(
        counts, counts.c.campaign_id == CouponCampaign.id,
    )
    if active:
        now = datetime.now(timezone.utc)
        statement = statement.where(CouponCampaign.starts_at <= now, CouponCampaign.ends_at > now)
    if kind:
        statement = statement.where(CouponCampaign.coupon_kind == kind)
    if store_id:
        statement = statement.where(CouponCampaign.store_id == store_id)
    if store_ids is not None:
        if not store_ids:
            return {"items": [], "has_more": False}
        statement = statement.where(CouponCampaign.store_id.in_(store_ids))
    rows = db.execute(statement.order_by(CouponCampaign.created_at.desc(), CouponCampaign.id.desc()).offset(offset).limit(31)).all()
    page_rows = rows[:30]
    stores, categories = _scope_names(db, [row for row, _ in page_rows])
    return {
        "items": [
            campaign_data(row, count, store_name=stores.get(row.store_id), category_name=categories.get(row.category_id))
            for row, count in page_rows
        ],
        "has_more": len(rows) > 30,
    }


def _persist_campaign(db: Session, payload: CampaignIn):
    if payload.store_id is not None and db.get(Store, payload.store_id) is None:
        raise HTTPException(404, "指定店铺不存在")
    if payload.category_id is not None and db.get(Category, payload.category_id) is None:
        raise HTTPException(404, "指定品类不存在")
    values = payload.model_dump()
    db.execute(insert(CouponCampaign).values(**values).on_conflict_do_nothing(index_elements=[CouponCampaign.request_id]))
    row = db.scalar(select(CouponCampaign).where(CouponCampaign.request_id == payload.request_id))
    if any(getattr(row, key) != value for key, value in values.items()):
        raise HTTPException(409, "该请求编号已用于其他优惠券活动")
    count = db.scalar(select(func.count()).select_from(CouponClaim).where(CouponClaim.campaign_id == row.id))
    stores, categories = _scope_names(db, [row])
    db.commit()
    return campaign_data(row, count, store_name=stores.get(row.store_id), category_name=categories.get(row.category_id))


@router.get(CAMPAIGNS)
def public_campaigns(
    db: Db,
    response: Response,
    offset: int = Query(0, ge=0),
    kind: CouponKind | None = None,
    store_id: UUID | None = None,
):
    response.headers["Cache-Control"] = "no-store"
    return campaign_list(db, offset, active=True, kind=kind, store_id=store_id)


@router.get(CAMPAIGNS + "/{campaign_id}")
def get_campaign(campaign_id: UUID, db: Db):
    row = db.get(CouponCampaign, campaign_id)
    if not row:
        raise HTTPException(404, "优惠券活动不存在")
    count = db.scalar(select(func.count()).select_from(CouponClaim).where(CouponClaim.campaign_id == row.id))
    stores, categories = _scope_names(db, [row])
    return campaign_data(row, count, store_name=stores.get(row.store_id), category_name=categories.get(row.category_id))


@router.get("/consumer/coupons")
def wallet(db: Db, user: Consumer, response: Response, offset: int = Query(0, ge=0)):
    response.headers["Cache-Control"] = "no-store"
    now = datetime.now(timezone.utc)
    rows = db.execute(select(CouponClaim, CouponCampaign).join(CouponCampaign).where(CouponClaim.user_id == user.id)
                      .order_by(CouponClaim.created_at.desc(), CouponClaim.id.desc()).offset(offset).limit(51)).all()
    page_rows = rows[:50]
    stores, categories = _scope_names(db, [row for _, row in page_rows])
    return {
        "items": [
            claim_data(claim, row, now, store_name=stores.get(row.store_id), category_name=categories.get(row.category_id))
            for claim, row in page_rows
        ],
        "has_more": len(rows) > 50,
    }


@router.post(CAMPAIGNS + "/{campaign_id}/claim", status_code=201)
def claim_coupon(campaign_id: UUID, db: Db, user: Consumer):
    row = db.get(CouponCampaign, campaign_id, with_for_update=True)
    if not row:
        raise HTTPException(404, "优惠券活动不存在")
    now = datetime.now(timezone.utc)
    stores, categories = _scope_names(db, [row])
    previous = db.scalar(select(CouponClaim).where(CouponClaim.campaign_id == row.id, CouponClaim.user_id == user.id))
    if previous:
        return claim_data(previous, row, now, store_name=stores.get(row.store_id), category_name=categories.get(row.category_id))
    if not row.starts_at <= now < row.ends_at:
        raise HTTPException(409, "优惠券当前不可领取")
    if (row.new_user_only or row.coupon_kind == "new") and has_prior_paid_order(db, user.id):
        raise HTTPException(409, "该优惠券仅限新用户领取")
    count = db.scalar(select(func.count()).select_from(CouponClaim).where(CouponClaim.campaign_id == row.id))
    if count >= row.quantity_limit:
        raise HTTPException(409, "优惠券已领完")
    claim = CouponClaim(campaign_id=row.id, user_id=user.id)
    db.add(claim)
    db.commit()
    return claim_data(claim, row, now, store_name=stores.get(row.store_id), category_name=categories.get(row.category_id))


@router.get(PLATFORM)
def platform_campaigns(db: Db, admin: Admin, offset: int = Query(0, ge=0), kind: CouponKind | None = None):
    return campaign_list(db, offset, kind=kind)


@router.post(PLATFORM, status_code=201)
def publish_campaign(payload: CampaignIn, db: Db, admin: Admin):
    return _persist_campaign(db, payload)


@router.get(MERCHANT)
def merchant_campaigns(db: Db, auth: MerchantAuth, offset: int = Query(0, ge=0)):
    store_ids = db.scalars(select(Store.id).where(Store.merchant_id == auth.merchant.id)).all()
    return campaign_list(db, offset, store_ids=list(store_ids))


@router.post(MERCHANT, status_code=201)
def publish_merchant_campaign(payload: MerchantCampaignIn, db: Db, auth: MerchantAuth):
    store = db.scalar(select(Store).where(Store.id == payload.store_id, Store.merchant_id == auth.merchant.id))
    if store is None:
        raise HTTPException(404, "店铺不存在或无权操作")
    campaign_payload = CampaignIn(
        request_id=payload.request_id,
        title=payload.title,
        coupon_kind="shop",
        scope_type="store",
        store_id=store.id,
        minimum_cents=payload.minimum_cents,
        discount_cents=payload.discount_cents,
        discount_bps=payload.discount_bps,
        max_discount_cents=payload.max_discount_cents,
        new_user_only=payload.new_user_only,
        quantity_limit=payload.quantity_limit,
        starts_at=payload.starts_at,
        ends_at=payload.ends_at,
    )
    return _persist_campaign(db, campaign_payload)

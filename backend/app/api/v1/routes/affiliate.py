"""Consumer promotion, merchant product rates and platform approval."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from sqlalchemy import and_, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.consumer_auth import get_current_consumer
from app.core.security import MerchantIdentity, get_current_merchant, get_current_platform_admin
from app.db.session import get_db
from app.models.affiliate import AffiliateLink, AffiliateProfile, AffiliateRate
from app.models.product import Product
from app.models.store import Store
from app.models.user import User
from app.services.affiliate import BASIS_POINTS, VISIT_TTL, active_links, ledger_page, promotional_products, utc_now, visit_token

router = APIRouter(tags=["商品推广与佣金"])
Db = Annotated[Session, Depends(get_db)]
Buyer = Annotated[User, Depends(get_current_consumer)]
MerchantAuth = Annotated[MerchantIdentity, Depends(get_current_merchant)]
Admin = Annotated[User, Depends(get_current_platform_admin)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]
ProfileStatus = Literal["pending", "approved", "rejected", "disabled"]

CONSUMER = "/consumer/affiliate"
MERCHANT = "/merchant/affiliate"
PLATFORM = "/platform/affiliate"


class RateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rate_bps: StrictInt = Field(ge=0, le=BASIS_POINTS)


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    status: Literal["approved", "rejected", "disabled"]
    note: str = Field(min_length=2, max_length=500)


class VisitIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: UUID
    ref: UUID


def profile_view(profile: AffiliateProfile | None) -> dict:
    if not profile:
        return {"status": "not_applied"}
    return {"status": profile.status, "applied_at": profile.created_at, "review_note": profile.review_note,
            "reviewed_at": profile.reviewed_at}


def require_approved(db: Session, user: User) -> None:
    profile = db.get(AffiliateProfile, user.id)
    if not profile or profile.status != "approved":
        raise HTTPException(403, "推广申请通过后可以分享推广商品")


@router.get(CONSUMER + "/profile")
def my_profile(db: Db, user: Buyer):
    return profile_view(db.get(AffiliateProfile, user.id))


@router.post(CONSUMER + "/profile")
def apply(db: Db, user: Buyer):
    db.execute(insert(AffiliateProfile).values(user_id=user.id).on_conflict_do_nothing())
    db.commit()
    return profile_view(db.get(AffiliateProfile, user.id))


@router.get(CONSUMER + "/products")
def consumer_products(db: Db, user: Buyer, limit: Limit = 20, offset: Offset = 0):
    require_approved(db, user)
    rows = promotional_products(select(
        Product.id.label("product_id"), Product.name, Product.price, Store.name.label("store_name"),
        AffiliateRate.rate_bps, AffiliateLink.id.label("ref"),
    )).outerjoin(AffiliateLink, and_(
        AffiliateLink.product_id == Product.id, AffiliateLink.promoter_id == user.id,
    ))
    total = db.scalar(select(func.count()).select_from(rows.subquery()))
    items = db.execute(rows.order_by(Product.created_at.desc(), Product.id).offset(offset).limit(limit)).mappings()
    return {"items": [dict(row) for row in items], "total": total}


@router.post(CONSUMER + "/products/{product_id}/link")
def promotion_link(product_id: UUID, db: Db, user: Buyer):
    require_approved(db, user)
    if db.scalar(promotional_products(select(Product.id)).where(Product.id == product_id)) is None:
        raise HTTPException(404, "商品暂不可推广")
    # Unique per promoter and product, including concurrent clicks and retries.
    db.execute(insert(AffiliateLink).values(product_id=product_id, promoter_id=user.id)
               .on_conflict_do_nothing(constraint="uq_affiliate_link_promoter_product"))
    ref = db.scalar(select(AffiliateLink.id).where(
        AffiliateLink.product_id == product_id, AffiliateLink.promoter_id == user.id,
    ))
    db.commit()
    return {"ref": ref}


@router.post("/affiliate/visit")
def promotion_visit(payload: VisitIn, db: Db):
    link_id = db.scalar(active_links(promotional_products(
        select(AffiliateLink.id).join(AffiliateLink, AffiliateLink.product_id == Product.id)
    )).where(AffiliateLink.id == payload.ref, Product.id == payload.product_id))
    if link_id is None:
        return {"token": None, "expires_at": None}
    expires_at = utc_now() + VISIT_TTL
    return {"token": visit_token(payload.product_id, link_id, expires_at), "expires_at": expires_at}


@router.get(CONSUMER + "/ledger")
def my_ledger(db: Db, user: Buyer, limit: Limit = 20, offset: Offset = 0):
    return ledger_page(db, scope="promoter", owner_id=user.id, limit=limit, offset=offset)


@router.get(MERCHANT + "/products")
def merchant_products(db: Db, auth: MerchantAuth, limit: Limit = 20, offset: Offset = 0):
    rows = (select(Product.id.label("product_id"), Product.name, Product.price, Product.status,
                   Product.review_status, Store.name.label("store_name"), func.coalesce(AffiliateRate.rate_bps, 0).label("rate_bps"))
            .select_from(Product).join(Store, Store.id == Product.store_id)
            .outerjoin(AffiliateRate, AffiliateRate.product_id == Product.id)
            .where(Store.merchant_id == auth.merchant.id, Product.deleted_at.is_(None)))
    total = db.scalar(select(func.count()).select_from(rows.subquery()))
    items = db.execute(rows.order_by(Product.created_at.desc(), Product.id).offset(offset).limit(limit)).mappings()
    return {"items": [dict(row) for row in items], "total": total}


@router.put(MERCHANT + "/products/{product_id}")
def set_rate(product_id: UUID, payload: RateIn, db: Db, auth: MerchantAuth):
    owned = db.scalar(select(Product.id).join(Store, Store.id == Product.store_id).where(
        Product.id == product_id, Store.merchant_id == auth.merchant.id, Product.deleted_at.is_(None),
    ).with_for_update(of=Product))
    if owned is None:
        raise HTTPException(404, "商品不存在")
    rate = db.get(AffiliateRate, product_id)
    if rate is None:
        rate = AffiliateRate(product_id=product_id)
        db.add(rate)
    rate.rate_bps = payload.rate_bps
    db.commit()
    return {"product_id": product_id, "rate_bps": payload.rate_bps}


@router.get(MERCHANT + "/ledger")
def merchant_ledger(db: Db, auth: MerchantAuth, limit: Limit = 20, offset: Offset = 0):
    return ledger_page(db, scope="merchant", owner_id=auth.merchant.id, limit=limit, offset=offset)


@router.get(PLATFORM + "/profiles")
def platform_profiles(db: Db, admin: Admin, status: ProfileStatus | None = "pending", limit: Limit = 20, offset: Offset = 0):
    rows = select(AffiliateProfile, User.nickname).join(User, User.id == AffiliateProfile.user_id)
    if status:
        rows = rows.where(AffiliateProfile.status == status)
    total = db.scalar(select(func.count()).select_from(rows.subquery()))
    items = db.execute(rows.order_by(AffiliateProfile.created_at.desc(), AffiliateProfile.user_id)
                       .offset(offset).limit(limit))
    return {"items": [{"user_id": profile.user_id, "nickname": nickname, **profile_view(profile)}
                      for profile, nickname in items], "total": total}


@router.put(PLATFORM + "/profiles/{user_id}")
def review_profile(user_id: UUID, payload: ReviewIn, db: Db, admin: Admin):
    profile = db.scalar(select(AffiliateProfile).where(AffiliateProfile.user_id == user_id).with_for_update())
    if profile is None:
        raise HTTPException(404, "推广申请不存在")
    if profile.status == payload.status:
        return profile_view(profile)
    allowed = {"pending": ("approved", "rejected"), "approved": ("disabled",),
               "disabled": ("approved",), "rejected": ("approved",)}
    if payload.status not in allowed[profile.status]:
        raise HTTPException(409, "该申请状态暂不支持此操作，请刷新审核列表")
    if payload.status == "approved":
        user = db.get(User, user_id)
        if not user or not user.is_active or not user.wechat_openid:
            raise HTTPException(409, "该消费者账号当前不可用")
    profile.status = payload.status
    profile.review_note = payload.note
    profile.reviewed_by = admin.id
    profile.reviewed_at = utc_now()
    db.commit()
    return profile_view(profile)


@router.get(PLATFORM + "/ledger")
def platform_ledger(db: Db, admin: Admin, limit: Limit = 20, offset: Offset = 0):
    return ledger_page(db, scope="platform", owner_id=admin.id, limit=limit, offset=offset)

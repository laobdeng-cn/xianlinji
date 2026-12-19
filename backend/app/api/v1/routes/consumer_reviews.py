"""Verified-purchase reviews with scoped media and moderation."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Path, Query, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1.routes.order_followup import lock_pair
from app.core import product_images
from app.core.consumer_auth import get_current_consumer
from app.core.security import MerchantIdentity, get_current_merchant, get_current_platform_admin, require_merchant_roles
from app.db.session import get_db
from app.models.consumer_review import ConsumerReview, ConsumerReviewImage
from app.models.merchant import Merchant
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.product import Product
from app.models.store import Store
from app.models.user import User
from app.services.after_sales import full_refund, refunded_items
from app.services.catalog import product_catalog, public_product_conditions, public_store_conditions

router = APIRouter(tags=["商品和店铺评价"])
Db = Annotated[Session, Depends(get_db)]
Buyer = Annotated[User, Depends(get_current_consumer)]
Seller = Annotated[MerchantIdentity, Depends(get_current_merchant)]
Admin = Annotated[User, Depends(get_current_platform_admin)]
Score = Annotated[int, Field(strict=True, ge=1, le=5)]
PhotoSlot = Annotated[int, Path(ge=0, le=3)]
ReviewTag = Literal["描述相符", "新鲜度高", "口感香甜", "包装很好", "物流很快", "服务周到"]
BUYER = "/consumer/reviews"
PUBLIC = "/reviews"
PLATFORM = "/platform/consumer-reviews"


class ServiceScore(BaseModel):
    model_config = ConfigDict(extra="forbid")
    delivery: Score
    service: Score
    packing: Score


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    score: Score
    service: ServiceScore
    comment: str = Field(max_length=500)
    tags: list[ReviewTag] = Field(max_length=6)
    anonymous: bool
    image_slots: list[Annotated[int, Field(strict=True, ge=0, le=3)]] = Field(max_length=4)


class ModerationIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    decision: Literal["published", "hidden"]
    version: int = Field(ge=1)
    note: str = Field(min_length=3, max_length=300)


class ReplyIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=2, max_length=500)


def orders_for_line():
    return select(OrderItem, MerchantOrder, ConsumerOrder).join(MerchantOrder, MerchantOrder.id == OrderItem.merchant_order_id).join(
        ConsumerOrder, ConsumerOrder.id == MerchantOrder.consumer_order_id,
    )


def owned_line(db: Session, item_id: UUID, buyer: User, *, verify: bool = False):
    result = db.execute(orders_for_line().where(OrderItem.id == item_id, ConsumerOrder.user_id == buyer.id)).one_or_none()
    if not result:
        raise HTTPException(404, "订单商品不存在")
    line, child, parent = result
    if verify:
        parent, child = lock_pair(db, parent.id, child.id)
        refunded = db.execute(refunded_items([line.id])).one_or_none()
        if (parent.status != "paid" or child.status != "completed" or db.scalar(select(full_refund(child.id)))
                or (refunded and refunded.quantity >= line.quantity)):
            raise HTTPException(409, "商品须完成收货且保留已购数量后才能评价")
    return line, child, parent


def review_rows():
    return select(ConsumerReview, OrderItem, MerchantOrder, ConsumerOrder, User).join(
        OrderItem, OrderItem.id == ConsumerReview.order_item_id,
    ).join(MerchantOrder, MerchantOrder.id == OrderItem.merchant_order_id).join(
        ConsumerOrder, ConsumerOrder.id == MerchantOrder.consumer_order_id,
    ).join(User, User.id == ConsumerOrder.user_id)


def snapshot(review, line, child, parent, user, *, public):
    image_root = PUBLIC if public else BUYER
    return {"target":{"id":line.id, "orderId":None if public else parent.id, "storeOrderId":line.id if public else child.id,
                      "storeId":child.store_id, "storeName":child.store_name_snapshot, "productId":line.product_id,
                      "name":line.product_name_snapshot, "unit":line.unit_snapshot, "price":str(line.unit_price),
                      "orderedAt":None if public else parent.created_at, "completedAt":None if public else child.completed_at},
            "score":review.score, "service":review.service, "comment":review.comment, "tags":review.tags,
            "images":[f"/api/v1{image_root}/{line.id}/images/{slot}" for slot in review.image_slots],
            "anonymous":review.anonymous, "author":"匿名用户" if review.anonymous else (user.nickname or "自戎贡耕用户"),
            "createdAt":review.created_at, "reply":review.reply, "status":review.status,
            "moderation_note":None if public else review.moderation_note, "version":review.version}


@router.get(BUYER)
def my_reviews(db: Db, buyer: Buyer, response: Response, order_id: UUID | None = None, offset: int = Query(0, ge=0)):
    response.headers["Cache-Control"] = "no-store"
    statement = review_rows().where(ConsumerOrder.user_id == buyer.id)
    if order_id:
        statement = statement.where(ConsumerOrder.id == order_id)
    rows = db.execute(statement.order_by(ConsumerReview.created_at.desc(), ConsumerReview.order_item_id.desc()).offset(offset).limit(51)).all()
    return {"items":[snapshot(*row, public=False) for row in rows[:50]], "has_more":len(rows) > 50}


@router.get(BUYER + "/{item_id}")
def my_review(item_id: UUID, db: Db, buyer: Buyer, response: Response):
    response.headers["Cache-Control"] = "no-store"
    row = db.execute(review_rows().where(OrderItem.id == item_id, ConsumerOrder.user_id == buyer.id)).one_or_none()
    if not row:
        raise HTTPException(404, "评价不存在")
    return snapshot(*row, public=False)


@router.post(BUYER + "/{item_id}/images/{slot}", status_code=201)
def upload_picture(item_id: UUID, slot: PhotoSlot, db: Db, buyer: Buyer, file: UploadFile = File(...)):
    owned_line(db, item_id, buyer, verify=True)
    if db.get(ConsumerReview, item_id):
        raise HTTPException(409, "提交评价后图片已锁定")
    picture = db.get(ConsumerReviewImage, (item_id, slot))
    previous = picture.storage_key if picture else None
    key = product_images.save_product_image(file)
    if picture:
        picture.storage_key = key
    else:
        db.add(ConsumerReviewImage(order_item_id=item_id, slot=slot, storage_key=key))
    try:
        db.commit()
    except Exception:
        product_images.discard_image(key)
        raise
    if previous:
        product_images.discard_image(previous)
    return {"slot":slot}


def picture_response(db: Session, item_id: UUID, slot: int, *, publish_only: bool):
    row = db.get(ConsumerReview, item_id)
    picture = db.get(ConsumerReviewImage, (item_id, slot))
    if not row or not picture or slot not in row.image_slots or (publish_only and row.status != "published"):
        raise HTTPException(404, "评价图片不存在")
    return product_images.jpeg_preview_response(picture.storage_key)


@router.get(BUYER + "/{item_id}/images/{slot}")
def my_picture(item_id: UUID, slot: PhotoSlot, db: Db, buyer: Buyer):
    owned_line(db, item_id, buyer)
    return picture_response(db, item_id, slot, publish_only=False)


@router.get(PUBLIC + "/{item_id}/images/{slot}")
def public_picture(item_id: UUID, slot: PhotoSlot, db: Db):
    return picture_response(db, item_id, slot, publish_only=True)


@router.get(PLATFORM + "/{item_id}/images/{slot}")
def platform_picture(item_id: UUID, slot: PhotoSlot, db: Db, admin: Admin):
    return picture_response(db, item_id, slot, publish_only=False)


@router.put(BUYER + "/{item_id}")
def submit_review(item_id: UUID, payload: ReviewIn, db: Db, buyer: Buyer):
    line, child, parent = owned_line(db, item_id, buyer, verify=True)
    content = payload.model_dump()
    content["tags"] = list(dict.fromkeys(content["tags"]))
    slots = list(dict.fromkeys(content["image_slots"]))
    content["image_slots"] = slots
    existing = db.get(ConsumerReview, item_id, with_for_update=True)
    if existing and all(getattr(existing, key) == value for key, value in content.items()):
        return snapshot(existing,line,child,parent,buyer,public=False)
    if existing and (existing.status != "pending" or existing.image_slots != slots):
        raise HTTPException(409, "仅可在审核前修改文字与评分，图片提交后不能变更")
    completed = set(db.scalars(select(ConsumerReviewImage.slot).where(ConsumerReviewImage.order_item_id == item_id)))
    if not set(slots).issubset(completed):
        raise HTTPException(422, "部分图片尚未上传")
    if existing:
        for field, value in content.items():
            setattr(existing, field, value)
        existing.version += 1
        saved = existing
    else:
        saved = ConsumerReview(order_item_id=item_id, **content)
        db.add(saved)
    db.commit()
    return snapshot(saved,line,child,parent,buyer,public=False)


@router.get(PUBLIC + "/{kind}/{target_id}")
def public_reviews(kind: Literal["product", "store"], target_id: UUID, db: Db, offset: int = Query(0, ge=0)):
    if kind == "product":
        exists = db.scalar(product_catalog(select(Product.id)).where(Product.id == target_id, *public_product_conditions()))
        scope = OrderItem.product_id == target_id
    else:
        exists = db.scalar(select(Store.id).join(Merchant).where(Store.id == target_id, *public_store_conditions()))
        ranked = select(ConsumerReview.order_item_id, func.row_number().over(partition_by=OrderItem.merchant_order_id,
            order_by=(ConsumerReview.created_at.desc(), ConsumerReview.order_item_id.desc())).label("rank")).join(OrderItem).join(
                MerchantOrder).where(MerchantOrder.store_id == target_id, ConsumerReview.status == "published").subquery()
        scope = ConsumerReview.order_item_id.in_(select(ranked.c.order_item_id).where(ranked.c.rank == 1))
    if not exists:
        raise HTTPException(404, "商品或店铺不可查看")
    rows = db.execute(review_rows().where(scope, ConsumerReview.status == "published")
                      .order_by(ConsumerReview.created_at.desc(), ConsumerReview.order_item_id.desc()).offset(offset).limit(31)).all()
    return {"items":[snapshot(*row, public=True) for row in rows[:30]], "has_more":len(rows) > 30}


@router.get(PLATFORM)
def platform_reviews(db: Db, admin: Admin, status: Literal["pending", "published", "hidden"] = "pending", offset: int = Query(0, ge=0)):
    rows = db.execute(review_rows().where(ConsumerReview.status == status)
                      .order_by(ConsumerReview.created_at.desc(), ConsumerReview.order_item_id.desc()).offset(offset).limit(31)).all()
    return {"items":[snapshot(*row, public=False) for row in rows[:30]], "has_more":len(rows) > 30}


@router.put(PLATFORM + "/{item_id}")
def moderate_review(item_id: UUID, payload: ModerationIn, db: Db, admin: Admin):
    row = db.get(ConsumerReview,item_id,with_for_update=True)
    if row is None:
        raise HTTPException(404, "评价不存在")
    if row.status == payload.decision and row.moderation_note == payload.note:
        return {"status":row.status}
    if row.version != payload.version:
        raise HTTPException(409, "评价已更新，请重新加载")
    row.status, row.moderation_note, row.moderated_by = payload.decision, payload.note, admin.id
    row.version += 1
    db.commit()
    return {"status":row.status}


@router.get("/merchant/consumer-reviews")
def merchant_reviews(db: Db, auth: Seller, offset: int = Query(0, ge=0)):
    rows = db.execute(review_rows().join(Store,Store.id == MerchantOrder.store_id).where(
        Store.merchant_id == auth.merchant.id, ConsumerReview.status == "published",
    ).order_by(ConsumerReview.created_at.desc(), ConsumerReview.order_item_id.desc()).offset(offset).limit(31)).all()
    return {"items":[snapshot(*row, public=True) for row in rows[:30]], "has_more":len(rows) > 30}


@router.put("/merchant/consumer-reviews/{item_id}/reply")
def reply_review(item_id: UUID, payload: ReplyIn, db: Db, auth: Seller):
    require_merchant_roles(auth, "owner")
    row = db.scalar(select(ConsumerReview).join(OrderItem).join(MerchantOrder).join(Store).where(
        ConsumerReview.order_item_id == item_id, Store.merchant_id == auth.merchant.id, ConsumerReview.status == "published",
    ).with_for_update(of=ConsumerReview))
    if row is None:
        raise HTTPException(404, "评价不存在或尚未发布")
    row.reply = payload.text
    db.commit()
    return {"reply":row.reply}

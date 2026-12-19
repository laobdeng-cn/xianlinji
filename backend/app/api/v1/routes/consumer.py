"""Consumer WeChat login, local-only development login, addresses and unpaid orders."""

import hashlib
import logging
import uuid
from datetime import date, datetime, timezone
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from redis.exceptions import RedisError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.cache import redis_client
from app.core import product_images
from app.core.config import get_settings
from app.core.consumer_auth import (
    ConsumerCredential, create_consumer_token, get_consumer_credential, get_consumer_identity, get_current_consumer,
)
from app.core.security import hash_password, verify_password
from app.db.session import get_db
from app.models.consumer_address import ConsumerAddress
from app.models.consumer_access import (
    ConsumerPolicyConsent, ConsumerPolicyDocument, ConsumerSession, ConsumerSessionRevocation,
)
from app.models.order import ConsumerOrder, MerchantOrder
from app.models.user import User
from app.schemas.consumer import (
    AddressIn, AddressOut, ConsumerProfileOut, ConsumerTokenOut,
    CheckoutQuoteIn, ConsumerPolicyKind, CreateOrderIn, DevLoginIn, OrderCountsOut, OrderFeedIn, OrderFeedOut, OrderOut, PolicyConsentIn,
    PolicyConsentStatusOut, PolicyDocumentOut, WechatCodeIn,
)
from app.schemas.catalog import Page
from app.schemas.delivery import CheckoutQuoteOut
from app.services.checkout import close_unpaid_order, create_order, create_quote, snapshot, snapshots
from app.services.consumer_order_feed import order_feed, order_search, order_shortcut_counts
from app.services.consumer_policies import consent_status, current_query, current_versions
from app.services.consumer_security import record_issued_session, record_security_event
from app.services.fulfillment_followup import record_receipt
from app.services.live_room import broadcast_live_order_tickers
from app.services.payment_flow import is_unattempted_payment
from app.services.private_membership import require_private_member_access


router = APIRouter(prefix="/consumer", tags=["消费者"])
Db = Annotated[Session, Depends(get_db)]
Auth = Annotated[User, Depends(get_current_consumer)]
Identity = Annotated[User, Depends(get_consumer_identity)]
Credential = Annotated[ConsumerCredential, Depends(get_consumer_credential)]
_DUMMY = hash_password("consumer-invalid-password-placeholder")
logger = logging.getLogger("uvicorn.error")


@router.post("/auth/wechat", response_model=ConsumerTokenOut)
def login_wechat(payload: WechatCodeIn, request: Request, db: Db):
    settings = get_settings()
    secret = settings.wechat_appsecret.get_secret_value() if settings.wechat_appsecret else ""
    if not settings.wechat_appid or not secret:
        raise HTTPException(503, "尚未配置微信小程序 AppID / AppSecret，无法使用微信登录")
    if current_versions(db).keys() != {"terms", "privacy"}:
        raise HTTPException(503, "用户协议或隐私指引尚未发布")
    try:
        response = httpx.get("https://api.weixin.qq.com/sns/jscode2session", params={
            "appid": settings.wechat_appid, "secret": secret,
            "js_code": payload.code, "grant_type": "authorization_code",
        }, timeout=6.0)
        response.raise_for_status()
        result = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, "微信身份服务暂不可用") from exc
    openid = result.get("openid") if isinstance(result, dict) else None
    if not isinstance(openid, str) or not 1 <= len(openid) <= 128:
        raise HTTPException(401, "微信登录凭证无效或已过期，请重试")
    user = db.scalar(select(User).where(User.wechat_openid == openid))
    if user is None:
        user = User(wechat_openid=openid, nickname="微信用户")
        db.add(user)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            user = db.scalar(select(User).where(User.wechat_openid == openid))
            if user is None:
                raise HTTPException(409, "微信账户初始化冲突，请重试")
    if not user.is_active:
        raise HTTPException(403, "消费者账号已被停用")
    token, expires = create_consumer_token(user.id, user.consumer_session_version)
    record_issued_session(db, user, token, "wechat", request, event_type="login_wechat", event_detail="通过微信小程序登录")
    db.commit()
    logger.info("consumer_session_issued provider=wechat user_id=%s", user.id)
    return {"access_token": token, "expires_in": expires}


@router.post("/auth/dev-login", response_model=ConsumerTokenOut)
def dev_login(payload: DevLoginIn, request: Request, db: Db):
    # Opt-in AND direct loopback only (reject proxied traffic): never enable on a production server.
    if (
        not get_settings().consumer_dev_auth_enabled
        or request.client is None
        or request.client.host not in ("127.0.0.1", "::1")
        or request.headers.get("x-forwarded-for")
        or request.headers.get("x-real-ip")
    ):
        raise HTTPException(404, "此功能仅允许在本机开发环境使用")
    email = payload.email.strip().lower()
    key = "xianlinji:consumer:devfail:" + hashlib.sha256(f"{email}|{request.client.host}".encode()).hexdigest()
    try:
        if int(redis_client.get(key) or 0) >= 5:
            raise HTTPException(429, "登录失败次数过多，15 分钟后再试")
    except RedisError as exc:
        raise HTTPException(503, "限流服务不可用") from exc

    user = db.scalar(select(User).where(func.lower(User.email) == email, User.wechat_openid.like("dev:%")))
    verified = verify_password(payload.password, user.password_hash if user else _DUMMY)
    if not user or not verified or not user.is_active:
        try:
            with redis_client.pipeline() as p:
                p.incr(key)
                p.expire(key, 900, nx=True)
                p.execute()
        except RedisError as exc:
            raise HTTPException(503, "限流服务不可用") from exc
        raise HTTPException(401, "账号或密码错误")
    try:
        redis_client.delete(key)
    except RedisError as exc:
        raise HTTPException(503, "限流服务不可用") from exc
    token, expires = create_consumer_token(user.id, user.consumer_session_version)
    record_issued_session(db, user, token, "dev", request, event_type="login_dev", event_detail="通过本地测试登录")
    db.commit()
    logger.info("consumer_session_issued provider=dev user_id=%s", user.id)
    return {"access_token": token, "expires_in": expires}


class ProfileIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    nickname: str = Field(min_length=1, max_length=36)
    gender: Literal["男", "女"] | None = None
    birthday: date | None = None
    region: str | None = Field(default=None, max_length=100)
    bio: str | None = Field(default=None, max_length=120)

    @field_validator("birthday")
    @classmethod
    def birthday_range(cls, value: date | None):
        if value and not date(1900, 1, 1) <= value <= date.today():
            raise ValueError("出生日期超出有效范围")
        return value


def profile_view(user: User):
    return {"id":user.id, "nickname":user.nickname, "gender":user.profile_gender, "birthday":user.profile_birthday,
            "region":user.profile_region, "bio":user.profile_bio,
            "avatar_url":"/api/v1/consumer/me/avatar" if user.profile_avatar_key else None}


@router.get("/me", response_model=ConsumerProfileOut)
def me(user: Auth, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return profile_view(user)


def persist_profile(db: Session, user_id: uuid.UUID, payload: ProfileIn, avatar: UploadFile | None = None):
    user = db.get(User, user_id, with_for_update=True, populate_existing=True)
    if user is None or not user.is_active:
        raise HTTPException(404, "当前账号不可修改")
    previous = user.profile_avatar_key
    key = product_images.save_product_image(avatar) if avatar else None
    user.nickname, user.profile_gender, user.profile_birthday = payload.nickname, payload.gender, payload.birthday
    user.profile_region, user.profile_bio = payload.region or None, payload.bio or None
    if key:
        user.profile_avatar_key = key
    try:
        db.commit()
    except Exception:
        if key:
            product_images.discard_image(key)
        raise
    if key and previous:
        product_images.discard_image(previous)
    return profile_view(user)


@router.put("/me", response_model=ConsumerProfileOut)
def update_profile(payload: ProfileIn, db: Db, user: Auth):
    return persist_profile(db, user.id, payload)


@router.post("/me/avatar", response_model=ConsumerProfileOut)
def upload_profile_avatar(db: Db, user: Auth, data: str = Form(..., max_length=4000), avatar: UploadFile = File(...)):
    try:
        payload = ProfileIn.model_validate_json(data)
    except ValidationError as exc:
        raise HTTPException(422, "请检查昵称及个人资料") from exc
    return persist_profile(db, user.id, payload, avatar)


@router.get("/me/avatar")
def profile_avatar(user: Auth):
    if not user.profile_avatar_key:
        raise HTTPException(404, "尚未设置头像")
    return product_images.jpeg_preview_response(user.profile_avatar_key)


def lock_user(db: Session, user_id: uuid.UUID):
    return db.scalar(select(User.id).where(User.id == user_id).with_for_update())


@router.post("/auth/logout", status_code=204)
def revoke_session(credential: Credential, request: Request, db: Db):
    if lock_user(db, credential.user_id) is None:
        return Response(status_code=204)
    if db.get(ConsumerSessionRevocation, credential.token_id) is None:
        db.add(ConsumerSessionRevocation(token_id=credential.token_id, user_id=credential.user_id,
                                         expires_at=credential.expires_at))
        session = db.get(ConsumerSession, credential.token_id)
        if session and session.revoked_at is None:
            session.revoked_at = datetime.now(timezone.utc)
        record_security_event(db, credential.user_id, "logout", "主动退出当前设备登录", request)
        db.commit()
        logger.info("consumer_session_revoked user_id=%s", credential.user_id)
    return Response(status_code=204)


@router.get("/policies", response_model=list[PolicyDocumentOut])
def policies(db: Db, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return db.scalars(current_query()).all()


@router.get("/policies/consent", response_model=PolicyConsentStatusOut)
def policy_status(user: Identity, db: Db, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return consent_status(db, user.id)


@router.post("/policies/consent", response_model=PolicyConsentStatusOut)
def accept_policies(payload: PolicyConsentIn, user: Identity, db: Db, response: Response):
    lock_user(db, user.id)
    active = current_versions(db)
    if not active or payload.versions != active:
        raise HTTPException(409, detail={
            "code": "consumer_policy_changed", "message": "协议版本已更新，请阅读最新版本后确认",
        })
    for kind, version in active.items():
        if db.get(ConsumerPolicyConsent, (user.id, kind, version)) is None:
            db.add(ConsumerPolicyConsent(user_id=user.id, kind=kind, version=version))
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return consent_status(db, user.id)


@router.get("/policies/{kind}/{version}", response_model=PolicyDocumentOut)
def policy_version(kind: ConsumerPolicyKind, version: str, db: Db):
    document = db.scalar(select(ConsumerPolicyDocument).where(
        ConsumerPolicyDocument.kind == kind, ConsumerPolicyDocument.version == version,
        ConsumerPolicyDocument.effective_at <= func.now(),
    ))
    if document is None:
        raise HTTPException(404, "协议版本不存在或尚未生效")
    return document


@router.get("/addresses", response_model=list[AddressOut])
def addresses(db: Db, user: Auth):
    return db.scalars(select(ConsumerAddress).where(
        ConsumerAddress.user_id == user.id,
    ).order_by(ConsumerAddress.is_default.desc(), ConsumerAddress.created_at, ConsumerAddress.id)).all()


@router.post("/addresses", response_model=AddressOut, status_code=201)
def add_address(payload: AddressIn, db: Db, user: Auth):
    lock_user(db, user.id)
    existing = db.scalars(select(ConsumerAddress).where(ConsumerAddress.user_id == user.id)).all()
    if len(existing) >= 10:
        raise HTTPException(409, "最多保存 10 个收货地址")
    if payload.is_default or not existing:
        for entry in existing:
            entry.is_default = False
        # Flush the old default before setting the new one (partial unique index).
        db.flush()
    data = payload.model_dump()
    data["is_default"] = payload.is_default or not existing
    address = ConsumerAddress(user_id=user.id, **data)
    db.add(address)
    db.commit()
    db.refresh(address)
    return address


def owned_address(db: Session, user_id: uuid.UUID, address_id: uuid.UUID):
    address = db.scalar(select(ConsumerAddress).where(
        ConsumerAddress.id == address_id, ConsumerAddress.user_id == user_id,
    ))
    if address is None:
        raise HTTPException(404, "收货地址不存在")
    return address


@router.put("/addresses/{address_id}", response_model=AddressOut)
def edit_address(address_id: uuid.UUID, payload: AddressIn, db: Db, user: Auth):
    lock_user(db, user.id)
    address = owned_address(db, user.id, address_id)
    all_addresses = db.scalars(select(ConsumerAddress).where(
        ConsumerAddress.user_id == user.id,
    ).order_by(ConsumerAddress.created_at, ConsumerAddress.id)).all()
    if payload.is_default:
        for entry in all_addresses:
            entry.is_default = False
        db.flush()
    for key, value in payload.model_dump().items():
        setattr(address, key, value)
    if not any(entry.is_default for entry in all_addresses):
        all_addresses[0].is_default = True
    db.commit()
    db.refresh(address)
    return address


@router.delete("/addresses/{address_id}", status_code=204)
def delete_address(address_id: uuid.UUID, db: Db, user: Auth):
    lock_user(db, user.id)
    address = owned_address(db, user.id, address_id)
    was_default = address.is_default
    db.delete(address)
    db.flush()  # Release unique default slot before promoting a replacement.
    if was_default:
        replacement = db.scalar(select(ConsumerAddress).where(
            ConsumerAddress.user_id == user.id,
            ConsumerAddress.id != address_id,
        ).order_by(ConsumerAddress.created_at, ConsumerAddress.id).limit(1))
        if replacement:
            replacement.is_default = True
    db.commit()


@router.post("/orders", response_model=OrderOut, status_code=201)
def place_order(payload: CreateOrderIn, db: Db, user: Auth):
    require_private_member_access(db, user, action_label="下单购买")
    try:
        order = create_order(db, user.id, payload)
        db.commit()
        try:
            broadcast_live_order_tickers(db, order)
        except Exception:
            logger.exception("Failed to broadcast live order ticker for order %s", order.id)
        return snapshot(db, order)
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "订单冲突，请刷新后重试") from exc


@router.post("/checkout/quote", response_model=CheckoutQuoteOut)
def checkout_quote(payload: CheckoutQuoteIn, db: Db, user: Auth, include_delivery_issues: bool = False):
    require_private_member_access(db, user, action_label="下单结算")
    return create_quote(db, user.id, payload, include_delivery_issues=include_delivery_issues)


@router.get("/orders", response_model=Page[OrderOut])
def my_orders(
    db: Db,
    user: Auth,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    q: Annotated[str, Query(max_length=150)] = "",
):
    conditions = [ConsumerOrder.user_id == user.id, order_search(q.strip())]
    query = select(ConsumerOrder).where(*conditions)
    orders = db.scalars(query.order_by(ConsumerOrder.created_at.desc(), ConsumerOrder.id.desc()).offset(offset).limit(limit)).all()
    total = db.scalar(select(func.count(ConsumerOrder.id)).where(*conditions)) or 0
    return {"items": snapshots(db, orders, history_limit=1), "total": total, "limit": limit, "offset": offset}


@router.post("/orders/feed", response_model=OrderFeedOut)
def my_order_feed(
    payload: OrderFeedIn, db: Db, user: Auth,
    compact: Annotated[bool, Query(description="每店仅保留最新物流，省略售后、退货和退款事件明细")] = False,
):
    # Older servers ignore this query option but reject unknown JSON fields.
    return order_feed(db, user.id, payload, compact=compact)


@router.get("/orders/counts", response_model=OrderCountsOut)
def my_order_counts(db: Db, user: Auth):
    return order_shortcut_counts(db, user.id)


@router.get("/orders/{order_id}", response_model=OrderOut)
def my_order(order_id: uuid.UUID, db: Db, user: Auth):
    order = db.scalar(select(ConsumerOrder).where(
        ConsumerOrder.id == order_id, ConsumerOrder.user_id == user.id,
    ))
    if order is None:
        raise HTTPException(404, "订单不存在")
    return snapshot(db, order, include_refund_total=True)


@router.post("/orders/{order_id}/cancel", response_model=OrderOut)
def cancel_order(order_id: uuid.UUID, db: Db, user: Auth):
    order = db.scalar(select(ConsumerOrder).where(
        ConsumerOrder.id == order_id, ConsumerOrder.user_id == user.id,
    ).with_for_update())
    if order is None:
        raise HTTPException(404, "订单不存在")
    if order.status not in ("pending_payment", "cancelled", "expired"):
        raise HTTPException(409, "订单当前不可取消")
    if order.status == "pending_payment":
        if not is_unattempted_payment(db, order):
            raise HTTPException(409, "订单已有支付记录或存在异常，须先核查付款状态")
        close_unpaid_order(db, order, expired=order.expires_at <= datetime.now(timezone.utc))
        db.commit()
    return snapshot(db, order)


@router.post("/merchant-orders/{merchant_order_id}/confirm-receipt", response_model=OrderOut)
def confirm_receipt(merchant_order_id: uuid.UUID, db: Db, user: Auth):
    # Restrict by parent ownership before retrieving any delivery details.
    visible = db.scalar(select(MerchantOrder).join(
        ConsumerOrder, MerchantOrder.consumer_order_id == ConsumerOrder.id,
    ).where(MerchantOrder.id == merchant_order_id, ConsumerOrder.user_id == user.id))
    if visible is None:
        raise HTTPException(404, "订单不存在")
    parent = db.scalar(select(ConsumerOrder).where(
        ConsumerOrder.id == visible.consumer_order_id,
        ConsumerOrder.user_id == user.id,
    ).with_for_update())
    child = db.scalar(select(MerchantOrder).where(MerchantOrder.id == merchant_order_id)
                      .with_for_update().execution_options(populate_existing=True))
    if parent is None or child is None or parent.status != "paid":
        raise HTTPException(409, "订单尚未验证支付成功")
    if child.status == "completed":
        return snapshot(db, parent)
    if child.status != "shipped":
        raise HTTPException(409, "商品尚未发货，不能确认收货")
    record_receipt(db, parent, child, actor=user.id)
    db.commit()
    return snapshot(db, parent)

"""Consumer WeChat login, local-only development login, addresses and unpaid orders."""

import hashlib
import uuid
from datetime import datetime, timezone
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from redis.exceptions import RedisError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.cache import redis_client
from app.core.config import get_settings
from app.core.consumer_auth import create_consumer_token, get_current_consumer
from app.core.security import hash_password, verify_password
from app.db.session import get_db
from app.models.consumer_address import ConsumerAddress
from app.models.order import ConsumerOrder, MerchantOrder
from app.models.logistics import LogisticsEvent
from app.models.user import User
from app.schemas.consumer import (
    AddressIn, AddressOut, ConsumerProfileOut, ConsumerTokenOut,
    CreateOrderIn, DevLoginIn, OrderOut, WechatCodeIn,
)
from app.schemas.catalog import Page
from app.services.checkout import close_unpaid_order, create_order, snapshot
from app.services.payment_flow import is_unattempted_payment


router = APIRouter(prefix="/consumer", tags=["消费者"])
Db = Annotated[Session, Depends(get_db)]
Auth = Annotated[User, Depends(get_current_consumer)]
_DUMMY = hash_password("consumer-invalid-password-placeholder")


@router.post("/auth/wechat", response_model=ConsumerTokenOut)
def login_wechat(payload: WechatCodeIn, db: Db):
    settings = get_settings()
    secret = settings.wechat_appsecret.get_secret_value() if settings.wechat_appsecret else ""
    if not settings.wechat_appid or not secret:
        raise HTTPException(503, "尚未配置微信小程序 AppID / AppSecret，无法使用微信登录")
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
    token, expires = create_consumer_token(user.id)
    return {"access_token": token, "expires_in": expires}


@router.post("/auth/dev-login", response_model=ConsumerTokenOut)
def dev_login(payload: DevLoginIn, request: Request, db: Db):
    # Opt-in AND loopback only: never enable this on a production server.
    if not get_settings().consumer_dev_auth_enabled or request.client is None or request.client.host not in ("127.0.0.1", "::1"):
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
    token, expires = create_consumer_token(user.id)
    return {"access_token": token, "expires_in": expires}


@router.get("/me", response_model=ConsumerProfileOut)
def me(user: Auth):
    return {"id": user.id, "nickname": user.nickname}


def lock_user(db: Session, user_id: uuid.UUID):
    db.scalar(select(User.id).where(User.id == user_id).with_for_update())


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
    try:
        order = create_order(db, user.id, payload)
        db.commit()
        return snapshot(db, order)
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "订单冲突，请刷新后重试") from exc


@router.get("/orders", response_model=Page[OrderOut])
def my_orders(db: Db, user: Auth, limit: int = Query(default=20, ge=1, le=50), offset: int = Query(default=0, ge=0)):
    query = select(ConsumerOrder).where(ConsumerOrder.user_id == user.id)
    orders = db.scalars(query.order_by(ConsumerOrder.created_at.desc(), ConsumerOrder.id.desc()).offset(offset).limit(limit)).all()
    total = db.scalar(select(func.count(ConsumerOrder.id)).where(ConsumerOrder.user_id == user.id)) or 0
    return {"items": [snapshot(db, o) for o in orders], "total": total, "limit": limit, "offset": offset}


@router.get("/orders/{order_id}", response_model=OrderOut)
def my_order(order_id: uuid.UUID, db: Db, user: Auth):
    order = db.scalar(select(ConsumerOrder).where(
        ConsumerOrder.id == order_id, ConsumerOrder.user_id == user.id,
    ))
    if order is None:
        raise HTTPException(404, "订单不存在")
    return snapshot(db, order)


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
    child.status = "completed"
    child.completed_at = datetime.now(timezone.utc)
    db.add(LogisticsEvent(merchant_order_id=child.id, actor_user_id=user.id,
        event_type="received", description="消费者确认收货"))
    db.commit()
    return snapshot(db, parent)

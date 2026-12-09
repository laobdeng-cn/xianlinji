"""Verifies existing consumer phone ownership through a configured SMS gateway."""

import hmac
import logging
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from redis.exceptions import RedisError
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.cache import redis_client
from app.core.config import get_settings
from app.core.consumer_auth import (
    ConsumerCredential, create_consumer_token, get_consumer_credential, get_current_consumer, unauthorized,
)
from app.core.security import jwt_key
from app.db.session import get_db
from app.models.consumer_access import ConsumerSessionRevocation
from app.models.consumer_phone import ConsumerPhoneChallenge
from app.models.user import User
from app.schemas.consumer import ConsumerTokenOut
from app.services.consumer_policies import current_versions
from app.services.consumer_security import record_issued_session, record_security_event

router = APIRouter(prefix="/consumer", tags=["消费者手机号"])
Db = Annotated[Session, Depends(get_db)]
Buyer = Annotated[User, Depends(get_current_consumer)]
Credential = Annotated[ConsumerCredential, Depends(get_consumer_credential)]
Phone = Annotated[str, Field(pattern=r"^1[3-9][0-9]{9}$")]
Code = Annotated[str, Field(pattern=r"^[0-9]{6}$")]
logger = logging.getLogger("uvicorn.error")
CODE_TTL = 300
RESEND_AFTER = 60
MAX_ATTEMPTS = 5

_RESERVE_SEND = """
if redis.call('EXISTS', KEYS[1]) == 1 then return 0 end
if tonumber(redis.call('GET', KEYS[2]) or '0') >= 5 then return 0 end
if tonumber(redis.call('GET', KEYS[3]) or '0') >= 25 then return 0 end
redis.call('SET', KEYS[1], '1', 'EX', ARGV[1])
for i = 2, 3 do
    if redis.call('INCR', KEYS[i]) == 1 then redis.call('EXPIRE', KEYS[i], 3600) end
end
return 1
"""


class PhoneIn(BaseModel):
    phone: Phone


class CodeIn(BaseModel):
    challenge_id: uuid.UUID
    code: Code


class LoginIn(PhoneIn, CodeIn):
    pass


class BindIn(PhoneIn):
    current_challenge_id: uuid.UUID | None = None


class ConfirmBindIn(BindIn, CodeIn):
    pass


def _phone_digest(value: str) -> str:
    return _digest("phone", value)


def _digest(domain: str, value: str) -> str:
    return hmac.digest(jwt_key().encode(), f"consumer-sms:{domain}:{value}".encode(), "sha256").hex()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _supports_gateway() -> bool:
    settings = get_settings()
    try:
        url = httpx.URL(settings.consumer_sms_gateway_url or "")
    except httpx.InvalidURL:
        return False
    return bool(url.scheme == "https" and url.host and not url.userinfo and not url.query and not url.fragment
                and settings.consumer_sms_gateway_token and settings.consumer_sms_gateway_token.get_secret_value())


def _require_gateway() -> None:
    if not _supports_gateway():
        raise HTTPException(503, "手机号服务暂未开通")


def _send_sms(phone: str, code: str, purpose: str, reference: uuid.UUID) -> None:
    settings = get_settings()
    try:
        response = httpx.post(
            settings.consumer_sms_gateway_url,
            headers={"Authorization": "Bearer " + settings.consumer_sms_gateway_token.get_secret_value()},
            json={"phone": phone, "code": code, "purpose": purpose, "reference": str(reference), "expires_in": CODE_TTL},
            timeout=5.0, follow_redirects=False,
        )
        response.raise_for_status()
    except httpx.HTTPError:
        raise HTTPException(503, "短信发送暂不可用，请稍后重试") from None


def _reserve_send(request: Request, phone: str) -> None:
    prefix = "xianlinji:consumer:sms:"
    phone_key = _phone_digest(phone)
    peer = request.client.host if request.client else "unknown"
    try:
        allowed = redis_client.eval(_RESERVE_SEND, 3, prefix + "wait:" + phone_key, prefix + "phone:" + phone_key,
                                    prefix + "ip:" + _digest("ip", peer), RESEND_AFTER)
    except RedisError:
        raise HTTPException(503, "短信服务暂不可用，请稍后重试") from None
    if not allowed:
        raise HTTPException(429, "验证码请求过于频繁，请稍后重试")


def _bound_phone(user: User) -> str | None:
    return user.phone if user.consumer_phone_verified_at else None


def _status(user: User) -> dict:
    phone = _bound_phone(user)
    return {"enabled": _supports_gateway(), "phone": f"{phone[:3]}****{phone[-4:]}" if phone else None,
            "verified_at": user.consumer_phone_verified_at}


def _account(db: Session, user_id: uuid.UUID, credential: ConsumerCredential) -> User:
    user = db.get(User, user_id, with_for_update=True, populate_existing=True)
    if (user is None or not user.is_active or credential.session_version != user.consumer_session_version
            or db.get(ConsumerSessionRevocation, credential.token_id) is not None):
        raise unauthorized()
    return user


def _find_login_user(db: Session, phone: str, *, lock: bool = False) -> User | None:
    query = select(User).where(User.phone == phone, User.consumer_phone_verified_at.is_not(None),
                               User.is_active.is_(True), User.wechat_openid.is_not(None))
    return db.scalar(query.with_for_update() if lock else query)


def _issue(db: Session, request: Request, phone: str, purpose: str,
           user: User | None, session_id: uuid.UUID | None = None) -> dict:
    _reserve_send(request, phone)
    challenge_id = uuid.uuid4()
    if user is not None:
        now = _now()
        expired = select(ConsumerPhoneChallenge.id).where(ConsumerPhoneChallenge.expires_at <= now).order_by(
            ConsumerPhoneChallenge.expires_at,
        ).limit(100).with_for_update(skip_locked=True)
        db.execute(delete(ConsumerPhoneChallenge).where(ConsumerPhoneChallenge.id.in_(expired)))
        code = f"{secrets.randbelow(1000000):06d}"
        db.add(ConsumerPhoneChallenge(
            id=challenge_id, user_id=user.id, session_id=session_id, session_version=user.consumer_session_version,
            purpose=purpose, phone_digest=_phone_digest(phone), code_digest=_digest(str(challenge_id), code),
            expires_at=now + timedelta(seconds=CODE_TTL),
        ))
        db.flush()
        _send_sms(phone, code, purpose, challenge_id)
        db.commit()
    return {"challenge_id": challenge_id, "expires_in": CODE_TTL, "resend_after": RESEND_AFTER}


def _challenge_error() -> HTTPException:
    return HTTPException(400, "验证码错误、已使用或已过期，请重新获取")


def _challenge(db: Session, user: User, challenge_id: uuid.UUID, phone: str, purpose: str,
               session_id: uuid.UUID | None = None) -> ConsumerPhoneChallenge:
    record = db.get(ConsumerPhoneChallenge, challenge_id, with_for_update=True)
    if (record is None or record.user_id != user.id or record.session_id != session_id
            or record.session_version != user.consumer_session_version or record.purpose != purpose
            or record.phone_digest != _phone_digest(phone) or record.used_at or record.expires_at <= _now()):
        raise _challenge_error()
    return record


def _verify_code(db: Session, record: ConsumerPhoneChallenge, code: str) -> None:
    if record.verified_at or record.attempts >= MAX_ATTEMPTS:
        raise _challenge_error()
    if not hmac.compare_digest(record.code_digest, _digest(str(record.id), code)):
        record.attempts += 1
        db.commit()
        raise _challenge_error()
    record.verified_at = _now()


def _recheck_old(db: Session, user: User, credential: ConsumerCredential,
                 challenge_id: uuid.UUID | None) -> ConsumerPhoneChallenge | None:
    phone = _bound_phone(user)
    if phone is None:
        if challenge_id is not None:
            raise _challenge_error()
        return None
    if challenge_id is None:
        raise HTTPException(409, "请先验证当前手机号")
    proof = _challenge(db, user, challenge_id, phone, "current", credential.token_id)
    if proof.verified_at is None:
        raise HTTPException(409, "请先验证当前手机号")
    return proof


def _check_target(db: Session, user: User, phone: str) -> None:
    if phone == _bound_phone(user):
        raise HTTPException(409, "新手机号不能与当前号码相同")
    if db.scalar(select(User.id).where(User.phone == phone, User.id != user.id)) is not None:
        raise HTTPException(409, "该手机号已被占用")


@router.get("/auth/phone")
def phone_capability(response: Response):
    response.headers["Cache-Control"] = "no-store"
    return {"enabled": _supports_gateway()}


@router.post("/auth/phone/code")
def send_login_code(payload: PhoneIn, request: Request, db: Db):
    _require_gateway()
    return _issue(db, request, payload.phone, "login", _find_login_user(db, payload.phone))


@router.post("/auth/phone", response_model=ConsumerTokenOut)
def login_phone(payload: LoginIn, request: Request, db: Db, response: Response):
    _require_gateway()
    if current_versions(db).keys() != {"terms", "privacy"}:
        raise HTTPException(503, "用户协议或隐私指引尚未发布")
    user = _find_login_user(db, payload.phone, lock=True)
    if user is None:
        raise _challenge_error()
    record = _challenge(db, user, payload.challenge_id, payload.phone, "login")
    _verify_code(db, record, payload.code)
    record.used_at = _now()
    access, expires = create_consumer_token(user.id, user.consumer_session_version)
    record_issued_session(db, user, access, "phone", request, event_type="login_phone", event_detail="通过手机号验证码登录")
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    logger.info("consumer_session_issued provider=phone user_id=%s", user.id)
    return {"access_token": access, "expires_in": expires}


@router.get("/me/phone")
def phone_status(user: Buyer, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return _status(user)


@router.post("/me/phone/current/code")
def send_current_code(request: Request, db: Db, user: Buyer, credential: Credential):
    _require_gateway()
    account = _account(db, user.id, credential)
    phone = _bound_phone(account)
    if not phone:
        raise HTTPException(409, "当前账号尚未绑定手机号")
    return _issue(db, request, phone, "current", account, credential.token_id)


@router.post("/me/phone/current/verify", status_code=204)
def verify_current_phone(payload: CodeIn, db: Db, user: Buyer, credential: Credential):
    _require_gateway()
    account = _account(db, user.id, credential)
    phone = _bound_phone(account)
    if not phone:
        raise HTTPException(409, "当前账号尚未绑定手机号")
    proof = _challenge(db, account, payload.challenge_id, phone, "current", credential.token_id)
    _verify_code(db, proof, payload.code)
    db.commit()


@router.post("/me/phone/new/code")
def send_bind_code(payload: BindIn, request: Request, db: Db, user: Buyer, credential: Credential):
    _require_gateway()
    account = _account(db, user.id, credential)
    _recheck_old(db, account, credential, payload.current_challenge_id)
    _check_target(db, account, payload.phone)
    return _issue(db, request, payload.phone, "bind", account, credential.token_id)


@router.post("/me/phone")
def bind_phone(payload: ConfirmBindIn, request: Request, db: Db, user: Buyer, credential: Credential, response: Response):
    _require_gateway()
    account = _account(db, user.id, credential)
    previous = _recheck_old(db, account, credential, payload.current_challenge_id)
    _check_target(db, account, payload.phone)
    record = _challenge(db, account, payload.challenge_id, payload.phone, "bind", credential.token_id)
    _verify_code(db, record, payload.code)
    now = _now()
    if previous:
        previous.used_at = now
    record.used_at = now
    account.phone = payload.phone
    account.consumer_phone_verified_at = now
    account.consumer_session_version += 1
    access, expires = create_consumer_token(account.id, account.consumer_session_version)
    record_issued_session(db, account, access, "phone", request)
    record_security_event(
        db, account.id,
        "phone_changed" if previous is not None else "phone_bound",
        f"{'更换' if previous is not None else '绑定'}手机号为 {payload.phone[:3]}****{payload.phone[-4:]}",
        request,
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "该手机号已被占用") from None
    response.headers["Cache-Control"] = "no-store"
    logger.info("consumer_phone_changed user_id=%s replaced=%s", account.id, previous is not None)
    return {**_status(account), "access_token": access, "expires_in": expires}

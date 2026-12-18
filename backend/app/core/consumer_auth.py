"""Consumer-only JWTs, separate audience from merchant and platform accounts."""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import InvalidTokenError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import TOKEN_ISSUER, jwt_key
from app.db.session import get_db
from app.models.consumer_access import ConsumerSessionRevocation
from app.models.user import User
from app.services.consumer_policies import requires_consent


CONSUMER_AUDIENCE = "xianlinji-consumer"
consumer_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class ConsumerCredential:
    user_id: uuid.UUID
    token_id: uuid.UUID
    expires_at: datetime
    session_version: int = 0


def unauthorized():
    return HTTPException(status_code=401, detail="请先登录消费者账号", headers={"WWW-Authenticate": "Bearer"})


def create_consumer_token(user_id: uuid.UUID, session_version: int = 0) -> tuple[str, int]:
    seconds = get_settings().jwt_access_minutes * 60
    now = datetime.now(timezone.utc)
    token = jwt.encode({
        "sub": str(user_id), "iss": TOKEN_ISSUER, "aud": CONSUMER_AUDIENCE,
        "iat": now, "exp": now + timedelta(seconds=seconds),
        "jti": uuid.uuid4().hex, "type": "consumer_access",
        "session_version": session_version,
    }, jwt_key(), algorithm="HS256")
    return token, seconds


def get_consumer_credential(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(consumer_bearer)],
) -> ConsumerCredential:
    if not credentials or credentials.scheme.lower() != "bearer":
        raise unauthorized()
    try:
        claims = jwt.decode(
            credentials.credentials, jwt_key(), algorithms=["HS256"],
            issuer=TOKEN_ISSUER, audience=CONSUMER_AUDIENCE,
            options={"require": ["sub", "iss", "aud", "exp", "iat", "jti"]},
        )
        version = claims.get("session_version", 0)
        if claims.get("type") != "consumer_access" or type(version) is not int or version < 0:
            raise unauthorized()
        return ConsumerCredential(uuid.UUID(claims["sub"]), uuid.UUID(claims["jti"]),
                                  datetime.fromtimestamp(claims["exp"], tz=timezone.utc), version)
    except (InvalidTokenError, ValueError, TypeError, KeyError, OverflowError, OSError) as exc:
        raise unauthorized() from exc


def get_consumer_identity(
    credential: Annotated[ConsumerCredential, Depends(get_consumer_credential)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    user = db.get(User, credential.user_id)
    if (user is None or not user.is_active or not user.wechat_openid
            or credential.session_version != user.consumer_session_version):
        raise unauthorized()
    if db.get(ConsumerSessionRevocation, credential.token_id) is not None:
        raise unauthorized()
    return user


def get_current_consumer(
    user: Annotated[User, Depends(get_consumer_identity)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    if requires_consent(db, user.id):
        raise HTTPException(status_code=403, detail={
            "code": "consumer_policy_required", "message": "请阅读并确认当前用户协议和隐私指引",
        })
    return user


def resolve_consumer_from_token_str(db: Session, raw_token: str | None) -> User | None:
    """Resolve a valid consumer User from a raw JWT string without raising; returns None if absent/invalid."""
    token = (raw_token or "").strip()
    if not token:
        return None
    try:
        claims = jwt.decode(
            token, jwt_key(), algorithms=["HS256"],
            issuer=TOKEN_ISSUER, audience=CONSUMER_AUDIENCE,
            options={"require": ["sub", "iss", "aud", "exp", "iat", "jti"]},
        )
        version = claims.get("session_version", 0)
        if claims.get("type") != "consumer_access" or type(version) is not int or version < 0:
            return None
        user_id = uuid.UUID(claims["sub"])
        token_id = uuid.UUID(claims["jti"])
    except (InvalidTokenError, ValueError, TypeError, KeyError, OverflowError, OSError):
        return None
    user = db.get(User, user_id)
    if (user is None or not user.is_active or not user.wechat_openid
            or version != user.consumer_session_version):
        return None
    if db.get(ConsumerSessionRevocation, token_id) is not None:
        return None
    if requires_consent(db, user.id):
        return None
    return user


def get_optional_consumer(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(consumer_bearer)],
    db: Annotated[Session, Depends(get_db)],
) -> User | None:
    if not credentials or credentials.scheme.lower() != "bearer":
        return None
    return resolve_consumer_from_token_str(db, credentials.credentials)

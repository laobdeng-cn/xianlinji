"""Consumer-only JWTs, separate audience from merchant and platform accounts."""

import uuid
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
from app.models.user import User


CONSUMER_AUDIENCE = "xianlinji-consumer"
consumer_bearer = HTTPBearer(auto_error=False)


def create_consumer_token(user_id: uuid.UUID) -> tuple[str, int]:
    seconds = get_settings().jwt_access_minutes * 60
    now = datetime.now(timezone.utc)
    token = jwt.encode({
        "sub": str(user_id), "iss": TOKEN_ISSUER, "aud": CONSUMER_AUDIENCE,
        "iat": now, "exp": now + timedelta(seconds=seconds),
        "jti": uuid.uuid4().hex, "type": "consumer_access",
    }, jwt_key(), algorithm="HS256")
    return token, seconds


def get_current_consumer(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(consumer_bearer)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    unauthorized = HTTPException(status_code=401, detail="请先登录消费者账号", headers={"WWW-Authenticate": "Bearer"})
    if not credentials or credentials.scheme.lower() != "bearer":
        raise unauthorized
    try:
        claims = jwt.decode(
            credentials.credentials, jwt_key(), algorithms=["HS256"],
            issuer=TOKEN_ISSUER, audience=CONSUMER_AUDIENCE,
            options={"require": ["sub", "iss", "aud", "exp", "iat", "jti"]},
        )
        if claims.get("type") != "consumer_access":
            raise unauthorized
        user_id = uuid.UUID(claims["sub"])
    except (InvalidTokenError, ValueError, TypeError, KeyError) as exc:
        raise unauthorized from exc
    user = db.get(User, user_id)
    if user is None or not user.is_active or not user.wechat_openid:
        raise unauthorized
    return user

"""Merchant password hashing and JWT validation.

The JWT secret is explicitly configured; there is no insecure default key.
"""

import base64
import binascii
import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import InvalidTokenError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.models.merchant import Merchant, MerchantStaffBinding
from app.models.user import User


HASH_ITERATIONS = 600_000
TOKEN_AUDIENCE = "xianlinji-merchant"
TOKEN_ISSUER = "xianlinji-api"
PLATFORM_AUDIENCE = "xianlinji-platform"
bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(24)
    key = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, HASH_ITERATIONS)
    encode = lambda value: base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")
    return f"pbkdf2_sha256${HASH_ITERATIONS}${encode(salt)}${encode(key)}"


def verify_password(password: str, encoded: str | None) -> bool:
    if not encoded:
        return False
    try:
        algorithm, iterations_text, salt_text, key_text = encoded.split("$")
        iterations = int(iterations_text)
        if algorithm != "pbkdf2_sha256" or not 100_000 <= iterations <= 2_000_000:
            return False
        decode = lambda value: base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
        salt, expected = decode(salt_text), decode(key_text)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
        return hmac.compare_digest(expected, actual)
    except (ValueError, TypeError, binascii.Error):
        return False


def jwt_key() -> str:
    value = get_settings().jwt_secret
    key = value.get_secret_value() if value else ""
    if len(key) < 32:
        raise HTTPException(status_code=503, detail="商家认证尚未配置 JWT_SECRET（至少 32 字符）")
    return key


def create_access_token(user_id: uuid.UUID, merchant_id: uuid.UUID) -> tuple[str, int]:
    expires = get_settings().jwt_access_minutes * 60
    now = datetime.now(timezone.utc)
    claims = {
        "sub": str(user_id), "merchant_id": str(merchant_id), "iss": TOKEN_ISSUER, "aud": TOKEN_AUDIENCE,
        "iat": now, "exp": now + timedelta(seconds=expires),
        "jti": uuid.uuid4().hex, "type": "merchant_access",
    }
    return jwt.encode(claims, jwt_key(), algorithm="HS256"), expires


def create_platform_access_token(user_id: uuid.UUID) -> tuple[str, int]:
    expires = get_settings().jwt_access_minutes * 60
    now = datetime.now(timezone.utc)
    claims = {
        "sub": str(user_id), "iss": TOKEN_ISSUER, "aud": PLATFORM_AUDIENCE,
        "iat": now, "exp": now + timedelta(seconds=expires),
        "jti": uuid.uuid4().hex, "type": "platform_access",
    }
    return jwt.encode(claims, jwt_key(), algorithm="HS256"), expires


def get_current_platform_admin(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    unauthorized = HTTPException(status_code=401, detail="平台审核员登录已失效", headers={"WWW-Authenticate": "Bearer"})
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise unauthorized
    try:
        claims = jwt.decode(
            credentials.credentials, jwt_key(), algorithms=["HS256"],
            audience=PLATFORM_AUDIENCE, issuer=TOKEN_ISSUER,
            options={"require": ["sub", "exp", "iat", "iss", "aud", "jti"]},
        )
        if claims.get("type") != "platform_access":
            raise unauthorized
        user_id = uuid.UUID(claims["sub"])
    except (InvalidTokenError, ValueError, TypeError) as exc:
        raise unauthorized from exc
    user = db.get(User, user_id)
    if user is None or not user.is_active or not user.is_platform_admin:
        raise HTTPException(status_code=403, detail="无平台审核权限")
    return user


@dataclass(frozen=True)
class MerchantIdentity:
    user: User
    merchant: Merchant
    role: str = "owner"


def get_current_merchant(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    db: Annotated[Session, Depends(get_db)],
) -> MerchantIdentity:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="登录已失效，请重新登录",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise unauthorized
    try:
        claims = jwt.decode(
            credentials.credentials, jwt_key(), algorithms=["HS256"],
            audience=TOKEN_AUDIENCE, issuer=TOKEN_ISSUER,
            options={"require": ["sub", "merchant_id", "exp", "iat", "iss", "aud", "jti"]},
        )
        if claims.get("type") != "merchant_access":
            raise unauthorized
        user_id = uuid.UUID(claims["sub"])
        merchant_id = uuid.UUID(claims["merchant_id"])
    except (InvalidTokenError, ValueError, TypeError) as exc:
        raise unauthorized from exc

    user = db.get(User, user_id)
    merchant = db.get(Merchant, merchant_id)
    if user is None or not user.is_active or merchant is None or merchant.status != "approved":
        raise HTTPException(status_code=403, detail="商家账号不可用或尚未通过审核")
    if merchant.owner_user_id == user_id:
        return MerchantIdentity(user=user, merchant=merchant, role="owner")
    binding = db.scalar(
        select(MerchantStaffBinding).where(
            MerchantStaffBinding.merchant_id == merchant_id,
            MerchantStaffBinding.user_id == user_id,
            MerchantStaffBinding.is_active.is_(True),
        )
    )
    if binding is None:
        raise HTTPException(status_code=403, detail="商家账号绑定已解除或无访问权限")
    return MerchantIdentity(user=user, merchant=merchant, role=binding.role)


def client_ip(request: Request) -> str:
    """Resolve real client IP when behind a trusted local reverse proxy (Nginx/Caddy)."""
    peer = request.client.host if request.client else "unknown"
    if peer in ("127.0.0.1", "::1"):
        xff = request.headers.get("x-forwarded-for", "").strip()
        if xff:
            # Right-most untrusted hop added by our local reverse proxy
            parts = [p.strip() for p in xff.split(",") if p.strip()]
            if parts:
                return parts[-1]
        real_ip = request.headers.get("x-real-ip", "").strip()
        if real_ip:
            return real_ip
    return peer


def merchant_role_capabilities(role: str) -> dict[str, bool]:
    """Return canonical least-privilege capabilities for owner / host / verifier workspace roles."""
    is_owner = role == "owner"
    is_host = role == "host"
    is_verifier = role == "verifier"
    return {
        "manage_products": is_owner or is_host,
        "manage_live": is_owner or is_host,
        "verify_pickup": is_owner or is_verifier,
        "ship_orders": is_owner,
        "view_orders": is_owner or is_verifier,
        "review_after_sales": is_owner,
        "view_buyer_pii": is_owner,
        "view_buyer_full_address": is_owner,
        "view_analytics": is_owner,
        "manage_staff": is_owner,
    }


def require_merchant_roles(auth: MerchantIdentity, *allowed: str) -> None:
    """Enforce role-based access control across owner / host / verifier workspace roles."""
    if auth.role not in allowed:
        role_labels = {"owner": "店主", "host": "主播场控", "verifier": "自提核销员"}
        needed = " / ".join(role_labels.get(r, r) for r in allowed)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"当前角色（{role_labels.get(auth.role, auth.role)}）无权执行此操作，仅限：{needed}",
        )

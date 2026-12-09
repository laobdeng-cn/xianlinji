"""One-click sign-in for the synthetic storefront review environment."""

import hashlib
import hmac
import os
from typing import Annotated
from uuid import NAMESPACE_URL, uuid5

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from redis.exceptions import RedisError
from sqlalchemy.orm import Session

from app.core.cache import redis_client
from app.core.config import get_settings
from app.core.consumer_auth import create_consumer_token
from app.db.session import get_db
from app.models.user import User
from app.schemas.consumer import ConsumerTokenOut
from app.services.consumer_security import record_issued_session


DEMO_BUYER_ID = uuid5(NAMESPACE_URL, "xianlinji:preprod-business-demo:v1:buyer")
DEMO_BUYER_OPENID = "dev:preprod-business-buyer"
router = APIRouter()


def _client_key(request: Request) -> str:
    forwarded = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    remote = forwarded or (request.client.host if request.client else "unknown")
    return "xianlinji:preview:testfail:" + hashlib.sha256(remote.encode()).hexdigest()


@router.post("/api/v1/consumer/auth/storefront-test", response_model=ConsumerTokenOut, include_in_schema=False)
def storefront_test_login(request: Request, response: Response, db: Annotated[Session, Depends(get_db)]):
    port = os.environ.get("XIANLINJI_STOREFRONT_TEST_LOGIN_PORT", "")
    passcode = os.environ.get("XIANLINJI_STOREFRONT_PREVIEW_PASSCODE", "").strip()
    settings = get_settings()
    if (
        os.environ.get("XIANLINJI_PREPROD_SIMULATED") != "1"
        or settings.wechat_pay_enabled
        or settings.wechat_shipping_enabled
        or settings.affiliate_manual_payout_enabled
        or request.headers.get("x-xianlinji-storefront-preview") != "1"
    ):
        raise HTTPException(status_code=404, detail="测试登录仅在本机演练环境开放")

    is_local_host = port.isdecimal() and request.headers.get("host") in (f"127.0.0.1:{port}", f"localhost:{port}")
    if not is_local_host:
        if len(passcode) < 8:
            raise HTTPException(status_code=404, detail="测试登录仅在本机演练环境开放")
        fail_key = _client_key(request)
        try:
            if int(redis_client.get(fail_key) or 0) >= 5:
                raise HTTPException(status_code=429, detail="口令错误次数过多，请 15 分钟后再试")
        except RedisError as exc:
            raise HTTPException(status_code=503, detail="限流服务暂不可用") from exc

        provided = (request.headers.get("x-xianlinji-preview-passcode") or "").strip()
        if not provided or not hmac.compare_digest(provided, passcode):
            try:
                with redis_client.pipeline() as pipe:
                    pipe.incr(fail_key)
                    pipe.expire(fail_key, 900, nx=True)
                    pipe.execute()
            except RedisError as exc:
                raise HTTPException(status_code=503, detail="限流服务暂不可用") from exc
            raise HTTPException(status_code=401, detail="测试口令不正确，请重新输入")
        try:
            redis_client.delete(fail_key)
        except RedisError:
            pass

    buyer = db.get(User, DEMO_BUYER_ID)
    if buyer is None or buyer.wechat_openid != DEMO_BUYER_OPENID or not buyer.is_active or buyer.is_platform_admin:
        raise HTTPException(status_code=503, detail="演练消费者还未准备好")
    version = getattr(buyer, "consumer_session_version", None)
    access_token, expires_in = (
        create_consumer_token(buyer.id) if version is None else create_consumer_token(buyer.id, version)
    )
    if hasattr(db, "add") and hasattr(db, "commit"):
        try:
            record_issued_session(
                db, buyer, access_token, "preview", request,
                event_type="login_preview", event_detail="通过预览体验账号登录",
            )
            db.commit()
        except Exception:
            if hasattr(db, "rollback"):
                db.rollback()
    response.headers["Cache-Control"] = "no-store"
    return {"access_token": access_token, "expires_in": expires_in}

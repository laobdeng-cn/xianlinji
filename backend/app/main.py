"""Fresh produce marketplace API."""

from contextlib import asynccontextmanager
import logging
import os
import re
import time
import uuid

from fastapi import FastAPI, HTTPException, Request
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.router import api_router
from app.core.cache import redis_client
from app.core.config import enforce_production_safety
from app.db.session import engine
from app.services.checkout_errors import CheckoutError, checkout_error_response

logger = logging.getLogger("uvicorn.error")
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
SLOW_REQUEST_MS = 500.0


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    enforce_production_safety()
    yield


_hide_docs = os.environ.get("DISABLE_OPENAPI_DOCS", "").strip().lower() in ("1", "true", "yes")
app = FastAPI(
    title="自戎贡耕 API",
    description="自戎贡耕 - 本地农产品多商家销售平台",
    version="0.1.0",
    lifespan=_lifespan,
    docs_url=None if _hide_docs else "/docs",
    redoc_url=None if _hide_docs else "/redoc",
    openapi_url=None if _hide_docs else "/openapi.json",
)


@app.middleware("http")
async def request_tracing_middleware(request: Request, call_next):
    incoming = (request.headers.get("x-request-id") or "").strip()
    request_id = incoming if _REQUEST_ID_RE.fullmatch(incoming) else uuid.uuid4().hex
    request.state.request_id = request_id
    started = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    response.headers["X-Request-Id"] = request_id
    if elapsed_ms >= SLOW_REQUEST_MS:
        logger.warning(
            "slow_http_request method=%s path=%s status=%s duration_ms=%.1f request_id=%s",
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
            request_id,
        )
    return response


app.include_router(api_router)
app.add_exception_handler(CheckoutError, checkout_error_response)


@app.get("/", tags=["系统"])
async def root():
    return {
        "message": "欢迎使用自戎贡耕 API",
        "version": "0.1.0",
    }


@app.get("/health", tags=["系统"])
async def health_check():
    return {
        "status": "ok",
        "service": "xianlinji-api",
    }


@app.get("/health/dependencies", tags=["系统"])
def dependency_health_check():
    """Verify real PostgreSQL authentication and Redis connectivity."""
    services = {"postgres": "down", "redis": "down"}

    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        services["postgres"] = "ok"
    except SQLAlchemyError:
        pass

    try:
        if redis_client.ping():
            services["redis"] = "ok"
    except RedisError:
        pass

    if "down" in services.values():
        raise HTTPException(status_code=503, detail=services)

    return {"status": "ok", "services": services}

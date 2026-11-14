"""Fresh produce marketplace API."""

from fastapi import FastAPI, HTTPException
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.router import api_router
from app.core.cache import redis_client
from app.db.session import engine


app = FastAPI(
    title="鲜邻集 API",
    description="鲜邻集 - 本地农产品多商家销售平台",
    version="0.1.0",
)

app.include_router(api_router)


@app.get("/", tags=["系统"])
async def root():
    return {
        "message": "欢迎使用鲜邻集 API",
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

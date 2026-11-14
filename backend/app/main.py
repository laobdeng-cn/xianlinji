from fastapi import FastAPI

app = FastAPI(
    title="鲜邻集 API",
    description="鲜邻集 - 本地农产品多商家销售平台",
    version="0.1.0",
)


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
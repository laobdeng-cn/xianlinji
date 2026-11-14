"""Public, read-only marketplace API v1."""

from fastapi import APIRouter

from app.api.v1.routes import categories, products, stores


api_router = APIRouter(prefix="/api/v1")
api_router.include_router(categories.router)
api_router.include_router(stores.router)
api_router.include_router(products.router)

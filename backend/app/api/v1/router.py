"""Public catalog and authenticated merchant API v1."""

from fastapi import APIRouter

from app.api.v1.routes import categories, consumer, merchant, merchant_orders, product_review, products, qualification, stores


api_router = APIRouter(prefix="/api/v1")
api_router.include_router(categories.router)
api_router.include_router(stores.router)
api_router.include_router(products.router)
api_router.include_router(merchant.router)\napi_router.include_router(consumer.router)\napi_router.include_router(merchant_orders.router)
api_router.include_router(qualification.merchant_router)
api_router.include_router(qualification.platform_router)
api_router.include_router(product_review.router)

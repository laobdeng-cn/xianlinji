"""Public catalog and authenticated merchant API v1."""

from fastapi import APIRouter

from app.api.v1.routes import categories, consumer, merchant, merchant_orders, payments, product_review, products, qualification, stores, order_followup, payment_investigations, refunds, platform_analytics, platform_analytics_detail


api_router = APIRouter(prefix="/api/v1")
api_router.include_router(categories.router)
api_router.include_router(stores.router)
api_router.include_router(products.router)
api_router.include_router(merchant.router)
api_router.include_router(consumer.router)
api_router.include_router(payments.router)
api_router.include_router(merchant_orders.router)
api_router.include_router(order_followup.consumer_router)
api_router.include_router(order_followup.merchant_router)
api_router.include_router(payment_investigations.router)
api_router.include_router(refunds.platform_router)
api_router.include_router(refunds.callback_router)
api_router.include_router(platform_analytics.router)
api_router.include_router(platform_analytics_detail.router)
api_router.include_router(qualification.merchant_router)
api_router.include_router(qualification.platform_router)
api_router.include_router(product_review.router)

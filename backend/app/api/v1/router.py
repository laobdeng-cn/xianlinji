"""Public catalog and authenticated merchant/platform API v1."""

from fastapi import APIRouter

from app.api.v1.routes import (
    categories,
    consumer,
    consumer_cart,
    consumer_inbox,
    consumer_library,
    consumer_membership,
    consumer_phone,
    consumer_reviews,
    consumer_security,
    coupons,
    delivery,
    gifts_presale,
    live,
    live_room,
    market_region,
    merchant,
    merchant_mobile,
    merchant_orders,
    order_followup,
    p1_retention,
    p2_local,
    payments,
    platform_analytics,
    platform_analytics_detail,
    product_batches,
    product_review,
    products,
    qualification,
    refunds,
    storefront_cms,
    stores,
    wechat_shipping,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(categories.router)
api_router.include_router(stores.router)
api_router.include_router(stores.merchant_router)
api_router.include_router(products.router)
api_router.include_router(merchant.router)
api_router.include_router(merchant_mobile.router)
api_router.include_router(consumer.router)
api_router.include_router(consumer_phone.router)
api_router.include_router(consumer_security.router)
api_router.include_router(consumer_library.router)
api_router.include_router(consumer_cart.router)
api_router.include_router(consumer_inbox.router)
api_router.include_router(consumer_reviews.router)
api_router.include_router(coupons.router)
api_router.include_router(market_region.router)
api_router.include_router(storefront_cms.router)
api_router.include_router(gifts_presale.router)
api_router.include_router(p1_retention.router)
api_router.include_router(p2_local.router)
api_router.include_router(consumer_membership.router)
api_router.include_router(consumer_membership.platform_router)
api_router.include_router(product_batches.router)
api_router.include_router(payments.router)
api_router.include_router(merchant_orders.router)
api_router.include_router(delivery.router)
api_router.include_router(order_followup.consumer_router)
api_router.include_router(order_followup.merchant_router)
api_router.include_router(refunds.platform_router)
api_router.include_router(refunds.callback_router)
api_router.include_router(platform_analytics.router)
api_router.include_router(platform_analytics_detail.router)
api_router.include_router(qualification.merchant_router)
api_router.include_router(qualification.consumer_router)
api_router.include_router(qualification.platform_router)
api_router.include_router(product_review.router)
api_router.include_router(wechat_shipping.router)
api_router.include_router(live_room.router)
api_router.include_router(live.router)

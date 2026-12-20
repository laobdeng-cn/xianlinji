"""Import model classes so Alembic sees all tables in Base.metadata."""

from app.models.affiliate import AffiliateProfile, AffiliateRate, AffiliateLink, AffiliateAttribution, AffiliateLedgerEntry
from app.models.category import Category
from app.models.inventory_movement import InventoryMovement
from app.models.merchant import Merchant
from app.models.product import Product, ProductSpec
from app.models.phase4_growth import GiftOrder, PresaleReminder
from app.models.phase5_p1 import (
    ConsumerSubscription,
    ConsumerWalletAccount,
    ConsumerWalletLedger,
    RedemptionCard,
    StoredValueTier,
    SubscriptionPlan,
)
from app.models.phase6_p2 import (
    GroupProcurementInquiry,
    PickupPoint,
    PickupReservation,
)
from app.models.product_batch import PackedBatch, ProductBatch, ProductBatchEvent
from app.models.product_review_event import ProductQuickPriceLog, ProductReviewEvent
from app.models.store import Store
from app.models.storefront_cms import StorefrontBanner, StorefrontConfig
from app.models.user import User
from app.models.consumer_address import ConsumerAddress
from app.models.consumer_access import (
    ConsumerFeedbackTicket, ConsumerPolicyConsent, ConsumerPolicyDocument, ConsumerSecurityEvent, ConsumerSession,
    ConsumerSessionRevocation,
)
from app.models.consumer_phone import ConsumerPhoneChallenge
from app.models.consumer_library import ConsumerLibraryEntry
from app.models.consumer_cart import ConsumerCartLine, ConsumerCartMerge
from app.models.consumer_membership import ConsumerMembership, MemberInviteCode, MemberInviteRedemption
from app.models.consumer_message import (
    ConsumerMessage, ConsumerMessagePreference, ConsumerMessageRead, LiveNotificationJob, WechatSubscribeAuthorization,
    WechatSubscribeDelivery,
)
from app.models.coupon import CouponCampaign, CouponClaim
from app.models.consumer_review import ConsumerReview, ConsumerReviewImage
from app.models.invoice import InvoiceRequest, InvoiceTitle
from app.models.market_region import MarketRegion
from app.models.consumer_points import PointEvent, PointGrant, PointUse
from app.models.delivery import DeliveryRule, DeliverySlot
from app.models.live import LiveComment, LiveRoomMute, LiveSession, LiveSessionProduct, WechatShopConnection, WechatShopProductBinding
from app.models.live_replay import ConsumerReplayWatch, LiveReplay, LiveReplayViewing
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.payment_notification import PaymentNotification
from app.models.after_sales import AfterSaleRequest, AfterSaleItem, AfterSaleEvent, AfterSaleReturnEvent
from app.models.logistics import CarrierEvent, LogisticsEvent
from app.models.payment_investigation import PaymentInvestigation
from app.models.order_expiry_event import OrderExpiryEvent
from app.models.refund import RefundRecord, RefundEvent
from app.models.withdrawal import CommissionPayoutAttempt, CommissionPayoutEvidence, CommissionWithdrawal, WithdrawalEvent
from app.models.wechat_shipping import WechatShippingReport
from app.models.wechat_trade_bill import WechatTradeBill, WechatTradeBillReviewEvent
from app.models.wechat_fund_bill import WechatFundBill, WechatFundBillReviewEvent
from app.models.wechat_shop_alert import WechatShopAlert, WechatShopAlertEvent
from app.models.wechat_shop_readiness import WechatShopAcceptanceResult
from app.models.wechat_shop_pilot import WechatShopPilotEvent
from app.models.wechat_shop_period import WechatShopPeriod, WechatShopPeriodCase, WechatShopPeriodEvent, WechatShopPeriodFlow
from app.models.wechat_shop_trade import (
    WechatShopLiveBinding, WechatShopOrder, WechatShopRefund, WechatShopSettlement, WechatShopSettlementJob,
    WechatShopSettlementReview, WechatShopSettlementReviewEvent, WechatShopSync,
)
from app.models.qualification import QualificationApplication, QualificationDocument

__all__ = ["User", "Merchant", "Store", "Category", "Product", "ProductReviewEvent", "InventoryMovement", "QualificationApplication", "QualificationDocument", "ConsumerAddress", "ConsumerOrder", "MerchantOrder", "OrderItem", "PaymentNotification", "AfterSaleRequest", "AfterSaleEvent", "LogisticsEvent", "PaymentInvestigation", "OrderExpiryEvent", "RefundRecord", "RefundEvent", "WechatShippingReport", "AffiliateProfile", "AffiliateRate", "AffiliateLink", "AffiliateAttribution", "AffiliateLedgerEntry", "LiveSession", "LiveSessionProduct", "CommissionWithdrawal", "WithdrawalEvent", "WechatTradeBill"]

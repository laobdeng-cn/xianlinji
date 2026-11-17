"""Import model classes so Alembic sees all tables in Base.metadata."""

from app.models.category import Category
from app.models.inventory_movement import InventoryMovement
from app.models.merchant import Merchant
from app.models.product import Product
from app.models.product_review_event import ProductReviewEvent
from app.models.store import Store
from app.models.user import User
from app.models.consumer_address import ConsumerAddress
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.payment_notification import PaymentNotification
from app.models.after_sales import AfterSaleRequest, AfterSaleEvent
from app.models.logistics import LogisticsEvent
from app.models.payment_investigation import PaymentInvestigation
from app.models.order_expiry_event import OrderExpiryEvent
from app.models.refund import RefundRecord, RefundEvent
from app.models.qualification import QualificationApplication, QualificationDocument

__all__ = ["User", "Merchant", "Store", "Category", "Product", "ProductReviewEvent", "InventoryMovement", "QualificationApplication", "QualificationDocument", "ConsumerAddress", "ConsumerOrder", "MerchantOrder", "OrderItem", "PaymentNotification", "AfterSaleRequest", "AfterSaleEvent", "LogisticsEvent", "PaymentInvestigation", "OrderExpiryEvent", "RefundRecord", "RefundEvent"]

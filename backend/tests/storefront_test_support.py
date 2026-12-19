"""Shared PostgreSQL test fixture helpers for core storefront, live, membership, and refund DB tests."""

import os
import unittest

import test_local_delivery_db as delivery
import test_phase6b_db as payment
import test_phase6c_db as refunds

from app.core.security import create_access_token, create_platform_access_token
from app.db.session import SessionLocal
from app.models.merchant import Merchant
from app.models.user import User


@unittest.skipUnless(os.environ.get("XIANLINJI_RUN_DB_TESTS") == "1", "Requires isolated PostgreSQL")
class StorefrontDatabaseFixtures(unittest.TestCase):
    payload = delivery.LocalDeliveryTests.payload
    stock = delivery.LocalDeliveryTests.stock
    save_rule = delivery.LocalDeliveryTests.save_rule
    add_slot = delivery.LocalDeliveryTests.add_slot
    enable_delivery = delivery.LocalDeliveryTests.enable_delivery
    priced_payload = delivery.LocalDeliveryTests.priced_payload
    draft = delivery.LocalDeliveryTests.draft
    quote = delivery.LocalDeliveryTests.quote
    quote_url = delivery.LocalDeliveryTests.quote_url
    orders_url = delivery.LocalDeliveryTests.orders_url
    place = delivery.LocalDeliveryTests.place
    paid_provider_data = payment.PaymentFulfillmentDatabaseTests.paid_provider_data
    mark_verified_payment = payment.PaymentFulfillmentDatabaseTests.mark_verified_payment
    configured = refunds.Phase6CRefundTests.configured
    refund = refunds.Phase6CRefundTests.refund
    query_refund = refunds.Phase6CRefundTests.query_refund
    mchid = refunds.Phase6CRefundTests.mchid

    consumer = "/api/v1/consumer"
    merchant = "/api/v1/merchant"
    platform = "/api/v1/platform"

    def setUp(self):
        delivery.LocalDeliveryTests.setUp(self)
        with SessionLocal() as db:
            admin = User(nickname="平台测试审核员", is_platform_admin=True)
            stranger = User(nickname="另一个商家")
            db.add_all([admin, stranger])
            db.flush()
            other_merchant = Merchant(
                owner_user_id=stranger.id,
                business_name="测试外部店铺",
                status="approved",
                qualification_status="approved",
            )
            db.add(other_merchant)
            db.flush()
            token, _ = create_platform_access_token(admin.id)
            foreign, _ = create_access_token(stranger.id, other_merchant.id)
            self.admin_headers = {"Authorization": "Bearer " + token}
            self.foreign_merchant = {"Authorization": "Bearer " + foreign}
            db.commit()


# Backward-compatible alias for existing DB test classes
AffiliateDatabaseTests = StorefrontDatabaseFixtures

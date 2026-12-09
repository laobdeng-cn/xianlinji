"""Commerce-integrated tests for single-level attribution and verified commissions."""

import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select

import test_local_delivery_db as delivery
import test_phase6b_db as payment
import test_phase6c_db as refunds

from app.core.security import create_access_token, create_platform_access_token
from app.db.session import SessionLocal
from app.models.affiliate import AffiliateAttribution
from app.models.merchant import Merchant
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.user import User
from app.services.affiliate import utc_now, visit_token
from app.services.payment_flow import apply_verified_payment


@unittest.skipUnless(os.environ.get("XIANLINJI_RUN_DB_TESTS") == "1", "Requires isolated PostgreSQL")
class AffiliateDatabaseTests(unittest.TestCase):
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

    consumer = "/api/v1/consumer/affiliate"
    merchant = "/api/v1/merchant/affiliate"
    platform = "/api/v1/platform/affiliate"

    def setUp(self):
        delivery.LocalDeliveryTests.setUp(self)
        with SessionLocal() as db:
            admin = User(nickname="分销测试审核员", is_platform_admin=True)
            stranger = User(nickname="另一个商家")
            db.add_all([admin, stranger])
            db.flush()
            other_merchant = Merchant(owner_user_id=stranger.id, business_name="测试外部店铺",
                                      status="approved", qualification_status="approved")
            db.add(other_merchant)
            db.flush()
            token, _ = create_platform_access_token(admin.id)
            foreign, _ = create_access_token(stranger.id, other_merchant.id)
            self.admin_headers = {"Authorization": "Bearer " + token}
            self.foreign_merchant = {"Authorization": "Bearer " + foreign}
            db.commit()

    def rate(self, product_id, bps=1000, headers=None):
        return self.client.put(f"{self.merchant}/products/{product_id}", json={"rate_bps": bps},
                               headers=headers or self.merchant_headers)

    def apply(self, headers=None):
        return self.client.post(self.consumer + "/profile", headers=headers or self.other_headers)

    def approve(self, user_id=None, status="approved", headers=None):
        return self.client.put(f"{self.platform}/profiles/{user_id or self.other_id}",
                               json={"status": status, "note": "测试审核决定"},
                               headers=headers or self.admin_headers)

    def link(self, product_id, headers=None):
        return self.client.post(f"{self.consumer}/products/{product_id}/link", headers=headers or self.other_headers)

    def visit(self, product_id, code):
        response = self.client.post("/api/v1/affiliate/visit", json={"product_id": str(product_id), "ref": code})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["token"]

    def ready(self, product_id, rate=1000):
        self.assertEqual(self.rate(product_id, rate).status_code, 200)
        self.assertEqual(self.apply().status_code, 200)
        self.assertEqual(self.approve().status_code, 200)
        response = self.link(product_id)
        self.assertEqual(response.status_code, 200, response.text)
        code = response.json()["ref"]
        token = self.visit(product_id, code)
        self.assertTrue(token)
        return code, token

    def ledger(self, base=None, headers=None):
        response = self.client.get((base or self.consumer) + "/ledger", headers=headers or self.other_headers)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def located_order(self, payload, tokens):
        response = self.place({**payload, "promotion_tokens": tokens})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def attribution_count(self, order_id):
        with SessionLocal() as db:
            return db.scalar(select(func.count()).select_from(AffiliateAttribution)
                             .join(OrderItem, OrderItem.id == AffiliateAttribution.order_item_id)
                             .join(MerchantOrder, MerchantOrder.id == OrderItem.merchant_order_id)
                             .where(MerchantOrder.consumer_order_id == UUID(order_id)))

    def confirm_refund(self, order, child_id, refund_amount, total_amount):
        case = self.client.post(f"/api/v1/consumer/merchant-orders/{child_id}/after-sale",
                                json={"reason": "商品已损坏申请售后退款"}, headers=self.headers)
        self.assertEqual(case.status_code, 201, case.text)
        ticket = case.json()["id"]
        review = self.client.post(f"/api/v1/merchant/after-sales/{ticket}/review",
                                  json={"decision": "approved", "note": "核实后同意整单退款"},
                                  headers=self.merchant_headers)
        self.assertEqual(review.status_code, 200, review.text)
        with SessionLocal() as db:
            parent = db.get(ConsumerOrder, UUID(order["id"]))
            self.transaction, self.order_number = parent.wx_transaction_id, parent.id.hex
        self.refund_cents, self.total_cents = refund_amount, total_amount
        url = f"/api/v1/platform/refunds/{ticket}"
        settings_patch, gateway_patch = self.configured()
        prior = self.ledger()
        with settings_patch, gateway_patch:
            response = self.client.post(url + "/submit", headers=self.admin_headers)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(self.ledger(), prior)
            gateway = refunds.FakeRefundGateway
            previous_status = gateway.status
            gateway.status = "SUCCESS"
            try:
                for _ in range(2):
                    result = self.client.post(url + "/recheck", headers=self.admin_headers)
                    self.assertEqual(result.status_code, 200, result.text)
            finally:
                gateway.status = previous_status

    def test_application_scoped_rates_and_concurrent_link_creation(self):
        product = self.products[0]
        self.assertEqual(self.link(product).status_code, 403)
        self.assertEqual(self.rate(product, 1000, self.foreign_merchant).status_code, 404)
        self.assertEqual(self.rate(product, 10001).status_code, 422)
        self.assertEqual(self.rate(product, 800).status_code, 200)
        self.assertEqual(self.apply().json()["status"], "pending")
        self.assertEqual(self.apply().json()["status"], "pending")
        self.assertEqual(self.approve(headers=self.merchant_headers).status_code, 401)
        self.assertEqual(self.approve(status="disabled").status_code, 409)
        self.assertEqual(self.approve().json()["status"], "approved")
        self.assertEqual(self.approve(status="rejected").status_code, 409)
        approved = self.client.get(self.platform + "/profiles?status=approved", headers=self.admin_headers)
        self.assertTrue(any(row["user_id"] == str(self.other_id) for row in approved.json()["items"]))

        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(self.link, [product, product]))
        self.assertEqual([result.status_code for result in replies], [200, 200])
        self.assertEqual(replies[0].json(), replies[1].json())
        ref = replies[0].json()["ref"]
        listing = self.client.get(self.consumer + "/products?limit=100", headers=self.other_headers)
        self.assertEqual(listing.status_code, 200, listing.text)
        self.assertTrue(any(row["product_id"] == str(product) and row["ref"] == ref
                            for row in listing.json()["items"]))
        full = self.client.get(self.merchant + "/products", headers=self.merchant_headers)
        self.assertEqual(full.status_code, 200, full.text)
        self.assertEqual({row["rate_bps"] for row in full.json()["items"]}, {0, 800})
        self.assertEqual(self.client.get(self.merchant + "/products", headers=self.foreign_merchant).json()["total"], 0)

    def test_delivery_fee_excluded_and_original_rate_survives_paid_retry(self):
        product = self.products[0]
        _, token = self.ready(product, 1250)
        slot = self.enable_delivery()
        payload = self.priced_payload(slot)
        order = self.located_order(payload, {str(product): token})
        self.assertEqual(order["total_amount"], "31.50")
        self.assertEqual(self.attribution_count(order["id"]), 1)
        self.assertEqual(self.ledger()["total"], 0)
        self.assertEqual(self.rate(product, 3000).status_code, 200)
        self.assertEqual(self.approve(status="disabled").status_code, 200)
        self.assertEqual(self.mark_verified_payment(order["id"], 3150), "applied")
        with SessionLocal() as db, db.begin():
            saved = db.scalar(select(ConsumerOrder).where(ConsumerOrder.id == UUID(order["id"])).with_for_update())
            evidence = self.paid_provider_data(order["id"], 3150)
            evidence["transaction_id"] = saved.wx_transaction_id
            self.assertEqual(apply_verified_payment(db, saved, evidence, merchant_id="CI_MCH", appid="CI_APP"), "duplicate")
        ledger = self.ledger()
        self.assertEqual(ledger["pending_amount"], "3.12")
        self.assertEqual(ledger["total"], 1)
        self.assertNotIn("merchant_order_id", ledger["items"][0])
        self.assertEqual(self.ledger(headers=self.headers)["total"], 0)
        self.assertEqual(self.ledger(self.merchant, self.foreign_merchant)["total"], 0)
        self.assertEqual(self.ledger(self.merchant, self.merchant_headers)["pending_amount"], "3.12")

    def test_verified_refund_reverses_only_one_store_once(self):
        first, second = self.products
        _, a = self.ready(first)
        _, b = self.ready(second)
        payload = self.payload([{"product_id": str(item), "quantity": 1} for item in self.products])
        order = self.located_order(payload, {str(first): a, str(second): b})
        self.assertEqual(self.mark_verified_payment(order["id"], 3240), "applied")
        self.assertEqual(self.ledger()["pending_amount"], "3.24")
        child = next(row for row in order["stores"] if row["store_id"] == str(self.stores[0]))
        self.confirm_refund(order, child["id"], 1250, 3240)
        ledger = self.ledger()
        self.assertEqual(ledger["pending_amount"], "1.99")
        self.assertEqual(ledger["total"], 3)
        [reversal] = [row for row in ledger["items"] if row["kind"] == "reversed"]
        self.assertEqual((reversal["product_name"], reversal["amount"]), ("白菜", "-1.25"))

    def test_invalid_expired_wrong_product_or_disabled_visits_do_not_block_checkout(self):
        first, second = self.products
        code, valid = self.ready(first)
        self.assertIsNone(self.visit(second, code))
        stale = visit_token(first, UUID(code), utc_now() - timedelta(seconds=1))
        for key, token in ((first, stale), (first, "fake-token"), (second, valid)):
            payload = self.payload([{"product_id": str(key), "quantity": 1}])
            order = self.located_order(payload, {str(key): token})
            self.assertEqual(self.attribution_count(order["id"]), 0)
        self.assertEqual(self.rate(first, 0).status_code, 200)
        self.assertIsNone(self.visit(first, code))
        order = self.located_order(self.payload(), {str(first): valid})
        self.assertEqual(self.attribution_count(order["id"]), 0)

    def test_self_referral_is_ignored_and_cancelled_order_never_accrues(self):
        product = self.products[0]
        self.assertEqual(self.rate(product).status_code, 200)
        self.apply(self.headers)
        self.approve(self.user_id)
        link = self.link(product, self.headers).json()["ref"]
        own_token = self.visit(product, link)
        payload = self.payload()
        order = self.located_order(payload, {str(product): own_token})
        self.assertEqual(self.attribution_count(order["id"]), 0)
        self.assertEqual(self.mark_verified_payment(order["id"]), "applied")
        self.assertEqual(self.ledger(headers=self.headers)["total"], 0)

        _, token = self.ready(product)
        payload = self.payload()
        cancelled = self.located_order(payload, {str(product): token})
        self.assertEqual(self.attribution_count(cancelled["id"]), 1)
        replay = self.located_order(payload, {str(product): "a-replacement-token"})
        self.assertEqual(replay["id"], cancelled["id"])
        response = self.client.post(f"{self.orders_url}/{cancelled['id']}/cancel", headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.mark_verified_payment(cancelled["id"]), "exception")
        self.assertEqual(self.ledger()["total"], 0)

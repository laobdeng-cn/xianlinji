"""Exercise the shipping queue and scope guards on disposable PostgreSQL."""

import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event
from unittest.mock import patch
from uuid import UUID

import test_phase6b_db as payment_fixtures
import test_phase7_1_insights_db as analytics_fixtures
import test_local_delivery_db as delivery_fixtures

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models.order import ConsumerOrder
from app.models.user import User
from app.models.wechat_shipping import WechatShippingReport
from app.scripts.report_wechat_shipping import run_once
from app.services.shipping_reports import utc_now
from app.services.wechat_open_shipping import WechatShippingError


class Gateway:
    def __init__(self, order_id, transaction_id, openid):
        self.remote = {"transaction_id": transaction_id, "merchant_trade_no": UUID(order_id).hex,
                       "openid": openid, "order_state": 1}
        self.uploads = []
        self.lookups = 0
        self.timeout_after_upload = False

    def providers(self):
        return {"SF": "顺丰速运", "ZTO": "中通快递"}

    def get_order(self, transaction_id):
        self.lookups += 1
        if transaction_id != self.remote["transaction_id"]:
            raise AssertionError("queried incorrect transaction")
        return self.remote

    def upload(self, payload):
        self.uploads.append(payload)
        self.remote.update(order_state=2, shipping={
            "finish_shipping": True, "logistics_type": payload["logistics_type"],
            "delivery_mode": payload["delivery_mode"], "shipping_list": payload["shipping_list"],
        })
        if self.timeout_after_upload:
            raise WechatShippingError("transport_error", transient=True)


@unittest.skipUnless(os.environ.get("XIANLINJI_RUN_DB_TESTS") == "1", "Requires isolated PostgreSQL")
class WechatShippingTests(unittest.TestCase):
    payload = delivery_fixtures.LocalDeliveryTests.payload
    stock = delivery_fixtures.LocalDeliveryTests.stock
    enable_delivery = delivery_fixtures.LocalDeliveryTests.enable_delivery
    save_rule = delivery_fixtures.LocalDeliveryTests.save_rule
    add_slot = delivery_fixtures.LocalDeliveryTests.add_slot
    priced_payload = delivery_fixtures.LocalDeliveryTests.priced_payload
    draft = delivery_fixtures.LocalDeliveryTests.draft
    quote = delivery_fixtures.LocalDeliveryTests.quote
    quote_url = delivery_fixtures.LocalDeliveryTests.quote_url
    orders_url = delivery_fixtures.LocalDeliveryTests.orders_url
    place = delivery_fixtures.LocalDeliveryTests.place
    paid_provider_data = payment_fixtures.PaymentFulfillmentDatabaseTests.paid_provider_data
    mark_verified_payment = payment_fixtures.PaymentFulfillmentDatabaseTests.mark_verified_payment
    admin = analytics_fixtures.PlatformDetailedAnalyticsTests.admin

    def setUp(self):
        delivery_fixtures.LocalDeliveryTests.setUp(self)
        settings = get_settings()
        before = settings.wechat_shipping_enabled
        settings.wechat_shipping_enabled = True
        self.addCleanup(setattr, settings, "wechat_shipping_enabled", before)
        self.openid = "synthetic-app-openid-" + self.user_id.hex
        with SessionLocal() as db:
            db.get(User, self.user_id).wechat_openid = self.openid
            db.commit()
        provider = Gateway("00000000-0000-0000-0000-000000000000", "", self.openid)
        for module in ("merchant_orders", "wechat_shipping"):
            patcher = patch(f"app.api.v1.routes.{module}.wechat_shipping_client", return_value=provider)
            patcher.start()
            self.addCleanup(patcher.stop)

    def create(self, *, multistore=False, local=False):
        if local:
            body = self.priced_payload(self.enable_delivery())
        elif multistore:
            body = self.payload([{"product_id": str(product), "quantity": 1} for product in self.products])
        else:
            body = self.payload()
        response = self.place(body)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def verify_payment(self, order, cents):
        self.assertEqual(self.mark_verified_payment(order["id"], amount=cents), "applied")
        with SessionLocal() as db:
            tx = db.get(ConsumerOrder, UUID(order["id"])).wx_transaction_id
        return Gateway(order["id"], tx, self.openid)

    def ship(self, child, tracking="SF-12345678", code="SF"):
        path = f"/api/v1/merchant/orders/{child['id']}/ship"
        data = {"carrier": "顺丰速运", "tracking_number": tracking, "shipping_provider_code": code}
        if code is None:
            data = {"carrier": "商家配送"}
        return self.client.post(path, headers=self.merchant_headers, json=data)

    def report(self, order):
        with SessionLocal() as db:
            return db.get(WechatShippingReport, UUID(order["id"]))

    def run_report(self, order, gateway):
        return run_once(target_order_id=UUID(order["id"]), gateway=gateway)

    def make_due(self, order):
        with SessionLocal() as db:
            db.get(WechatShippingReport, UUID(order["id"])).available_at = utc_now() - timedelta(seconds=1)
            db.commit()

    def test_two_express_stores_wait_for_last_dispatch_and_send_one_split_report(self):
        order = self.create(multistore=True)
        first, second = order["stores"]
        self.assertEqual(self.ship(first).status_code, 409)
        gateway = self.verify_payment(order, 3240)
        self.assertEqual(self.ship(first, code="UNSUPPORTED").status_code, 422)
        shipped = self.ship(first)
        self.assertEqual(shipped.status_code, 200, shipped.text)
        self.assertEqual(shipped.json()["wechat_shipping"]["status"], "waiting")
        self.assertIsNone(self.report(order))
        final = self.ship(second, tracking="ZTO-222222", code="ZTO")
        self.assertEqual(final.status_code, 200, final.text)
        self.assertEqual(final.json()["wechat_shipping"]["status"], "queued")
        self.assertEqual(self.ship(second, tracking="ZTO-222222", code="ZTO").status_code, 200)
        self.assertEqual(self.run_report(order, gateway), {"synced": 1})
        self.assertEqual(self.run_report(order, gateway), {})
        [upload] = gateway.uploads
        self.assertEqual(upload["delivery_mode"], 2)
        self.assertTrue(upload["is_all_delivered"])
        self.assertEqual(upload["logistics_type"], 1)
        boxes = {box["express_company"]: box for box in upload["shipping_list"]}
        self.assertEqual(boxes["SF"]["contact"], {"receiver_contact": "****0000"})
        self.assertEqual(boxes["ZTO"]["tracking_no"], "ZTO-222222")
        listing = self.client.get("/api/v1/platform/wechat-shipping", headers=self.admin())
        self.assertEqual(listing.status_code, 200, listing.text)
        row = next(item for item in listing.json()["items"] if item["order_id"] == order["id"])
        self.assertEqual(row["status"], "synced")
        self.assertNotIn("transaction_id", row)
        self.assertNotIn("openid", row)

    def test_single_local_dispatch_and_timeout_are_reconciled_without_second_upload(self):
        order = self.create(local=True)
        gateway = self.verify_payment(order, 3150)
        gateway.timeout_after_upload = True
        self.assertEqual(self.ship(order["stores"][0]).status_code, 422)
        shipped = self.ship(order["stores"][0], code=None)
        self.assertEqual(shipped.status_code, 200, shipped.text)
        self.assertEqual(self.run_report(order, gateway), {"retry_wait": 1})
        self.assertIsNotNone(self.report(order).submitted_at)
        self.make_due(order)
        self.assertEqual(self.run_report(order, gateway), {"synced": 1})
        self.assertEqual(gateway.lookups, 2)
        [upload] = gateway.uploads
        self.assertEqual(upload["logistics_type"], 2)
        self.assertEqual(upload["delivery_mode"], 1)
        self.assertEqual(upload["shipping_list"], [{"item_desc": "白菜×2"}])

    def test_one_worker_claims_and_existing_remote_waybill_is_not_overwritten(self):
        order = self.create()
        gateway = self.verify_payment(order, 2500)
        self.assertEqual(self.ship(order["stores"][0]).status_code, 200)
        gateway.remote.update(order_state=2, shipping={
            "finish_shipping": True, "delivery_mode": 1, "logistics_type": 1,
            "shipping_list": [{"tracking_no": "someone-else", "express_company": "SF"}],
        })
        started = Event()
        release = Event()
        read_order = gateway.get_order

        def block_read(transaction_id):
            started.set()
            if not release.wait(10):
                raise AssertionError("test did not release claim")
            return read_order(transaction_id)

        gateway.get_order = block_read
        with ThreadPoolExecutor(max_workers=2) as workers:
            result = workers.submit(self.run_report, order, gateway)
            try:
                self.assertTrue(started.wait(10))
                self.assertEqual(workers.submit(self.run_report, order, gateway).result(timeout=10), {})
            finally:
                release.set()
            self.assertEqual(result.result(timeout=10), {"needs_review": 1})
        self.assertEqual(gateway.uploads, [])
        self.assertEqual(self.report(order).last_code, "remote_shipping_differs")
        base = "/api/v1/platform/wechat-shipping"
        self.assertEqual(self.client.get(base, headers=self.merchant_headers).status_code, 401)
        url = base + "/" + order["id"] + "/recheck"
        self.assertEqual(self.client.post(url, headers=self.merchant_headers).status_code, 401)
        response = self.client.post(url, headers=self.admin())
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.report(order).rechecked_by, self.other_id)
        self.assertEqual(self.run_report(order, gateway), {"needs_review": 1})
        self.assertEqual(gateway.uploads, [])

    def test_checkout_blocks_mixed_shipping_before_creating_payment_order(self):
        self.enable_delivery()
        payload = self.payload([{"product_id": str(product), "quantity": 1} for product in self.products])
        quoted = self.quote(payload)
        self.assertEqual(quoted.status_code, 422, quoted.text)
        self.assertIn("单独结算", quoted.json()["detail"])
        self.assertEqual(self.place(payload).status_code, 422)
        self.assertEqual(self.stock(self.products[0]), 5)
        self.assertEqual(self.stock(self.products[1]), 3)

    def test_historical_mixed_cart_cannot_initiate_payment_after_sync_turned_on(self):
        self.enable_delivery()
        payload = self.payload([{"product_id": str(product), "quantity": 1} for product in self.products])
        slot = self.client.get(self.rule_url, headers=self.merchant_headers).json()["slots"][0]["id"]
        get_settings().wechat_shipping_enabled = False
        created = self.place(self.priced_payload(slot, payload))
        self.assertEqual(created.status_code, 201, created.text)
        order_id = created.json()["id"]
        get_settings().wechat_shipping_enabled = True
        with patch("app.api.v1.routes.payments.WechatPay") as pay:
            res = self.client.post(f"{self.orders_url}/{order_id}/wechat-prepay", headers=self.headers)
            self.assertEqual(res.status_code, 422, res.text)
            pay.return_value.prepay.assert_not_called()
        with SessionLocal() as db:
            self.assertIsNone(db.get(ConsumerOrder, UUID(order_id)).payment_initiated_at)

    def test_worker_paused_preserves_pending_reports(self):
        order = self.create()
        gateway = self.verify_payment(order, 2500)
        self.assertEqual(self.ship(order["stores"][0]).status_code, 200)
        get_settings().wechat_shipping_enabled = False
        self.assertEqual(self.run_report(order, gateway), {})
        self.assertEqual(gateway.lookups, 0)
        self.assertEqual(self.report(order).status, "queued")

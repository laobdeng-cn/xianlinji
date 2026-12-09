"""Checkout and fulfillment regression coverage with real PostgreSQL transactions."""

import os
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from threading import Barrier

import test_phase6_db as checkout_fixtures
import test_phase6b_db as payment_fixtures
import test_phase7_1_insights_db as analytics_fixtures

from app.core.security import create_access_token
from app.db.session import SessionLocal
from app.models.consumer_address import ConsumerAddress
from app.models.merchant import Merchant
from app.models.order import ConsumerOrder
from app.models.product import Product
from app.scripts.expire_orders import run_once
from app.services.delivery import sign_quote


@unittest.skipUnless(os.environ.get("XIANLINJI_RUN_DB_TESTS") == "1", "Requires isolated PostgreSQL")
class LocalDeliveryTests(unittest.TestCase):
    payload = checkout_fixtures.OrderDatabaseTests.payload
    stock = checkout_fixtures.OrderDatabaseTests.stock
    mark_verified_payment = payment_fixtures.PaymentFulfillmentDatabaseTests.mark_verified_payment
    paid_provider_data = payment_fixtures.PaymentFulfillmentDatabaseTests.paid_provider_data
    admin = analytics_fixtures.PlatformDetailedAnalyticsTests.admin
    fixture_date = analytics_fixtures.PlatformDetailedAnalyticsTests.fixture_date
    insights = analytics_fixtures.PlatformDetailedAnalyticsTests.insights
    orders_url = "/api/v1/consumer/orders"
    quote_url = "/api/v1/consumer/checkout/quote"

    def setUp(self):
        checkout_fixtures.OrderDatabaseTests.setUp(self)
        token, _ = create_access_token(self.owner_id, self.merchant_id)
        self.merchant_headers = {"Authorization": "Bearer " + token}
        self.rule_url = f"/api/v1/merchant/stores/{self.stores[0]}/delivery"
        self.rule = {"enabled": True, "province": "重庆市", "city": "重庆市", "districts": ["渝北区"], "fee": "6.50"}
        self.start = datetime.now(timezone.utc) + timedelta(days=1)
        self.end = self.start + timedelta(hours=2)

    def save_rule(self, **changes):
        return self.client.put(self.rule_url, json={**self.rule, **changes}, headers=self.merchant_headers)

    def add_slot(self, capacity=1):
        return self.client.post(self.rule_url + "/slots", json={
            "starts_at": self.start.isoformat(), "ends_at": self.end.isoformat(), "capacity": capacity,
        }, headers=self.merchant_headers)

    def enable_delivery(self, capacity=1):
        response = self.save_rule()
        self.assertEqual(response.status_code, 200, response.text)
        response = self.add_slot(capacity)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["id"]

    def draft(self, payload):
        return {key: value for key, value in payload.items() if key != "client_request_id"}

    def quote(self, payload, headers=None):
        return self.client.post(self.quote_url, json=self.draft(payload), headers=headers or self.headers)

    def priced_payload(self, slot_id, payload=None, headers=None):
        payload = {**(payload or self.payload()), "delivery_slots": {str(self.stores[0]): slot_id}}
        response = self.quote(payload, headers)
        self.assertEqual(response.status_code, 200, response.text)
        payload["quote_token"] = response.json()["quote_token"]
        self.assertTrue(payload["quote_token"])
        return payload

    def place(self, payload, headers=None):
        return self.client.post(self.orders_url, json=payload, headers=headers or self.headers)

    def available(self):
        response = self.quote(self.payload())
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["stores"][0]["slots"]

    def test_read_only_quote_and_mixed_store_totals(self):
        slot = self.enable_delivery()
        payload = self.payload([
            {"product_id": str(self.products[0]), "quantity": 2},
            {"product_id": str(self.products[1]), "quantity": 1},
        ])
        initial = self.quote(payload)
        self.assertEqual(initial.status_code, 200, initial.text)
        self.assertIsNone(initial.json()["quote_token"])
        self.assertEqual(self.stock(self.products[0]), 5)
        self.assertEqual(self.place(payload).status_code, 409)
        selected = self.priced_payload(slot, payload)
        token = selected["quote_token"]
        selected["quote_token"] = sign_quote(self.user_id, "expired", datetime.now(timezone.utc) - timedelta(seconds=1))
        expired = self.place(selected)
        self.assertEqual(expired.status_code, 409)
        self.assertEqual(expired.json()["checkout"]["code"], "quote_expired")
        selected["quote_token"] = token
        order = self.place(selected)
        self.assertEqual(order.status_code, 201, order.text)
        body = order.json()
        self.assertEqual(body["total_amount"], "51.40")
        children = {child["store_id"]: child for child in body["stores"]}
        self.assertEqual(children[str(self.stores[0])]["subtotal_amount"], "25.00")
        self.assertEqual(children[str(self.stores[0])]["delivery_fee"], "6.50")
        self.assertEqual(children[str(self.stores[0])]["delivery_slot"]["id"], slot)
        self.assertEqual(children[str(self.stores[1])]["delivery_fee"], "0.00")
        self.assertIsNone(children[str(self.stores[1])]["delivery_slot"])
        self.assertEqual(self.stock(self.products[0]), 3)
        selected["quote_token"] = "invalid-or-expired"
        self.assertEqual(self.place(selected).json()["id"], body["id"])

    def test_reject_missing_quote_and_price_changes_even_at_same_total(self):
        slot = self.enable_delivery()
        payload = self.priced_payload(slot)
        self.assertEqual(self.place({key: value for key, value in payload.items() if key != "quote_token"}).status_code, 409)
        with SessionLocal() as db:
            db.get(Product, self.products[0]).price = Decimal("13.50")
            db.commit()
        self.assertEqual(self.save_rule(fee="4.50").status_code, 200)
        response = self.place(payload)
        self.assertEqual(response.status_code, 409, response.text)
        self.assertIn("已变更", response.json()["detail"])
        self.assertEqual(self.stock(self.products[0]), 5)

    def test_region_pausing_and_slot_ownership(self):
        slot = self.enable_delivery()
        self.assertEqual(self.add_slot().status_code, 409)
        with SessionLocal() as db:
            other_merchant = Merchant(owner_user_id=self.other_id, business_name="另一个农场",
                                      status="approved", qualification_status="approved")
            db.add(other_merchant)
            db.commit()
            token, _ = create_access_token(self.other_id, other_merchant.id)
        wrong_shop = {"Authorization": "Bearer " + token}
        self.assertEqual(self.client.get(self.rule_url, headers=wrong_shop).status_code, 404)
        self.assertEqual(self.client.put(self.rule_url, json=self.rule, headers=wrong_shop).status_code, 404)
        self.assertEqual(self.client.patch(self.rule_url + "/slots/" + slot, json={"enabled": False},
                                          headers=wrong_shop).status_code, 404)
        self.assertEqual(self.save_rule(districts=["江北区"]).status_code, 200)
        self.assertEqual(self.quote(self.payload()).status_code, 422)
        self.assertEqual(self.save_rule(enabled=False).status_code, 200)
        self.assertEqual(self.quote(self.payload()).status_code, 409)
        self.assertEqual(self.save_rule().status_code, 200)
        self.assertEqual(self.client.patch(self.rule_url + "/slots/" + slot, json={"enabled": False},
                                          headers=self.merchant_headers).status_code, 200)
        self.assertEqual(self.available(), [])

    def test_public_market_region_agrees_with_checkout_and_updates_on_unlisting(self):
        self.enable_delivery()
        marker = uuid.uuid4().hex[:10]
        with SessionLocal() as db:
            for product_id in self.products:
                db.get(Product, product_id).name = "地区回归" + marker
            db.commit()
        region = {"province": self.rule["province"], "city": self.rule["city"], "banner_title": "地区运营横幅"}
        for code, district in (("500112", "渝北区"), ("500105", "江北区")):
            saved = self.client.put(f"/api/v1/platform/market-regions/{code}", headers=self.admin(), json={**region, "district": district})
            self.assertEqual(saved.status_code, 200, saved.text)
        home = self.client.get("/api/v1/catalog/regional-home", params={"region_code": "500112"})
        self.assertEqual(home.json()["content"]["banner_title"], "地区运营横幅")

        def search(code, **extra):
            reply = self.client.get("/api/v1/catalog/search", params={"kind": "product", "q": marker, "region_code": code, **extra})
            self.assertEqual(reply.status_code, 200, reply.text)
            return reply.json()

        first = search("500112", sort="price_asc", limit=1)
        second = search("500112", sort="price_asc", limit=1, offset=first["next"])
        self.assertEqual([first["items"][0]["id"], second["items"][0]["id"]], list(map(str, self.products)))
        self.assertEqual([item["id"] for item in search("500105")["items"]], [str(self.products[1])])
        # Browse results do not alter checkout; it still uses the selected shipping address in 渝北.
        self.assertEqual(self.quote(self.payload()).status_code, 200)
        with SessionLocal() as db:
            db.get(Product, self.products[0]).status = "off_sale"
            db.commit()
        self.assertEqual([item["id"] for item in search("500112")["items"]], [str(self.products[1])])

    def test_quote_returns_shop_specific_recovery_without_allowing_checkout(self):
        first_slot = self.enable_delivery()
        self.start += timedelta(hours=3)
        self.end += timedelta(hours=3)
        alternative = self.add_slot()
        self.assertEqual(alternative.status_code, 201, alternative.text)
        payload = self.payload([
            {"product_id": str(self.products[0]), "quantity": 1},
            {"product_id": str(self.products[1]), "quantity": 1},
        ])
        selected = self.priced_payload(first_slot, payload)
        url = self.quote_url + "?include_delivery_issues=true"

        def quote_details(draft):
            response = self.client.post(url, json=self.draft(draft), headers=self.headers)
            self.assertEqual(response.status_code, 200, response.text)
            body = response.json()
            return body, {row["store_id"]: row for row in body["stores"]}

        self.assertEqual(self.save_rule(districts=["江北区"]).status_code, 200)
        body, shops = quote_details(payload)
        local, other = (shops[str(store)] for store in self.stores[:2])
        self.assertEqual(local["delivery_issue"], "address_out_of_range")
        self.assertEqual(local["slots"], [])
        self.assertIsNone(other["delivery_issue"])
        self.assertIsNone(body["total_amount"])
        self.assertIsNone(body["quote_token"])
        out_of_range = self.place(selected)
        self.assertEqual(out_of_range.status_code, 422)
        self.assertEqual(out_of_range.json()["checkout"], {"code": "address_out_of_range", "store_id": str(self.stores[0])})

        self.assertEqual(self.save_rule().status_code, 200)
        self.assertEqual(self.client.patch(self.rule_url + "/slots/" + first_slot, json={"enabled": False},
                                          headers=self.merchant_headers).status_code, 200)
        selection = {"delivery_slots": selected["delivery_slots"]}
        body, shops = quote_details({**payload, **selection})
        local = shops[str(self.stores[0])]
        self.assertEqual(local["delivery_issue"], "slot_unavailable")
        self.assertEqual(local["selected_slot_id"], None)
        self.assertEqual([slot["id"] for slot in local["slots"]], [alternative.json()["id"]])
        self.assertEqual(local["lines"][0]["product_id"], str(self.products[0]))
        self.assertIsNone(body["quote_token"])
        unavailable = self.place(selected)
        self.assertEqual(unavailable.status_code, 409)
        self.assertEqual(unavailable.json()["checkout"], {"code": "slot_unavailable", "store_id": str(self.stores[0])})

        replacement = {str(self.stores[0]): alternative.json()["id"]}
        body, shops = quote_details({**payload, "delivery_slots": replacement})
        self.assertIsNone(shops[str(self.stores[0])]["delivery_issue"])
        self.assertTrue(body["quote_token"])

    def test_concurrent_different_products_compete_for_last_slot(self):
        slot = self.enable_delivery()
        with SessionLocal() as db:
            original = db.get(Product, self.products[0])
            second = Product(store_id=original.store_id, category_id=original.category_id, sku=original.sku + "-2",
                             name="测试番茄", unit="500g", price=Decimal("10.00"), stock_quantity=5,
                             status="on_sale", review_status="approved")
            first_address = db.get(ConsumerAddress, self.address_id)
            second_address = ConsumerAddress(user_id=self.other_id, recipient_name="第二位买家",
                recipient_phone="13800000001", province=first_address.province, city=first_address.city,
                district=first_address.district, detail="测试另一街道100号", is_default=True)
            db.add_all([second, second_address])
            db.commit()
            second_id = second.id
            other = self.payload([{"product_id": str(second_id), "quantity": 2}])
            other["address_id"] = str(second_address.id)
        first = self.priced_payload(slot)
        second = self.priced_payload(slot, other, self.other_headers)
        barrier = Barrier(2)

        def compete(payload, headers):
            barrier.wait(timeout=10)
            return self.place(payload, headers)

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = [executor.submit(compete, first, self.headers), executor.submit(compete, second, self.other_headers)]
            statuses = sorted(result.result(timeout=15).status_code for result in results)
        self.assertEqual(statuses, [201, 409])
        self.assertEqual(sorted([self.stock(self.products[0]), self.stock(second_id)]), [3, 5])
        settings = self.client.get(self.rule_url, headers=self.merchant_headers).json()
        self.assertEqual(settings["slots"][0]["booked"], 1)

    def test_cancel_and_expiry_release_reservation(self):
        slot = self.enable_delivery()
        first = self.place(self.priced_payload(slot)).json()
        self.assertEqual(self.available(), [])
        cancelled = self.client.post(f"{self.orders_url}/{first['id']}/cancel", headers=self.headers)
        self.assertEqual(cancelled.status_code, 200, cancelled.text)
        self.assertEqual(self.available()[0]["id"], slot)
        second = self.place(self.priced_payload(slot)).json()
        order_id = uuid.UUID(second["id"])
        repeated_cancel = self.client.post(f"{self.orders_url}/{first['id']}/cancel", headers=self.headers)
        self.assertEqual(repeated_cancel.status_code, 200, repeated_cancel.text)
        self.assertEqual(self.available(), [])
        with SessionLocal() as db:
            db.get(ConsumerOrder, order_id).expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            db.commit()
        result = run_once(target_order_id=order_id)
        self.assertEqual((result["expired"], result["error"]), (1, 0))
        repeated_expiry = run_once(target_order_id=order_id)
        self.assertEqual((repeated_expiry["expired"], repeated_expiry["error"]), (0, 0))
        self.assertEqual(self.available()[0]["id"], slot)
        self.assertEqual(self.stock(self.products[0]), 5)

    def test_verified_local_delivery_and_refund_include_fee(self):
        slot = self.enable_delivery()
        result = self.place(self.priced_payload(slot))
        self.assertEqual(result.status_code, 201, result.text)
        order = result.json()
        child_id = order["stores"][0]["id"]
        ship_url = f"/api/v1/merchant/orders/{child_id}/ship"
        dispatch = {"carrier": "商家配送"}
        blocked = self.client.post(ship_url, json=dispatch, headers=self.merchant_headers)
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(self.mark_verified_payment(order["id"], amount=3150), "applied")
        shipped = self.client.post(ship_url, json=dispatch, headers=self.merchant_headers)
        self.assertEqual(shipped.status_code, 200, shipped.text)
        self.assertEqual(shipped.json()["shipping_carrier"], "商家配送")
        self.assertIsNone(shipped.json()["shipping_tracking"])
        self.assertEqual(len(self.client.post(ship_url, json=dispatch,
                                             headers=self.merchant_headers).json()["logistics"]), 1)
        received = self.client.post(f"/api/v1/consumer/merchant-orders/{child_id}/confirm-receipt", headers=self.headers)
        self.assertEqual(received.status_code, 200, received.text)
        self.assertEqual(received.json()["stores"][0]["status"], "completed")
        refund = self.client.post(f"/api/v1/consumer/merchant-orders/{child_id}/after-sale",
                                   json={"reason": "测试子订单全额售后金额"}, headers=self.headers)
        self.assertEqual(refund.status_code, 201, refund.text)
        self.assertEqual(Decimal(str(refund.json()["requested_amount"])), Decimal("31.50"))
        report_day = "2044-04-17"
        self.fixture_date(order["id"], datetime(2044, 4, 17, 5, tzinfo=timezone.utc))
        insights = self.insights(start=report_day, end=report_day, store=self.stores[0])
        self.assertEqual(insights.status_code, 200, insights.text)
        self.assertEqual(insights.json()["cash_flow"]["verified_gmv"], "31.50")
        overview = self.client.get("/api/v1/platform/analytics/overview",
                                   params={"start": report_day, "end": report_day}, headers=self.admin())
        self.assertEqual(overview.status_code, 200, overview.text)
        self.assertEqual(overview.json()["summary"]["verified_gmv"], "31.50")
        self.assertEqual(overview.json()["top_stores"][0]["gmv"], "31.50")
        self.assertEqual(overview.json()["top_products"][0]["gmv"], "25.00")

"""Phase 7 analytics contracts against CI's disposable PostgreSQL database.

Uses only synthetic CI orders. No real payment provider and no writes exposed
through the admin analytics API. Test rows are assigned remote future dates
to avoid contamination by other integration fixtures in the shared CI job.
"""
import os
import unittest
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import select

from app.core.security import create_access_token, create_platform_access_token
from app.db.session import SessionLocal
from app.models.order import ConsumerOrder
from app.models.product import Product
from app.models.refund import RefundRecord
from app.models.user import User
import test_phase6b_db as phase6b_fixtures


@unittest.skipUnless(os.environ.get("XIANLINJI_RUN_DB_TESTS") == "1",
                     "Disposable CI PostgreSQL required")
class PlatformAnalyticsDatabaseTests(unittest.TestCase):
    setUp = phase6b_fixtures.PaymentFulfillmentDatabaseTests.setUp
    payload = phase6b_fixtures.PaymentFulfillmentDatabaseTests.payload
    order = phase6b_fixtures.PaymentFulfillmentDatabaseTests.order
    mark_verified_payment = phase6b_fixtures.PaymentFulfillmentDatabaseTests.mark_verified_payment
    paid_provider_data = phase6b_fixtures.PaymentFulfillmentDatabaseTests.paid_provider_data

    def platform(self):
        with SessionLocal() as db:
            admin = db.get(User, self.other_id)
            admin.is_platform_admin = True
            db.commit()
        token, _ = create_platform_access_token(self.other_id)
        return {"Authorization": "Bearer " + token}

    def merchant(self):
        token, _ = create_access_token(self.owner_id, self.merchant_id)
        return {"Authorization": "Bearer " + token}

    def request(self, day, headers=None, threshold=10):
        q = f"/api/v1/platform/analytics/overview?start={day}&end={day}&low_stock_threshold={threshold}"
        return self.client.get(q, headers=headers or self.platform())

    def schedule(self, order_id, created, paid=None):
        with SessionLocal() as db:
            order = db.get(ConsumerOrder, uuid.UUID(order_id))
            order.created_at = created
            if paid is not None:
                order.paid_at = paid
            db.commit()

    def case(self, order):
        child = order["stores"][0]["id"]
        result = self.client.post(
            f"/api/v1/consumer/merchant-orders/{child}/after-sale",
            json={"reason": "订单商品严重破损，申请退款"}, headers=self.headers,
        )
        self.assertEqual(result.status_code, 201, result.text)
        ticket = result.json()
        approved = self.client.post(
            f"/api/v1/merchant/after-sales/{ticket['id']}/review",
            json={"decision": "approved", "note": "核实包装破损，同意退款"},
            headers=self.merchant(),
        )
        self.assertEqual(approved.status_code, 200, approved.text)
        return ticket

    def test_privilege_and_csv_read_only(self):
        self.assertEqual(self.client.get("/api/v1/platform/analytics/overview").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/platform/analytics/overview",
                                         headers=self.merchant()).status_code, 401)
        self.assertEqual(self.client.get("/api/v1/platform/analytics/overview",
                                         headers=self.headers).status_code, 401)
        self.assertEqual(self.client.get("/api/v1/platform/analytics/daily.csv",
                                         headers=self.merchant()).status_code, 401)
        admin = self.platform()
        result = self.request("2040-02-01", admin)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["window"]["timezone"], "Asia/Shanghai")
        csv = self.client.get("/api/v1/platform/analytics/daily.csv?start=2040-02-01&end=2040-02-01",
                              headers=admin)
        self.assertEqual(csv.status_code, 200)
        self.assertEqual(csv.content[:3], b"\xef\xbb\xbf")
        self.assertIn("text/csv", csv.headers["content-type"])
        self.assertIn("2040-02-01", csv.text)

    def test_only_verified_paid_and_refund_success_count(self):
        day = "2040-02-02"
        paid = self.order()
        unpaid = self.order()
        self.assertEqual(self.mark_verified_payment(paid["id"]), "applied")
        ticket = self.case(paid)
        when = datetime(2040, 2, 2, 5, 15, tzinfo=timezone.utc)
        self.schedule(paid["id"], when, when)
        self.schedule(unpaid["id"], when)
        with SessionLocal() as db:
            row = db.get(ConsumerOrder, uuid.UUID(paid["id"]))
            refund = RefundRecord(
                after_sale_request_id=uuid.UUID(ticket["id"]),
                consumer_order_id=row.id,
                out_refund_no="XLJ" + uuid.UUID(ticket["id"]).hex,
                original_transaction_id=row.wx_transaction_id,
                refund_cents=2500, total_cents=2500,
                state="processing", requested_at=when, created_at=when,
            )
            db.add(refund)
            db.commit()
            refund_id = refund.id
        response = self.request(day)
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["summary"]["created_orders"], 2)
        self.assertEqual(data["summary"]["paid_orders"], 1)
        self.assertEqual(data["lifecycle"]["pending_payment"], 1)
        self.assertEqual(data["summary"]["verified_gmv"], "25.00")
        self.assertEqual(data["summary"]["verified_refunds"], "0.00")
        self.assertEqual(data["summary"]["refund_success_count"], 0)
        self.assertEqual(data["summary"]["net_verified_flow"], "25.00")
        self.assertEqual(data["after_sales"]["approved_pending_refund"], 0)  # created in CI's actual 2026 date
        self.assertEqual(data["refund_cases"]["processing"], 1)
        with SessionLocal() as db:
            row = db.get(RefundRecord, refund_id)
            row.state = "succeeded"
            row.verified_at = when
            db.commit()
        settled = self.request(day).json()
        self.assertEqual(settled["summary"]["verified_refunds"], "25.00")
        self.assertEqual(settled["summary"]["refund_success_count"], 1)
        self.assertEqual(settled["summary"]["net_verified_flow"], "0.00")
        self.assertEqual(settled["daily"][0]["refund_count"], 1)
        self.assertEqual(settled["daily"][0]["refunds"], "25.00")
        self.assertEqual(settled["daily"][0]["gmv"], "25.00")

    def test_split_store_exact_values_rankings_and_low_stock(self):
        day = "2040-02-03"
        first = self.order()  # 2 x 12.50
        mixed_res = self.client.post(
            "/api/v1/consumer/orders",
            json=self.payload(items=[
                {"product_id": str(self.products[0]), "quantity": 1},
                {"product_id": str(self.products[1]), "quantity": 1},
            ]), headers=self.headers,
        )
        self.assertEqual(mixed_res.status_code, 201, mixed_res.text)
        mixed = mixed_res.json()
        self.assertEqual(self.mark_verified_payment(first["id"]), "applied")
        self.assertEqual(self.mark_verified_payment(mixed["id"], amount=3240), "applied")
        when = datetime(2040, 2, 3, 5, 15, tzinfo=timezone.utc)
        self.schedule(first["id"], when, when)
        self.schedule(mixed["id"], when, when)
        with SessionLocal() as db:
            product = db.get(Product, self.products[0])
            product.stock_quantity = 0
            db.commit()
        result = self.request(day, threshold=0)
        self.assertEqual(result.status_code, 200, result.text)
        data = result.json()
        self.assertEqual(data["summary"]["paid_orders"], 2)
        self.assertEqual(data["summary"]["verified_gmv"], "57.40")
        stores = {item["id"]: item for item in data["top_stores"]}
        self.assertEqual(stores[str(self.stores[0])]["gmv"], "37.50")
        self.assertEqual(stores[str(self.stores[0])]["paid_orders"], 2)
        self.assertEqual(stores[str(self.stores[1])]["gmv"], "19.90")
        products = {item["id"]: item for item in data["top_products"]}
        self.assertEqual(products[str(self.products[0])]["units"], 3)
        self.assertEqual(products[str(self.products[0])]["gmv"], "37.50")
        self.assertEqual(products[str(self.products[1])]["units"], 1)
        self.assertEqual(products[str(self.products[1])]["gmv"], "19.90")
        low = {row["id"]: row for row in data["inventory"]["items"]}
        self.assertEqual(low[str(self.products[0])]["stock"], 0)
        self.assertNotIn(str(self.products[1]), low)

    def test_shanghai_day_boundaries_and_invalid_queries(self):
        day = "2040-02-04"
        at_midnight = self.order()
        after_midnight = self.order()
        self.assertEqual(self.mark_verified_payment(at_midnight["id"]), "applied")
        self.assertEqual(self.mark_verified_payment(after_midnight["id"]), "applied")
        # Local +08:00 day starts at the previous UTC date's 16:00.
        start_utc = datetime(2040, 2, 3, 16, 0, tzinfo=timezone.utc)
        next_utc = datetime(2040, 2, 4, 16, 0, tzinfo=timezone.utc)
        self.schedule(at_midnight["id"], start_utc, start_utc)
        self.schedule(after_midnight["id"], next_utc, next_utc)
        data = self.request(day).json()
        self.assertEqual(data["summary"]["paid_orders"], 1)
        self.assertEqual(data["summary"]["verified_gmv"], "25.00")
        self.assertEqual(data["daily"][0]["date"], day)
        self.assertEqual(data["daily"][0]["gmv"], "25.00")
        bad_ranges = [
            "?start=2040-02-05&end=2040-02-04",
            "?start=2040-01-01&end=2040-12-31",
            "?start=not-a-date&end=2040-02-04",
            "?start=2040-02-04&end=2040-02-04&low_stock_threshold=101",
        ]
        for suffix in bad_ranges:
            response = self.client.get("/api/v1/platform/analytics/overview" + suffix,
                                       headers=self.platform())
            self.assertEqual(response.status_code, 422, (suffix, response.text))


if __name__ == "__main__":
    unittest.main()

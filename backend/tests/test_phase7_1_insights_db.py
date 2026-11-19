"""Phase 7.1: real PostgreSQL financial, cohort, scope and CSV security tests.

Only enabled in the disposable CI database; never run against Mac demo data.
"""
import os
import unittest
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.core.security import create_access_token, create_platform_access_token
from app.db.session import SessionLocal
from app.models.order import ConsumerOrder, MerchantOrder
from app.models.category import Category
from app.models.product import Product
from app.models.store import Store
from app.models.user import User
from app.models.refund import RefundRecord
import test_phase6b_db as fixtures


@unittest.skipUnless(os.environ.get("XIANLINJI_RUN_DB_TESTS") == "1",
                     "Only isolated PostgreSQL CI database")
class PlatformDetailedAnalyticsTests(unittest.TestCase):
    setUp = fixtures.PaymentFulfillmentDatabaseTests.setUp
    payload = fixtures.PaymentFulfillmentDatabaseTests.payload
    order = fixtures.PaymentFulfillmentDatabaseTests.order
    mark_verified_payment = fixtures.PaymentFulfillmentDatabaseTests.mark_verified_payment
    paid_provider_data = fixtures.PaymentFulfillmentDatabaseTests.paid_provider_data

    def admin(self):
        with SessionLocal() as db:
            user = db.get(User, self.other_id)
            user.is_platform_admin = True
            db.commit()
        token, _ = create_platform_access_token(self.other_id)
        return {"Authorization": "Bearer " + token}

    def merchant(self):
        token, _ = create_access_token(self.owner_id, self.merchant_id)
        return {"Authorization": "Bearer " + token}

    def fixture_date(self, order_id: str, when: datetime):
        with SessionLocal() as db:
            row = db.get(ConsumerOrder, uuid.UUID(order_id))
            row.created_at = when
            if row.status == "paid":
                row.paid_at = when
            for child in db.scalars(select(MerchantOrder).where(
                MerchantOrder.consumer_order_id == row.id,
            )):
                child.created_at = when
            db.commit()

    def insights(self, start="2042-04-10", end="2042-04-10", store=None, limit=30, threshold=10):
        params={"start":start,"end":end,"limit":str(limit),
                "low_stock_threshold":str(threshold)}
        if store is not None:
            params["store_id"]=str(store)
        return self.client.get("/api/v1/platform/analytics/insights",
                               params=params, headers=self.admin())

    def test_role_isolation_unknown_store_and_query_bounds(self):
        for path in ("/api/v1/platform/analytics/stores",
                     "/api/v1/platform/analytics/insights",
                     "/api/v1/platform/analytics/export/daily.csv"):
            self.assertEqual(self.client.get(path).status_code, 401)
            self.assertEqual(self.client.get(path,headers=self.headers).status_code,401)
            self.assertEqual(self.client.get(path,headers=self.merchant()).status_code,401)
        self.assertEqual(self.insights(store=uuid.uuid4()).status_code,404)
        for query in (
            {"start":"2042-05-01","end":"2042-04-01"},
            {"start":"2042-01-01","end":"2042-12-01"},
            {"start":"2042-04-01","end":"2042-04-01","low_stock_threshold":"101"},
            {"start":"2042-04-01","end":"2042-04-01","limit":"501"},
        ):
            res=self.client.get("/api/v1/platform/analytics/insights",
                                params=query,headers=self.admin())
            self.assertEqual(res.status_code,422,res.text)
        self.assertEqual(self.client.get(
            "/api/v1/platform/analytics/export/unknown.csv",headers=self.admin()).status_code,422)

    def test_created_cohort_denominator_and_cross_store_revenue(self):
        paid=self.order()
        pending=self.order()
        self.assertEqual(self.mark_verified_payment(paid["id"]),"applied")
        moment=datetime(2042,4,10,1,0,tzinfo=timezone.utc)
        self.fixture_date(paid["id"],moment)
        self.fixture_date(pending["id"],moment)
        full=self.insights().json()
        self.assertEqual(full["conversion"]["created_cohort"],2)
        self.assertEqual(full["conversion"]["cohort_paid_as_of_now"],1)
        self.assertEqual(full["conversion"]["rate_percent"],"50.00")
        self.assertEqual(full["cash_flow"]["verified_gmv"],"25.00")
        self.assertEqual(full["cash_flow"]["average_paid_order_value"],"25.00")
        self.assertEqual(full["cash_flow"]["paid_orders"],1)
        self.assertEqual(full["daily"][0]["gmv"],"25.00")
        store_one=self.insights(store=self.stores[0]).json()
        self.assertEqual(store_one["conversion"]["denominator"],"本店铺子订单")
        self.assertEqual(store_one["conversion"]["rate_percent"],"50.00")
        self.assertEqual(store_one["cash_flow"]["verified_gmv"],"25.00")
        store_two=self.insights(store=self.stores[1]).json()
        self.assertEqual(store_two["conversion"]["created_cohort"],0)
        self.assertIsNone(store_two["conversion"]["rate_percent"])
        self.assertEqual(store_two["cash_flow"]["verified_gmv"],"0.00")
        self.assertEqual(store_two["stores"]["items"][0]["name"],"CI二号店")

    def test_paid_split_refunds_by_store_and_inventory_estimate(self):
        mixed=self.client.post("/api/v1/consumer/orders",
                               json=self.payload(items=[
                                   {"product_id":str(self.products[0]),"quantity":1},
                                   {"product_id":str(self.products[1]),"quantity":1},
                               ]),headers=self.headers)
        self.assertEqual(mixed.status_code,201,mixed.text)
        paid=mixed.json()
        self.assertEqual(self.mark_verified_payment(paid["id"],amount=3240),"applied")
        moment=datetime(2042,4,12,4,0,tzinfo=timezone.utc)
        self.fixture_date(paid["id"],moment)
        a=self.insights(start="2042-04-11",end="2042-04-20",store=self.stores[0],threshold=0)
        self.assertEqual(a.status_code,200,a.text)
        data=a.json()
        self.assertEqual(data["cash_flow"]["verified_gmv"],"12.50")
        self.assertEqual(data["cash_flow"]["paid_orders"],1)
        self.assertEqual(data["conversion"]["rate_percent"],"100.00")
        self.assertEqual(data["products"]["items"][0]["paid_units"],1)
        self.assertEqual(data["products"]["items"][0]["verified_gmv"],"12.50")
        item=next(x for x in data["inventory"]["items"] if x["id"]==str(self.products[0]))
        self.assertEqual(item["stock"],4)
        self.assertEqual(item["estimated_stock_cover_days"],"40.0")
        self.assertEqual(item["avg_daily_paid_units"],"0.10")
        b=self.insights(start="2042-04-11",end="2042-04-20",store=self.stores[1]).json()
        self.assertEqual(b["cash_flow"]["verified_gmv"],"19.90")

        # Authentic refund record belongs to only one after-sale merchant order.
        first_store_child=next(row for row in paid["stores"]
                               if row["store_id"] == str(self.stores[0]))
        ticket=self.client.post(
            f"/api/v1/consumer/merchant-orders/{first_store_child['id']}/after-sale",
            headers=self.headers, json={"reason":"商品质量问题，申请退款"},
        )
        self.assertEqual(ticket.status_code,201,ticket.text)
        with SessionLocal() as db:
            parent=db.get(ConsumerOrder,uuid.UUID(paid["id"]))
            record=RefundRecord(
                after_sale_request_id=uuid.UUID(ticket.json()["id"]),
                consumer_order_id=parent.id,
                out_refund_no="XLJ"+uuid.UUID(ticket.json()["id"]).hex,
                original_transaction_id=parent.wx_transaction_id,
                refund_cents=1250,total_cents=3240,state="processing",
                requested_at=moment,
            )
            db.add(record)
            db.commit()
            record_id=record.id
        pending=self.insights(start="2042-04-11",end="2042-04-20",store=self.stores[0]).json()
        self.assertEqual(pending["cash_flow"]["verified_refunds"],"0.00")
        with SessionLocal() as db:
            record=db.get(RefundRecord,record_id)
            record.state="succeeded"
            record.verified_at=moment
            db.commit()
        settled=self.insights(start="2042-04-11",end="2042-04-20",store=self.stores[0]).json()
        self.assertEqual(settled["cash_flow"]["verified_refunds"],"12.50")
        self.assertEqual(settled["cash_flow"]["net_verified_flow"],"0.00")
        self.assertEqual(settled["cash_flow"]["successful_refund_count"],1)
        other=self.insights(start="2042-04-11",end="2042-04-20",store=self.stores[1]).json()
        self.assertEqual(other["cash_flow"]["verified_refunds"],"0.00")
        global_result=self.insights(start="2042-04-11",end="2042-04-20").json()
        self.assertEqual(global_result["cash_flow"]["verified_gmv"],"32.40")
        self.assertEqual(global_result["cash_flow"]["verified_refunds"],"12.50")

    def test_non_sellable_and_no_paid_sales_have_no_fabricated_cover(self):
        with SessionLocal() as db:
            row=db.get(Product,self.products[0])
            row.stock_quantity=0
            other=db.get(Product,self.products[1])
            other.status="off_sale"
            db.commit()
        data=self.insights(store=self.stores[0]).json()
        product=next(x for x in data["inventory"]["items"] if x["id"]==str(self.products[0]))
        self.assertEqual(product["risk"],"out_of_stock")
        self.assertIsNone(product["estimated_stock_cover_days"])
        another=self.insights(store=self.stores[1]).json()
        self.assertEqual(another["inventory"]["sellable_count"],0)
        self.assertEqual(another["inventory"]["items"],[])
        visible=another["products"]["items"][0]
        self.assertEqual(visible["risk"],"not_sellable")
        self.assertFalse(visible["is_sellable"])

    def test_diagnostics_use_mature_orders_and_verified_payments(self):
        now = datetime.now(timezone.utc)
        old = now - timedelta(days=4)
        start = (now.date() - timedelta(days=6)).isoformat()
        end = (now.date() + timedelta(days=1)).isoformat()
        with SessionLocal() as db:
            db.get(Product, self.products[0]).stock_quantity = 100
            db.commit()

        orders = [self.order() for _ in range(10)]
        for item in orders[1:]:
            self.fixture_date(item["id"], old)
        initial = self.insights(start=start, end=end, store=self.stores[0]).json()["diagnostics"]
        self.assertEqual(initial["conversion"]["created"], 9)
        self.assertNotIn("low_conversion", [item["code"] for item in initial["items"]])

        for item in orders[:2]:
            self.assertEqual(self.mark_verified_payment(item["id"]), "applied")
            self.fixture_date(item["id"], old)
        diagnostics = self.insights(start=start, end=end, store=self.stores[0]).json()["diagnostics"]
        signals = {item["code"]: item for item in diagnostics["items"]}
        self.assertEqual(diagnostics["conversion"]["rate_percent"], "20.00")
        self.assertEqual(signals["low_conversion"]["count"], 8)
        self.assertEqual(signals["late_fulfillment"]["count"], 2)
        self.assertEqual(signals["late_fulfillment"]["examples"][0]["store_id"], str(self.stores[0]))

        self.assertEqual(self.mark_verified_payment(orders[2]["id"]), "applied")
        updated = self.insights(start=start, end=end, store=self.stores[0]).json()["diagnostics"]
        self.assertEqual(updated["conversion"]["rate_percent"], "30.00")
        self.assertNotIn("low_conversion", [item["code"] for item in updated["items"]])
        self.assertEqual(next(item for item in updated["items"] if item["code"] == "late_fulfillment")["count"], 2)

        child_id = orders[0]["stores"][0]["id"]
        ticket = self.client.post(f"/api/v1/consumer/merchant-orders/{child_id}/after-sale",
                                  headers=self.headers, json={"reason": "希望退款无需继续配送商品"})
        self.assertEqual(ticket.status_code, 201, ticket.text)
        paused = self.insights(start=start, end=end, store=self.stores[0]).json()["diagnostics"]
        self.assertEqual(next(item for item in paused["items"] if item["code"] == "late_fulfillment")["count"], 1)

    def test_disabled_category_is_hidden_from_catalog_checkout_and_inventory_views(self):
        product_id = self.products[0]
        with SessionLocal() as db:
            product = db.get(Product, product_id)
            product.image_storage_key = "f" * 48 + ".webp"
            db.get(Category, product.category_id).is_active = False
            db.commit()
        products = self.client.get("/api/v1/products", params={"store_id": str(self.stores[0])}).json()
        self.assertEqual(products["total"], 0)
        self.assertEqual(self.client.get(f"/api/v1/products/{product_id}").status_code, 404)
        image = self.client.get(f"/api/v1/products/{product_id}/image")
        self.assertIn("尚未公开", image.json()["detail"])
        order = self.client.post("/api/v1/consumer/orders", headers=self.headers, json=self.payload())
        self.assertEqual(order.status_code, 409, order.text)
        data = self.insights(store=self.stores[0]).json()
        self.assertEqual(data["inventory"]["sellable_count"], 0)
        self.assertEqual(data["inventory"]["items"], [])
        self.assertFalse(data["products"]["items"][0]["is_sellable"])
        self.assertNotIn("low_stock", [item["code"] for item in data["diagnostics"]["items"]])
        overview = self.client.get("/api/v1/platform/analytics/overview", headers=self.admin()).json()
        self.assertNotIn(str(product_id), [item["id"] for item in overview["inventory"]["items"]])

    def test_diagnostics_inventory_counts_full_scope_and_checks_window(self):
        now = datetime.now(timezone.utc)
        old = now - timedelta(days=45)
        with SessionLocal() as db:
            product = db.get(Product, self.products[0])
            product.stock_quantity = 0
            db.get(Product, self.products[1]).stock_quantity = 0
            products = [Product(
                store_id=product.store_id, category_id=product.category_id, sku=f"diagnostic-{index}",
                name=f"诊断商品 {index}", unit=product.unit, price=product.price,
                stock_quantity=1 if index < 6 else 20, status="on_sale", review_status="approved",
                created_at=old, reviewed_at=now if index == 7 else old,
            ) for index in range(8)]
            db.add_all(products)
            db.commit()
            eligible_id = str(products[6].id)
        start = (now.date() - timedelta(days=29)).isoformat()
        end = now.date().isoformat()
        full = self.insights(start=start, end=end, store=self.stores[0], limit=1).json()["diagnostics"]
        signals = {item["code"]: item for item in full["items"]}
        self.assertEqual(list(signals), ["out_of_stock", "low_stock", "zero_sales"])
        self.assertEqual(signals["out_of_stock"]["count"], 1)
        self.assertEqual(signals["low_stock"]["count"], 6)
        self.assertEqual(len(signals["low_stock"]["examples"]), 5)
        self.assertEqual([item["id"] for item in signals["zero_sales"]["examples"]], [eligible_id])
        short = self.insights(start=end, end=end, store=self.stores[0], threshold=0).json()["diagnostics"]
        self.assertEqual([item["code"] for item in short["items"]], ["out_of_stock"])
        self.assertLess(short["zero_sales"]["elapsed_days"], short["zero_sales"]["minimum_days"])

    def test_refund_review_signal_follows_current_state_and_store(self):
        paid = self.order()
        self.assertEqual(self.mark_verified_payment(paid["id"]), "applied")
        ticket = self.client.post(
            f"/api/v1/consumer/merchant-orders/{paid['stores'][0]['id']}/after-sale",
            headers=self.headers, json={"reason": "商品质量问题，申请退款"},
        )
        self.assertEqual(ticket.status_code, 201, ticket.text)
        ticket_id = uuid.UUID(ticket.json()["id"])
        with SessionLocal() as db:
            parent = db.get(ConsumerOrder, uuid.UUID(paid["id"]))
            record = RefundRecord(
                after_sale_request_id=ticket_id, consumer_order_id=parent.id,
                out_refund_no="XLJ" + ticket_id.hex, original_transaction_id=parent.wx_transaction_id,
                refund_cents=1250, total_cents=2500, state="verification_required",
            )
            db.add(record)
            db.commit()
            record_id = record.id

        today = (datetime.now(timezone.utc) + timedelta(hours=8)).date().isoformat()
        report = self.insights(start=today, end=today, store=self.stores[0]).json()
        item = report["diagnostics"]["items"][0]
        self.assertEqual((item["code"], item["priority"], item["count"]), ("refund_review", "high", 1))
        self.assertEqual(item["examples"][0]["store_id"], str(self.stores[0]))
        self.assertEqual(report["cash_flow"]["verified_refunds"], "0.00")
        other = self.insights(start=today, end=today, store=self.stores[1]).json()["diagnostics"]
        self.assertNotIn("refund_review", [item["code"] for item in other["items"]])
        with SessionLocal() as db:
            db.get(RefundRecord, record_id).state = "closed"
            db.commit()
        updated = self.insights(start=today, end=today, store=self.stores[0]).json()["diagnostics"]
        self.assertIn("refund_review", [item["code"] for item in updated["items"]])
        with SessionLocal() as db:
            record = db.get(RefundRecord, record_id)
            record.state = "processing"
            record.exception_code = "refund_query_unavailable"
            db.commit()
        uncertain = self.insights(start=today, end=today, store=self.stores[0]).json()["diagnostics"]
        self.assertIn("refund_review", [item["code"] for item in uncertain["items"]])
        with SessionLocal() as db:
            db.get(RefundRecord, record_id).exception_code = None
            db.commit()
        settled = self.insights(start=today, end=today, store=self.stores[0]).json()["diagnostics"]
        self.assertNotIn("refund_review", [item["code"] for item in settled["items"]])

    def test_csv_sanitization_bom_store_scope_and_leading_dates(self):
        with SessionLocal() as db:
            store=db.get(Store,self.stores[0]);store.name='=HYPERLINK("evil")'
            product=db.get(Product,self.products[0])
            product.name='@SUM(A1:A2)'
            product.sku='+cmd'
            db.commit()
        params={"start":"2042-04-01","end":"2042-04-03","store_id":str(self.stores[0])}
        for kind in ("stores","products","inventory","daily"):
            res=self.client.get(f"/api/v1/platform/analytics/export/{kind}.csv",
                                params=params,headers=self.admin())
            self.assertEqual(res.status_code,200,res.text)
            self.assertTrue(res.content.startswith(b"\xef\xbb\xbf"))
            self.assertIn("text/csv",res.headers["content-type"])
            self.assertIn("no-store",res.headers["cache-control"])
            if kind=="daily":
                self.assertIn("2042-04-01",res.text)
                self.assertIn("2042-04-03",res.text)
            else:
                self.assertIn("'=HYPERLINK",res.text)
                if kind!="stores":
                    self.assertIn("'@SUM",res.text)
                    self.assertIn("'+cmd",res.text)
                self.assertNotIn("\n=HYPERLINK",res.text)
        selector=self.client.get("/api/v1/platform/analytics/stores",
                                 params={"q":"HYPERLINK"},headers=self.admin())
        self.assertEqual(selector.status_code,200,selector.text)
        self.assertTrue(any(x["id"]==str(self.stores[0]) for x in selector.json()["items"]))


if __name__=="__main__":
    unittest.main()

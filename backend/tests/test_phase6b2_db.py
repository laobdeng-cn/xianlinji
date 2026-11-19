"""Phase 6B.2 PostgreSQL integration tests. CI disposable database only."""
import os
import unittest
import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select

from app.core.security import create_access_token, create_platform_access_token
from app.db.session import SessionLocal
from app.models.after_sales import AfterSaleRequest, AfterSaleEvent
from app.models.logistics import LogisticsEvent
from app.models.user import User
from test_phase6b_db import PaymentFulfillmentDatabaseTests


@unittest.skipUnless(os.environ.get("XIANLINJI_RUN_DB_TESTS") == "1", "Isolated PostgreSQL only")
class AfterSalesAndTrackingTests(unittest.TestCase):
    setUp = PaymentFulfillmentDatabaseTests.setUp
    payload = PaymentFulfillmentDatabaseTests.payload
    stock = PaymentFulfillmentDatabaseTests.stock
    order = PaymentFulfillmentDatabaseTests.order
    paid_provider_data = PaymentFulfillmentDatabaseTests.paid_provider_data
    mark_verified_payment = PaymentFulfillmentDatabaseTests.mark_verified_payment

    def merchant_headers(self):
        token, _ = create_access_token(self.owner_id, self.merchant_id)
        return {"Authorization": "Bearer " + token}

    def test_reject_unpaid_and_cross_account_after_sale(self):
        order = self.order()
        child = order["stores"][0]["id"]
        url = "/api/v1/consumer/merchant-orders/" + child + "/after-sale"
        denied = self.client.post(url, headers=self.headers, json={"reason": "商品质量严重不符合预期"})
        self.assertEqual(denied.status_code, 409, denied.text)
        other = self.client.post(url, headers=self.other_headers, json={"reason": "商品质量严重不符合预期"})
        self.assertEqual(other.status_code, 404, other.text)
        self.assertEqual(self.stock(self.products[0]), 3)

    def test_approved_after_sale_is_not_refund_and_audited(self):
        order = self.order()
        child = order["stores"][0]["id"]
        self.assertEqual(self.mark_verified_payment(order["id"]), "applied")
        url = "/api/v1/consumer/merchant-orders/" + child + "/after-sale"
        created = self.client.post(url, headers=self.headers, json={"reason": "鲜菜包装破损且商品质量不符合预期"})
        self.assertEqual(created.status_code, 201, created.text)
        ticket = created.json()
        self.assertEqual(ticket["status"], "requested")
        self.assertEqual(ticket["requested_amount"], "25.00")
        duplicate = self.client.post(url, headers=self.headers, json={"reason": "另一个理由不能再重新申请"})
        self.assertEqual(duplicate.status_code, 409)
        seen = self.client.get(url, headers=self.other_headers)
        self.assertEqual(seen.status_code, 404)
        merchant = self.merchant_headers()
        shipment_url = "/api/v1/merchant/orders/" + child + "/ship"
        premature_shipment = self.client.post(shipment_url, headers=merchant,
            json={"carrier": "顺丰", "tracking_number": "SF1234567"})
        self.assertEqual(premature_shipment.status_code, 409, premature_shipment.text)
        queue = self.client.get("/api/v1/merchant/after-sales", headers=merchant)
        self.assertEqual(queue.status_code, 200, queue.text)
        self.assertEqual(queue.json()["total"], 1)
        reviewed = self.client.post("/api/v1/merchant/after-sales/" + ticket["id"] + "/review",
            headers=merchant, json={"decision": "approved", "note": "已确认包装问题，同意发起后续退款流程"})
        self.assertEqual(reviewed.status_code, 200, reviewed.text)
        self.assertEqual(reviewed.json()["status"], "approved_pending_refund")
        self.assertFalse(reviewed.json()["funds_settled"])
        self.assertEqual(len(reviewed.json()["events"]), 2)
        approved_shipment = self.client.post(shipment_url, headers=merchant,
            json={"carrier": "顺丰", "tracking_number": "SF1234567"})
        self.assertEqual(approved_shipment.status_code, 409, approved_shipment.text)
        second = self.client.post("/api/v1/merchant/after-sales/" + ticket["id"] + "/review",
            headers=merchant, json={"decision": "rejected", "note": "不应该允许重复审核"})
        self.assertEqual(second.status_code, 409)
        order_details = self.client.get("/api/v1/consumer/orders/" + order["id"], headers=self.headers)
        self.assertEqual(order_details.status_code, 200, order_details.text)
        self.assertEqual(order_details.json()["stores"][0]["after_sale"]["status"], "approved_pending_refund")
        self.assertEqual(self.stock(self.products[0]), 3)
        with SessionLocal() as db:
            count = db.scalar(select(func.count(AfterSaleEvent.id)).where(
                AfterSaleEvent.request_id == uuid.UUID(ticket["id"]),
            ))
            self.assertEqual(count, 2)

    def test_logistics_scoped_and_append_only(self):
        order = self.order()
        child = order["stores"][0]["id"]
        merchant = self.merchant_headers()
        url = "/api/v1/merchant/orders/" + child + "/logistics"
        denied = self.client.post(url, headers=merchant, json={"event_type": "in_transit", "description": "货物正在途中"})
        self.assertEqual(denied.status_code, 409)
        self.assertEqual(self.mark_verified_payment(order["id"]), "applied")
        shipped = self.client.post("/api/v1/merchant/orders/" + child + "/ship", headers=merchant,
            json={"carrier": "顺丰", "tracking_number": "SF1234567"})
        self.assertEqual(shipped.status_code, 200, shipped.text)
        progress = self.client.post(url, headers=merchant,
            json={"event_type": "in_transit", "description": "商家已查询到运输中"})
        self.assertEqual(progress.status_code, 200, progress.text)
        self.assertEqual(len(progress.json()["items"]), 2)
        self.assertEqual(progress.json()["items"][1]["source"], "merchant_record")
        other = self.client.get("/api/v1/consumer/merchant-orders/" + child + "/logistics",
            headers=self.other_headers)
        self.assertEqual(other.status_code, 404)
        customer = self.client.get("/api/v1/consumer/orders/" + order["id"], headers=self.headers)
        self.assertEqual(len(customer.json()["stores"][0]["logistics"]), 2)
        receipt = self.client.post("/api/v1/consumer/merchant-orders/" + child + "/confirm-receipt", headers=self.headers)
        self.assertEqual(receipt.status_code, 200, receipt.text)
        repeated = self.client.post("/api/v1/consumer/merchant-orders/" + child + "/confirm-receipt", headers=self.headers)
        self.assertEqual(repeated.status_code, 200)
        with SessionLocal() as db:
            records = db.scalars(select(LogisticsEvent).where(LogisticsEvent.merchant_order_id == uuid.UUID(child))).all()
            self.assertEqual([x.event_type for x in records], ["shipped", "in_transit", "received"])

    def test_payment_anomaly_queue_access_and_recheck_fail_closed(self):
        order = self.order()
        outcome = self.mark_verified_payment(order["id"], amount=2400)
        self.assertEqual(outcome, "exception")
        with SessionLocal() as db:
            reviewer = db.get(User, self.other_id)
            reviewer.is_platform_admin = True
            db.commit()
        token, _ = create_platform_access_token(self.other_id)
        platform_headers = {"Authorization": "Bearer " + token}
        url = "/api/v1/platform/payment-anomalies"
        unauthorized = self.client.get(url, headers=self.merchant_headers())
        self.assertEqual(unauthorized.status_code, 401)
        rows = self.client.get(url, headers=platform_headers)
        self.assertEqual(rows.status_code, 200, rows.text)
        self.assertGreaterEqual(rows.json()["total"], 1)
        self.assertTrue(any(x["id"] == order["id"] for x in rows.json()["items"]))
        self.assertNotIn("recipient_phone", rows.text)
        recheck = self.client.post(url + "/" + order["id"] + "/recheck", headers=platform_headers)
        self.assertEqual(recheck.status_code, 503, recheck.text)
        self.assertEqual(self.stock(self.products[0]), 3)


if __name__ == "__main__":
    unittest.main()

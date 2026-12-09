"""Phase 6B state integration: CI disposable PostgreSQL only."""
import os
import subprocess
import sys
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

from sqlalchemy import select
from fastapi.testclient import TestClient

from app.api.v1.routes import merchant_orders
from app.core.security import create_access_token
from app.db.session import SessionLocal
from app.main import app
from app.models.order import ConsumerOrder, MerchantOrder
from app.models.payment_notification import PaymentNotification
from app.models.product import Product
from app.services.payment_flow import apply_verified_payment
from test_phase6_db import OrderDatabaseTests


@unittest.skipUnless(os.environ.get("XIANLINJI_RUN_DB_TESTS") == "1", "Requires isolated CI PostgreSQL")
class PaymentFulfillmentDatabaseTests(unittest.TestCase):
    setUp = OrderDatabaseTests.setUp
    payload = OrderDatabaseTests.payload
    stock = OrderDatabaseTests.stock

    def order(self):
        response = self.client.post("/api/v1/consumer/orders", json=self.payload(), headers=self.headers)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def paid_provider_data(self, order_id, amount=2500):
        with SessionLocal() as db:
            user = db.get(__import__("app.models.user",fromlist=["User"]).User,self.user_id)
            openid = user.wechat_openid
        return {
            "trade_state":"SUCCESS", "out_trade_no":uuid.UUID(order_id).hex,
            "transaction_id":"CI-TX-"+uuid.uuid4().hex[:20],
            "mchid":"CI_MCH", "appid":"CI_APP",
            "amount":{"total":amount,"currency":"CNY"},
            "payer":{"openid":openid}
        }

    def mark_verified_payment(self, order_id, amount=2500):
        """Use synthetic trusted provider data directly in a disposable DB,
        never expose a fake-payment endpoint in the application."""
        with SessionLocal() as db:
            row = db.scalar(select(ConsumerOrder).where(
                ConsumerOrder.id == uuid.UUID(order_id),
            ).with_for_update())
            row.payment_initiated_at = datetime.now(timezone.utc)
            db.flush()
            result = apply_verified_payment(db,row,self.paid_provider_data(order_id,amount),
                merchant_id="CI_MCH",appid="CI_APP",event_id="CI-EVENT-"+uuid.uuid4().hex)
            db.commit()
            return result

    def test_payment_default_disabled(self):
        result=self.order()
        self.assertFalse(result["payment_pending_confirmation"])
        pay=self.client.post("/api/v1/consumer/orders/"+result["id"]+"/wechat-prepay",headers=self.headers)
        self.assertEqual(pay.status_code,503,pay.text)
        self.assertEqual(self.stock(self.products[0]),3)

    def test_initiated_payment_never_expires_or_cancels_before_reconciliation(self):
        order=self.order()
        with SessionLocal() as db:
            row=db.get(ConsumerOrder,uuid.UUID(order["id"]))
            row.payment_initiated_at=datetime.now(timezone.utc)
            row.expires_at=datetime.now(timezone.utc)-timedelta(minutes=2)
            db.commit()
        order_url = "/api/v1/consumer/orders/" + order["id"]
        self.assertTrue(self.client.get(order_url, headers=self.headers).json()["payment_pending_confirmation"])
        listed = self.client.get("/api/v1/consumer/orders", params={"q": order["id"]}, headers=self.headers).json()["items"]
        self.assertTrue(listed[0]["payment_pending_confirmation"])
        cancel=self.client.post("/api/v1/consumer/orders/"+order["id"]+"/cancel",headers=self.headers)
        self.assertEqual(cancel.status_code,409,cancel.text)
        run=subprocess.run([sys.executable,"-m","app.scripts.expire_orders","--apply"],
            cwd=Path(__file__).resolve().parents[1],capture_output=True,text=True,check=True,timeout=25)
        self.assertIn("本次已释放 0 个超时订单",run.stdout)
        self.assertEqual(self.stock(self.products[0]),3)

    def test_amount_mismatch_keeps_unpaid_and_blocks_shipment(self):
        order=self.order()
        outcome=self.mark_verified_payment(order["id"],amount=2400)
        self.assertEqual(outcome,"exception")
        with SessionLocal() as db:
            parent=db.get(ConsumerOrder,uuid.UUID(order["id"]))
            self.assertEqual(parent.status,"pending_payment")
            self.assertEqual(parent.payment_exception,"amount_mismatch")
        token,_=create_access_token(self.owner_id,self.merchant_id)
        ship=self.client.post("/api/v1/merchant/orders/"+order["stores"][0]["id"]+"/ship",
            headers={"Authorization":"Bearer "+token},json={"carrier":"顺丰","tracking_number":"SF1234567"})
        self.assertEqual(ship.status_code,409,ship.text)
        self.assertEqual(self.stock(self.products[0]),3)

    def test_cancel_checks_persisted_payment_notification_even_without_marker(self):
        order = self.order()
        order_id = uuid.UUID(order["id"])
        with SessionLocal() as db:
            db.add(PaymentNotification(consumer_order_id=order_id, event_id=uuid.uuid4().hex,
                                       outcome="exception", reason="payment_not_initiated"))
            db.commit()
        response = self.client.post(f"/api/v1/consumer/orders/{order_id}/cancel", headers=self.headers)
        self.assertEqual(response.status_code, 409, response.text)
        detail = self.client.get(f"/api/v1/consumer/orders/{order_id}", headers=self.headers)
        self.assertTrue(detail.json()["payment_pending_confirmation"])
        self.assertEqual(self.stock(self.products[0]), 3)
        with SessionLocal() as db:
            self.assertEqual(db.get(ConsumerOrder, order_id).status, "pending_payment")

    def test_paid_order_free_suborder_returns_clear_refund_rejection(self):
        with SessionLocal() as db:
            db.get(Product, self.products[1]).price = Decimal("0.00")
            db.commit()
        result = self.client.post("/api/v1/consumer/orders", headers=self.headers, json=self.payload(items=[
            {"product_id": str(self.products[0]), "quantity": 2},
            {"product_id": str(self.products[1]), "quantity": 1},
        ]))
        self.assertEqual(result.status_code, 201, result.text)
        order = result.json()
        self.assertEqual(self.mark_verified_payment(order["id"]), "applied")
        free_child = next(child for child in order["stores"] if child["store_id"] == str(self.stores[1]))
        response = self.client.post(f"/api/v1/consumer/merchant-orders/{free_child['id']}/after-sale",
                                    headers=self.headers, json={"reason": "商品质量存在问题申请售后"})
        self.assertEqual(response.status_code, 409, response.text)
        self.assertIn("没有可退金额", response.json()["detail"])

    def test_concurrent_shipments_keep_first_waybill_and_record_one_event(self):
        order = self.order()
        self.assertEqual(self.mark_verified_payment(order["id"]), "applied")
        child_id = order["stores"][0]["id"]
        token, _ = create_access_token(self.owner_id, self.merchant_id)
        headers = {"Authorization": "Bearer " + token}
        barrier = Barrier(2, timeout=5)
        authorized_order = merchant_orders.authorized_order

        def load_before_lock(*args):
            child = authorized_order(*args)
            barrier.wait()
            return child

        def ship(tracking_number):
            return self.client.post(f"/api/v1/merchant/orders/{child_id}/ship", headers=headers,
                                    json={"carrier": "顺丰", "tracking_number": tracking_number})

        with patch.object(merchant_orders, "authorized_order", side_effect=load_before_lock):
            with ThreadPoolExecutor(max_workers=2) as pool:
                responses = list(pool.map(ship, ("SF00000001", "SF00000002")))
        self.assertEqual(sorted(response.status_code for response in responses), [200, 409])
        accepted = next(response.json() for response in responses if response.status_code == 200)
        detail = self.client.get(f"/api/v1/merchant/orders/{child_id}", headers=headers).json()
        self.assertEqual(detail["shipping_tracking"], accepted["shipping_tracking"])
        self.assertEqual([event["event_type"] for event in detail["logistics"]], ["shipped"])

    def test_order_queue_counts_search_and_pagination_follow_fulfillment_rules(self):
        paid = self.order()
        pending = self.order()
        self.assertEqual(self.mark_verified_payment(paid["id"]), "applied")
        token, _ = create_access_token(self.owner_id, self.merchant_id)
        headers = {"Authorization": "Bearer " + token}
        url = "/api/v1/merchant/orders"
        ready = self.client.get(url, headers=headers, params={"status": "ready_to_ship", "q": "白菜", "limit": 1})
        self.assertEqual(ready.status_code, 200, ready.text)
        self.assertEqual(ready.json()["total"], 1)
        self.assertEqual(ready.json()["status_counts"]["all"], 2)
        self.assertEqual(ready.json()["status_counts"]["pending_payment"], 1)
        self.assertEqual(ready.json()["items"][0]["consumer_order_id"], paid["id"])

        second_page = self.client.get(url, headers=headers, params={"limit": 1, "offset": 1}).json()
        self.assertEqual(second_page["total"], 2)
        self.assertEqual(second_page["items"][0]["consumer_order_id"], paid["id"])
        match = self.client.get(url, headers=headers, params={"q": pending["id"][:8]}).json()
        self.assertEqual(match["total"], 1)
        self.assertEqual(self.client.get(url, headers=headers, params={"q": "%"}).json()["total"], 0)

        child_id = paid["stores"][0]["id"]
        ticket = self.client.post(f"/api/v1/consumer/merchant-orders/{child_id}/after-sale",
                                  headers=self.headers, json={"reason": "需要变更配送计划申请退款"})
        self.assertEqual(ticket.status_code, 201, ticket.text)
        queue = self.client.get(url, headers=headers, params={"status": "after_sale_requested"}).json()
        self.assertEqual(queue["total"], 1)
        self.assertEqual(queue["items"][0]["id"], child_id)
        self.assertEqual(queue["status_counts"]["ready_to_ship"], 0)
        self.assertEqual(queue["status_counts"]["awaiting_fulfillment"], 1)

    def test_verified_paid_shipment_and_buyer_receipt(self):
        order=self.order()
        child_id=order["stores"][0]["id"]
        token,_=create_access_token(self.owner_id,self.merchant_id)
        merchant_headers={"Authorization":"Bearer "+token}
        blocked=self.client.post("/api/v1/merchant/orders/"+child_id+"/ship",
            headers=merchant_headers,json={"carrier":"顺丰","tracking_number":"SF1234567"})
        self.assertEqual(blocked.status_code,409)
        self.assertEqual(self.mark_verified_payment(order["id"]),"applied")
        self.assertEqual(self.stock(self.products[0]),3)
        delivered=self.client.post("/api/v1/merchant/orders/"+child_id+"/ship",
            headers=merchant_headers,json={"carrier":"顺丰","tracking_number":"SF1234567"})
        self.assertEqual(delivered.status_code,200,delivered.text)
        self.assertEqual(delivered.json()["status"],"shipped")
        same=self.client.post("/api/v1/merchant/orders/"+child_id+"/ship",
            headers=merchant_headers,json={"carrier":"顺丰","tracking_number":"SF1234567"})
        self.assertEqual(same.status_code,200)
        other=self.client.post("/api/v1/merchant/orders/"+child_id+"/ship",
            headers=merchant_headers,json={"carrier":"顺丰","tracking_number":"SF9999999"})
        self.assertEqual(other.status_code,409)
        unauthorized=self.client.post("/api/v1/consumer/merchant-orders/"+child_id+"/confirm-receipt",
            headers=self.other_headers)
        self.assertEqual(unauthorized.status_code,404)
        received=self.client.post("/api/v1/consumer/merchant-orders/"+child_id+"/confirm-receipt",
            headers=self.headers)
        self.assertEqual(received.status_code,200,received.text)
        self.assertEqual(received.json()["stores"][0]["status"],"completed")
        repeated=self.client.post("/api/v1/consumer/merchant-orders/"+child_id+"/confirm-receipt",
            headers=self.headers)
        self.assertEqual(repeated.status_code,200)
        self.assertEqual(self.stock(self.products[0]),3)
        cannot_cancel=self.client.post("/api/v1/consumer/orders/"+order["id"]+"/cancel",headers=self.headers)
        self.assertEqual(cannot_cancel.status_code,409)

    def test_duplicate_verified_callback_is_idempotent(self):
        order=self.order()
        data=self.paid_provider_data(order["id"])
        with SessionLocal() as db:
            row=db.scalar(select(ConsumerOrder).where(ConsumerOrder.id==uuid.UUID(order["id"])).with_for_update())
            row.payment_initiated_at=datetime.now(timezone.utc)
            db.flush()
            first=apply_verified_payment(db,row,data,merchant_id="CI_MCH",appid="CI_APP",event_id="CI_EVENT_1"+uuid.uuid4().hex)
            second=apply_verified_payment(db,row,data,merchant_id="CI_MCH",appid="CI_APP",event_id="CI_EVENT_2"+uuid.uuid4().hex)
            db.commit()
        self.assertEqual(first,"applied")
        self.assertEqual(second,"duplicate")
        self.assertEqual(self.stock(self.products[0]),3)


if __name__ == "__main__":
    unittest.main()

"""Phase 6B state integration: CI disposable PostgreSQL only."""
import os
import subprocess
import sys
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select
from fastapi.testclient import TestClient

from app.core.security import create_access_token
from app.db.session import SessionLocal
from app.main import app
from app.models.order import ConsumerOrder, MerchantOrder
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

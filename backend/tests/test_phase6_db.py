"""PostgreSQL-backed order tests; only run in an ephemeral CI database.

Opt in with XIANLINJI_RUN_DB_TESTS=1 after applying Alembic to a throwaway DB.
Never run against a real merchant/consumer database.
"""

import os
import subprocess
import sys
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select

from fastapi.testclient import TestClient

from app.core.consumer_auth import create_consumer_token
from app.db.session import SessionLocal
from app.main import app
from app.models.category import Category
from app.models.consumer_address import ConsumerAddress
from app.models.merchant import Merchant
from app.models.inventory_movement import InventoryMovement
from app.models.order import ConsumerOrder
from app.models.product import Product
from app.models.store import Store
from app.models.user import User


@unittest.skipUnless(os.environ.get("XIANLINJI_RUN_DB_TESTS") == "1", "Requires isolated PostgreSQL CI database")
class OrderDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        suffix = uuid.uuid4().hex[:10]
        with SessionLocal() as db:
            buyer = User(wechat_openid="dev:ci:" + suffix, nickname="测试消费者")
            stranger = User(wechat_openid="dev:ci:other:" + suffix, nickname="其他消费者")
            owner = User(nickname="测试商家")
            db.add_all([buyer, stranger, owner])
            db.flush()
            merchant = Merchant(owner_user_id=owner.id, business_name="CI测试农场", status="approved", qualification_status="approved")
            cat = Category(name="集成测试蔬菜", slug="integration-"+suffix, is_active=True)
            db.add_all([merchant,cat])
            db.flush()
            store1 = Store(merchant_id=merchant.id, name="CI一号店", slug="ci-a-"+suffix, status="active")
            store2 = Store(merchant_id=merchant.id, name="CI二号店", slug="ci-b-"+suffix, status="active")
            db.add_all([store1,store2])
            db.flush()
            product1 = Product(store_id=store1.id, category_id=cat.id, sku="A-"+suffix,
                               name="白菜", unit="500g", price=Decimal("12.50"),
                               stock_quantity=5, status="on_sale", review_status="approved")
            product2 = Product(store_id=store2.id, category_id=cat.id, sku="B-"+suffix,
                               name="草莓", unit="500g", price=Decimal("19.90"),
                               stock_quantity=3, status="on_sale", review_status="approved")
            address = ConsumerAddress(
                user_id=buyer.id, recipient_name="测试用户", recipient_phone="13800000000",
                province="重庆市", city="重庆市", district="渝北区", detail="测试街道100号",
                is_default=True,
            )
            db.add_all([product1,product2,address])
            db.commit()
            self.user_id, self.other_id = buyer.id, stranger.id
            self.owner_id, self.merchant_id = owner.id, merchant.id
            self.products = [product1.id,product2.id]
            self.stores = [store1.id,store2.id]
            self.address_id = address.id
        token,_ = create_consumer_token(self.user_id)
        other,_ = create_consumer_token(self.other_id)
        self.headers = {"Authorization":"Bearer "+token}
        self.other_headers = {"Authorization":"Bearer "+other}

    def payload(self, items=None, request_id=None):
        return {
            "address_id":str(self.address_id),
            "client_request_id":str(request_id or uuid.uuid4()),
            "items": items or [{"product_id":str(self.products[0]),"quantity":2}],
        }

    def stock(self, product_id):
        with SessionLocal() as db:
            return db.get(Product,product_id).stock_quantity

    def test_order_create_and_idempotency(self):
        payload=self.payload()
        first=self.client.post("/api/v1/consumer/orders",json=payload,headers=self.headers)
        self.assertEqual(first.status_code,201,first.text)
        self.assertEqual(first.json()["status"],"pending_payment")
        self.assertEqual(first.json()["total_amount"],"25.00")
        self.assertEqual(self.stock(self.products[0]),3)
        second=self.client.post("/api/v1/consumer/orders",json=payload,headers=self.headers)
        self.assertEqual(second.status_code,201,second.text)
        self.assertEqual(first.json()["id"],second.json()["id"])
        self.assertEqual(self.stock(self.products[0]),3)
        payload["items"][0]["quantity"]=1
        conflict=self.client.post("/api/v1/consumer/orders",json=payload,headers=self.headers)
        self.assertEqual(conflict.status_code,409)

    def test_zero_amount_checkout_does_not_reserve_stock(self):
        with SessionLocal() as db:
            db.get(Product, self.products[0]).price = Decimal("0.00")
            db.commit()
        response = self.client.post("/api/v1/consumer/orders", json=self.payload(), headers=self.headers)
        self.assertEqual(response.status_code, 422, response.text)
        self.assertIn("0.01 元", response.json()["detail"])
        self.assertEqual(self.stock(self.products[0]), 5)
        with SessionLocal() as db:
            self.assertIsNone(db.scalar(select(ConsumerOrder.id).where(ConsumerOrder.user_id == self.user_id)))
            self.assertIsNone(db.scalar(select(InventoryMovement.id).where(
                InventoryMovement.product_id == self.products[0],
            )))

    def test_cross_user_order_access_denied(self):
        response=self.client.post("/api/v1/consumer/orders",json=self.payload(),headers=self.headers)
        self.assertEqual(response.status_code,201,response.text)
        order_id=response.json()["id"]
        forbidden=self.client.get("/api/v1/consumer/orders/"+order_id,headers=self.other_headers)
        self.assertEqual(forbidden.status_code,404)

    def test_cancel_releases_stock_exactly_once(self):
        order=self.client.post("/api/v1/consumer/orders",json=self.payload(),headers=self.headers)
        self.assertEqual(order.status_code,201,order.text)
        self.assertEqual(self.stock(self.products[0]),3)
        url="/api/v1/consumer/orders/"+order.json()["id"]+"/cancel"
        first=self.client.post(url,headers=self.headers)
        self.assertEqual(first.status_code,200,first.text)
        self.assertEqual(first.json()["status"],"cancelled")
        self.assertEqual(self.stock(self.products[0]),5)
        second=self.client.post(url,headers=self.headers)
        self.assertEqual(second.status_code,200,second.text)
        self.assertEqual(self.stock(self.products[0]),5)

    def test_multi_store_split_and_authoritative_price(self):
        response=self.client.post("/api/v1/consumer/orders",json=self.payload([
            {"product_id":str(self.products[0]),"quantity":1},
            {"product_id":str(self.products[1]),"quantity":2},
        ]),headers=self.headers)
        self.assertEqual(response.status_code,201,response.text)
        body=response.json()
        self.assertEqual(body["total_amount"],"52.30")
        self.assertEqual(len(body["stores"]),2)
        self.assertEqual({row["store_id"] for row in body["stores"]},{str(x) for x in self.stores})
        self.assertEqual(self.stock(self.products[0]),4)
        self.assertEqual(self.stock(self.products[1]),1)

    def test_unavailable_product_and_insufficient_stock(self):
        bad=self.client.post("/api/v1/consumer/orders",json=self.payload([
            {"product_id":str(self.products[0]),"quantity":6}
        ]),headers=self.headers)
        self.assertEqual(bad.status_code,409)
        self.assertEqual(self.stock(self.products[0]),5)
        with SessionLocal() as db:
            db.get(Product,self.products[0]).status="off_sale"
            db.commit()
        bad2=self.client.post("/api/v1/consumer/orders",json=self.payload(),headers=self.headers)
        self.assertEqual(bad2.status_code,409)
        self.assertEqual(self.stock(self.products[0]),5)

    def test_default_address_uniqueness(self):
        create=self.client.post("/api/v1/consumer/addresses",json={
            "recipient_name":"第二地址","recipient_phone":"13900000000",
            "province":"四川省","city":"自贡市","district":"富顺县",
            "detail":"测试路200号","is_default":True
        },headers=self.headers)
        self.assertEqual(create.status_code,201,create.text)
        addresses=self.client.get("/api/v1/consumer/addresses",headers=self.headers)
        self.assertEqual(addresses.status_code,200)
        self.assertEqual(sum(1 for a in addresses.json() if a["is_default"]),1)
        self.assertEqual(next(a["id"] for a in addresses.json() if a["is_default"]),create.json()["id"])


    def movement_deltas(self, product_id):
        with SessionLocal() as db:
            rows = db.scalars(select(InventoryMovement).where(
                InventoryMovement.product_id == product_id
            ).order_by(InventoryMovement.created_at, InventoryMovement.id)).all()
            return sorted(row.delta for row in rows)

    def test_simultaneous_cancel_releases_stock_once(self):
        order = self.client.post("/api/v1/consumer/orders", json=self.payload(), headers=self.headers)
        self.assertEqual(order.status_code, 201, order.text)
        self.assertEqual(self.stock(self.products[0]), 3)
        url = "/api/v1/consumer/orders/" + order.json()["id"] + "/cancel"

        def cancel():
            with TestClient(app) as client:
                return client.post(url, headers=self.headers)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: cancel(), (1, 2)))
        self.assertTrue(all(result.status_code == 200 for result in results), [r.text for r in results])
        self.assertTrue(all(result.json()["status"] == "cancelled" for result in results))
        self.assertEqual(self.stock(self.products[0]), 5)
        # One -2 reservation and exactly one +2 release, not two releases.
        self.assertEqual(self.movement_deltas(self.products[0]), [-2, 2])

    def test_expire_script_dry_run_and_repeat_are_idempotent(self):
        order = self.client.post("/api/v1/consumer/orders", json=self.payload(), headers=self.headers)
        self.assertEqual(order.status_code, 201, order.text)
        order_id = uuid.UUID(order.json()["id"])
        self.assertEqual(self.stock(self.products[0]), 3)
        with SessionLocal() as db:
            record = db.get(ConsumerOrder, order_id)
            record.expires_at = datetime.now(timezone.utc) - timedelta(seconds=3)
            db.commit()
        command = [sys.executable, "-m", "app.scripts.expire_orders"]
        cwd = Path(__file__).resolve().parents[1]

        dry = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=25, check=True)
        self.assertIn("待释放超时订单:", dry.stdout)
        self.assertEqual(self.stock(self.products[0]), 3, "dry run must not release stock")

        first = subprocess.run(command + ["--apply"], cwd=cwd, capture_output=True,
                               text=True, timeout=25, check=True)
        self.assertIn("本次已释放 1 个超时订单", first.stdout)
        self.assertEqual(self.stock(self.products[0]), 5)
        detail = self.client.get("/api/v1/consumer/orders/" + str(order_id), headers=self.headers)
        self.assertEqual(detail.status_code, 200, detail.text)
        self.assertEqual(detail.json()["status"], "expired")
        self.assertEqual(detail.json()["stores"][0]["status"], "expired")

        second = subprocess.run(command + ["--apply"], cwd=cwd, capture_output=True,
                                text=True, timeout=25, check=True)
        self.assertIn("本次已释放 0 个超时订单", second.stdout)
        self.assertEqual(self.stock(self.products[0]), 5)
        self.assertEqual(self.movement_deltas(self.products[0]), [-2, 2])

    def test_multi_store_cancel_releases_each_product_once(self):
        payload = self.payload([
            {"product_id": str(self.products[0]), "quantity": 1},
            {"product_id": str(self.products[1]), "quantity": 2},
        ])
        result = self.client.post("/api/v1/consumer/orders", json=payload, headers=self.headers)
        self.assertEqual(result.status_code, 201, result.text)
        self.assertEqual([self.stock(p) for p in self.products], [4, 1])
        url = "/api/v1/consumer/orders/" + result.json()["id"] + "/cancel"
        denied = self.client.post(url, headers=self.other_headers)
        self.assertEqual(denied.status_code, 404)
        self.assertEqual([self.stock(p) for p in self.products], [4, 1])

        for _ in range(2):
            cancel = self.client.post(url, headers=self.headers)
            self.assertEqual(cancel.status_code, 200, cancel.text)
            self.assertEqual(cancel.json()["status"], "cancelled")
        self.assertEqual([self.stock(p) for p in self.products], [5, 3])
        self.assertEqual(self.movement_deltas(self.products[0]), [-1, 1])
        self.assertEqual(self.movement_deltas(self.products[1]), [-2, 2])


if __name__ == "__main__":
    unittest.main()

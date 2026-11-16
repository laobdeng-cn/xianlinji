"""PostgreSQL-backed order tests; only run in an ephemeral CI database.

Opt in with XIANLINJI_RUN_DB_TESTS=1 after applying Alembic to a throwaway DB.
Never run against a real merchant/consumer database.
"""

import os
import unittest
import uuid
from decimal import Decimal

from fastapi.testclient import TestClient

from app.core.consumer_auth import create_consumer_token
from app.db.session import SessionLocal
from app.main import app
from app.models.category import Category
from app.models.consumer_address import ConsumerAddress
from app.models.merchant import Merchant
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


if __name__ == "__main__":
    unittest.main()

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
from threading import Barrier
from unittest.mock import patch

from sqlalchemy import select

from fastapi.testclient import TestClient

from app.core.consumer_auth import create_consumer_token
from app.core.config import get_settings
from app.core.security import create_access_token, create_platform_access_token
from app.db.session import SessionLocal
from app.main import app
from app.models.category import Category
from app.models.consumer_address import ConsumerAddress
from app.models.consumer_membership import ConsumerMembership
from app.models.consumer_points import PointGrant
from app.models.merchant import Merchant
from app.models.inventory_movement import InventoryMovement
from app.models.live import LiveSession
from app.models.order import ConsumerOrder, MerchantOrder
from app.models.product import Product
from app.models.refund import RefundRecord
from app.models.store import Store
from app.models.user import User
from app.services.payment_flow import apply_verified_payment
from app.services.carrier_tracking import CarrierReply
from app.services.fulfillment_followup import _finish_due_receipts
from app.services.refund_flow import apply_refund_evidence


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

    def seller(self):
        access, _ = create_access_token(self.owner_id, self.merchant_id)
        return {"Authorization": "Bearer " + access}

    def administrator(self):
        with SessionLocal() as db:
            db.get(User, self.other_id).is_platform_admin = True
            db.commit()
        access, _ = create_platform_access_token(self.other_id)
        return {"Authorization": "Bearer " + access}

    def verify_payment(self, order):
        with SessionLocal() as db:
            parent = db.get(ConsumerOrder, uuid.UUID(order["id"]), with_for_update=True)
            parent.payment_initiated_at = datetime.now(timezone.utc)
            signed = {"trade_state": "SUCCESS", "out_trade_no": parent.id.hex,
                      "transaction_id": f"CI-{uuid.uuid4().hex}", "mchid": "CI_MCH", "appid": "CI_APP",
                      "amount": {"total": int(parent.total_amount * 100), "currency": "CNY"},
                      "payer": {"openid": db.get(User, self.user_id).wechat_openid}}
            self.assertEqual(apply_verified_payment(db, parent, signed, merchant_id="CI_MCH", appid="CI_APP"), "applied")
            db.commit()

    def verify_refund(self, order, claim):
        with SessionLocal() as db:
            parent = db.get(ConsumerOrder, uuid.UUID(order["id"]), with_for_update=True)
            refund = RefundRecord(after_sale_request_id=uuid.UUID(claim["id"]), consumer_order_id=parent.id,
                                  out_refund_no="CI-" + uuid.uuid4().hex, original_transaction_id=parent.wx_transaction_id,
                                  refund_cents=int(Decimal(claim["requested_amount"]) * 100), total_cents=int(parent.total_amount * 100))
            db.add(refund); db.flush()
            signed = {"status": "SUCCESS", "out_trade_no": parent.id.hex, "out_refund_no": refund.out_refund_no,
                      "transaction_id": refund.original_transaction_id, "refund_id": "CI-RF-" + uuid.uuid4().hex,
                      "amount": {"total": refund.total_cents, "refund": refund.refund_cents, "currency": "CNY"}}
            for _ in range(2):
                self.assertTrue(apply_refund_evidence(db, refund, parent, signed, source="query"))
                db.flush()
            db.commit()

    def test_member_points_receipt_quote_concurrent_reservation_and_partial_refund(self):
        wallet_url = "/api/v1/consumer/membership"
        orders_url = "/api/v1/consumer/orders"
        settings = get_settings().model_copy(update={"consumer_points_enabled": True, "consumer_membership_open_enabled": True})

        def read_points(headers=self.headers):
            reply = self.client.get(wallet_url + "/points", headers=headers)
            self.assertEqual(reply.status_code, 200, reply.text)
            return reply.json()

        def place(body):
            return self.client.post(orders_url, json=body, headers=self.headers)

        with patch("app.api.v1.routes.consumer_membership.get_settings", return_value=settings), patch(
                "app.services.consumer_points.get_settings", return_value=settings):
            self.assertEqual(self.client.get(wallet_url, headers=self.headers).json()["status"], "inactive")
            active = self.client.post(wallet_url + "/activate", headers=self.headers)
            self.assertEqual(active.status_code, 200, active.text)
            self.assertEqual(active.json()["status"], "active")
            self.assertEqual(self.client.post(wallet_url + "/activate", headers=self.headers).json(), active.json())
            original = place(self.payload()).json()
            self.verify_payment(original)
            child = original["stores"][0]["id"]
            shipment = self.client.post(f"/api/v1/merchant/orders/{child}/ship", headers=self.seller(),
                                        json={"carrier": "顺丰", "tracking_number": "P2-POINTS-123"})
            self.assertEqual(shipment.status_code, 200, shipment.text)
            for _ in range(2):
                receipt = self.client.post(f"/api/v1/consumer/merchant-orders/{child}/confirm-receipt", headers=self.headers)
                self.assertEqual(receipt.status_code, 200, receipt.text)
            self.assertEqual(read_points()["balance"], 25)
            self.assertEqual(read_points(self.other_headers)["balance"], 0)
            with SessionLocal() as db:
                db.get(Product, self.products[1]).stock_quantity = 8
                db.commit()

            draft = {"address_id": str(self.address_id), "points_to_use": 20, "items": [
                {"product_id": str(self.products[0]), "quantity": 1}, {"product_id": str(self.products[1]), "quantity": 2},
            ]}
            quote = self.client.post("/api/v1/consumer/checkout/quote", headers=self.headers, json=draft)
            self.assertEqual(quote.status_code, 200, quote.text)
            self.assertEqual((quote.json()["goods_amount"], quote.json()["total_amount"]), ("52.30", "52.10"))
            self.assertEqual(sum(row["points_discount"] for row in quote.json()["stores"]), 20)
            priced = {**draft, "quote_token": quote.json()["quote_token"]}
            altered = place({**priced, "points_to_use": 19, "client_request_id": str(uuid.uuid4())})
            self.assertEqual(altered.json()["checkout"]["code"], "quote_changed")
            start = Barrier(2)

            def compete(_):
                start.wait(timeout=5)
                return place({**priced, "client_request_id": str(uuid.uuid4())})

            with ThreadPoolExecutor(max_workers=2) as pool:
                attempts = list(pool.map(compete, range(2)))
            self.assertEqual(sorted(reply.status_code for reply in attempts), [201, 409])
            self.assertEqual(next(reply.json()["checkout"]["code"] for reply in attempts if reply.status_code == 409), "points_unavailable")
            held = next(reply.json() for reply in attempts if reply.status_code == 201)
            self.assertEqual(read_points()["balance"], 5)
            for _ in range(2):
                self.assertEqual(self.client.post(f"{orders_url}/{held['id']}/cancel", headers=self.headers).status_code, 200)
            self.assertEqual(read_points()["balance"], 25)
            redeemed = place({**priced, "client_request_id": str(uuid.uuid4())}).json()
            self.verify_payment(redeemed)
            shop = next(row for row in redeemed["stores"] if row["items"][0]["quantity"] == 2)
            item, = shop["items"]
            returned = item["points_discount"] // 2
            requested = self.client.post(f"/api/v1/consumer/merchant-orders/{shop['id']}/after-sale", headers=self.headers,
                json={"reason": "商品验收发现问题，申请退一件", "client_request_id": str(uuid.uuid4()),
                      "items": [{"order_item_id":item["id"], "quantity":1}]})
            self.assertEqual(requested.status_code, 201, requested.text)
            self.assertEqual(requested.json()["points_return"], returned)
            self.assertEqual(Decimal(requested.json()["requested_amount"]), Decimal("19.90") - Decimal(returned) / 100)
            self.verify_refund(redeemed, requested.json())
            self.assertEqual(read_points()["balance"], 5 + returned)
            entire = self.client.post(f"/api/v1/consumer/merchant-orders/{child}/after-sale", headers=self.headers,
                                       json={"reason": "首笔订单退款后应冲回赠送积分"})
            self.assertEqual(entire.status_code, 201, entire.text)
            self.verify_refund(original, entire.json())
            ledger = read_points()
            self.assertEqual(ledger["balance"], 0)
            self.assertEqual(sum(entry["delta"] for entry in ledger["items"] if entry["kind"] == "refund_reversal"), -25)
            remaining = self.client.post(f"/api/v1/consumer/merchant-orders/{shop['id']}/after-sale", headers=self.headers,
                json={"reason": "继续申请剩余一件退款以核对积分尾差", "client_request_id": str(uuid.uuid4()),
                      "items": [{"order_item_id":item["id"], "quantity":1}]})
            self.assertEqual(remaining.status_code, 201, remaining.text)
            self.assertEqual(remaining.json()["points_return"] + returned, item["points_discount"])
            self.assertEqual(Decimal(remaining.json()["requested_amount"]) + Decimal(requested.json()["requested_amount"]),
                             Decimal(item["line_total"]))
            self.verify_refund(redeemed, remaining.json())
            whole_shop = next(row for row in redeemed["stores"] if row["id"] != shop["id"])
            full = self.client.post(f"/api/v1/consumer/merchant-orders/{whole_shop['id']}/after-sale", headers=self.headers,
                                    json={"reason": "全退剩余店铺订单以核对积分全额返还"})
            self.assertEqual(full.status_code, 201, full.text)
            self.assertEqual(Decimal(full.json()["requested_amount"]), Decimal(whole_shop["subtotal_amount"]))
            self.verify_refund(redeemed, full.json())
            self.assertEqual(sum(entry["delta"] for entry in read_points()["items"] if entry["kind"] == "refund_return"), 20)

    def test_wallet_expiry_is_posted_once_and_expired_member_cannot_redeem(self):
        root = "/api/v1/consumer/membership"
        self.assertEqual(self.client.post(root + "/activate", headers=self.headers).status_code, 409)
        created = self.client.post("/api/v1/consumer/orders", headers=self.headers, json=self.payload()).json()
        child_id = uuid.UUID(created["stores"][0]["id"])
        now = datetime.now(timezone.utc)
        with SessionLocal() as db:
            db.add(ConsumerMembership(user_id=self.user_id, activated_at=now - timedelta(days=4), expires_at=now - timedelta(days=1)))
            db.add(PointGrant(merchant_order_id=child_id, user_id=self.user_id, issued=20, remaining=20, reversed=0,
                              forfeited=0, expires_at=now - timedelta(seconds=1)))
            db.commit()
        settings = get_settings().model_copy(update={"consumer_points_enabled": True})
        with patch("app.services.consumer_points.get_settings", return_value=settings):
            status = self.client.get(root, headers=self.headers).json()
            self.assertEqual(status["status"], "expired")
            blocked = self.client.post("/api/v1/consumer/checkout/quote", headers=self.headers, json={
                "address_id": str(self.address_id), "items": [{"product_id": str(self.products[1]), "quantity": 1}], "points_to_use": 1,
            })
            self.assertEqual(blocked.json()["checkout"]["code"], "points_unavailable")
        for _ in range(2):
            points = self.client.get(root + "/points", headers=self.headers).json()
            self.assertEqual(points["balance"], 0)
            self.assertEqual([row["delta"] for row in points["items"] if row["kind"] == "expire"], [-20])

    def test_moderated_batch_and_immutable_shipment_by_quantity(self):
        product = self.products[0]
        public = f"/api/v1/products/{product}/trace"
        merchant = f"/api/v1/merchant/products/{product}/batches"
        admin = self.administrator()
        seller = self.seller()
        first_input = {"code": "BATCH-A", "origin": "重庆北碚一号田", "growing": "分批采摘", "harvested_on": "2026-11-20"}
        batches = []
        for data in (first_input, {**first_input, "code": "BATCH-B", "origin": "重庆北碚二号田"}):
            created = self.client.post(merchant, headers=seller, json=data)
            self.assertEqual(created.status_code, 201, created.text)
            id_ = created.json()["id"]
            batches.append(id_)
            self.assertNotIn(id_, {row["id"] for row in self.client.get(public).json()["items"]})
            self.assertEqual(self.client.post(f"{merchant}/{id_}/status", headers=seller, json={"action": "submit"}).status_code, 200)
            review = f"/api/v1/platform/product-batches/{id_}/review"
            self.assertIn(self.client.post(review, headers=seller, json={"decision": "published", "note": "已核对产地"}).status_code, (401, 403))
            self.assertEqual(self.client.post(review, headers=admin, json={"decision": "published", "note": "已核对产地"}).status_code, 200)
        self.assertEqual({row["id"] for row in self.client.get(public).json()["items"]}, set(batches))
        order_response = self.client.post("/api/v1/consumer/orders", json=self.payload(), headers=self.headers)
        self.assertEqual(order_response.status_code, 201, order_response.text)
        order = order_response.json()
        self.verify_payment(order)
        child = order["stores"][0]
        line = child["items"][0]
        path = f"/api/v1/merchant/orders/{child['id']}/ship"
        waybill = {"carrier": "顺丰", "tracking_number": "P2-TRACE-123"}
        self.assertEqual(self.client.post(path, headers=seller, json=waybill).status_code, 422)
        both = {**waybill, "batches": {line["id"]: dict.fromkeys(batches, 1)}}
        dispatched = self.client.post(path, headers=seller, json=both)
        self.assertEqual(dispatched.status_code, 200, dispatched.text)
        self.assertEqual(self.client.post(path, headers=seller, json=both).status_code, 200)
        self.assertEqual(self.client.post(path, headers=seller, json={**waybill, "batches": {line["id"]: {batches[0]: 2}}}).status_code, 409)
        batch = batches[0]
        self.assertEqual(self.client.post(f"{merchant}/{batch}/status", headers=seller, json={"action": "withdraw"}).status_code, 200)
        self.assertEqual(self.client.put(f"{merchant}/{batch}", headers=seller, json={**first_input, "origin": "新的产地描述"}).status_code, 200)
        self.assertNotIn(batch, {item["id"] for item in self.client.get(public).json()["items"]})
        consumer = "/api/v1/consumer/orders/" + order["id"]
        self.assertEqual(self.client.get(consumer, headers=self.other_headers).status_code, 404)
        detail = self.client.get(consumer, headers=self.headers)
        self.assertEqual(detail.status_code, 200, detail.text)
        traces = {row["id"]: row for row in detail.json()["stores"][0]["items"][0]["trace_batches"]}
        self.assertEqual(sum(row["quantity"] for row in traces.values()), 2)
        self.assertEqual(traces[batch]["origin"], first_input["origin"])

    def test_return_refund_requires_waybill_receipt_and_inspection(self):
        accepted = self.client.post("/api/v1/consumer/orders", json=self.payload(), headers=self.headers)
        self.assertEqual(accepted.status_code, 201, accepted.text)
        order = accepted.json()
        child, = order["stores"]
        line, = child["items"]
        buyer_url = f"/api/v1/consumer/merchant-orders/{child['id']}/after-sale"
        payload = {"kind": "return_refund", "reason": "实物商品需要退回后办理退款", "client_request_id": str(uuid.uuid4()),
                   "items": [{"order_item_id": line["id"], "quantity": 1}]}
        self.verify_payment(order)
        self.assertEqual(self.client.post(buyer_url, headers=self.headers, json=payload).status_code, 409)
        seller = self.seller()
        shipped = self.client.post(f"/api/v1/merchant/orders/{child['id']}/ship", headers=seller,
                                   json={"carrier": "顺丰", "tracking_number": "P1-OUT-123"})
        self.assertEqual(shipped.status_code, 200, shipped.text)
        applied = self.client.post(buyer_url, headers=self.headers, json=payload)
        self.assertEqual(applied.status_code, 201, applied.text)
        case = applied.json()
        self.assertEqual(case["requested_amount"], "12.50")
        self.assertEqual(self.client.post(buyer_url, headers=self.headers, json=payload).json()["id"], case["id"])
        self.assertEqual(self.client.post(buyer_url, headers=self.headers, json={**payload, "kind":"refund_only"}).status_code, 409)
        self.assertEqual(self.client.post(buyer_url, headers=self.headers, json={**payload, "client_request_id": str(uuid.uuid4())}).status_code, 409)
        path = f"{buyer_url}/{case['id']}"
        returns = f"/api/v1/merchant/after-sales/{case['id']}"
        address = {"recipient": "验收服务台", "phone": "023-00001111", "detail": "验收小区一栋隔离测试收件点"}
        self.assertEqual(self.client.get(path, headers=self.other_headers).status_code, 404)
        self.assertEqual(self.client.put(path + "/return-waybill", headers=self.headers,
                                         json={"carrier": "顺丰", "number": "RET-1234"}).status_code, 409)
        review = {"decision": "approved", "note": "同意寄回商品并验货"}
        self.assertEqual(self.client.post(returns + "/review", headers=seller, json=review).status_code, 422)
        reviewed = self.client.post(returns + "/review", headers=seller, json={**review, "return_address":address})
        self.assertEqual(reviewed.status_code, 200, reviewed.text)
        self.assertEqual(reviewed.json()["status"], "awaiting_return")
        self.assertEqual(self.client.get(path, headers=self.headers).json()["return_address"], address)
        snapshot = self.client.get(f"/api/v1/consumer/orders/{order['id']}", headers=self.headers).json()
        self.assertEqual(snapshot["stores"][0]["after_sale"]["return_address"], address)
        queue_url = "/api/v1/platform/refunds"
        admin = self.administrator()
        ids = lambda: [row["request_id"] for row in self.client.get(queue_url, headers=admin).json()["items"]]
        self.assertNotIn(case["id"], ids())
        waybill = {"carrier": "顺丰", "number": "RET-1234"}
        self.assertEqual(self.client.put(path + "/return-waybill", headers=self.other_headers, json=waybill).status_code, 404)
        for _ in range(2):
            sent = self.client.put(path + "/return-waybill", headers=self.headers, json=waybill)
            self.assertEqual(sent.status_code, 200, sent.text)
            self.assertEqual([row["action"] for row in sent.json()["events"]].count("return_in_transit"), 1)
        self.assertEqual(self.client.put(path + "/return-waybill", headers=self.headers,
                                        json={**waybill, "number":"RET-9999"}).status_code, 409)
        action = returns + "/return-action"
        verify = {"action": "accept", "note": "验货数量一致，同意退款"}
        self.assertEqual(self.client.post(action, headers=seller, json=verify).status_code, 409)
        for _ in range(2):
            received = self.client.post(action, headers=seller, json={"action": "receive"})
            self.assertEqual(received.status_code, 200, received.text)
            self.assertEqual([row["action"] for row in received.json()["events"]].count("return_received"), 1)
        self.assertNotIn(case["id"], ids())
        for _ in range(2):
            inspected = self.client.post(action, headers=seller, json=verify)
            self.assertEqual(inspected.status_code, 200, inspected.text)
            self.assertEqual([row["action"] for row in inspected.json()["events"]].count("approved_pending_refund"), 1)
        self.assertIn(case["id"], ids())
        self.assertFalse(inspected.json()["funds_settled"])
        self.verify_refund(order, inspected.json())
        self.assertTrue(self.client.get(path, headers=self.headers).json()["funds_settled"])
        remaining = self.client.get(f"/api/v1/consumer/orders/{order['id']}", headers=self.headers).json()
        self.assertEqual(remaining["stores"][0]["items"][0]["refundable_quantity"], 1)

    def test_carrier_query_reminder_extension_and_receipt_freeze(self):
        cart = [{"product_id": str(product), "quantity": 1} for product in self.products]
        order = self.client.post("/api/v1/consumer/orders", headers=self.headers, json=self.payload(cart)).json()
        self.verify_payment(order)
        first, second = order["stores"]
        package = f"/api/v1/consumer/merchant-orders/{first['id']}"
        reminder = package + "/remind-shipment"
        self.assertEqual(self.client.post(reminder, headers=self.other_headers).status_code, 404)
        created = self.client.post(reminder, headers=self.headers).json()
        self.assertEqual(created["status"], "reminded")
        repeated = self.client.post(reminder, headers=self.headers).json()
        self.assertEqual(repeated, {"status": "already_reminded", "reminded_at": created["reminded_at"]})
        seller = self.seller()
        merchant_package = f"/api/v1/merchant/orders/{first['id']}"
        self.assertIsNotNone(self.client.get(merchant_package, headers=seller).json()["shipment_reminded_at"])
        shipped = self.client.post(merchant_package + "/ship", headers=seller, json={"carrier": "顺丰", "tracking_number": "P1-CARRIER-123"})
        self.assertEqual(shipped.status_code, 200, shipped.text)
        self.assertEqual(self.client.post(reminder, headers=self.headers).status_code, 409)
        refresh = package + "/logistics/refresh"
        self.assertEqual(self.client.post(refresh, headers=self.headers).json()["refresh"], "manual")
        now = datetime.now(timezone.utc)
        evidence = CarrierReply(carrier="顺丰", tracking_number="P1-CARRIER-123", events=[{
            "id":"evt-1", "type":"delivered", "description":"已交付门卫签收", "occurred_at":now,
        }])
        settings = get_settings().model_copy(update={"shipping_auto_receipt_days": 7})
        with patch("app.services.carrier_tracking.get_settings", return_value=settings), patch(
                "app.services.carrier_tracking.carrier_adapter", return_value=("test", "test")), patch(
                "app.services.carrier_tracking.read_carrier", return_value=evidence) as reader:
            refreshed = self.client.post(refresh, headers=self.headers).json()
            self.assertEqual([row["source"] for row in refreshed["items"]], ["merchant_record", "carrier"])
            self.assertEqual(self.client.post(refresh, headers=self.headers).json()["refresh"], "recent")
            self.assertEqual(reader.call_count, 1)
            with SessionLocal() as db:
                db.get(MerchantOrder, uuid.UUID(first["id"])).tracking_checked_at = now - timedelta(hours=1)
                db.commit()
            self.assertEqual(len(self.client.post(refresh, headers=self.headers).json()["items"]), 2)
        second_events = self.client.get(f"/api/v1/consumer/merchant-orders/{second['id']}/logistics", headers=self.headers)
        self.assertEqual(second_events.json()["items"], [])
        with SessionLocal() as db:
            due = db.get(MerchantOrder, uuid.UUID(first["id"])).receipt_due_at
        extension = package + "/extend-receipt"
        extended = self.client.post(extension, headers=self.headers)
        self.assertEqual(extended.status_code, 200, extended.text)
        self.assertEqual(datetime.fromisoformat(extended.json()["receipt_due_at"]), due + timedelta(days=3))
        self.assertEqual(self.client.post(extension, headers=self.headers).json(), extended.json())
        sale = self.client.post(package + "/after-sale", headers=self.headers, json={"reason": "核对售后期间暂停自动收货"})
        self.assertEqual(sale.status_code, 201, sale.text)
        future = now + timedelta(days=15)
        self.assertEqual(_finish_due_receipts(20, future), 0)
        answer = self.client.post(f"/api/v1/merchant/after-sales/{sale.json()['id']}/review", headers=seller,
                                  json={"decision":"rejected", "note":"验收用例拒绝申请"})
        self.assertEqual(answer.status_code, 200, answer.text)
        self.assertEqual(_finish_due_receipts(20, future), 1)
        self.assertEqual(_finish_due_receipts(20, future), 0)
        self.assertEqual(self.client.get(package + "/logistics", headers=self.headers).json()["items"][-1]["source"], "system_confirmation")

    def test_consumer_inbox_is_server_scoped_and_announcements_have_per_user_reads(self):
        root = "/api/v1/consumer/inbox"
        sales = "/api/v1/consumer/orders"
        payload = self.payload()
        first = self.client.post(sales, json=payload, headers=self.headers).json()
        self.assertEqual(self.client.post(sales, json=payload, headers=self.headers).json()["id"], first["id"])
        self.verify_payment(first)
        page = self.client.get(root, headers=self.headers, params={"limit":1, "category":"order"}).json()
        self.assertEqual(page["unread"]["order"], 2)
        self.assertTrue(page["has_more"])
        first_message, = page["items"]
        self.assertIn(first["id"], first_message["target"])
        reader = root + f"/messages/{first_message['id']}/read"
        self.assertEqual(self.client.put(reader, headers=self.other_headers).status_code, 404)
        for _ in range(2):
            self.assertEqual(self.client.put(reader, headers=self.headers).status_code, 204)
        renewed, _ = create_consumer_token(self.user_id)
        second_device = {"Authorization": "Bearer " + renewed}
        unread = self.client.get(root, params={"unread":True, "category":"order"}, headers=second_device).json()
        self.assertEqual(unread["unread"]["order"], 1)
        self.assertNotIn(first_message["id"], [row["id"] for row in unread["items"]])
        announcement = {"request_id":str(uuid.uuid4()), "title":"验收公告", "body":"用于验证两个账号的已读状态彼此独立。"}
        admin = self.administrator()
        announce = "/api/v1/platform/inbox/announcements"
        self.assertIn(self.client.post(announce, headers=self.headers, json=announcement).status_code, (401,403))
        created = self.client.post(announce, headers=admin, json=announcement)
        self.assertEqual(created.status_code, 201, created.text)
        shared_id = created.json()["id"]
        self.assertEqual(self.client.post(announce, headers=admin, json=announcement).json()["id"], shared_id)
        self.assertEqual(self.client.put(root + f"/messages/{shared_id}/read", headers=self.headers).status_code, 204)
        for headers, seen in ((self.headers,True), (self.other_headers,False)):
            page = self.client.get(root, headers=headers, params={"category":"system"}).json()
            self.assertEqual(bool(next(row for row in page["items"] if row["id"] == shared_id)["read_at"]), seen)
        settings = {"order":False, "live":True, "offers":True, "system":False}
        self.assertEqual(self.client.put(root+"/preferences", headers=self.headers, json=settings).json(), settings)
        self.assertEqual(self.client.get(root+"/preferences", headers=second_device).json(), settings)
        self.assertEqual(self.client.get(root, headers=self.headers).json()["unread"]["order"], 0)
        library = "/api/v1/consumer/library"
        store_follow = f"{library}/store_follow/{self.stores[0]}"
        live_follow = f"{library}/live_follow/{self.stores[0]}"
        self.assertEqual(self.client.put(store_follow, headers=self.headers).status_code, 200)
        self.assertEqual(self.client.put(live_follow, headers=self.other_headers).status_code, 200)
        muted = {**settings, "live": False}
        self.assertEqual(self.client.put(root + "/preferences", headers=self.other_headers, json=muted).json(), muted)

        def start_live(title):
            live = self.client.post("/api/v1/merchant/live/sessions", headers=self.seller(), json={
                "store_id": str(self.stores[0]), "title": title, "product_ids": [str(self.products[0])],
            })
            self.assertEqual(live.status_code, 201, live.text)
            session_id = live.json()["id"]
            for _ in range(2):
                reply = self.client.post(f"/api/v1/merchant/live/sessions/{session_id}/start", headers=self.seller())
                self.assertEqual(reply.status_code, 200, reply.text)
            return session_id

        first_live = start_live("菜园开播通知")
        live_filter = {"category": "live", "unread": True}
        live_inbox = self.client.get(root, params=live_filter, headers=self.headers).json()
        self.assertEqual(live_inbox["unread"]["live"], 1)
        message, = live_inbox["items"]
        self.assertEqual(message["target"], f"/pages/live/detail?id={first_live}")
        mark = root + f"/messages/{message['id']}/read"
        self.assertEqual(self.client.put(mark, headers=self.other_headers).status_code, 404)
        self.assertEqual(self.client.put(mark, headers=self.headers).status_code, 204)
        across_devices = self.client.get(root, params=live_filter, headers=second_device).json()
        self.assertEqual((across_devices["unread"]["live"], across_devices["items"]), (0, []))
        self.assertEqual(self.client.put(root + "/preferences", headers=self.other_headers, json=settings).json(),
                         settings)
        self.assertEqual(self.client.get(root, params=live_filter, headers=self.other_headers).json()["items"], [])
        self.assertEqual(self.client.post(f"/api/v1/merchant/live/sessions/{first_live}/end",
                                         headers=self.seller()).status_code, 200)
        self.assertEqual(self.client.put(live_follow, headers=self.headers).status_code, 200)
        second_live = start_live("双关注去重")
        for headers in (second_device, self.other_headers):
            inbox = self.client.get(root, params=live_filter, headers=headers).json()
            self.assertEqual(inbox["unread"]["live"], 1)
            self.assertEqual([row["target"] for row in inbox["items"]], [f"/pages/live/detail?id={second_live}"])

    def test_unverified_success_needs_evidence_before_cash_is_counted(self):
        orders = "/api/v1/consumer/orders"
        order = self.client.post(orders, headers=self.headers, json=self.payload()).json()
        self.verify_payment(order)
        child, = order["stores"]
        detail_url = f"/api/v1/merchant/orders/{child['id']}"
        other = OrderDatabaseTests()
        other.setUp()
        self.assertEqual(self.client.get(detail_url, headers=other.seller()).status_code, 404)
        case = self.client.post(f"/api/v1/consumer/merchant-orders/{child['id']}/after-sale", headers=self.headers,
                                json={"reason": "测试确认全额退款", "client_request_id": str(uuid.uuid4())}).json()
        with SessionLocal() as db:
            parent = db.get(ConsumerOrder, uuid.UUID(order["id"]))
            refund = RefundRecord(after_sale_request_id=uuid.UUID(case["id"]), consumer_order_id=parent.id,
                                  out_refund_no="CI-" + uuid.uuid4().hex, original_transaction_id=parent.wx_transaction_id,
                                  wx_refund_id="RF-" + uuid.uuid4().hex, state="succeeded", refund_cents=2500,
                                  total_cents=2500)
            db.add(refund)
            db.flush()
            rid = refund.id
            db.commit()

        def read_cash():
            buyer = self.client.get(f"{orders}/{order['id']}", headers=self.headers).json()
            seller = self.client.get(detail_url, headers=self.seller()).json()
            self.assertEqual(buyer["stores"][0]["after_sales"][0]["funds_settled"], seller["after_sale"]["funds_settled"])
            row = seller["reconciliation"]
            self.assertEqual(Decimal(buyer["refund_amount"]) * 100, row["refunded_cents"])
            return seller["after_sale"]["funds_settled"], row["pending_refunds"], row["net_cents"], row["needs_review"]

        self.assertEqual(read_cash(), (False, 1, 2500, True))
        with SessionLocal() as db:
            parent = db.get(ConsumerOrder, uuid.UUID(order["id"]), with_for_update=True)
            refund = db.get(RefundRecord, rid, with_for_update=True)
            evidence = {"status": "SUCCESS", "out_trade_no": parent.id.hex, "out_refund_no": refund.out_refund_no,
                        "transaction_id": parent.wx_transaction_id, "refund_id": refund.wx_refund_id,
                        "amount": {"total": 2500, "refund": 2500, "currency": "CNY"}}
            self.assertTrue(apply_refund_evidence(db, refund, parent, evidence, source="query"))
            self.assertIsNotNone(refund.verified_at)
            db.commit()
        self.assertEqual(read_cash(), (True, 0, 0, False))

    def test_stackable_cross_shop_quote_and_reconciliation(self):
        now = datetime.now(timezone.utc)
        orders = "/api/v1/consumer/orders"
        seed = self.client.post(orders, headers=self.headers, json=self.payload()).json()
        self.verify_payment(seed)
        with SessionLocal() as db:
            db.add(ConsumerMembership(user_id=self.user_id, activated_at=now, expires_at=now + timedelta(days=5)))
            grant = PointGrant(merchant_order_id=uuid.UUID(seed["stores"][0]["id"]), user_id=self.user_id,
                               issued=500, remaining=500, reversed=0, forfeited=0, expires_at=now + timedelta(days=5))
            db.add(grant)
            db.flush()
            grant_id = grant.id
            db.commit()
        campaign = self.client.post("/api/v1/platform/coupon-campaigns", headers=self.administrator(), json={
            "request_id": str(uuid.uuid4()), "title": "跨店叠加测试", "minimum_cents": 4000,
            "discount_cents": 1001, "quantity_limit": 1, "starts_at": (now - timedelta(hours=1)).isoformat(),
            "ends_at": (now + timedelta(days=1)).isoformat(),
        })
        self.assertEqual(campaign.status_code, 201, campaign.text)
        url = f"/api/v1/coupon-campaigns/{campaign.json()['id']}/claim"
        coupon = self.client.post(url, headers=self.headers).json()["id"]
        body = {"address_id": str(self.address_id), "coupon_id": coupon, "items": [
            {"product_id": str(self.products[0]), "quantity": 1},
            {"product_id": str(self.products[1]), "quantity": 2},
        ]}
        settings = get_settings().model_copy(update={"consumer_points_enabled": True,
                                                      "consumer_coupon_points_stack_enabled": True})

        def quote(points):
            return self.client.post("/api/v1/consumer/checkout/quote", headers=self.headers,
                                    json={**body, "points_to_use": points})

        def ledger(child):
            result = self.client.get(f"/api/v1/merchant/orders/{child['id']}", headers=self.seller())
            self.assertEqual(result.status_code, 200, result.text)
            return result.json()["reconciliation"]

        with patch("app.services.consumer_points.get_settings", return_value=settings):
            self.assertEqual(quote(423).json()["checkout"]["code"], "points_unavailable")
            bill = quote(422).json()
            self.assertTrue(bill["coupon_points_stackable"])
            self.assertEqual((bill["points_limit"], bill["total_amount"]), (422, "38.07"))
            create = {**body, "points_to_use": 422, "quote_token": bill["quote_token"],
                      "client_request_id": str(uuid.uuid4())}
            held = self.client.post(orders, headers=self.headers, json=create).json()
            self.assertEqual(ledger(held["stores"][0])["paid_cents"], 0)
            self.assertEqual(self.client.post(orders, headers=self.headers, json=create).json()["id"], held["id"])
            self.assertEqual(self.client.post(f"{orders}/{held['id']}/cancel", headers=self.headers).status_code, 200)
            create["client_request_id"] = str(uuid.uuid4())
            order = self.client.post(orders, headers=self.headers, json=create).json()
            self.verify_payment(order)
            with SessionLocal() as db:
                self.assertEqual(db.get(PointGrant, grant_id).remaining, 78)

        children = order["stores"]
        rows = [ledger(child) for child in children]
        for field, expected in (("paid_cents", 3807), ("goods_cents", 5230), ("points_cents", 422), ("coupon_cents", 1001)):
            self.assertEqual(sum(row[field] for row in rows), expected)
        self.assertFalse(any(row["needs_review"] for row in rows))
        with SessionLocal() as db:
            parent = db.get(ConsumerOrder, uuid.UUID(order["id"]))
            parent.coupon_discount += 1
            db.commit()
            self.assertTrue(ledger(children[0])["needs_review"])
            parent.coupon_discount -= 1
            db.commit()
        # Refund from the order snapshots, even after the feature is switched off.
        for child in children:
            item, = child["items"]
            for _ in range(item["quantity"]):
                response = self.client.post(f"/api/v1/consumer/merchant-orders/{child['id']}/after-sale",
                    headers=self.headers, json={"reason": "退一件核对优惠分摊", "client_request_id": str(uuid.uuid4()),
                                               "items": [{"order_item_id": item["id"], "quantity": 1}]})
                self.assertEqual(response.status_code, 201, response.text)
                self.verify_refund(order, response.json())
            row = ledger(child)
            self.assertEqual(row["refunded_cents"], row["paid_cents"])
            self.assertEqual((row["net_cents"], row["pending_refunds"], row["needs_review"]), (0, 0, False))
        with SessionLocal() as db:
            self.assertEqual(db.get(PointGrant, grant_id).remaining, 500)
        detail = self.client.get(f"{orders}/{order['id']}", headers=self.headers).json()
        self.assertEqual(Decimal(detail["refund_amount"]), Decimal("38.07"))

    def test_platform_coupon_limit_concurrent_hold_settlement_and_partial_refund(self):
        now = datetime.now(timezone.utc)
        campaign = {"request_id":str(uuid.uuid4()), "title":"隔离测试平台满减券", "minimum_cents":4000,
                    "discount_cents":1001, "quantity_limit":1, "starts_at":(now - timedelta(hours=1)).isoformat(),
                    "ends_at":(now + timedelta(days=1)).isoformat()}
        campaigns = "/api/v1/platform/coupon-campaigns"
        admin = self.administrator()
        released = self.client.post(campaigns, headers=admin, json=campaign)
        self.assertEqual(released.status_code, 201, released.text)
        promo = released.json()
        self.assertEqual(self.client.post(campaigns, headers=admin, json=campaign).json()["id"], promo["id"])
        url = f"/api/v1/coupon-campaigns/{promo['id']}/claim"
        claim = self.client.post(url, headers=self.headers)
        self.assertEqual(claim.status_code, 201, claim.text)
        claim_id = claim.json()["id"]
        self.assertEqual(self.client.post(url, headers=self.headers).json()["id"], claim_id)
        self.assertEqual(self.client.post(url, headers=self.other_headers).status_code, 409)
        wallet = "/api/v1/consumer/coupons"
        self.assertEqual(self.client.get(wallet, headers=self.other_headers).json()["items"], [])
        quote_url = "/api/v1/consumer/checkout/quote"
        quote_body = {"address_id":str(self.address_id), "coupon_id":claim_id, "items":[
            {"product_id":str(self.products[0]),"quantity":1}, {"product_id":str(self.products[1]),"quantity":2},
        ]}
        self.assertEqual(self.client.post(quote_url, headers=self.headers, json={**quote_body,"points_to_use":1})
                         .json()["checkout"]["code"], "discount_conflict")
        self.assertEqual(self.client.post(quote_url, headers=self.headers, json={**quote_body,"items":quote_body["items"][:1]})
                         .json()["checkout"]["code"], "coupon_minimum")
        quote = self.client.post(quote_url, headers=self.headers, json=quote_body)
        self.assertEqual(quote.status_code, 200, quote.text)
        bill = quote.json()
        self.assertEqual((bill["goods_amount"], bill["total_amount"], bill["coupon_discount"]), ("52.30", "42.29", 1001))
        self.assertEqual(sum(store["coupon_discount"] for store in bill["stores"]), 1001)
        order_url = "/api/v1/consumer/orders"
        ready = {**quote_body, "quote_token":bill["quote_token"]}
        start = Barrier(2)

        def create(_):
            start.wait(timeout=5)
            return self.client.post(order_url, headers=self.headers, json={**ready, "client_request_id":str(uuid.uuid4())})

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(create, range(2)))
        self.assertEqual(sorted(row.status_code for row in outcomes), [201,409])
        hold = next(row.json() for row in outcomes if row.status_code == 201)
        self.assertEqual(self.client.get(wallet, headers=self.headers).json()["items"][0]["status"], "held")
        for _ in range(2):
            self.assertEqual(self.client.post(f"{order_url}/{hold['id']}/cancel", headers=self.headers).status_code, 200)
        self.assertEqual(self.client.get(wallet, headers=self.headers).json()["items"][0]["status"], "available")
        paid = self.client.post(order_url, headers=self.headers, json={**ready, "client_request_id":str(uuid.uuid4())})
        self.assertEqual(paid.status_code, 201, paid.text)
        order = paid.json()
        self.verify_payment(order)
        self.assertEqual(self.client.get(wallet, headers=self.headers).json()["items"][0]["status"], "used")
        child = next(row for row in order["stores"] if row["items"][0]["quantity"] == 2)
        item, = child["items"]
        refunds = []
        for _ in range(2):
            response = self.client.post(f"/api/v1/consumer/merchant-orders/{child['id']}/after-sale", headers=self.headers,
                json={"reason":"优惠券分摊验收，申请退款一件", "client_request_id":str(uuid.uuid4()),
                      "items":[{"order_item_id":item["id"], "quantity":1}]})
            self.assertEqual(response.status_code, 201, response.text)
            refunds.append(Decimal(response.json()["requested_amount"]))
            self.verify_refund(order, response.json())
        self.assertEqual(sum(refunds), Decimal(item["line_total"]))
        self.assertEqual(self.client.get(wallet, headers=self.headers).json()["items"][0]["status"], "used")

    def test_verified_review_is_account_scoped_moderated_and_updates_pending_feed(self):
        from io import BytesIO
        from tempfile import TemporaryDirectory
        from PIL import Image

        orders_url = "/api/v1/consumer/orders"
        order = self.client.post(orders_url, headers=self.headers, json=self.payload()).json()
        first, = order["stores"]
        item, = first["items"]
        item_id = item["id"]
        root = f"/api/v1/consumer/reviews/{item_id}"
        photo = root + "/images/0"
        review = {"score":5, "service":{"delivery":4,"service":5,"packing":5}, "comment":"收到的白菜新鲜脆嫩",
                  "tags":["新鲜度高"], "anonymous":True, "image_slots":[0]}
        self.assertEqual(self.client.put(root, headers=self.headers, json=review).status_code, 409)
        self.assertEqual(self.client.put(root, headers=self.other_headers, json=review).status_code, 404)
        self.verify_payment(order)
        shipment = self.client.post(f"/api/v1/merchant/orders/{first['id']}/ship", headers=self.seller(),
            json={"carrier":"顺丰", "tracking_number":"P1-REVIEW-123"})
        self.assertEqual(shipment.status_code, 200, shipment.text)
        self.assertEqual(self.client.post(f"/api/v1/consumer/merchant-orders/{first['id']}/confirm-receipt", headers=self.headers).status_code, 200)
        feed = orders_url + "/feed"
        self.assertEqual(self.client.post(feed, headers=self.headers, json={"filter":"review"}).json()["counts"]["review"], 1)
        public = f"/api/v1/reviews/product/{item['product_id']}"
        public_media = f"/api/v1/reviews/{item_id}/images/0"
        with TemporaryDirectory() as media, patch("app.core.product_images.IMAGE_DIR", Path(media)):
            self.assertEqual(self.client.put(root, headers=self.headers, json=review).status_code, 422)
            raw = BytesIO()
            Image.new("RGB",(80,80),"green").save(raw,format="PNG")
            files = {"file":("produce.png",raw.getvalue(),"image/png")}
            self.assertEqual(self.client.post(photo, headers=self.other_headers, files=files).status_code, 404)
            self.assertEqual(self.client.post(photo, headers=self.headers, files=files).status_code, 201)
            saved = self.client.put(root, headers=self.headers, json=review)
            self.assertEqual(saved.status_code, 200, saved.text)
            self.assertEqual(saved.json()["status"], "pending")
            self.assertEqual(self.client.put(root, headers=self.headers, json=review).json()["version"], 1)
            self.assertEqual(self.client.get(public).json()["items"], [])
            self.assertEqual(self.client.get(public_media).status_code, 404)
            self.assertEqual(self.client.get(photo, headers=self.headers).status_code, 200)
            self.assertEqual(self.client.post(feed, headers=self.headers, json={"filter":"review"}).json()["counts"]["review"], 0)
            admin = self.administrator()
            moderate = f"/api/v1/platform/consumer-reviews/{item_id}"
            decision = {"decision":"published", "version":1, "note":"已审核评价与图片"}
            self.assertEqual(self.client.put(moderate, headers=admin, json=decision).status_code, 200)
            self.assertEqual(self.client.get(public_media).status_code, 200)
            reply = f"/api/v1/merchant/consumer-reviews/{item_id}/reply"
            self.assertEqual(self.client.put(reply, headers=self.seller(), json={"text":"感谢认可"}).status_code, 200)
            shown, = self.client.get(public).json()["items"]
            self.assertEqual((shown["author"], shown["reply"], shown["target"]["orderId"]), ("匿名用户", "感谢认可", None))
            self.assertEqual(len(self.client.get(f"/api/v1/reviews/store/{first['store_id']}").json()["items"]), 1)
            self.assertEqual(self.client.put(root, headers=self.headers, json={**review,"score":1}).status_code, 409)
            self.assertEqual(self.client.put(moderate, headers=admin, json={**decision,"decision":"hidden","version":2}).status_code, 200)
            self.assertEqual(self.client.get(public).json()["items"], [])
            self.assertEqual(self.client.get(public_media).status_code, 404)

    def test_library_paginates_isolates_and_removes_unlisted_favorites(self):
        root = "/api/v1/consumer/library/favorite"
        first, second = self.products
        for target in (first, first, second):
            result = self.client.put(f"{root}/{target}", headers=self.headers)
            self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(self.client.get(f"{root}/{first}", headers=self.other_headers).json(), {"saved": False})
        self.assertEqual(self.client.get(root, headers=self.other_headers).json()["total"], 0)
        page = self.client.get(root, headers=self.headers, params={"limit": 1}).json()
        self.assertEqual(page["total"], 2)
        following = self.client.get(root, headers=self.headers, params={"cursor": page["next_cursor"]}).json()
        self.assertEqual({page["items"][0]["id"], following["items"][0]["id"]}, {str(first), str(second)})
        with SessionLocal() as db:
            db.get(Product, first).status = "off_sale"
            db.commit()
        hidden = next(row for row in self.client.get(root, headers=self.headers).json()["items"] if row["id"] == str(first))
        self.assertIsNone(hidden["product"])
        self.assertIsNone(hidden["store"])
        self.assertEqual(self.client.delete(f"{root}/{first}", headers=self.other_headers).status_code, 204)
        self.assertEqual(self.client.get(f"{root}/{first}", headers=self.headers).json(), {"saved": True})
        self.assertEqual(self.client.delete(f"{root}/{first}", headers=self.headers).status_code, 204)
        self.assertEqual(self.client.get(root, headers=self.headers).json()["total"], 1)

    def test_profile_avatar_and_fields_share_one_account_save(self):
        import json
        from io import BytesIO
        from tempfile import TemporaryDirectory
        from PIL import Image

        root = "/api/v1/consumer/me"
        profile = {"nickname":"验收昵称", "birthday":"2000-10-20", "gender":"男", "region":"重庆市 · 北碚区", "bio":"本地农产验收"}
        self.assertEqual(self.client.put(root, headers=self.headers, json={**profile,"birthday":"2100-01-01"}).status_code, 422)
        with TemporaryDirectory() as media, patch("app.core.product_images.IMAGE_DIR", Path(media)):
            raw = BytesIO()
            Image.new("RGB",(80,80),"green").save(raw,format="PNG")
            self.assertEqual(self.client.post(root+"/avatar", headers=self.headers, data={"data":json.dumps(profile)},
                files={"avatar":("invalid.png", b"not a photo", "image/png")}).status_code, 422)
            self.assertNotEqual(self.client.get(root, headers=self.headers).json()["nickname"], profile["nickname"])
            saved = self.client.post(root+"/avatar", headers=self.headers, data={"data":json.dumps(profile)},
                files={"avatar":("profile.png", raw.getvalue(), "image/png")})
            self.assertEqual(saved.status_code, 200, saved.text)
            token, _ = create_consumer_token(self.user_id)
            second_device = {"Authorization":"Bearer " + token}
            self.assertEqual(self.client.get(root, headers=second_device).json(), saved.json())
            self.assertEqual(self.client.get(root+"/avatar", headers=second_device).status_code, 200)
            self.assertEqual(self.client.get(root+"/avatar", headers=self.other_headers).status_code, 404)
            updated = self.client.put(root, headers=self.headers, json={**profile,"region":None})
            self.assertEqual(updated.status_code, 200, updated.text)
            self.assertIsNone(updated.json()["region"])
            self.assertIsNotNone(updated.json()["avatar_url"])

    def test_invoice_is_scoped_to_paid_completed_store_and_private_file(self):
        root = "/api/v1/consumer/invoices"
        order = self.client.post("/api/v1/consumer/orders", headers=self.headers, json=self.payload()).json()
        child, = order["stores"]
        title = {"kind":"person","name":"隔离库开票验收","taxId":""}
        self.assertEqual(self.client.post(root+"/titles",headers=self.headers,json=title).status_code, 201)
        self.assertEqual(self.client.get(root+"/titles",headers=self.other_headers).json(), [])
        application = {"merchant_order_id":child["id"], "request_id":str(uuid.uuid4()), "type":"ordinary",
                       "content":"items", "title":title}
        self.assertEqual(self.client.post(root,headers=self.headers,json=application).status_code,409)
        self.assertEqual(self.client.post(root,headers=self.other_headers,json=application).status_code,404)
        self.verify_payment(order)
        seller = self.seller()
        shipped = self.client.post(f"/api/v1/merchant/orders/{child['id']}/ship", headers=seller,
                                   json={"carrier":"顺丰","tracking_number":"INV-001"})
        self.assertEqual(shipped.status_code,200,shipped.text)
        self.assertEqual(self.client.post(f"/api/v1/consumer/merchant-orders/{child['id']}/confirm-receipt",headers=self.headers).status_code,200)
        eligible = self.client.get(root+"/eligible",headers=self.headers).json()["items"]
        self.assertEqual([row["id"] for row in eligible], [child["id"]])
        requested = self.client.post(root,headers=self.headers,json=application)
        self.assertEqual(requested.status_code,201,requested.text)
        row = requested.json()
        self.assertEqual((row["order"]["amount"],row["status"]),("25.00","pending"))
        self.assertEqual(self.client.post(root,headers=self.headers,json=application).json()["id"],row["id"])
        self.assertEqual(self.client.post(root,headers=self.headers,json={**application,"request_id":str(uuid.uuid4())}).status_code,409)
        issue = f"/api/v1/merchant/invoices/{row['id']}/issue"
        pdf = b"%PDF-1.4\n% isolated test data\n%%EOF\n"
        attachment = {"file":("issued.pdf",pdf,"application/pdf")}
        number = "TEST-" + uuid.uuid4().hex[:16]
        self.assertEqual(self.client.post(issue,headers=seller,data={"invoice_number":number,"amount_cents":2499},files=attachment).status_code,409)
        ref = f"{root}/{row['id']}/pdf"
        self.assertEqual(self.client.get(ref,headers=self.headers).status_code,404)
        published = self.client.post(issue,headers=seller,data={"invoice_number":number,"amount_cents":2500},files=attachment)
        self.assertEqual(published.status_code,200,published.text)
        self.assertEqual(published.json()["status"],"issued")
        self.assertEqual(self.client.get(ref,headers=self.other_headers).status_code,404)
        self.assertEqual(self.client.get(ref,headers=self.headers).content,pdf)

    def test_live_follow_finds_next_public_session_and_history_clear_is_private(self):
        store = self.stores[0]
        with SessionLocal() as db:
            live = LiveSession(store_id=store, title="公开场次", status="live")
            draft = LiveSession(store_id=store, title="内部场次", status="draft")
            db.add_all([live, draft]); db.commit()
            live_id = str(live.id)
        root = "/api/v1/consumer/library"
        for kind in ("store_follow", "live_follow"):
            self.assertEqual(self.client.put(f"{root}/{kind}/{store}", headers=self.headers).status_code, 200)
        row, = self.client.get(root + "/live_follow", headers=self.headers).json()["items"]
        self.assertEqual((row["live_id"], row["live_status"]), (live_id, "live"))
        self.assertEqual(self.client.get(root + "/live_follow", headers=self.other_headers).json()["items"], [])
        history = root + "/history"
        first, second = self.products
        for product in (first, second, first):
            self.assertEqual(self.client.put(f"{history}/{product}", headers=self.headers).status_code, 200)
        page = self.client.get(history, headers=self.headers).json()
        self.assertEqual([row["id"] for row in page["items"]], [str(first), str(second)])
        self.assertEqual(self.client.delete(history, headers=self.other_headers).status_code, 204)
        self.assertEqual(self.client.get(history, headers=self.headers).json()["total"], 2)
        self.assertEqual(self.client.delete(f"{history}/{first}", headers=self.headers).status_code, 204)
        self.assertEqual(self.client.get(history, headers=self.headers).json()["total"], 1)
        self.assertEqual(self.client.delete(history, headers=self.headers).status_code, 204)
        self.assertEqual(self.client.get(history, headers=self.headers).json()["total"], 0)

    def test_account_cart_merges_retains_selection_and_consumes_once_on_checkout(self):
        root = "/api/v1/consumer/cart"
        product = str(self.products[0])

        def change(operation, qty=1, selected=True, key=None):
            response = self.client.post(root + "/changes", headers=self.headers, json={
                "operation": operation, "request_id": str(key or uuid.uuid4()),
                "lines": [{"product_id": product, "quantity": qty, "selected": selected}],
            })
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()

        self.assertEqual(change("add", 2)["added"], 2)
        self.assertFalse(change("select", selected=False)["items"][0]["selected"])
        merge = uuid.uuid4()
        self.assertEqual(change("merge", 4, key=merge)["items"][0]["quantity"], 4)
        self.assertEqual(change("merge", 4, key=merge)["items"][0]["quantity"], 4)
        self.assertFalse(self.client.get(root, headers=self.headers).json()["items"][0]["selected"])
        renewed, _ = create_consumer_token(self.user_id)
        second_device = {"Authorization": "Bearer " + renewed}
        same_cart = self.client.get(root, headers=second_device).json()["items"]
        self.assertEqual((same_cart[0]["quantity"], same_cart[0]["selected"]), (4, False))
        poll = self.client.post(root + "/changes", headers=second_device, json={"operation": "select", "request_id": str(uuid.uuid4()),
                    "lines": [{"product_id": product, "selected": True}]})
        self.assertEqual(poll.status_code, 200, poll.text)
        self.assertTrue(self.client.get(root, headers=self.headers).json()["items"][0]["selected"])
        self.assertEqual(self.client.get(root, headers=self.other_headers).json()["items"], [])
        payload = {**self.payload(), "from_cart": True}
        order = self.client.post("/api/v1/consumer/orders", headers=self.headers, json=payload)
        self.assertEqual(order.status_code, 201, order.text)
        again = self.client.post("/api/v1/consumer/orders", headers=self.headers, json=payload)
        self.assertEqual(again.json()["id"], order.json()["id"])
        self.assertEqual(self.client.get(root, headers=self.headers).json()["items"][0]["quantity"], 2)
        with SessionLocal() as db:
            db.get(Product, self.products[0]).status = "off_sale"
            db.commit()
        self.assertIsNone(self.client.get(root, headers=self.headers).json()["items"][0]["product"])
        self.assertEqual(change("remove")["items"], [])
        self.assertEqual(change("merge", 4, key=merge)["items"], [])

    def test_order_search_matches_snapshots_and_respects_owner(self):
        url = "/api/v1/consumer/orders"
        first = self.client.post(url, json=self.payload(), headers=self.headers)
        second = self.client.post(url, json=self.payload([
            {"product_id": str(self.products[1]), "quantity": 1},
        ]), headers=self.headers)
        self.assertEqual(first.status_code, 201, first.text)
        self.assertEqual(second.status_code, 201, second.text)
        order_id = first.json()["id"]

        def search(keyword, headers=self.headers, **params):
            result = self.client.get(url, params={"q": keyword, **params}, headers=headers)
            self.assertEqual(result.status_code, 200, result.text)
            return result.json()

        for keyword in ("白菜", "ci一号店", order_id.upper()):
            with self.subTest(keyword=keyword):
                page = search(keyword, limit=1)
                self.assertEqual(page["total"], 1)
                self.assertEqual([item["id"] for item in page["items"]], [order_id])
                next_page = search(keyword, limit=1, offset=1)
                self.assertEqual(next_page["total"], 1)
                self.assertEqual(next_page["items"], [])
        self.assertEqual(search("%")["total"], 0)
        self.assertEqual(search("白菜", self.other_headers)["total"], 0)

    def test_order_feed_filters_all_pages_and_keeps_one_card_per_checkout(self):
        url = "/api/v1/consumer/orders"
        created = self.client.post(url, json=self.payload([
            {"product_id": str(product_id), "quantity": 1} for product_id in self.products
        ]), headers=self.headers)
        self.assertEqual(created.status_code, 201, created.text)
        order = created.json()
        shops = {shop["store_id"]: shop for shop in order["stores"]}
        first_shop = shops[str(self.stores[0])]
        second_shop = shops[str(self.stores[1])]
        with SessionLocal() as db:
            older = db.get(ConsumerOrder, uuid.UUID(order["id"]))
            older.status = "paid"
            db.get(MerchantOrder, uuid.UUID(first_shop["id"])).status = "shipped"
            db.get(MerchantOrder, uuid.UUID(second_shop["id"])).status = "completed"
            later = older.created_at + timedelta(seconds=1)
            address = {key: getattr(older, key) for key in (
                "recipient_name", "recipient_phone", "province", "city", "district", "address_detail",
            )}
            newer = [ConsumerOrder(
                user_id=self.user_id, client_request_id=uuid.uuid4(), request_fingerprint="feed-fixture",
                total_amount=Decimal("1.00"), expires_at=older.expires_at, created_at=later, **address,
            ) for _ in range(51)]
            db.add_all(newer)
            db.commit()
            expected_newer = sorted((str(row.id) for row in newer), reverse=True)

        def feed(state="all", **payload):
            response = self.client.post(f"{url}/feed", json={"filter": state, **payload}, headers=self.headers)
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()

        page = feed(limit=50)
        self.assertEqual([row["id"] for row in page["items"]], expected_newer[:50])
        self.assertEqual(page["counts"], {
            "all": 52, "pending_payment": 51, "awaiting_fulfillment": 0, "shipped": 1,
            "completed": 1, "review": 1, "after_sale": 0,
        })
        self.assertEqual(self.client.get(f"{url}/counts", headers=self.headers).json(), {
            "pending_payment": 51, "shipped": 1,
        })

        # An order inserted between pages must not shift or duplicate an already loaded card.
        inserted = self.client.post(url, json=self.payload(), headers=self.headers)
        self.assertEqual(inserted.status_code, 201, inserted.text)
        with SessionLocal() as db:
            db.get(ConsumerOrder, uuid.UUID(inserted.json()["id"])).created_at = later + timedelta(seconds=1)
            db.commit()
        more = feed(limit=50, before_order_id=page["next_before_order_id"])
        self.assertEqual([row["id"] for row in more["items"]], [expected_newer[-1], order["id"]])
        self.assertIsNone(more["next_before_order_id"])
        self.assertEqual(more["counts"]["pending_payment"], 52)
        outsider = self.client.post(f"{url}/feed", json={"before_order_id": order["id"]}, headers=self.other_headers)
        self.assertEqual(outsider.status_code, 404)

        self.assertEqual([row["id"] for row in feed("shipped", limit=1)["items"]], [order["id"]])
        self.assertEqual(feed("shipped", q="草莓")["items"], [])
        self.assertEqual(feed("completed", q="草莓")["items"][0]["id"], order["id"])
        self.assertEqual(feed("shipped", q=order["id"].upper())["counts"]["shipped"], 1)
        reviewed = feed("review", reviewed_item_ids=[second_shop["items"][0]["id"]])
        self.assertEqual((reviewed["items"], reviewed["counts"]["review"]), ([], 0))

        with SessionLocal() as db:
            db.get(MerchantOrder, uuid.UUID(second_shop["id"])).status = "shipped"
            db.commit()
        same_status = feed("shipped", q="草莓")
        self.assertEqual([row["id"] for row in same_status["items"]], [order["id"]])
        self.assertEqual(same_status["counts"]["shipped"], 1)
        self.assertEqual(feed("shipped")["counts"]["shipped"], 1)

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
        self.assertEqual(conflict.json()["checkout"]["code"], "request_conflict")

    def test_parallel_same_key_and_two_buyers_contending_for_last_item(self):
        url = "/api/v1/consumer/orders"
        with SessionLocal() as db:
            db.get(Product, self.products[0]).stock_quantity = 1
            address = ConsumerAddress(
                user_id=self.other_id, recipient_name="第二买家", recipient_phone="13800000001",
                province="重庆市", city="重庆市", district="渝北区", detail="测试街道 200 号", is_default=True,
            )
            db.add(address)
            db.commit()
            other_address = str(address.id)
        lines = [{"product_id": str(self.products[0]), "quantity": 1}]
        first = self.payload(lines)

        def concurrent(*attempts):
            start = Barrier(len(attempts))

            def place(payload, headers):
                start.wait(timeout=10)
                return self.client.post(url, json=payload, headers=headers)

            with ThreadPoolExecutor(max_workers=len(attempts)) as executor:
                return [future.result(timeout=15) for future in
                        [executor.submit(place, *attempt) for attempt in attempts]]

        same = concurrent((first, self.headers), (first, self.headers))
        self.assertEqual([response.status_code for response in same], [201, 201])
        self.assertEqual(same[0].json()["id"], same[1].json()["id"])
        self.assertEqual(self.stock(self.products[0]), 0)
        self.assertEqual(self.client.post(f"{url}/{same[0].json()['id']}/cancel", headers=self.headers).status_code, 200)
        self.assertEqual(self.stock(self.products[0]), 1)

        last = concurrent((self.payload(lines), self.headers),
                          ({**self.payload(lines), "address_id": other_address}, self.other_headers))
        self.assertEqual(sorted(response.status_code for response in last), [201, 409])
        rejected = next(response.json() for response in last if response.status_code == 409)
        self.assertEqual(rejected["checkout"]["code"], "product_sold_out")
        self.assertEqual(self.stock(self.products[0]), 0)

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
        self.assertEqual(bad.json()["checkout"], {"code": "insufficient_stock", "product_id": str(self.products[0]),
                                                  "store_id": str(self.stores[0])})
        self.assertEqual(self.stock(self.products[0]),5)
        with SessionLocal() as db:
            db.get(Product,self.products[0]).status="off_sale"
            db.commit()
        bad2=self.client.post("/api/v1/consumer/orders",json=self.payload(),headers=self.headers)
        self.assertEqual(bad2.status_code,409)
        self.assertEqual(bad2.json()["checkout"], {"code": "product_unavailable", "product_id": str(self.products[0])})
        self.assertEqual(self.stock(self.products[0]),5)

    def test_quote_and_submit_keep_readable_address_error(self):
        payload = {**self.payload(), "address_id": str(uuid.uuid4())}
        draft = {key: value for key, value in payload.items() if key != "client_request_id"}
        for url, data in (("/api/v1/consumer/checkout/quote", draft), ("/api/v1/consumer/orders", payload)):
            response = self.client.post(url, json=data, headers=self.headers)
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response.json(), {"detail": "请选择有效的收货地址", "checkout": {"code": "address_unavailable"}})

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

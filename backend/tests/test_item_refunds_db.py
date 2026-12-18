"""Integration coverage for item-level refunds, fulfillment and commission reversal."""

import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4
from unittest.mock import patch

from sqlalchemy import select

import test_affiliate_db as affiliate_tests
from test_phase6c_db import FakeRefundGateway

from app.db.session import SessionLocal
from app.models.after_sales import AfterSaleRequest
from app.models.affiliate import AffiliateLedgerEntry
from app.models.live import LiveSession
from app.models.order import ConsumerOrder, OrderItem
from app.models.product import Product
from app.models.refund import RefundRecord
from app.services.live import session_metrics


@unittest.skipUnless(os.environ.get("XIANLINJI_RUN_DB_TESTS") == "1", "Requires isolated PostgreSQL")
class ItemRefundTests(unittest.TestCase):
    fixture = affiliate_tests.AffiliateDatabaseTests
    setUp = fixture.setUp
    payload = fixture.payload
    orders_url = fixture.orders_url
    place = fixture.place
    stock = fixture.stock
    configured = fixture.configured
    refund = fixture.refund
    query_refund = fixture.query_refund
    decode_refund_callback = FakeRefundGateway.decode_refund_callback
    mchid = fixture.mchid
    paid_provider_data = fixture.paid_provider_data
    mark_verified_payment = fixture.mark_verified_payment
    rate = fixture.rate
    apply = fixture.apply
    approve = fixture.approve
    link = fixture.link
    visit = fixture.visit
    ready = fixture.ready
    ledger = fixture.ledger
    consumer = fixture.consumer
    merchant = fixture.merchant
    platform = fixture.platform

    def place_paid(self, items=None, tokens=None):
        result = self.place({**self.payload(items), "promotion_tokens": tokens or {}})
        self.assertEqual(result.status_code, 201, result.text)
        order = result.json()
        self.total_cents = int(Decimal(order["total_amount"]) * 100)
        self.assertEqual(self.mark_verified_payment(order["id"], amount=self.total_cents), "applied")
        with SessionLocal() as db:
            parent = db.get(ConsumerOrder, UUID(order["id"]))
            self.transaction, self.order_number = parent.wx_transaction_id, parent.id.hex
        return order

    def claim(self, child, item, quantity, request_id=None, headers=None):
        return self.client.post(f"/api/v1/consumer/merchant-orders/{child}/after-sale", json={
            "reason": "商品存在质量问题申请退款",
            "client_request_id": str(request_id or uuid4()),
            "items": [{"order_item_id": item, "quantity": quantity}],
        }, headers=headers or self.headers)

    def detail(self, order):
        response = self.client.get(f"{self.orders_url}/{order['id']}", headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def review(self, case, decision="approved", headers=None):
        return self.client.post(f"/api/v1/merchant/after-sales/{case}/review", json={
            "decision": decision, "note": "已核对所选商品件数",
        }, headers=headers or self.merchant_headers)

    def send(self, case, action="submit"):
        return self.client.post(f"/api/v1/platform/refunds/{case}/{action}", headers=self.admin_headers)

    def ship(self, child):
        return self.client.post(f"/api/v1/merchant/orders/{child}/ship",
                                json={"carrier": "顺丰", "tracking_number": "SF123456789"},
                                headers=self.merchant_headers)

    def allow_next_submission(self, case):
        with SessionLocal() as db:
            record = db.scalar(select(RefundRecord).where(RefundRecord.after_sale_request_id == UUID(case)))
            record.requested_at -= timedelta(minutes=2)
            db.commit()

    def finish(self, case, cents, *, expect_cooldown=False, result="SUCCESS"):
        self.refund_cents = cents
        settings, gateway = self.configured()
        with settings, gateway, patch.multiple(FakeRefundGateway, bad_amount=False, fail_submit=False, status=result):
            if expect_cooldown:
                wait = self.send(case)
                self.assertEqual(wait.status_code, 409, wait.text)
                self.assertIn("间隔", wait.json()["detail"])
                return
            submitted = self.send(case)
            self.assertEqual(submitted.status_code, 200, submitted.text)
            refund = submitted.json()["refund"]
            self.assertEqual(refund["amount"], f"{Decimal(cents) / 100:.2f}")
            self.assertFalse(refund["funds_settled"])
            if result == "SUCCESS":
                payload = {
                    "mchid": self.mchid, "out_refund_no": refund["out_refund_no"], "out_trade_no": self.order_number,
                    "refund_id": "CI-RF-0000001", "transaction_id": self.transaction, "refund_status": result,
                    "amount": {"refund": cents, "total": self.total_cents},
                }
                with patch.multiple(FakeRefundGateway, callback_event_id=uuid4().hex, callback_data=payload):
                    for _ in range(2):
                        notification = self.client.post("/api/v1/payments/wechat/refund-notify", json={})
                        self.assertEqual(notification.status_code, 204, notification.text)
            checked = self.send(case, "recheck")
            self.assertEqual(checked.status_code, 200, checked.text)
            self.assertEqual(checked.json()["funds_settled"], result == "SUCCESS")

    def test_three_refunds_reverse_only_selected_item_and_keep_shipped_quantities(self):
        with SessionLocal() as db:
            db.get(Product, self.products[0]).price = Decimal("1.01")
            db.get(Product, self.products[1]).store_id = self.stores[0]
            db.commit()
        _, first_token = self.ready(self.products[0], 333)
        self.assertEqual(self.rate(self.products[1], 1000).status_code, 200)
        second_code = self.link(self.products[1]).json()["ref"]
        order = self.place_paid(
            [{"product_id": str(self.products[0]), "quantity": 3}, {"product_id": str(self.products[1]), "quantity": 1}],
            {str(self.products[0]): first_token, str(self.products[1]): self.visit(self.products[1], second_code)},
        )
        store, = order["stores"]
        child = store["id"]
        selected, untouched = [next(item for item in store["items"] if item["product_id"] == str(pid)) for pid in self.products]
        item_id = selected["id"]
        with SessionLocal() as db:
            now = datetime.now(timezone.utc)
            session = LiveSession(store_id=self.stores[0], title="部分退款直播测试", scheduled_at=now)
            db.add(session)
            db.flush()
            sid = session.id
            db.get(OrderItem, UUID(item_id)).live_session_id = sid
            db.commit()

        request_id = uuid4()
        first = self.claim(child, item_id, 1, request_id)
        self.assertEqual(first.status_code, 201, first.text)
        case1 = first.json()["id"]
        self.assertEqual(first.json()["requested_amount"], "1.01")
        self.assertEqual(self.claim(child, item_id, 1, request_id).json()["id"], case1)
        self.assertEqual(self.claim(child, item_id, 2, request_id).status_code, 409)
        self.assertEqual(self.claim(child, item_id, 1).status_code, 409)
        self.assertEqual(self.ship(child).status_code, 409)
        self.assertEqual(self.review(case1).status_code, 200)
        platform = self.client.get("/api/v1/platform/refunds", headers=self.admin_headers).json()
        row = next(row for row in platform["items"] if row["request_id"] == case1)
        self.assertEqual(row["items"][0]["order_item_id"], item_id)
        self.finish(case1, 101)
        self.assertEqual(self.claim(child, item_id, 1, request_id).json()["id"], case1)
        fresh = self.detail(order)["stores"][0]
        self.assertFalse(fresh["after_sale_options"]["whole_order_available"])
        self.assertEqual(next(item["refundable_quantity"] for item in fresh["items"] if item["id"] == item_id), 2)
        self.assertEqual(self.claim(child, item_id, 3).status_code, 409)

        shipped = self.ship(child)
        self.assertEqual(shipped.status_code, 200, shipped.text)
        self.assertEqual({row["product_id"]: row["fulfillment_quantity"] for row in shipped.json()["items"]},
                         {selected["product_id"]: 2, untouched["product_id"]: 1})
        case2 = self.claim(child, item_id, 1).json()["id"]
        self.assertEqual(self.review(case2).status_code, 200)
        self.finish(case2, 101, expect_cooldown=True)
        self.allow_next_submission(case1)
        self.finish(case2, 101)
        case3 = self.claim(child, item_id, 1).json()["id"]
        self.assertEqual(self.review(case3).status_code, 200)
        self.allow_next_submission(case2)
        self.finish(case3, 101)

        fresh = self.detail(order)["stores"][0]
        self.assertEqual(fresh["after_sale_count"], 3)
        self.assertEqual({row["product_id"]: row["shipped_quantity"] for row in fresh["items"]},
                         {selected["product_id"]: 2, untouched["product_id"]: 1})
        self.assertEqual([case["id"] for case in fresh["after_sales"]], [case3, case2, case1])
        self.assertEqual(self.claim(child, item_id, 1).status_code, 409)
        feed_url = "/api/v1/consumer/orders/feed"
        returned = self.client.post(feed_url, json={"filter": "after_sale"}, headers=self.headers)
        self.assertEqual(returned.status_code, 200, returned.text)
        self.assertEqual([row["id"] for row in returned.json()["items"]], [order["id"]])
        self.assertEqual(returned.json()["counts"]["after_sale"], 1)
        received = self.client.post(f"/api/v1/consumer/merchant-orders/{child}/confirm-receipt", headers=self.headers)
        self.assertEqual(received.status_code, 200, received.text)
        reviewed = self.client.post(feed_url, json={"filter": "review", "reviewed_item_ids": [untouched["id"]]}, headers=self.headers)
        self.assertEqual(reviewed.status_code, 200, reviewed.text)
        self.assertEqual(reviewed.json()["items"], [])
        self.assertEqual(reviewed.json()["counts"]["review"], 0)
        with SessionLocal() as db:
            entries = list(db.scalars(select(AffiliateLedgerEntry).where(
                AffiliateLedgerEntry.order_item_id.in_([UUID(item_id), UUID(untouched["id"])]),
            )))
            self.assertEqual({str(entry.after_sale_request_id): entry.amount_cents for entry in entries if entry.kind == "reversed"},
                             {case1: -4, case2: -3, case3: -3})
            self.assertEqual(sum(entry.amount_cents for entry in entries), 199)
            self.assertEqual(db.get(OrderItem, UUID(item_id)).shipped_quantity, 2)
            self.assertEqual(session_metrics(db, [sid])[sid]["refund_amount"], "3.03")
        self.assertEqual(self.stock(self.products[0]), 2)

    def test_invalid_items_concurrent_requests_and_closed_refunds_release_quantity(self):
        order = self.place_paid([{"product_id": str(pid), "quantity": 1} for pid in self.products])
        one, two = order["stores"]
        item = one["items"][0]["id"]
        self.assertEqual(self.claim(one["id"], two["items"][0]["id"], 1).status_code, 422)
        self.assertEqual(self.claim(one["id"], item, 1, headers=self.other_headers).status_code, 404)
        self.assertEqual(self.claim(one["id"], item, 2).status_code, 409)
        with ThreadPoolExecutor(max_workers=2) as pool:
            attempts = list(pool.map(lambda _: self.claim(one["id"], item, 1), range(2)))
        self.assertEqual(sorted(response.status_code for response in attempts), [201, 409])
        case = next(response.json()["id"] for response in attempts if response.status_code == 201)
        self.assertEqual(self.review(case, headers=self.foreign_merchant).status_code, 404)
        self.assertEqual(self.review(case).status_code, 200)
        cents = int(Decimal(one["subtotal_amount"]) * 100)
        self.finish(case, cents, result="CLOSED")
        again = self.claim(one["id"], item, 1)
        self.assertEqual(again.status_code, 201, again.text)
        retry = again.json()["id"]
        self.assertEqual(self.review(retry).status_code, 200)
        self.allow_next_submission(case)
        self.finish(retry, cents)
        self.assertEqual(self.ship(one["id"]).status_code, 409)
        self.assertEqual(self.ship(two["id"]).status_code, 200)

    def test_refund_cannot_spend_another_shops_share_of_the_payment(self):
        order = self.place_paid([{"product_id": str(pid), "quantity": 1} for pid in self.products])
        one, _ = order["stores"]
        case = self.claim(one["id"], one["items"][0]["id"], 1).json()["id"]
        self.assertEqual(self.review(case).status_code, 200)
        with SessionLocal() as db:
            db.get(AfterSaleRequest, UUID(case)).requested_amount += Decimal("0.01")
            db.commit()
        settings, gateway = self.configured()
        with settings, gateway:
            denied = self.send(case)
            self.assertEqual(denied.status_code, 409, denied.text)
            self.assertIn("超过本店订单金额", denied.json()["detail"])
        with SessionLocal() as db:
            self.assertIsNone(db.scalar(select(RefundRecord.id).where(RefundRecord.after_sale_request_id == UUID(case))))

    def test_payment_cap_counts_refunds_from_all_stores(self):
        order = self.place_paid([{"product_id": str(pid), "quantity": 1} for pid in self.products])
        one, two = order["stores"]
        first = self.claim(one["id"], one["items"][0]["id"], 1).json()["id"]
        second = self.claim(two["id"], two["items"][0]["id"], 1).json()["id"]
        self.assertEqual(self.review(first).status_code, 200)
        self.assertEqual(self.review(second).status_code, 200)
        self.finish(first, int(Decimal(one["subtotal_amount"]) * 100))
        self.allow_next_submission(first)

        # Even an inconsistent historical approval cannot exceed the original payment.
        with SessionLocal() as db:
            ticket = db.get(AfterSaleRequest, UUID(second))
            ticket.requested_amount += Decimal("0.01")
            db.commit()
        settings, gateway = self.configured()
        with settings, gateway:
            denied = self.send(second)
            self.assertEqual(denied.status_code, 409, denied.text)
            self.assertIn("超过原交易金额", denied.json()["detail"])
        with SessionLocal() as db:
            self.assertIsNone(db.scalar(select(RefundRecord.id).where(RefundRecord.after_sale_request_id == UUID(second))))

"""Safe expiry reconciliation tests. Requires the disposable CI PostgreSQL database."""
import os
import uuid
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier, Event
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import func, select

from app.api.v1.routes import payment_investigations, payments
from app.core.security import create_platform_access_token
from app.db.session import SessionLocal
from app.models.inventory_movement import InventoryMovement
from app.models.order import ConsumerOrder, MerchantOrder
from app.models.order_expiry_event import OrderExpiryEvent
from app.models.payment_notification import PaymentNotification
from app.models.product import Product
from app.models.user import User
from app.scripts.expire_orders import run_once
from app.services.payment_flow import apply_verified_payment
from app.services.payment_status import scan_pending_payments
from app.services.wechatpay import GatewayError
from test_phase6b_db import PaymentFulfillmentDatabaseTests


class FakeGateway:
    mchid = "CI_MCH"
    appid = "CI_APP"

    def __init__(self, responses=None, close_error=None):
        self.responses = list(responses or [])
        self.close_error = close_error
        self.queried = 0
        self.closed = 0

    def query(self, out_trade_no: str) -> dict:
        self.queried += 1
        if not self.responses:
            raise GatewayError("No simulated response")
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    def close(self, out_trade_no: str) -> None:
        self.closed += 1
        if self.close_error:
            raise self.close_error


@unittest.skipUnless(os.environ.get("XIANLINJI_RUN_DB_TESTS") == "1", "Disposable CI PostgreSQL only")
class OrderExpiryWorkerDatabaseTests(unittest.TestCase):
    setUp = PaymentFulfillmentDatabaseTests.setUp
    payload = PaymentFulfillmentDatabaseTests.payload
    stock = PaymentFulfillmentDatabaseTests.stock
    order = PaymentFulfillmentDatabaseTests.order
    paid_provider_data = PaymentFulfillmentDatabaseTests.paid_provider_data

    def make_overdue(self, order_id: str, *, initiated: bool = False) -> None:
        with SessionLocal() as db:
            row = db.get(ConsumerOrder, uuid.UUID(order_id))
            row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=10)
            if initiated:
                row.payment_initiated_at = datetime.now(timezone.utc) - timedelta(minutes=20)
            db.commit()

    def current(self, order_id: str) -> ConsumerOrder:
        with SessionLocal() as db:
            return db.get(ConsumerOrder, uuid.UUID(order_id))

    def attempts(self, order_id: str) -> list[OrderExpiryEvent]:
        with SessionLocal() as db:
            return list(db.scalars(select(OrderExpiryEvent).where(
                OrderExpiryEvent.consumer_order_id == uuid.UUID(order_id),
            )).all())

    def flow(self, order_id: str, *states: str) -> FakeGateway:
        responses = [{
            "out_trade_no": uuid.UUID(order_id).hex,
            "mchid": "CI_MCH", "appid": "CI_APP", "trade_state": state,
        } for state in states]
        return FakeGateway(responses)

    def refresh(self, order, headers=None):
        return self.client.post(f"/api/v1/consumer/orders/{order['id']}/payment-status/refresh",
                                headers=self.headers if headers is None else headers)

    def test_refresh_is_owner_only_and_deduplicates_provider_calls(self):
        order = self.order()
        gateway = self.flow(order["id"], "USERPAYING")
        with patch.object(payments, "WechatPay", return_value=gateway):
            self.assertEqual(self.refresh(order, self.other_headers).status_code, 404)
            self.assertEqual(self.refresh(order, {}).status_code, 401)
            self.assertEqual(self.refresh(order).json()["retry_after_seconds"], 0)
            self.assertEqual(gateway.queried, 0)
            self.make_overdue(order["id"], initiated=True)
            start = Barrier(2)

            def concurrent_refresh(_):
                start.wait(timeout=5)
                return self.refresh(order)

            with ThreadPoolExecutor(max_workers=2) as pool:
                responses = list(pool.map(concurrent_refresh, range(2)))
        for response in responses:
            self.assertEqual(response.status_code, 200, response.text)
            self.assertTrue(response.json()["order"]["payment_pending_confirmation"])
            self.assertFalse(response.json()["order"]["payment_requires_review"])
            self.assertGreater(response.json()["retry_after_seconds"], 0)
        self.assertEqual(gateway.queried, 1)
        self.assertEqual(len(self.attempts(order["id"])), 1)
        self.assertEqual(self.stock(self.products[0]), 3)

    def test_automatic_preexpiry_lookup_applies_delayed_payment(self):
        order = self.order()
        gateway = FakeGateway([self.paid_provider_data(order["id"])])
        with SessionLocal() as db:
            row = db.get(ConsumerOrder, uuid.UUID(order["id"]))
            row.payment_initiated_at = datetime.now(timezone.utc) - timedelta(minutes=2)
            db.commit()
        self.assertEqual(scan_pending_payments(1, gateway_factory=lambda: gateway), {"paid": 1})
        self.assertEqual(scan_pending_payments(1, gateway_factory=lambda: gateway), {})
        self.assertEqual(gateway.queried, 1)
        saved = self.refresh(order).json()
        self.assertEqual(saved["order"]["status"], "paid")
        self.assertEqual(saved["order"]["stores"][0]["status"], "awaiting_fulfillment")
        self.assertEqual(saved["retry_after_seconds"], 0)

    def test_refresh_preserves_unknown_and_amount_mismatch(self):
        order = self.order()
        self.make_overdue(order["id"], initiated=True)
        invalid = self.paid_provider_data(order["id"], amount=2400)
        gateway = FakeGateway([GatewayError("network timeout"), invalid])
        with patch.object(payments, "WechatPay", return_value=gateway):
            unresolved = self.refresh(order)
            self.assertEqual(unresolved.status_code, 200, unresolved.text)
            self.assertTrue(unresolved.json()["order"]["payment_pending_confirmation"])
            self.assertFalse(unresolved.json()["order"]["payment_requires_review"])
            with SessionLocal() as db:
                event, = db.scalars(select(OrderExpiryEvent).where(
                    OrderExpiryEvent.consumer_order_id == uuid.UUID(order["id"]),
                )).all()
                self.assertEqual(event.exception_code, "payment_query_failed")
                event.created_at -= timedelta(minutes=2)
                db.commit()
            mismatch = self.refresh(order)
            self.assertEqual(mismatch.status_code, 200, mismatch.text)
            self.assertEqual(mismatch.json()["order"]["status"], "pending_payment")
            self.assertTrue(mismatch.json()["order"]["payment_requires_review"])
        gateway = self.flow(order["id"], "CLOSED")
        result = run_once(target_order_id=uuid.UUID(order["id"]), gateway_factory=lambda: gateway)
        self.assertEqual(result["held"], 1)
        self.assertEqual(self.current(order["id"]).payment_exception, "amount_mismatch")
        self.assertEqual(self.stock(self.products[0]), 3)

    def test_refresh_racing_expiry_and_repeated_callback_only_applies_once(self):
        order = self.order()
        self.make_overdue(order["id"], initiated=True)
        signed = self.paid_provider_data(order["id"])
        gateway = FakeGateway([signed])
        querying, allow_result = Event(), Event()
        query = gateway.query

        def pause(trade):
            querying.set()
            if not allow_result.wait(6):
                raise AssertionError("timed out waiting for concurrent expiry")
            return query(trade)

        gateway.query = pause
        gateway.decode_callback = lambda *_: ("late-callback-" + order["id"], signed)
        with patch.object(payments, "WechatPay", return_value=gateway), ThreadPoolExecutor(max_workers=2) as pool:
            refresh = pool.submit(self.refresh, order)
            try:
                self.assertTrue(querying.wait(5))
                expiry_gateway = self.flow(order["id"], "CLOSED")
                expiry = run_once(target_order_id=uuid.UUID(order["id"]), gateway_factory=lambda: expiry_gateway)
                self.assertEqual(expiry["expired"], 0)
                self.assertEqual(expiry_gateway.queried, 0)
                callback = pool.submit(self.client.post, "/api/v1/payments/wechat/notify")
            finally:
                allow_result.set()
            self.assertEqual(refresh.result(timeout=6).json()["order"]["status"], "paid")
            self.assertEqual(callback.result(timeout=6).status_code, 204)
            self.assertEqual(self.client.post("/api/v1/payments/wechat/notify").status_code, 204)
        self.assertEqual(self.stock(self.products[0]), 3)
        self.assertEqual([row.outcome for row in self.attempts(order["id"])], ["payment_query_paid"])
        with SessionLocal() as db:
            rows = db.scalars(select(PaymentNotification).where(
                PaymentNotification.consumer_order_id == uuid.UUID(order["id"]),
            )).all()
            self.assertEqual([row.outcome for row in rows], ["duplicate"])

    def test_uninitiated_expired_and_stock_released_once(self):
        order = self.order()
        self.make_overdue(order["id"])
        self.assertEqual(self.stock(self.products[0]), 3)
        result = run_once(batch_size=200, gateway_factory=lambda: FakeGateway(), target_order_id=uuid.UUID(order['id']))
        self.assertGreaterEqual(result["expired"], 1)
        self.assertEqual(self.current(order["id"]).status, "expired")
        self.assertEqual(self.stock(self.products[0]), 5)
        second = run_once(batch_size=200, gateway_factory=lambda: FakeGateway(), target_order_id=uuid.UUID(order['id']))
        self.assertEqual(self.stock(self.products[0]), 5)
        with SessionLocal() as db:
            count = db.scalar(select(func.count(InventoryMovement.id)).where(
                InventoryMovement.reason == "订单超时释放 " + order["id"],
            ))
            self.assertEqual(count, 1)
            children = db.scalars(select(MerchantOrder).where(
                MerchantOrder.consumer_order_id == uuid.UUID(order["id"]),
            )).all()
            self.assertTrue(all(child.status == "expired" for child in children))
        forbidden = self.client.get("/api/v1/consumer/orders/" + order["id"], headers=self.other_headers)
        self.assertEqual(forbidden.status_code, 404)

    def test_uninitiated_with_payment_anomaly_never_releases(self):
        order = self.order()
        self.make_overdue(order["id"])
        with SessionLocal() as db:
            row = db.get(ConsumerOrder, uuid.UUID(order["id"]))
            row.payment_exception = "payment_not_initiated"
            db.commit()
        run_once(batch_size=200, gateway_factory=lambda: FakeGateway(), target_order_id=uuid.UUID(order["id"]))
        self.assertEqual(self.current(order["id"]).status, "pending_payment")
        self.assertEqual(self.stock(self.products[0]), 3)

    def test_notpay_close_unconfirmed_keeps_inventory(self):
        order = self.order()
        self.make_overdue(order["id"], initiated=True)
        gateway = self.flow(order["id"], "NOTPAY", "NOTPAY")
        run_once(batch_size=200, gateway_factory=lambda: gateway, target_order_id=uuid.UUID(order["id"]))
        self.assertEqual(gateway.closed, 1)
        self.assertEqual(self.current(order["id"]).status, "pending_payment")
        self.assertEqual(self.stock(self.products[0]), 3)
        self.assertTrue(any(e.exception_code == "expiry_close_unconfirmed" for e in self.attempts(order["id"])))

    def test_initiated_without_gateway_never_releases(self):
        order = self.order()
        self.make_overdue(order["id"], initiated=True)
        def unavailable():
            raise HTTPException(503, "configuration unavailable")
        result = run_once(batch_size=200, gateway_factory=unavailable, target_order_id=uuid.UUID(order['id']))
        self.assertGreaterEqual(result["held"], 1)
        self.assertEqual(self.current(order["id"]).status, "pending_payment")
        self.assertEqual(self.stock(self.products[0]), 3)
        self.assertEqual(self.current(order["id"]).payment_exception, "expiry_gateway_unavailable")
        self.assertTrue(any(e.exception_code == "expiry_gateway_unavailable" for e in self.attempts(order["id"])))

    def test_initiated_notpay_closes_only_after_signed_closed_requery(self):
        order = self.order()
        self.make_overdue(order["id"], initiated=True)
        gateway = self.flow(order["id"], "NOTPAY", "CLOSED")
        result = run_once(batch_size=200, gateway_factory=lambda: gateway, target_order_id=uuid.UUID(order['id']))
        self.assertEqual(gateway.closed, 1)
        self.assertEqual(gateway.queried, 2)
        self.assertEqual(self.current(order["id"]).status, "expired")
        self.assertEqual(self.stock(self.products[0]), 5)
        self.assertTrue(any(e.outcome == "confirmed_closed" for e in self.attempts(order["id"])))
        run_once(batch_size=200, gateway_factory=lambda: gateway, target_order_id=uuid.UUID(order['id']))
        self.assertEqual(self.stock(self.products[0]), 5)

    def test_close_failure_and_unconfirmed_query_keep_stock(self):
        order = self.order()
        self.make_overdue(order["id"], initiated=True)
        gateway = self.flow(order["id"], "NOTPAY")
        gateway.close_error = GatewayError("timeout")
        run_once(batch_size=200, gateway_factory=lambda: gateway, target_order_id=uuid.UUID(order['id']))
        self.assertEqual(self.current(order["id"]).status, "pending_payment")
        self.assertEqual(self.stock(self.products[0]), 3)
        self.assertTrue(any(e.exception_code == "expiry_close_failed" for e in self.attempts(order["id"])))

    def test_paid_provider_result_preserves_inventory_and_updates_status(self):
        order = self.order()
        self.make_overdue(order["id"], initiated=True)
        signed = self.paid_provider_data(order["id"])
        gateway = FakeGateway([signed])
        run_once(batch_size=200, gateway_factory=lambda: gateway, target_order_id=uuid.UUID(order['id']))
        self.assertEqual(self.current(order["id"]).status, "paid")
        self.assertEqual(self.stock(self.products[0]), 3)
        with SessionLocal() as db:
            child = db.scalar(select(MerchantOrder).where(
                MerchantOrder.consumer_order_id == uuid.UUID(order["id"]),
            ))
            self.assertEqual(child.status, "awaiting_fulfillment")

    def test_invalid_amount_paid_provider_data_never_marks_paid(self):
        order = self.order()
        self.make_overdue(order["id"], initiated=True)
        invalid = self.paid_provider_data(order["id"], amount=2400)
        run_once(batch_size=200, gateway_factory=lambda: FakeGateway([invalid]), target_order_id=uuid.UUID(order['id']))
        self.assertEqual(self.current(order["id"]).status, "pending_payment")
        self.assertEqual(self.current(order["id"]).payment_exception, "amount_mismatch")
        self.assertEqual(self.stock(self.products[0]), 3)

    def test_remote_identity_mismatch_and_ambiguous_states_hold(self):
        order = self.order()
        self.make_overdue(order["id"], initiated=True)
        bad = self.flow(order["id"], "CLOSED").responses[0]
        bad["mchid"] = "OTHER_MERCHANT"
        run_once(batch_size=200, gateway_factory=lambda: FakeGateway([bad]), target_order_id=uuid.UUID(order['id']))
        self.assertEqual(self.current(order["id"]).status, "pending_payment")
        self.assertEqual(self.stock(self.products[0]), 3)
        self.assertTrue(any(e.exception_code == "expiry_provider_mismatch" for e in self.attempts(order["id"])))

    def test_platform_closed_recheck_preserves_unresolved_payment_anomaly(self):
        order = self.order()
        order_id = uuid.UUID(order["id"])
        self.make_overdue(order["id"], initiated=True)
        with SessionLocal() as db:
            db.get(User, self.other_id).is_platform_admin = True
            db.get(ConsumerOrder, order_id).payment_exception = "amount_mismatch"
            db.commit()
        token, _ = create_platform_access_token(self.other_id)
        url = f"/api/v1/platform/payment-anomalies/{order_id}/recheck"
        gateway = self.flow(order["id"], "CLOSED", "CLOSED")
        headers = {"Authorization": "Bearer " + token}
        with patch.object(payment_investigations, "WechatPay", return_value=gateway):
            result = self.client.post(url, headers=headers)
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(result.json()["result"], "needs_manual_review")
            self.assertEqual(self.stock(self.products[0]), 3)
            with SessionLocal() as db:
                db.get(ConsumerOrder, order_id).payment_exception = "expiry_query_failed"
                db.commit()
            result = self.client.post(url, headers=headers)
            self.assertEqual(result.json()["result"], "confirmed_closed_stock_released")
        self.assertEqual(self.current(order["id"]).status, "expired")
        self.assertIsNone(self.current(order["id"]).payment_exception)
        self.assertEqual(self.stock(self.products[0]), 5)

    def test_already_verified_paid_is_never_expired(self):
        order = self.order()
        self.make_overdue(order["id"], initiated=True)
        with SessionLocal() as db:
            row = db.scalar(select(ConsumerOrder).where(ConsumerOrder.id == uuid.UUID(order["id"])).with_for_update())
            self.assertEqual(apply_verified_payment(db, row, self.paid_provider_data(order["id"]),
                merchant_id="CI_MCH", appid="CI_APP"), "applied")
            db.commit()
        run_once(batch_size=200, gateway_factory=lambda: FakeGateway(), target_order_id=uuid.UUID(order['id']))
        self.assertEqual(self.current(order["id"]).status, "paid")
        self.assertEqual(self.stock(self.products[0]), 3)

    def test_two_workers_never_release_same_stock_twice(self):
        order = self.order()
        self.make_overdue(order["id"])
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: run_once(batch_size=200, gateway_factory=lambda: FakeGateway(), target_order_id=uuid.UUID(order['id'])), range(2)))
        self.assertEqual(self.current(order["id"]).status, "expired")
        self.assertEqual(self.stock(self.products[0]), 5)
        with SessionLocal() as db:
            count = db.scalar(select(func.count(InventoryMovement.id)).where(
                InventoryMovement.reason == "订单超时释放 " + order["id"],
            ))
            self.assertEqual(count, 1)


if __name__ == "__main__":
    unittest.main()

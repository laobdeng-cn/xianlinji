"""Phase 6C: PostgreSQL transaction and refund authorization regression tests.

Synthetic provider responses are injected ONLY in disposable CI integration DB.
The production API has no fake-paid, fake-refund, or manual settlement endpoint.
"""
import os
import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import func, select

from app.core.security import create_access_token, create_platform_access_token
from app.db.session import SessionLocal
from app.models.order import ConsumerOrder
from app.models.refund import RefundEvent, RefundRecord
from app.models.user import User
from app.services.wechatpay import GatewayError
from test_phase6b_db import PaymentFulfillmentDatabaseTests


class FakeRefundGateway:
    mchid = "CI_MCH"
    appid = "CI_APP"
    status = "PROCESSING"
    bad_amount = False
    fail_submit = False
    submissions = 0
    callback_event_id = "CI-refund-callback"
    callback_data = {}

    def refund(self, out_refund_no, transaction_id, refund_cents, total_cents, notify_url):
        FakeRefundGateway.submissions += 1
        if FakeRefundGateway.fail_submit:
            raise GatewayError("Simulated timeout with unknown provider outcome")
        return {
            "refund_id": "CI-RF-0000001", "out_refund_no": out_refund_no,
            "transaction_id": transaction_id,
            "out_trade_no": self.order_number,
            "amount": {"refund": refund_cents, "total": total_cents, "currency": "CNY"},
            "status": "PROCESSING",
        }

    def query_refund(self, out_refund_no):
        return {
            "refund_id": "CI-RF-0000001", "out_refund_no": out_refund_no,
            "transaction_id": self.transaction,
            "out_trade_no": self.order_number,
            "amount": {
                "refund": self.refund_cents - (1 if FakeRefundGateway.bad_amount else 0),
                "total": self.total_cents, "currency": "CNY",
            },
            "status": FakeRefundGateway.status,
        }

    def decode_refund_callback(self, headers, raw):
        return FakeRefundGateway.callback_event_id, FakeRefundGateway.callback_data


@unittest.skipUnless(os.getenv("XIANLINJI_RUN_DB_TESTS") == "1", "Disposable CI database only")
class Phase6CRefundTests(unittest.TestCase):
    setUp = PaymentFulfillmentDatabaseTests.setUp
    payload = PaymentFulfillmentDatabaseTests.payload
    stock = PaymentFulfillmentDatabaseTests.stock
    order = PaymentFulfillmentDatabaseTests.order
    paid_provider_data = PaymentFulfillmentDatabaseTests.paid_provider_data
    mark_verified_payment = PaymentFulfillmentDatabaseTests.mark_verified_payment

    def merchant_headers(self):
        token, _ = create_access_token(self.owner_id, self.merchant_id)
        return {"Authorization": "Bearer " + token}

    def platform_headers(self):
        with SessionLocal() as db:
            reviewer = db.get(User, self.other_id)
            reviewer.is_platform_admin = True
            db.commit()
        token, _ = create_platform_access_token(self.other_id)
        return {"Authorization": "Bearer " + token}

    def approved_case(self):
        order = self.order()
        child = order["stores"][0]["id"]
        self.assertEqual(self.mark_verified_payment(order["id"]), "applied")
        result = self.client.post("/api/v1/consumer/merchant-orders/" + child + "/after-sale",
                                  json={"reason": "包装破损，商品到货状态不符合约定"}, headers=self.headers)
        self.assertEqual(result.status_code, 201, result.text)
        ticket = result.json()
        reviewed = self.client.post("/api/v1/merchant/after-sales/" + ticket["id"] + "/review",
                                    json={"decision": "approved", "note": "确认该订单符合售后申请要求"},
                                    headers=self.merchant_headers())
        self.assertEqual(reviewed.status_code, 200, reviewed.text)
        with SessionLocal() as db:
            row = db.get(ConsumerOrder, uuid.UUID(order["id"]))
            self.transaction = row.wx_transaction_id
            self.order_number = row.id.hex
            self.refund_cents = 2500
            self.total_cents = 2500
        return order, ticket

    def configured(self):
        settings = SimpleNamespace(wechat_pay_refund_notify_url="https://merchant.example/api/v1/payments/wechat/refund-notify")
        return (
            patch("app.api.v1.routes.refunds.get_settings", return_value=settings),
            patch("app.api.v1.routes.refunds.WechatPay", return_value=self),
        )

    # FakeRefundGateway delegates HTTP-like gateway methods via test instance.
    refund = FakeRefundGateway.refund
    query_refund = FakeRefundGateway.query_refund
    decode_refund_callback = FakeRefundGateway.decode_refund_callback
    mchid = FakeRefundGateway.mchid
    appid = FakeRefundGateway.appid

    def test_no_credentials_and_role_isolation(self):
        order, ticket = self.approved_case()
        case = ticket["id"]
        self.assertEqual(self.client.get("/api/v1/platform/refunds", headers=self.headers).status_code, 401)
        self.assertEqual(self.client.get("/api/v1/platform/refunds", headers=self.merchant_headers()).status_code, 401)
        platform = self.platform_headers()
        queue = self.client.get("/api/v1/platform/refunds", headers=platform)
        self.assertEqual(queue.status_code, 200, queue.text)
        self.assertGreaterEqual(queue.json()["total"], 1)
        self.assertTrue(any(row["request_id"] == case for row in queue.json()["items"]))
        blocked = self.client.post("/api/v1/platform/refunds/" + case + "/submit", headers=platform)
        self.assertEqual(blocked.status_code, 503)
        with SessionLocal() as db:
            self.assertEqual(db.scalar(select(func.count(RefundRecord.id)).where(RefundRecord.after_sale_request_id == uuid.UUID(case))), 0)
        self.assertEqual(self.stock(self.products[0]), 3)

    def test_one_submit_stable_key_then_verified_success(self):
        order, ticket = self.approved_case()
        platform = self.platform_headers()
        FakeRefundGateway.submissions = 0
        FakeRefundGateway.status = "PROCESSING"
        FakeRefundGateway.bad_amount = False
        FakeRefundGateway.fail_submit = False
        settings_patch, gateway_patch = self.configured()
        with settings_patch, gateway_patch:
            url = "/api/v1/platform/refunds/" + ticket["id"]
            first = self.client.post(url + "/submit", headers=platform)
            self.assertEqual(first.status_code, 200, first.text)
            self.assertEqual(first.json()["refund"]["status"], "processing")
            self.assertFalse(first.json()["refund"]["funds_settled"])
            second = self.client.post(url + "/submit", headers=platform)
            self.assertEqual(second.status_code, 200, second.text)
            self.assertEqual(FakeRefundGateway.submissions, 1)
            self.assertEqual(first.json()["refund"]["out_refund_no"], second.json()["refund"]["out_refund_no"])
            buyer = self.client.get("/api/v1/consumer/orders/" + order["id"], headers=self.headers)
            self.assertEqual(buyer.json()["stores"][0]["after_sale"]["refund"]["status"], "processing")
            FakeRefundGateway.status = "SUCCESS"
            checked = self.client.post(url + "/recheck", headers=platform)
            self.assertEqual(checked.status_code, 200, checked.text)
            self.assertEqual(checked.json()["status"], "succeeded")
            self.assertTrue(checked.json()["funds_settled"])
            still = self.client.post(url + "/recheck", headers=platform)
            self.assertEqual(still.status_code, 200)
            self.assertEqual(self.stock(self.products[0]), 3)
            buyer = self.client.get("/api/v1/consumer/orders/" + order["id"], headers=self.headers)
            self.assertTrue(buyer.json()["stores"][0]["after_sale"]["funds_settled"])
        with SessionLocal() as db:
            self.assertEqual(db.scalar(select(func.count(RefundRecord.id)).where(RefundRecord.after_sale_request_id == uuid.UUID(ticket["id"]))), 1)

    def test_provider_amount_mismatch_blocks_success(self):
        order, ticket = self.approved_case()
        platform = self.platform_headers()
        FakeRefundGateway.status = "SUCCESS"
        FakeRefundGateway.bad_amount = True
        FakeRefundGateway.fail_submit = False
        settings_patch, gateway_patch = self.configured()
        with settings_patch, gateway_patch:
            url = "/api/v1/platform/refunds/" + ticket["id"]
            self.assertEqual(self.client.post(url + "/submit", headers=platform).status_code, 200)
            bad = self.client.post(url + "/recheck", headers=platform)
            self.assertEqual(bad.status_code, 409, bad.text)
        with SessionLocal() as db:
            record = db.scalar(select(RefundRecord).where(RefundRecord.after_sale_request_id == uuid.UUID(ticket["id"])))
            self.assertEqual(record.state, "processing")
            self.assertEqual(record.exception_code, "refund_provider_payload_mismatch")
        self.assertEqual(self.stock(self.products[0]), 3)

    def test_uncertain_submission_not_duplicated(self):
        order, ticket = self.approved_case()
        platform = self.platform_headers()
        FakeRefundGateway.submissions = 0
        FakeRefundGateway.fail_submit = True
        FakeRefundGateway.bad_amount = False
        settings_patch, gateway_patch = self.configured()
        with settings_patch, gateway_patch:
            url = "/api/v1/platform/refunds/" + ticket["id"] + "/submit"
            result = self.client.post(url, headers=platform)
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(result.json()["refund"]["status"], "verification_required")
            repeat = self.client.post(url, headers=platform)
            self.assertEqual(repeat.status_code, 200)
            self.assertEqual(FakeRefundGateway.submissions, 1)
        with SessionLocal() as db:
            self.assertEqual(db.scalar(select(func.count(RefundRecord.id)).where(RefundRecord.after_sale_request_id == uuid.UUID(ticket['id']))), 1)

    def test_callback_is_deduplicated_and_requires_correct_amount(self):
        order, ticket = self.approved_case()
        platform = self.platform_headers()
        FakeRefundGateway.fail_submit = False
        FakeRefundGateway.bad_amount = False
        settings_patch, gateway_patch = self.configured()
        with settings_patch, gateway_patch:
            url = "/api/v1/platform/refunds/" + ticket["id"]
            submitted = self.client.post(url + "/submit", headers=platform).json()
            FakeRefundGateway.callback_event_id = "CI-refund-" + uuid.uuid4().hex
            FakeRefundGateway.callback_data = {
                "mchid": "CI_MCH", "out_refund_no": submitted["refund"]["out_refund_no"],
                "refund_id": "CI-RF-0000001", "out_trade_no": self.order_number,
                "transaction_id": self.transaction, "refund_status": "SUCCESS",
                "amount": {"refund": 2500, "total": 2500, "currency": "CNY"},
            }
            callback = "/api/v1/payments/wechat/refund-notify"
            first = self.client.post(callback, content=b"CI-verification-stub")
            second = self.client.post(callback, content=b"CI-verification-stub")
            self.assertEqual(first.status_code, 204, first.text)
            self.assertEqual(second.status_code, 204, second.text)
            with SessionLocal() as db:
                record = db.scalar(select(RefundRecord).where(
                    RefundRecord.after_sale_request_id == uuid.UUID(ticket["id"]),
                ))
                self.assertEqual(record.state, "succeeded")
                count = db.scalar(select(func.count(RefundEvent.id)).where(
                    RefundEvent.provider_event_id == FakeRefundGateway.callback_event_id,
                ))
                self.assertEqual(count, 1)

    def test_logistics_progress_is_idempotent_and_non_regressive(self):
        order = self.order()
        child = order["stores"][0]["id"]
        self.assertEqual(self.mark_verified_payment(order["id"]), "applied")
        merchant = self.merchant_headers()
        self.assertEqual(self.client.post("/api/v1/merchant/orders/" + child + "/ship",
            json={"carrier": "顺丰", "tracking_number": "SF1234567"}, headers=merchant).status_code, 200)
        url = "/api/v1/merchant/orders/" + child + "/logistics"
        payload = {"event_type": "in_transit", "description": "商家确认包裹运输途中"}
        first = self.client.post(url, json=payload, headers=merchant)
        second = self.client.post(url, json=payload, headers=merchant)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(len(second.json()["items"]), 2)
        backward = self.client.post(url, json={"event_type": "picked_up", "description": "错误回退到之前的揽件阶段"}, headers=merchant)
        self.assertEqual(backward.status_code, 409)
        other = self.client.get(url, headers=self.headers)
        self.assertEqual(other.status_code, 401)


if __name__ == "__main__":
    unittest.main()

"""PostgreSQL checks for commission maturity, payout audit and refund races."""

import os
import base64
import secrets
import hmac
import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from hashlib import sha256
from unittest.mock import patch
from uuid import UUID, uuid4

import httpx
from pydantic import SecretStr
import test_affiliate_db as fixtures
import test_phase6b_payment_crypto as crypto_fixtures

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models.order import MerchantOrder
from app.models.withdrawal import CommissionPayoutAttempt, CommissionWithdrawal
from app.services.affiliate import utc_now
from app.services.wechat_time import SHANGHAI
from app.services.wechat_commission_channel import recipient_reference, verification_enabled


@unittest.skipUnless(os.environ.get("XIANLINJI_RUN_DB_TESTS") == "1", "Requires isolated PostgreSQL")
class WithdrawalTests(unittest.TestCase):
    fixture = fixtures.AffiliateDatabaseTests
    setUp = fixture.setUp
    payload = fixture.payload
    place = fixture.place
    ready = fixture.ready
    rate = fixture.rate
    apply = fixture.apply
    approve = fixture.approve
    link = fixture.link
    visit = fixture.visit
    located_order = fixture.located_order
    paid_provider_data = fixture.paid_provider_data
    mark_verified_payment = fixture.mark_verified_payment
    confirm_refund = fixture.confirm_refund
    ledger = fixture.ledger
    query_refund = fixture.query_refund
    configured = fixture.configured
    refund = fixture.refund
    mchid = fixture.mchid
    orders_url = fixture.orders_url
    consumer = fixture.consumer
    merchant = fixture.merchant
    platform = fixture.platform
    withdraw_url = "/api/v1/consumer/affiliate/withdrawals"
    platform_url = "/api/v1/platform/affiliate/withdrawals"

    def allow_manual_pay(self):
        settings = get_settings()
        self.addCleanup(setattr, settings, "affiliate_manual_payout_enabled", settings.affiliate_manual_payout_enabled)
        settings.affiliate_manual_payout_enabled = True

    def allow_sandbox_pay(self):
        settings = get_settings()
        self.enterContext(patch.object(settings, "affiliate_sandbox_payout_enabled", True))
        self.enterContext(patch.dict(os.environ, {"XIANLINJI_PREPROD_SIMULATED": "1"}))

    def payout(self, row, action, attempt=None, key=None, *, headers=None, note="隔离模拟账务操作"):
        return self.client.post(f"{self.platform_url}/{row['id']}/payout", headers=headers or self.admin_headers, json={
            "expected_revision": row["revision"], "action": action, "request_id": str(key or uuid4()),
            "attempt_id": attempt, "note": note,
        })

    def run_payout(self, row, action, attempt=None, key=None):
        response = self.payout(row, action, attempt, key)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def paid_order(self, token=None):
        product_id = self.products[0]
        if token is None:
            _, token = self.ready(product_id)
        order = self.located_order(self.payload(), {str(product_id): token})
        self.assertEqual(self.mark_verified_payment(order["id"], 2500), "applied")
        return order, token

    def receive(self, order, age_days=8):
        child_id = order["stores"][0]["id"]
        sent = self.client.post(f"/api/v1/merchant/orders/{child_id}/ship", headers=self.merchant_headers,
                                json={"carrier": "中通", "tracking_number": "ZT-10020"})
        self.assertEqual(sent.status_code, 200, sent.text)
        result = self.client.post(f"/api/v1/consumer/merchant-orders/{child_id}/confirm-receipt", headers=self.headers)
        self.assertEqual(result.status_code, 200, result.text)
        self.age(child_id, age_days)
        return child_id

    def age(self, child_id, days):
        with SessionLocal() as db, db.begin():
            db.get(MerchantOrder, UUID(child_id)).completed_at = utc_now() - timedelta(days=days)

    def wallet(self, headers=None):
        response = self.client.get(self.consumer + "/balance", headers=headers or self.other_headers)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def request(self, amount="1.00", request_id=None, headers=None):
        return self.client.post(self.withdraw_url, headers=headers or self.other_headers,
                                json={"amount": amount, "client_request_id": str(request_id or uuid4())})

    def action(self, row, action, reference=None, headers=None):
        return self.client.post(self.platform_url + "/" + row["id"] + "/action", headers=headers or self.admin_headers,
                                json={"action": action, "expected_revision": row["revision"],
                                      "note": "隔离测试操作记录", "payout_reference": reference})

    def move(self, row, action, reference=None):
        reply = self.action(row, action, reference)
        self.assertEqual(reply.status_code, 200, reply.text)
        return reply.json()

    def create_request(self, amount="1.00", key=None):
        response = self.request(amount, key)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_maturity_concurrent_reservation_and_cancellation(self):
        order, _ = self.paid_order()
        self.assertEqual(self.wallet()["pending_amount"], "2.50")
        self.assertEqual(self.request().status_code, 409)
        child = self.receive(order, age_days=6)
        self.assertEqual(self.wallet()["available_amount"], "0.00")
        self.age(child, 8)
        self.assertEqual(self.wallet()["available_amount"], "2.50")
        keys = [uuid4(), uuid4()]
        with ThreadPoolExecutor(max_workers=2) as threads:
            replies = list(threads.map(lambda key: self.request("2.00", key), keys))
        self.assertEqual(sorted(reply.status_code for reply in replies), [201, 409])
        idx = next(index for index, reply in enumerate(replies) if reply.status_code == 201)
        row = replies[idx].json()
        self.assertEqual(self.create_request("2.00", keys[idx])["id"], row["id"])
        self.assertEqual(self.request("1.99", keys[idx]).status_code, 409)
        self.assertEqual(self.wallet()["reserved_amount"], "2.00")
        self.assertEqual(self.wallet()["available_amount"], "0.50")
        url = self.withdraw_url + "/" + row["id"]
        self.assertEqual(self.client.get(url, headers=self.headers).status_code, 404)
        self.assertEqual(self.client.post(url + "/cancel", headers=self.headers).status_code, 404)
        for _ in range(2):
            self.assertEqual(self.client.post(url + "/cancel", headers=self.other_headers).status_code, 200)
        self.assertEqual(self.wallet()["available_amount"], "2.50")
        result = self.client.get(url, headers=self.other_headers).json()
        self.assertEqual([event["action"] for event in result["events"]], ["apply", "cancel"])

    def test_manual_payout_and_reference_deduplication(self):
        order, _ = self.paid_order()
        self.receive(order)
        first = self.create_request()
        self.assertEqual(self.action(first, "approve", headers=self.merchant_headers).status_code, 401)
        self.assertEqual(self.action(first, "record_paid", "TEST-EXT-01").status_code, 409)
        approved = self.move(first, "approve")
        self.assertEqual(self.action(first, "reject").status_code, 409)
        self.assertEqual(self.action(approved, "begin").status_code, 409)
        self.allow_manual_pay()
        started = self.move(approved, "begin")
        self.assertEqual(self.wallet()["paid_amount"], "0.00")
        paid = self.move(started, "record_paid", "Test-Ext-01")
        self.assertEqual(self.move(started, "record_paid", "TEST-EXT-01")["revision"], paid["revision"])
        self.assertEqual(self.wallet()["paid_amount"], "1.00")
        self.assertEqual(self.wallet()["available_amount"], "1.50")
        second = self.move(self.move(self.create_request(), "approve"), "begin")
        self.assertEqual(self.action(second, "record_paid", "TEST-EXT-01").status_code, 409)
        self.assertEqual(self.wallet()["reserved_amount"], "1.00")
        self.assertEqual(self.wallet()["paid_amount"], "1.00")
        queue = self.client.get(self.platform_url + "?status=processing", headers=self.admin_headers)
        self.assertEqual(queue.status_code, 200, queue.text)
        self.assertTrue(any(row["id"] == second["id"] for row in queue.json()["items"]))
        returned = self.move(second, "return_approved")
        self.assertEqual(returned["status"], "approved")
        rejected = self.move(returned, "reject")
        self.assertEqual(self.wallet()["available_amount"], "1.50")
        consumer = self.client.get(self.withdraw_url + "/" + rejected["id"], headers=self.other_headers).json()
        self.assertNotIn("actor_user_id", consumer["events"][0])
        self.assertEqual(consumer["events"][-1]["note"], "隔离测试操作记录")

    def test_after_sale_freezes_matured_commission_before_payout(self):
        order, _ = self.paid_order()
        child = self.receive(order)
        requested = self.create_request()
        approved = self.move(requested, "approve")
        case = self.client.post(f"/api/v1/consumer/merchant-orders/{child}/after-sale", headers=self.headers,
                                json={"reason": "申请售后用于验证结算冻结"})
        self.assertEqual(case.status_code, 201, case.text)
        self.assertEqual(self.wallet()["held_amount"], "2.50")
        self.assertEqual(self.wallet()["available_amount"], "0.00")
        self.allow_manual_pay()
        self.assertEqual(self.action(approved, "begin").status_code, 409)
        rejection = self.client.post(f"/api/v1/merchant/after-sales/{case.json()['id']}/review",
                                     headers=self.merchant_headers, json={"decision": "rejected", "note": "测试恢复可结算"})
        self.assertEqual(rejection.status_code, 200, rejection.text)
        self.assertEqual(self.wallet()["available_amount"], "1.50")
        self.assertEqual(self.move(approved, "begin")["status"], "processing")

    def test_refund_after_processing_preserves_payment_evidence_and_offsets_future_balance(self):
        self.allow_manual_pay()
        order, token = self.paid_order()
        child = self.receive(order)
        started = self.move(self.move(self.create_request(), "approve"), "begin")
        self.confirm_refund(order, child, 2500, 2500)
        self.assertEqual(self.wallet()["available_amount"], "0.00")
        self.assertEqual(self.wallet()["paid_amount"], "0.00")
        paid = self.move(started, "record_paid", "QA-OFFLINE-200")
        self.assertEqual(paid["balance"]["shortfall_amount"], "1.00")
        self.assertEqual(paid["balance"]["available_amount"], "0.00")
        next_order, _ = self.paid_order(token)
        self.receive(next_order)
        self.assertEqual(self.wallet()["shortfall_amount"], "0.00")
        self.assertEqual(self.wallet()["available_amount"], "1.50")

    def test_sandbox_payout_freezes_unknown_and_applies_each_result_once(self):
        order, _ = self.paid_order()
        self.receive(order)
        approved = self.move(self.create_request(), "approve")
        self.assertEqual(self.payout(approved, "payout_start").status_code, 409)
        self.allow_sandbox_pay()
        with patch.dict(os.environ, {"XIANLINJI_PREPROD_SIMULATED": "0"}):
            self.assertEqual(self.payout(approved, "payout_start").status_code, 409)
        with patch.object(get_settings(), "wechat_pay_enabled", True):
            self.assertEqual(self.payout(approved, "payout_start").status_code, 409)
        self.assertEqual(self.payout(approved, "payout_start", headers=self.merchant_headers).status_code, 401)

        key = uuid4()
        with ThreadPoolExecutor(2) as workers:
            starts = list(workers.map(lambda _: self.run_payout(approved, "payout_start", key=key), range(2)))
        started = starts[0]
        self.assertEqual(starts[1]["payout_attempts"], started["payout_attempts"])
        attempt = started["payout_attempts"][0]["id"]
        self.assertEqual(self.payout(approved, "payout_start", key=key, note="另一个出款说明").status_code, 409)
        self.assertEqual(self.action(started, "record_paid", "LEGACY-001").status_code, 409)
        self.assertEqual(self.action(started, "return_approved").status_code, 409)
        timeout_key = uuid4()
        unknown = self.run_payout(started, "payout_timeout", attempt, timeout_key)
        self.assertEqual(self.run_payout(started, "payout_timeout", attempt, timeout_key)["revision"], unknown["revision"])
        self.assertEqual(unknown["status"], "payout_pending")
        self.assertEqual(unknown["payout_attempts"][0]["status"], "unknown")
        self.assertEqual(self.wallet()["reserved_amount"], "1.00")
        self.assertEqual(self.wallet()["available_amount"], "1.50")
        self.assertEqual(self.wallet()["paid_amount"], "0.00")
        self.assertEqual(self.payout(unknown, "payout_start").status_code, 409)
        self.assertEqual(self.action(unknown, "reject").status_code, 409)
        mine = self.client.get(f"{self.withdraw_url}/{unknown['id']}", headers=self.other_headers).json()
        self.assertEqual(mine["status"], "payout_pending")
        self.assertNotIn("payout_attempts", mine)
        self.assertIsNone(mine["events"][-1]["note"])

        failed = self.run_payout(unknown, "payout_failed", attempt)
        self.assertEqual((failed["status"], failed["balance"]["reserved_amount"]), ("approved", "1.00"))
        restarted = self.run_payout(failed, "payout_start")
        new_attempt = restarted["payout_attempts"][-1]["id"]
        self.assertNotEqual(attempt, new_attempt)
        self.assertEqual(self.payout(restarted, "payout_paid", attempt).status_code, 409)
        paid_key = uuid4()
        with ThreadPoolExecutor(2) as workers:
            payments = list(workers.map(lambda _: self.run_payout(restarted, "payout_paid", new_attempt, paid_key), range(2)))
        paid = payments[0]
        self.assertEqual(payments[1]["revision"], paid["revision"])
        self.assertEqual([item["status"] for item in paid["payout_attempts"]], ["failed", "succeeded"])
        self.assertEqual([event["action"] for event in paid["events"]].count("payout_paid"), 1)
        self.assertEqual(paid["payout_mode"], "sandbox")
        self.assertTrue(paid["payout_reference"].startswith("SIM-"))
        self.assertEqual(self.wallet()["reserved_amount"], "0.00")
        self.assertEqual(self.wallet()["paid_amount"], "1.00")

        release = self.run_payout(self.move(self.create_request("0.50"), "approve"), "payout_start")
        release = self.run_payout(release, "payout_failed", release["payout_attempts"][0]["id"])
        self.assertEqual(self.wallet()["reserved_amount"], "0.50")
        self.move(release, "reject")
        self.assertEqual(self.wallet()["reserved_amount"], "0.00")
        self.assertEqual(self.wallet()["available_amount"], "1.50")

    def test_sandbox_confirmation_races_refund_without_releasing_the_unknown_reservation(self):
        self.allow_sandbox_pay()
        order, token = self.paid_order()
        child = self.receive(order)
        started = self.run_payout(self.move(self.create_request("2.00"), "approve"), "payout_start")
        attempt = started["payout_attempts"][0]["id"]
        pending = self.run_payout(started, "payout_timeout", attempt)
        self.assertEqual(self.wallet()["reserved_amount"], "2.00")
        with ThreadPoolExecutor(2) as workers:
            refund = workers.submit(self.confirm_refund, order, child, 2500, 2500)
            payout = workers.submit(self.run_payout, pending, "payout_paid", attempt)
            refund.result(timeout=15)
            self.assertEqual(payout.result(timeout=15)["status"], "paid")
        final = self.wallet()
        self.assertEqual((final["paid_amount"], final["reserved_amount"], final["available_amount"], final["shortfall_amount"]),
                         ("2.00", "0.00", "0.00", "2.00"))
        next_order, _ = self.paid_order(token)
        self.receive(next_order)
        self.assertEqual(self.wallet()["available_amount"], "0.50")
        self.assertEqual(self.wallet()["shortfall_amount"], "0.00")

    def test_sandbox_channel_verifies_receipts_and_only_verified_lookup_releases_a_mismatch(self):
        self.allow_sandbox_pay()
        key = b"only-local-channel-evidence-test-key-0123456789"
        self.enterContext(patch.object(get_settings(), "affiliate_sandbox_channel_secret", SecretStr(key.decode())))
        self.enterContext(patch.object(get_settings(), "affiliate_sandbox_channel_url", "http://127.0.0.1:18197"))
        order, _ = self.paid_order()
        self.receive(order)
        record = self.run_payout(self.move(self.create_request("1.00"), "approve"), "payout_start")
        attempt = record["payout_attempts"][0]["id"]
        self.assertEqual(record["payout_attempts"][0]["channel"], "sandbox")
        self.assertEqual(self.payout(record, "payout_paid", attempt).status_code, 409)
        callback = "/api/v1/payments/affiliate/sandbox/notify"
        query = f"{self.platform_url}/{record['id']}/payout/{attempt}/query"
        reconcile = "/api/v1/platform/affiliate/payout-reconciliation"
        statement = {"attempt_id": attempt, "account": "sandbox-commission", "amount_cents": 100, "currency": "CNY",
                     "recipient_ref": sha256(f"sandbox-payout:{self.other_id}".encode()).hexdigest(),
                     "reference": "SYNTHETIC-RESULT-01"}
        day = utc_now().astimezone(SHANGHAI).date().isoformat()

        def result(**overrides):
            return {**statement, "event_id": "event-" + uuid4().hex, "status": "succeeded",
                    "occurred_at": utc_now().isoformat(), **overrides}

        def sign(payload, *, age=0):
            raw = json.dumps(payload).encode()
            ts = str(int(utc_now().timestamp()) - age)
            signature = hmac.new(key, ts.encode() + b"\n" + raw, sha256).hexdigest()
            return raw, {"X-Payout-Timestamp": ts, "X-Payout-Signature": signature}

        def deliver(payload, *, age=0, tamper=False):
            raw, headers = sign(payload, age=age)
            return self.client.post(callback, content=raw + (b" " if tamper else b""), headers=headers)

        def operator_mock(handler):
            return patch("app.services.commission_channel.httpx.Client",
                         return_value=httpx.Client(transport=httpx.MockTransport(handler)))

        clean = result()
        self.assertEqual(deliver(clean, tamper=True).status_code, 403)
        self.assertEqual(deliver(clean, age=360).status_code, 403)
        with patch.dict(os.environ, {"XIANLINJI_PREPROD_SIMULATED": "0"}):
            self.assertEqual(deliver(clean).status_code, 404)
        not_settled = self.client.post(reconcile, headers=self.admin_headers, json={"day": day, "rows": [statement]})
        self.assertEqual(not_settled.json()["items"][0]["outcome"], "not_settled")
        self.assertEqual(self.wallet()["paid_amount"], "0.00")

        first_bad = result(amount_cents=101)
        self.assertEqual(deliver(first_bad).status_code, 204)
        self.assertEqual(deliver(first_bad).status_code, 204)
        self.assertEqual(deliver({**first_bad, "amount_cents": 102}).status_code, 409)
        self.assertEqual(deliver(result(recipient_ref="other-recipient")).status_code, 204)
        self.assertEqual(deliver(clean).status_code, 204)
        pending = self.client.get(f"{self.platform_url}/{record['id']}", headers=self.admin_headers).json()
        self.assertEqual(pending["status"], "payout_pending")
        self.assertEqual({item["outcome"] for item in pending["payout_evidence"]},
                         {"amount_mismatch", "recipient_mismatch", "review_required"})
        self.assertEqual(len(pending["payout_evidence"]), 3)
        self.assertEqual((self.wallet()["reserved_amount"], self.wallet()["paid_amount"]), ("1.00", "0.00"))

        def unavailable(request):
            raise httpx.ReadTimeout("isolated exercise")

        with operator_mock(unavailable):
            self.assertEqual(self.client.post(query, headers=self.admin_headers).status_code, 502)
        self.assertEqual(self.client.post(query, headers=self.merchant_headers).status_code, 401)
        proof, headers = sign(clean)

        def responds(request):
            self.assertEqual(str(request.url), f"http://127.0.0.1:18197/payouts/{attempt}")
            return httpx.Response(200, content=proof, headers=headers)

        with operator_mock(responds):
            queried = self.client.post(query, headers=self.admin_headers)
        self.assertEqual(queried.status_code, 200, queried.text)
        paid = queried.json()
        self.assertEqual((paid["status"], paid["query_outcome"], paid["balance"]["paid_amount"]),
                         ("paid", "applied", "1.00"))
        self.assertEqual(deliver(result(status="failed")).status_code, 204)
        detail = self.client.get(f"{self.platform_url}/{record['id']}", headers=self.admin_headers).json()
        self.assertEqual(detail["status"], "paid")
        self.assertIn("terminal_conflict", {item["outcome"] for item in detail["payout_evidence"]})
        self.assertEqual([item["action"] for item in detail["events"]].count("payout_paid"), 1)
        self.assertEqual(self.wallet()["reserved_amount"], "0.00")

        matching = self.client.post(reconcile, headers=self.admin_headers, json={"day": day, "rows": [statement]}).json()
        self.assertEqual((matching["matched"], matching["attention"]), (1, 0))
        missing = self.client.post(reconcile, headers=self.admin_headers, json={"day": day, "rows": []}).json()
        self.assertEqual(missing["items"][0]["outcome"], "missing_channel")
        extra = {**statement, "attempt_id": str(uuid4()), "reference": "SYNTHETIC-UNKNOWN-01"}
        differences = self.client.post(reconcile, headers=self.admin_headers, json={
            "day": day, "rows": [{**statement, "amount_cents": 90}, extra],
        }).json()
        self.assertEqual({item["outcome"] for item in differences["items"]}, {"amount_mismatch", "missing_platform"})
        duplicate = self.client.post(reconcile, headers=self.admin_headers, json={"day": day, "rows": [statement, statement]}).json()
        self.assertEqual((duplicate["matched"], duplicate["attention"]), (0, 2))
        self.assertEqual(self.wallet()["paid_amount"], "1.00")
        consumer = self.client.get(f"{self.withdraw_url}/{record['id']}", headers=self.other_headers).json()
        self.assertNotIn("payout_evidence", consumer)

        second = self.run_payout(self.move(self.create_request("0.50"), "approve"), "payout_start")
        second_attempt = second["payout_attempts"][0]["id"]
        second_query = f"{self.platform_url}/{second['id']}/payout/{second_attempt}/query"
        failure = result(attempt_id=second_attempt, amount_cents=50, status="failed", reference="SYNTHETIC-RESULT-02")
        failed_raw, failed_headers = sign(failure)

        def confirms_failed(request):
            self.assertTrue(str(request.url).endswith(second_attempt))
            return httpx.Response(200, content=failed_raw, headers=failed_headers)

        with operator_mock(confirms_failed):
            failed = self.client.post(second_query, headers=self.admin_headers).json()
        self.assertEqual(failed["status"], "approved")
        self.assertEqual(deliver({**failure, "event_id": "late-conflict", "status": "succeeded"}).status_code, 204)
        self.assertEqual(self.payout(failed, "payout_start").status_code, 409)
        self.assertEqual(self.action(failed, "reject").status_code, 409)
        with operator_mock(confirms_failed):
            looked_up_again = self.client.post(second_query, headers=self.admin_headers)
        self.assertEqual(looked_up_again.status_code, 200, looked_up_again.text)
        self.assertEqual(self.action(failed, "reject").status_code, 200)
        self.assertEqual((self.wallet()["reserved_amount"], self.wallet()["paid_amount"]), ("0.00", "1.00"))

    def test_wechat_transfer_contract_with_offline_signed_callbacks_lookup_and_statement(self):
        callback = "/api/v1/payments/affiliate/wechat/notify"
        recon = "/api/v1/platform/affiliate/wechat-payout-reconciliation"
        self.assertEqual(self.client.post(callback, json={}).status_code, 404)
        self.assertEqual(self.client.post(recon, headers=self.admin_headers, json={
            "day": utc_now().date().isoformat(), "rows": [],
        }).status_code, 404)
        with patch.object(get_settings(), "affiliate_wechat_payout_verify_enabled", True), patch.dict(
            os.environ, {"XIANLINJI_PREPROD_SIMULATED": "1"},
        ):
            self.assertFalse(verification_enabled())

        keys = crypto_fixtures.PaymentCryptoTests()
        keys.setUp()
        gateway = keys.gateway
        self.enterContext(patch("app.api.v1.routes.withdrawals.verification_gateway", return_value=gateway))
        order, _ = self.paid_order()
        self.receive(order)
        withdrawal = self.move(self.create_request("1.00"), "approve")
        withdrawal_id = UUID(withdrawal["id"])
        attempt_id = uuid4()
        openid = "fixture-openid-no-real-account"
        recipient = recipient_reference(gateway.appid, openid)
        with SessionLocal() as db, db.begin():
            db.get(CommissionWithdrawal, withdrawal_id).status = "processing"
            db.add(CommissionPayoutAttempt(id=attempt_id, withdrawal_id=withdrawal_id, mode="wechat_transfer",
                                           channel="wechat_transfer", amount_cents=100, status="processing",
                                           channel_account=gateway.mchid, channel_appid=gateway.appid,
                                           recipient_ref=recipient))
        detail = f"{self.platform_url}/{withdrawal_id}"
        query = f"{detail}/payout/{attempt_id}/wechat-query"
        bill = {
            "out_bill_no": attempt_id.hex, "transfer_bill_no": "2026120200010000000001",
            "mch_id": gateway.mchid, "openid": openid, "transfer_amount": 100, "state": "SUCCESS",
            "update_time": utc_now().isoformat(),
        }

        def notification(data, *, tamper=False, corrupt_ciphertext=False):
            nonce = secrets.token_urlsafe(9)
            plaintext = json.dumps(data).encode()
            cipher = gateway.aes.encrypt(nonce.encode(), plaintext, b"mch_payment")
            if corrupt_ciphertext:
                cipher = cipher[:-1] + bytes([cipher[-1] ^ 1])
            event = {"id": "EVT-WECHAT-TRANSFER-TEST", "resource_type": "encrypt-resource",
                     "event_type": "MCHTRANSFER.BILL.FINISHED", "resource": {
                         "algorithm": "AEAD_AES_256_GCM", "original_type": "mch_payment", "nonce": nonce,
                         "associated_data": "mch_payment", "ciphertext": base64.b64encode(cipher).decode(),
                     }}
            raw = json.dumps(event).encode()
            return self.client.post(callback, content=raw + (b" " if tamper else b""), headers=keys.sign_headers(raw))

        def lookup(data, *, signed=True, code=200):
            raw = json.dumps(data).encode()

            def respond(request):
                self.assertEqual(request.method, "GET")
                self.assertEqual(str(request.url), "https://api.mch.weixin.qq.com/v3/fund-app/mch-transfer/"
                                                  f"transfer-bills/out-bill-no/{attempt_id.hex}")
                self.assertIn("WECHATPAY2-SHA256-RSA2048", request.headers["authorization"])
                return httpx.Response(code, content=raw, headers=keys.sign_headers(raw) if signed else {})

            with patch("app.services.wechatpay.httpx.Client",
                       return_value=httpx.Client(transport=httpx.MockTransport(respond))):
                return self.client.post(query, headers=self.admin_headers)

        self.assertEqual(notification(bill, tamper=True).status_code, 400)
        self.assertEqual(notification(bill, corrupt_ciphertext=True).status_code, 400)
        self.assertEqual(notification(bill).status_code, 204)
        self.assertEqual(notification(bill).status_code, 204)
        pending = self.client.get(detail, headers=self.admin_headers).json()
        self.assertEqual(pending["status"], "payout_pending")
        self.assertEqual([e["outcome"] for e in pending["payout_evidence"]], ["review_required"])
        self.assertEqual(self.client.post(query, headers=self.merchant_headers).status_code, 401)
        valid = {**bill, "appid": gateway.appid}
        self.assertEqual(lookup(valid, signed=False).status_code, 502)
        self.assertEqual(lookup({}, code=404).status_code, 502)
        for response_data, expected in (
            ({**valid, "state": "WAIT_USER_CONFIRM"}, "pending"),
            ({**valid, "appid": "wx-other-app"}, "appid_mismatch"),
            ({**valid, "transfer_amount": 110}, "amount_mismatch"),
            ({**valid, "openid": "other-user"}, "recipient_mismatch"),
            ({**valid, "openid": None}, "recipient_mismatch"),
        ):
            with self.subTest(expected=expected, fields=tuple(response_data)):
                response = lookup(response_data)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["query_outcome"], expected)
                self.assertEqual(response.json()["status"], "payout_pending")
        self.assertEqual((self.wallet()["paid_amount"], self.wallet()["reserved_amount"]), ("0.00", "1.00"))
        paid = lookup(valid).json()
        self.assertEqual((paid["status"], paid["payout_mode"], paid["query_outcome"]),
                         ("paid", "wechat_transfer", "applied"))
        self.assertEqual(lookup(valid).json()["query_outcome"], "applied")
        self.assertEqual((self.wallet()["paid_amount"], self.wallet()["reserved_amount"]), ("1.00", "0.00"))
        self.assertEqual(lookup({**valid, "state": "CANCELLED"}).json()["query_outcome"], "terminal_conflict")

        payload = {"day": utc_now().astimezone(SHANGHAI).date().isoformat(), "rows": [{
            "attempt_id": str(attempt_id), "account": gateway.mchid, "recipient_ref": recipient,
            "amount_cents": 100, "currency": "CNY", "reference": bill["transfer_bill_no"],
        }]}
        report = self.client.post(recon, headers=self.admin_headers, json=payload).json()
        self.assertEqual((report["matched"], report["attention"]), (1, 0))
        payload["rows"][0]["amount_cents"] = 99
        report = self.client.post(recon, headers=self.admin_headers, json=payload).json()
        self.assertEqual(report["items"][0]["outcome"], "amount_mismatch")
        final = self.client.get(detail, headers=self.admin_headers)
        self.assertNotIn(openid, final.text)
        self.assertEqual(sum(x["action"] == "payout_paid" for x in final.json()["events"]), 1)

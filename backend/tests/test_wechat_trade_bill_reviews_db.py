"""Verify two-way reconciliation and the cross-import review audit on PostgreSQL."""

import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import quote
from uuid import UUID, uuid4

from sqlalchemy import func, select

from app.db.session import SessionLocal
from app.models.order import ConsumerOrder
from app.models.product import Product
from app.models.refund import RefundRecord
from app.models.wechat_trade_bill import WechatTradeBillReviewEvent
from app.services.payment_flow import apply_verified_payment

import test_wechat_trade_bills_db as fixtures
from test_wechat_trade_bills import APPID, BILL_DAY, MERCHANT_NO, bill_csv, bill_row


@unittest.skipUnless(os.getenv("XIANLINJI_RUN_DB_TESTS") == "1", "Disposable PostgreSQL only")
class TradeBillReviewDatabaseTests(unittest.TestCase):
    fixture = fixtures.WechatTradeBillDatabaseTests
    setUp = fixture.setUp
    payload = fixture.payload
    order = fixture.order
    paid_provider_data = fixture.paid_provider_data
    merchant_headers = fixture.merchant_headers
    platform_headers = fixture.platform_headers
    scope = fixture.scope
    upload = fixture.upload
    path = fixture.path

    def paid(self, success_time, *, appid=APPID, merchant_no=MERCHANT_NO):
        order = self.order()
        data = self.paid_provider_data(order["id"])
        data.update(mchid=merchant_no, appid=appid, success_time=success_time)
        with SessionLocal() as db:
            parent = db.get(ConsumerOrder, UUID(order["id"]), with_for_update=True)
            parent.payment_initiated_at = datetime.now(timezone.utc)
            self.assertEqual(apply_verified_payment(db, parent, data, merchant_id=merchant_no, appid=appid), "applied")
            db.commit()
        return order, data

    def new_bill(self, raw, reviewer, day):
        reply = self.upload(raw, reviewer, day)
        self.assertEqual(reply.status_code, 201, reply.text)
        return self.path + "/" + reply.json()["bill"]["id"]

    def report(self, url, reviewer, outcome="all"):
        reply = self.client.get(url, headers=reviewer, params={"outcome": outcome})
        self.assertEqual(reply.status_code, 200, reply.text)
        return reply.json()

    def submit_partial(self, order, data, reviewer, create_time, *, capture_at_submit):
        child, = order["stores"]
        approved = self.client.post(
            f"/api/v1/consumer/merchant-orders/{child['id']}/after-sale", headers=self.headers,
            json={"reason": "商品存在破损，申请退一份", "client_request_id": str(uuid4()),
                  "items": [{"order_item_id": child["items"][0]["id"], "quantity": 1}]},
        )
        self.assertEqual(approved.status_code, 201, approved.text)
        case = approved.json()["id"]
        reviewed = self.client.post(f"/api/v1/merchant/after-sales/{case}/review", headers=self.merchant_headers(),
                                    json={"decision": "approved", "note": "核实质量问题同意退款"})
        self.assertEqual(reviewed.status_code, 200, reviewed.text)
        refund_id = "WXREFUND" + uuid4().hex
        response = {
            "refund_id": refund_id, "transaction_id": data["transaction_id"], "out_trade_no": data["out_trade_no"],
            "amount": {"refund": 1250, "total": 2500, "currency": "CNY"},
        }

        def submit(refund_no, *_args):
            response["out_refund_no"] = refund_no
            return dict(response, status="PROCESSING", create_time=create_time if capture_at_submit else None)

        def query(refund_no):
            self.assertEqual(refund_no, response["out_refund_no"])
            return dict(response, status="SUCCESS", create_time=create_time,
                        success_time="2026-10-24T13:00:01+08:00")

        gateway = SimpleNamespace(refund=submit, query_refund=query)
        settings = SimpleNamespace(wechat_pay_refund_notify_url="https://merchant.example/api/v1/payments/wechat/refund-notify")
        with patch("app.api.v1.routes.refunds.WechatPay", return_value=gateway), patch(
            "app.api.v1.routes.refunds.get_settings", return_value=settings,
        ):
            url = f"/api/v1/platform/refunds/{case}"
            submitted = self.client.post(url + "/submit", headers=reviewer)
            self.assertEqual(submitted.status_code, 200, submitted.text)
            self.assertEqual(bool(submitted.json()["refund"]["wechat_accepted_at"]), capture_at_submit)
            checked = self.client.post(url + "/recheck", headers=reviewer)
            self.assertEqual(checked.status_code, 200, checked.text)
            self.assertTrue(checked.json()["wechat_accepted_at"])
        with SessionLocal() as db:
            refund = db.scalar(select(RefundRecord).where(RefundRecord.after_sale_request_id == UUID(case)))
            # Advance the prior local submission past WeChat's inter-refund interval.
            refund.requested_at -= timedelta(minutes=2)
            db.commit()
        return case, response["out_refund_no"], refund_id

    def test_reverse_matches_each_partial_on_its_wechat_acceptance_day(self):
        day = BILL_DAY + timedelta(days=3)
        next_day = day + timedelta(days=1)
        reviewer = self.platform_headers()
        with SessionLocal() as db:
            db.get(Product, self.products[0]).stock_quantity = 12
            db.commit()
        order, provider = self.paid("2026-10-22T16:04:00Z")
        _, missing = self.paid("2026-10-23T15:59:50Z")
        self.paid("2026-10-23T15:58:01Z", appid="wx-other-app")
        older, older_payment = self.paid(None)
        with SessionLocal() as db:
            row = db.get(ConsumerOrder, UUID(older["id"]))
            row.paid_at = datetime(2026, 10, 23, 7, tzinfo=timezone.utc)
            row.wx_pay_mchid = row.wx_pay_appid = None
            db.commit()

        _, first_number, first_id = self.submit_partial(order, provider, reviewer, "2026-10-23T15:59:50Z", capture_at_submit=True)
        second_case, second_number, _ = self.submit_partial(order, provider, reviewer, "2026-10-23T16:00:10Z", capture_at_submit=False)
        with self.scope():
            covered = self.new_bill(bill_csv(
                bill_row(day, trade=provider["out_trade_no"], transaction=provider["transaction_id"]),
                bill_row(day, kind="REFUND", trade=provider["out_trade_no"], transaction=provider["transaction_id"],
                         pay="0.00", refund="12.50", refund_number=first_number, refund_id=first_id, refund_state="PROCESSING"),
            ), reviewer, day)
            report = self.report(covered, reviewer)
            self.assertEqual((report["summary"]["matched"], report["missing"], report["local_pending"]), (2, 1, 1))
            self.assertEqual({row["trade_number"] for row in report["items"] if row["missing"]}, {missing["out_trade_no"]})
            pending = next(row for row in report["items"] if row["trade_number"] == older_payment["out_trade_no"])
            self.assertEqual((pending["outcome"], pending["wechat_time"]), ("pending", None))
            self.assertNotIn(second_number, str(report["items"]))

            empty_scope = self.new_bill(bill_csv(bill_row(next_day, appid="wx-other-app")), reviewer, next_day)
            report = self.report(empty_scope, reviewer, "missing")
            self.assertEqual((report["bill"]["line_count"], report["missing"], report["total"]), (0, 1, 1))
            row, = report["items"]
            self.assertEqual((row["refund_number"], row["local_refund_case_id"]), (second_number, second_case))
            self.assertEqual(row["wechat_time"], "2026-10-24T00:00:10+08:00")
            csv = self.client.get(empty_scope + "/differences.csv", headers=reviewer)
            self.assertIn(second_number, csv.text)
            self.assertIn("本地查账单", csv.text)

        signed = dict(older_payment, trade_state="REFUND", success_time="2026-10-23T15:40:00Z")
        gateway = SimpleNamespace(mchid=MERCHANT_NO, appid=APPID, query=lambda _: signed)
        with patch("app.api.v1.routes.payment_investigations.WechatPay", return_value=gateway):
            reply = self.client.post(f"/api/v1/platform/payment-anomalies/{older['id']}/recheck", headers=reviewer)
            self.assertEqual(reply.json()["result"], "duplicate", reply.text)
        with self.scope():
            self.assertEqual(self.report(covered, reviewer)["missing"], 2)

    def test_review_history_survives_reimport_and_new_evidence_reopens_case(self):
        day = BILL_DAY + timedelta(days=5)
        reviewer = self.platform_headers()
        order, data = self.paid("2026-10-25T10:00:00+08:00")
        target = bill_row(day, trade=data["out_trade_no"], transaction=data["transaction_id"])
        key = "SUCCESS:" + data["out_trade_no"]
        other_bridge = bill_row(day, appid="wx-other-app")
        with self.scope():
            first = self.new_bill(bill_csv(other_bridge), reviewer, day)
            case = self.report(first, reviewer)["items"][0]

            def request_for(url, row, action, *, headers=reviewer):
                return self.client.post(url + "/reviews/" + quote(key, safe=""), headers=headers, json={
                    "action": action,
                    "note": "已复核对应业务证据",
                    "evidence_hash": row["review"]["evidence_hash"], "revision": row["review"]["revision"],
                })

            self.assertEqual(request_for(first, case, "start", headers=self.headers).status_code, 401)
            with ThreadPoolExecutor(max_workers=2) as pool:
                attempts = list(pool.map(lambda _: request_for(first, case, "start"), range(2)))
            self.assertEqual(sorted(reply.status_code for reply in attempts), [201, 409])
            current = self.report(first, reviewer)["items"][0]
            self.assertEqual(current["review"]["status"], "reviewing")
            self.assertEqual(request_for(first, current, "close").status_code, 409)
            duplicate = self.upload(bill_csv(other_bridge), reviewer, day)
            self.assertEqual(duplicate.status_code, 200)

            corrected = self.new_bill(bill_csv(target, other_bridge), reviewer, day)
            self.assertFalse(self.report(first, reviewer)["is_current"])
            self.assertEqual(request_for(first, current, "start").status_code, 409)
            fixed = self.report(corrected, reviewer, "attention")["items"][0]
            self.assertEqual((fixed["record_key"], fixed["outcome"], fixed["review"]["revision"]), (key, "matched", 1))
            self.assertEqual(request_for(corrected, current, "close").status_code, 409)
            closed = request_for(corrected, fixed, "close")
            self.assertEqual(closed.status_code, 201, closed.text)
            self.assertEqual(self.report(corrected, reviewer, "attention")["total"], 0)
            self.assertEqual(self.report(corrected, reviewer, "reviewed")["items"][0]["review"]["status"], "resolved")

            changed_row = bill_row(day, trade=data["out_trade_no"], transaction=data["transaction_id"], pay="24.00")
            revised = self.new_bill(bill_csv(other_bridge, changed_row), reviewer, day)
            changed = self.report(revised, reviewer, "attention")["items"][0]
            self.assertEqual(changed["review"]["status"], "reopened")
            self.assertEqual(request_for(revised, changed, "accept").status_code, 201)
            resolved = self.report(revised, reviewer, "reviewed")["items"][0]
            self.assertEqual((resolved["outcome"], resolved["review"]["status"]), ("discrepancy", "accepted"))
            audit = self.client.get(revised + "/reviews/" + quote(key, safe=""), headers=reviewer).json()["items"]
            self.assertEqual([event["action"] for event in audit], ["accept", "close", "start"])
            self.assertTrue(all(event["actor_id"] == str(self.other_id) for event in audit))
            self.assertEqual(self.client.get(revised + "/reviews/" + quote(key, safe=""), headers=self.merchant_headers()).status_code, 401)
        with self.scope(appid="wx-other-app"):
            self.assertEqual(self.client.get(revised + "/reviews/" + quote(key, safe=""), headers=reviewer).status_code, 404)
        with SessionLocal() as db:
            order_row = db.get(ConsumerOrder, UUID(order["id"]))
            self.assertEqual(order_row.status, "paid")
            self.assertEqual(db.scalar(select(func.count(WechatTradeBillReviewEvent.id))
                                       .where(WechatTradeBillReviewEvent.record_key == key)), 3)

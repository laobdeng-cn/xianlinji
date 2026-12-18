"""Phase 6C.1 end-to-end API acceptance on a THROWAWAY PostgreSQL database.

Simulated provider payloads are only injected into the CI/test process.
Production never exposes fake payment, fake refund, or force-settlement APIs.
"""
import os
import uuid
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.security import create_access_token, create_platform_access_token
from app.db.session import SessionLocal
from app.main import app
from app.models.after_sales import AfterSaleEvent, AfterSaleRequest
from app.models.inventory_movement import InventoryMovement
from app.models.logistics import LogisticsEvent
from app.models.order import ConsumerOrder, MerchantOrder
from app.models.refund import RefundEvent, RefundRecord
from app.models.user import User
import test_phase6b_db as phase6b_fixtures
from test_wechat_trade_bills import APPID, MERCHANT_NO, bill_csv, bill_row

# Keep these payments outside the trade and fund reconciliation fixture windows.
BILL_DAY = date(2026, 9, 10)


def safe_test_database() -> bool:
    if os.environ.get("XIANLINJI_E2E_TESTS") != "1" or os.environ.get("XIANLINJI_RUN_DB_TESTS") != "1":
        return False
    if os.environ.get("GITHUB_ACTIONS") == "true":
        # GitHub Actions job provisions a fresh, isolated Postgres service.
        return os.environ.get("POSTGRES_PASSWORD") == "ci_order_only_password"
    # Local: a completely separate Docker project, database name, and ports.
    return (os.environ.get("POSTGRES_DB") == "xianlinji_e2e"
            and os.environ.get("POSTGRES_PORT") == "15432"
            and os.environ.get("REDIS_URL") == "redis://127.0.0.1:16379/0")


class VerifiedProviderStub:
    """Test-only fake for already-verified official results; never network calls."""
    mchid = "CI_MCH"
    appid = "CI_APP"

    def __init__(self):
        self.refunds: dict[str, dict] = {}
        self.queries: dict[str, str] = {}
        self.submissions = 0
        self.force_error = False
        self.callback_on_submit = False
        self.callback_client: TestClient | None = None
        self.callback_event_id: str | None = None
        self.callback_data: dict = {}

    def refund(self, out_refund_no, transaction_id, refund_cents, total_cents, notify_url):
        self.submissions += 1
        if self.force_error:
            from app.services.wechatpay import GatewayError
            raise GatewayError("synthetic_network_uncertain")
        order_no = self.current_order.hex
        payload = {
            "refund_id": "CI-RF-" + uuid.uuid4().hex[:20],
            "out_refund_no": out_refund_no, "transaction_id": transaction_id,
            "out_trade_no": order_no,
            "amount": {"refund": refund_cents, "total": total_cents, "currency": "CNY"},
            "status": "PROCESSING",
        }
        self.refunds[out_refund_no] = payload
        if self.callback_on_submit:
            self.callback_event_id = "CI-refund-" + uuid.uuid4().hex
            self.callback_data = {
                **deepcopy(payload), "mchid": self.mchid, "refund_status": "SUCCESS",
            }
            result = self.callback_client.post(
                "/api/v1/payments/wechat/refund-notify",
                content=b"synthetic-signed-refund-resource",
            )
            if result.status_code != 204:
                raise AssertionError("simulated signed callback failed: " + result.text)
        return payload

    def query_refund(self, out_refund_no):
        if out_refund_no not in self.refunds:
            from app.services.wechatpay import GatewayError
            raise GatewayError("No confirmed provider record for this refund")
        return {
            **deepcopy(self.refunds[out_refund_no]),
            "status": self.queries.get(out_refund_no, "PROCESSING"),
        }

    def decode_refund_callback(self, headers, raw: bytes):
        return self.callback_event_id, deepcopy(self.callback_data)


@unittest.skipUnless(safe_test_database(), "Only separate E2E sandbox / disposable CI PostgreSQL")
class Phase6C1EndToEndTests(unittest.TestCase):
    setUp = phase6b_fixtures.PaymentFulfillmentDatabaseTests.setUp
    payload = phase6b_fixtures.PaymentFulfillmentDatabaseTests.payload
    stock = phase6b_fixtures.PaymentFulfillmentDatabaseTests.stock
    order = phase6b_fixtures.PaymentFulfillmentDatabaseTests.order
    mark_verified_payment = phase6b_fixtures.PaymentFulfillmentDatabaseTests.mark_verified_payment
    paid_provider_data = phase6b_fixtures.PaymentFulfillmentDatabaseTests.paid_provider_data

    def merchant_headers(self):
        token, _ = create_access_token(self.owner_id, self.merchant_id)
        return {"Authorization": "Bearer " + token}

    def platform_headers(self):
        with SessionLocal() as db:
            user = db.get(User, self.other_id)
            user.is_platform_admin = True
            db.commit()
        token, _ = create_platform_access_token(self.other_id)
        return {"Authorization": "Bearer " + token}

    def provider(self, order_id: str) -> VerifiedProviderStub:
        fake = VerifiedProviderStub()
        fake.current_order = uuid.UUID(order_id)
        fake.callback_client = self.client
        return fake

    def patched_gateway(self, provider: VerifiedProviderStub):
        settings = SimpleNamespace(
            wechat_pay_refund_notify_url="https://merchant.example/api/v1/payments/wechat/refund-notify"
        )
        return (
            patch("app.api.v1.routes.refunds.get_settings", return_value=settings),
            patch("app.api.v1.routes.refunds.WechatPay", return_value=provider),
        )

    def sale(self, child_id: str):
        created = self.client.post(
            f"/api/v1/consumer/merchant-orders/{child_id}/after-sale",
            headers=self.headers,
            json={"reason": "包装破损或农产品质量异常，申请商家核验退款"},
        )
        self.assertEqual(created.status_code, 201, created.text)
        ticket = created.json()
        self.assertEqual(ticket["status"], "requested")
        self.assertIsNone(ticket["refund"])
        self.assertFalse(ticket["funds_settled"])
        reviewed = self.client.post(
            f"/api/v1/merchant/after-sales/{ticket['id']}/review",
            headers=self.merchant_headers(),
            json={"decision": "approved", "note": "核实商品确有问题，同意售后"},
        )
        self.assertEqual(reviewed.status_code, 200, reviewed.text)
        self.assertEqual(reviewed.json()["status"], "approved_pending_refund")
        self.assertFalse(reviewed.json()["funds_settled"])
        return ticket

    def count_order_records(self, order_id: str):
        with SessionLocal() as db:
            oid = uuid.UUID(order_id)
            children = list(db.scalars(select(MerchantOrder.id).where(
                MerchantOrder.consumer_order_id == oid,
            )).all())
            logistics = db.scalar(select(func.count(LogisticsEvent.id)).where(
                LogisticsEvent.merchant_order_id.in_(children),
            ))
            sale_events = db.scalar(select(func.count(AfterSaleEvent.id)).join(
                AfterSaleRequest, AfterSaleRequest.id == AfterSaleEvent.request_id,
            ).where(AfterSaleRequest.merchant_order_id.in_(children)))
            refund_events = db.scalar(select(func.count(RefundEvent.id)).join(
                RefundRecord, RefundRecord.id == RefundEvent.refund_id,
            ).where(RefundRecord.consumer_order_id == oid))
            inventory = db.scalars(select(InventoryMovement.delta).where(
                InventoryMovement.product_id == self.products[0],
            )).all()
            return logistics, sale_events, refund_events, list(inventory)

    def test_full_chain_paid_ship_track_receive_sale_refund_settled(self):
        created = self.order()
        oid = created["id"]
        child = created["stores"][0]["id"]
        merchant = self.merchant_headers()
        admin = self.platform_headers()
        self.assertEqual(self.stock(self.products[0]), 3)
        ship_url = f"/api/v1/merchant/orders/{child}/ship"
        ship_payload = {"carrier": "顺丰", "tracking_number": "SFTEST12345"}
        self.assertEqual(self.client.post(ship_url, json=ship_payload, headers=merchant).status_code, 409)
        payment = {**self.paid_provider_data(oid), "appid": APPID, "mchid": MERCHANT_NO,
                   "success_time": f"{BILL_DAY}T18:21:05+08:00"}
        with SessionLocal() as db:
            db.get(ConsumerOrder, uuid.UUID(oid)).payment_initiated_at = datetime.now(timezone.utc)
            db.commit()
        gateway = SimpleNamespace(appid=APPID, mchid=MERCHANT_NO,
                                  decode_callback=lambda *_: (f"e2e-payment-{oid}", payment))
        with patch("app.api.v1.routes.payments.WechatPay", return_value=gateway):
            self.assertEqual(self.client.post("/api/v1/payments/wechat/notify").status_code, 204)
        self.assertEqual(self.client.get(f"/api/v1/consumer/orders/{oid}", headers=self.other_headers).status_code, 404)

        first_ship = self.client.post(ship_url, json=ship_payload, headers=merchant)
        self.assertEqual(first_ship.status_code, 200, first_ship.text)
        self.assertEqual(first_ship.json()["status"], "shipped")
        duplicate_ship = self.client.post(ship_url, json=ship_payload, headers=merchant)
        self.assertEqual(duplicate_ship.status_code, 200)
        progress_url = f"/api/v1/merchant/orders/{child}/logistics"
        for event_type, label in [
            ("picked_up", "承运人已揽收"),
            ("in_transit", "已转运至区域分拣中心"),
            ("out_for_delivery", "包裹正在安排配送"),
        ]:
            result = self.client.post(progress_url, headers=merchant,
                                      json={"event_type": event_type, "description": label})
            self.assertEqual(result.status_code, 200, result.text)
        same = self.client.post(progress_url, headers=merchant,
                                json={"event_type": "out_for_delivery", "description": "包裹正在安排配送"})
        self.assertEqual(len(same.json()["items"]), 4)
        backward = self.client.post(progress_url, headers=merchant,
                                    json={"event_type": "picked_up", "description": "物流不允许回退揽收"})
        self.assertEqual(backward.status_code, 409)
        seller_detail = self.client.get(f"/api/v1/merchant/orders/{child}", headers=merchant)
        self.assertEqual(len(seller_detail.json()["logistics"]), 4)
        self.assertEqual(self.client.get(f"/api/v1/consumer/merchant-orders/{child}/logistics",
                                         headers=self.other_headers).status_code, 404)

        received = self.client.post(
            f"/api/v1/consumer/merchant-orders/{child}/confirm-receipt", headers=self.headers)
        self.assertEqual(received.status_code, 200, received.text)
        again = self.client.post(
            f"/api/v1/consumer/merchant-orders/{child}/confirm-receipt", headers=self.headers)
        self.assertEqual(again.status_code, 200, again.text)
        self.assertEqual(again.json()["stores"][0]["status"], "completed")
        self.assertEqual(len(again.json()["stores"][0]["logistics"]), 5)
        self.assertEqual(self.client.post(progress_url, headers=merchant,
                                        json={"event_type": "in_transit", "description": "签收后无法补录"}
                                        ).status_code, 409)

        ticket = self.sale(child)
        self.assertEqual(self.client.post(f"/api/v1/consumer/merchant-orders/{child}/after-sale",
                                          headers=self.headers,
                                          json={"reason": "不可重复创建相同店铺子订单售后"}).status_code, 409)
        self.assertEqual(self.client.post(f"/api/v1/merchant/after-sales/{ticket['id']}/review",
                                         headers=merchant,
                                         json={"decision": "rejected", "note": "不可重复审核"}).status_code, 409)
        provider = self.provider(oid)
        provider.appid, provider.mchid = APPID, MERCHANT_NO
        settings_patch, gateway_patch = self.patched_gateway(provider)
        refund_url = f"/api/v1/platform/refunds/{ticket['id']}"
        with settings_patch, gateway_patch:
            first = self.client.post(refund_url + "/submit", headers=admin)
            self.assertEqual(first.status_code, 200, first.text)
            self.assertEqual(first.json()["refund"]["status"], "processing")
            self.assertFalse(first.json()["refund"]["funds_settled"])
            while_processing = self.client.get(f"/api/v1/consumer/orders/{oid}", headers=self.headers).json()
            self.assertEqual(Decimal(while_processing["refund_amount"]), 0)
            self.assertIsNotNone(while_processing["paid_at"])
            self.assertEqual(while_processing["payment_method"], "wechat")
            second = self.client.post(refund_url + "/submit", headers=admin)
            self.assertEqual(second.status_code, 200)
            self.assertEqual(provider.submissions, 1)
            refund_no = first.json()["refund"]["out_refund_no"]
            provider.refunds[refund_no]["create_time"] = f"{BILL_DAY}T18:21:05+08:00"
            provider.queries[refund_no] = "SUCCESS"
            checked = self.client.post(refund_url + "/recheck", headers=admin)
            self.assertEqual(checked.status_code, 200, checked.text)
            self.assertTrue(checked.json()["funds_settled"])
            old_history = len(checked.json()["events"])
            checked_again = self.client.post(refund_url + "/recheck", headers=admin)
            self.assertEqual(checked_again.status_code, 200, checked_again.text)
            self.assertEqual(len(checked_again.json()["events"]), old_history)
            provider.queries[refund_no] = "PROCESSING"
            stale = self.client.post(refund_url + "/recheck", headers=admin)
            self.assertEqual(stale.status_code, 409)
        for endpoint, headers in (
            (f"/api/v1/consumer/orders/{oid}", self.headers),
            (f"/api/v1/merchant/orders/{child}", merchant),
        ):
            detail = self.client.get(endpoint, headers=headers)
            self.assertEqual(detail.status_code, 200, detail.text)
            if endpoint.startswith("/api/v1/consumer"):
                summary = detail.json()
                returned = summary["stores"][0]["after_sale"]
                self.assertEqual(Decimal(summary["refund_amount"]), Decimal(returned["refund"]["amount"]))
            else:
                returned = detail.json()["after_sale"]
            self.assertEqual(returned["refund"]["status"], "succeeded")
            self.assertTrue(returned["funds_settled"])
            self.assertIsNotNone(returned["refund"]["verified_at"])
        self.assertEqual(self.stock(self.products[0]), 3)
        n_log, n_sale, n_refund, movements = self.count_order_records(oid)
        self.assertEqual(n_log, 5)
        self.assertEqual(n_sale, 2)
        self.assertEqual(n_refund, 4)  # submitting, processing, succeeded, rejected stale query
        self.assertIn(-2, movements)
        self.assertNotIn(+2, movements)
        bill_url = "/api/v1/platform/wechat-trade-bills"
        trade = uuid.UUID(oid).hex
        transaction = payment["transaction_id"]
        statement = bill_csv(
            bill_row(BILL_DAY, trade=trade, transaction=transaction, pay=created["total_amount"]),
            bill_row(BILL_DAY, trade=trade, transaction=transaction, kind="REFUND", pay="0.00", refund=returned["refund"]["amount"],
                     refund_number=refund_no, refund_id=provider.refunds[refund_no]["refund_id"], refund_state="SUCCESS"),
        )
        account = SimpleNamespace(wechat_pay_mchid=MERCHANT_NO, wechat_appid=APPID)
        with patch("app.api.v1.routes.wechat_trade_bills.get_settings", return_value=account):
            imported = self.client.post(bill_url, headers=admin, data={"bill_date": str(BILL_DAY)},
                                        files={"file": ("sample.csv", statement, "text/csv")})
            self.assertEqual(imported.status_code, 201, imported.text)
            report = self.client.get(bill_url + "/" + imported.json()["bill"]["id"], headers=admin,
                                     params={"outcome": "matched"})
            self.assertEqual(report.status_code, 200, report.text)
            sample = {item["kind"]: item for item in report.json()["items"] if item["trade_number"] == trade}
            self.assertEqual({kind: item["outcome"] for kind, item in sample.items()},
                             {"SUCCESS": "matched", "REFUND": "matched"})

    def test_multiple_stores_refund_only_child_subtotals(self):
        products = [
            {"product_id": str(self.products[0]), "quantity": 1},
            {"product_id": str(self.products[1]), "quantity": 1},
        ]
        result = self.client.post("/api/v1/consumer/orders",
                                  json=self.payload(items=products), headers=self.headers)
        self.assertEqual(result.status_code, 201, result.text)
        order = result.json()
        self.assertEqual(order["total_amount"], "32.40")
        self.assertEqual(self.mark_verified_payment(order["id"], amount=3240), "applied")
        admin = self.platform_headers()
        tickets = {}
        for child in order["stores"]:
            tickets[child["id"]] = self.sale(child["id"])
        provider = self.provider(order["id"])
        p1, p2 = self.patched_gateway(provider)
        with p1, p2:
            for child in order["stores"]:
                ticket = tickets[child["id"]]
                response = self.client.post(
                    f"/api/v1/platform/refunds/{ticket['id']}/submit", headers=admin)
                self.assertEqual(response.status_code, 200, response.text)
                refund_no = response.json()["refund"]["out_refund_no"]
                self.assertEqual(int(provider.refunds[refund_no]["amount"]["refund"]),
                                 round(float(child["subtotal_amount"]) * 100))
                self.assertEqual(provider.refunds[refund_no]["amount"]["total"], 3240)
                # Simulate the required interval before sending the next refund for this payment.
                with SessionLocal() as db:
                    record = db.scalar(select(RefundRecord).where(RefundRecord.out_refund_no == refund_no))
                    record.requested_at -= timedelta(minutes=2)
                    db.commit()
            self.assertEqual(provider.submissions, 2)
            buyer_detail = self.client.get(
                f"/api/v1/consumer/orders/{order['id']}", headers=self.headers)
            self.assertEqual(buyer_detail.status_code, 200, buyer_detail.text)
            self.assertEqual(len(buyer_detail.json()["stores"]), 2)
            for sub in buyer_detail.json()["stores"]:
                self.assertEqual(sub["after_sale"]["refund"]["status"], "processing")
            for number in provider.refunds:
                provider.queries[number] = "SUCCESS"
            for ticket in tickets.values():
                res = self.client.post(
                    f"/api/v1/platform/refunds/{ticket['id']}/recheck", headers=admin)
                self.assertEqual(res.status_code, 200, res.text)
                self.assertTrue(res.json()["funds_settled"])
        self.assertEqual(self.stock(self.products[0]), 4)
        self.assertEqual(self.stock(self.products[1]), 2)
        with SessionLocal() as db:
            refunds = list(db.scalars(select(RefundRecord).where(
                RefundRecord.consumer_order_id == uuid.UUID(order["id"]),
            )).all())
            self.assertEqual(sum(r.refund_cents for r in refunds), 3240)
            self.assertEqual(len(refunds), 2)
            self.assertEqual(len({r.out_refund_no for r in refunds}), 2)

    def test_signed_callback_before_refund_submit_response_cannot_regress_success(self):
        order = self.order()
        self.assertEqual(self.mark_verified_payment(order["id"]), "applied")
        ticket = self.sale(order["stores"][0]["id"])
        admin = self.platform_headers()
        provider = self.provider(order["id"])
        provider.callback_on_submit = True
        p1, p2 = self.patched_gateway(provider)
        with p1, p2:
            submitted = self.client.post(
                f"/api/v1/platform/refunds/{ticket['id']}/submit", headers=admin)
            self.assertEqual(submitted.status_code, 200, submitted.text)
            self.assertEqual(provider.submissions, 1)
            self.assertEqual(submitted.json()["refund"]["status"], "succeeded")
            self.assertTrue(submitted.json()["refund"]["funds_settled"])
        with SessionLocal() as db:
            row = db.scalar(select(RefundRecord).where(
                RefundRecord.after_sale_request_id == uuid.UUID(ticket["id"]),
            ))
            self.assertEqual(row.state, "succeeded")
            events = db.scalars(select(RefundEvent).where(
                RefundEvent.refund_id == row.id,
            ).order_by(RefundEvent.created_at)).all()
            self.assertEqual([e.action for e in events], ["submitting", "succeeded"])

    def test_concurrent_same_refund_case_only_one_provider_submit(self):
        order = self.order()
        self.assertEqual(self.mark_verified_payment(order["id"]), "applied")
        ticket = self.sale(order["stores"][0]["id"])
        admin = self.platform_headers()
        provider = self.provider(order["id"])
        p1, p2 = self.patched_gateway(provider)
        url = f"/api/v1/platform/refunds/{ticket['id']}/submit"
        def submit(_):
            with TestClient(app) as client:
                return client.post(url, headers=admin)
        with p1, p2, ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(submit, (0, 1)))
        self.assertTrue(all(r.status_code == 200 for r in responses), [(r.status_code,r.text) for r in responses])
        self.assertEqual(provider.submissions, 1)
        self.assertEqual(len({r.json()["refund"]["out_refund_no"] for r in responses}), 1)
        with SessionLocal() as db:
            rows = db.scalars(select(RefundRecord).where(
                RefundRecord.after_sale_request_id == uuid.UUID(ticket["id"]),
            )).all()
            self.assertEqual(len(rows), 1)

    def test_reject_unpaid_foreign_role_and_unsolicited_refund(self):
        order = self.order()
        child = order["stores"][0]["id"]
        self.assertEqual(self.client.post(
            f"/api/v1/consumer/merchant-orders/{child}/confirm-receipt",
            headers=self.headers).status_code, 409)
        self.assertEqual(self.client.post(
            f"/api/v1/consumer/merchant-orders/{child}/after-sale",
            headers=self.headers, json={"reason": "未支付不能申请商品退款"}).status_code, 409)
        admin = self.platform_headers()
        not_owned = uuid.uuid4()
        self.assertEqual(self.client.post(
            f"/api/v1/platform/refunds/{not_owned}/submit", headers=self.headers).status_code, 401)
        self.assertEqual(self.client.get(
            f"/api/v1/platform/refunds/{not_owned}", headers=admin).status_code, 404)
        self.assertEqual(self.stock(self.products[0]), 3)

    def test_unknown_provider_outcome_never_fakes_success_or_resubmits(self):
        order = self.order()
        self.assertEqual(self.mark_verified_payment(order["id"]), "applied")
        ticket = self.sale(order["stores"][0]["id"])
        admin = self.platform_headers()
        provider = self.provider(order["id"])
        provider.force_error = True
        p1,p2 = self.patched_gateway(provider)
        url = f"/api/v1/platform/refunds/{ticket['id']}"
        with p1,p2:
            first = self.client.post(url + "/submit", headers=admin)
            self.assertEqual(first.status_code, 200, first.text)
            self.assertEqual(first.json()["refund"]["status"], "verification_required")
            self.assertFalse(first.json()["refund"]["funds_settled"])
            second = self.client.post(url + "/submit", headers=admin)
            self.assertEqual(second.status_code, 200)
            self.assertEqual(provider.submissions, 1)
            lookup = self.client.post(url + "/recheck", headers=admin)
            # A synthetic provider without a recorded result fails safely.
            self.assertIn(lookup.status_code, (502, 503))
        self.assertEqual(self.stock(self.products[0]), 3)


if __name__ == "__main__":
    unittest.main()

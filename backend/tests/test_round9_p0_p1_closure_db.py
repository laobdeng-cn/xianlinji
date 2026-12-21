"""Round 9 P0/P1 behavioral regression suite.

Covers:
- R3-P1-01 / P0-01: Single & multi-spec sold-out with expected_stock_quantity + PC spec stock optimistic lock.
- R3-P1-04 / P0-02: Mobile spec is_active toggle flushes before parent stock sync + deleting last spec clears stock.
- R3-P1-06 / NEW-P0-05 / P0-08: Partial-refund pickup order preview/verify shows remaining deliverable qty (5 - 2 = 3),
  verifier receives masked buyer phone in preview/verify, and verifier is forbidden (403) from appending logistics.
- R3-P1-05: Pickup reservation idempotency checks full intent (spec, pickup_date, contact_name/phone, note).
- P1-08: Shipping worker retires legacy pure-wallet WechatShippingReport rows as not_applicable without calling WeChat.
- P0-04: Legacy wallet refund missing principal/bonus split is flagged wallet_split_needs_reconciliation=True.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import os
import uuid

from fastapi.testclient import TestClient
import pytest

from app.core.config import get_settings
from app.core.consumer_auth import create_consumer_token
from app.core.security import create_access_token, create_platform_access_token, hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.after_sales import AfterSaleItem, AfterSaleRequest
from app.models.category import Category
from app.models.consumer_membership import ConsumerMembership
from app.models.merchant import Merchant, MerchantStaffBinding
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.phase6_p2 import PickupPoint, PickupReservation
from app.models.product import Product, ProductSpec
from app.models.refund import RefundRecord
from app.models.store import Store
from app.models.user import User
from app.models.wechat_shipping import WechatShippingReport
from app.scripts import report_wechat_shipping
from app.services.order_reconciliation import reconcile_shop_order
from app.services.refund_flow import refund_snapshot
from app.services.wallet_checkout import wallet_transaction_ref

pytestmark = pytest.mark.skipif(
    os.environ.get("XIANLINJI_RUN_DB_TESTS") != "1",
    reason="Requires PostgreSQL + Redis (XIANLINJI_RUN_DB_TESTS=1)",
)


def _seed_r9_fixture():
    suffix = uuid.uuid4().hex[:8]
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        admin = User(
            email=f"r9-admin-{suffix}@example.test", password_hash=hash_password("Pass1234!"),
            nickname="九轮管理员", is_active=True, is_platform_admin=True,
        )
        owner = User(
            email=f"r9-owner-{suffix}@example.test", password_hash=hash_password("Pass1234!"),
            nickname="九轮店主", is_active=True,
        )
        verifier = User(
            email=f"r9-ver-{suffix}@example.test", password_hash=hash_password("Pass1234!"),
            nickname="九轮核销员", is_active=True,
        )
        buyer = User(wechat_openid=f"wx-r9-b-{suffix}", nickname="九轮会员", is_active=True)
        db.add_all([admin, owner, verifier, buyer])
        db.flush()

        db.add(ConsumerMembership(
            user_id=buyer.id, status="active", activated_at=now,
            expires_at=now + timedelta(days=365), invite_quota=5, invites_used=0,
        ))
        merchant = Merchant(
            owner_user_id=owner.id, business_name=f"九轮农场-{suffix}",
            status="approved", qualification_status="approved",
        )
        db.add(merchant)
        db.flush()
        db.add(MerchantStaffBinding(merchant_id=merchant.id, user_id=verifier.id, role="verifier", label="核销员", is_active=True))
        store = Store(merchant_id=merchant.id, name=f"九轮鲜果店-{suffix}", slug=f"r9-{suffix}", status="active")
        cat = Category(name=f"九轮鲜果-{suffix}", slug=f"r9-cat-{suffix}")
        db.add_all([store, cat])
        db.flush()

        single_prod = Product(
            store_id=store.id, category_id=cat.id, sku=f"R9-SG-{suffix}", name="九轮单规格番茄",
            unit="斤", price=Decimal("15.00"), stock_quantity=25, status="on_sale", review_status="approved",
        )
        multi_prod = Product(
            store_id=store.id, category_id=cat.id, sku=f"R9-MS-{suffix}", name="九轮多规格草莓",
            unit="盒", price=Decimal("30.00"), stock_quantity=20, status="on_sale", review_status="approved",
        )
        point = PickupPoint(
            store_id=store.id, name="九轮自提点", district="翠屏区", address="翠屏路9号",
            pickup_hours="09:00-19:00", contact_name="王站长", contact_phone="13900009999", is_active=True,
        )
        db.add_all([single_prod, multi_prod, point])
        db.flush()

        spec_a = ProductSpec(
            product_id=multi_prod.id, sku=f"R9-SA-{suffix}", label="500g尝鲜装", unit="盒",
            price=Decimal("30.00"), stock_quantity=12, sort_order=1, is_default=True, is_active=True,
        )
        spec_b = ProductSpec(
            product_id=multi_prod.id, sku=f"R9-SB-{suffix}", label="1kg家庭装", unit="盒",
            price=Decimal("58.00"), stock_quantity=8, sort_order=2, is_default=False, is_active=True,
        )
        db.add_all([spec_a, spec_b])
        db.commit()
        return {
            "suffix": suffix,
            "buyer_id": buyer.id,
            "store_id": store.id,
            "cat_id": cat.id,
            "point_id": point.id,
            "single_prod_id": single_prod.id,
            "multi_prod_id": multi_prod.id,
            "spec_a_id": spec_a.id,
            "spec_b_id": spec_b.id,
            "admin_h": {"Authorization": f"Bearer {create_platform_access_token(admin.id)[0]}"},
            "owner_h": {"Authorization": f"Bearer {create_access_token(owner.id, merchant.id)[0]}"},
            "ver_h": {"Authorization": f"Bearer {create_access_token(verifier.id, merchant.id)[0]}"},
            "buyer_h": {"Authorization": f"Bearer {create_consumer_token(buyer.id)[0]}"},
        }


def test_r3_p1_01_and_p0_01_sold_out_and_pc_spec_stock_optimistic_lock():
    fx = _seed_r9_fixture()
    client = TestClient(app)

    # Single-spec sold-out without expected_stock_quantity -> 422
    r_miss = client.post(
        f"/api/v1/merchant/products/{fx['single_prod_id']}/quick-update",
        headers=fx["owner_h"],
        json={"stock_quantity": 0},
    )
    assert r_miss.status_code == 422

    # Single-spec sold-out with stale expected_stock_quantity -> 409
    r_stale = client.post(
        f"/api/v1/merchant/products/{fx['single_prod_id']}/quick-update",
        headers=fx["owner_h"],
        json={"stock_quantity": 0, "expected_stock_quantity": 24},
    )
    assert r_stale.status_code == 409

    # Single-spec sold-out with matching expected_stock_quantity -> 200 & stock=0
    r_ok = client.post(
        f"/api/v1/merchant/products/{fx['single_prod_id']}/quick-update",
        headers=fx["owner_h"],
        json={"stock_quantity": 0, "expected_stock_quantity": 25},
    )
    assert r_ok.status_code == 200, r_ok.text
    assert r_ok.json()["stock_quantity"] == 0

    # PC spec PATCH without expected_stock_quantity -> 422; stale -> 409; valid delta -> 200
    r_pc_422 = client.patch(
        f"/api/v1/merchant/products/{fx['multi_prod_id']}/specs/{fx['spec_a_id']}",
        headers=fx["owner_h"],
        json={"stock_quantity": 10},
    )
    assert r_pc_422.status_code == 422

    r_pc_409 = client.patch(
        f"/api/v1/merchant/products/{fx['multi_prod_id']}/specs/{fx['spec_a_id']}",
        headers=fx["owner_h"],
        json={"stock_quantity": 10, "expected_stock_quantity": 99},
    )
    assert r_pc_409.status_code == 409

    r_pc_delta = client.patch(
        f"/api/v1/merchant/products/{fx['multi_prod_id']}/specs/{fx['spec_a_id']}",
        headers=fx["owner_h"],
        json={"stock_delta": -2},
    )
    assert r_pc_delta.status_code == 200, r_pc_delta.text
    assert r_pc_delta.json()["stock_quantity"] == 10

    # Multi-spec sold-out carrying exact versions -> 200 & parent stock = 0
    r_ms_ok = client.post(
        f"/api/v1/merchant/products/{fx['multi_prod_id']}/quick-update",
        headers=fx["owner_h"],
        json={
            "specs": [
                {"spec_id": str(fx["spec_a_id"]), "stock_quantity": 0, "expected_stock_quantity": 10},
                {"spec_id": str(fx["spec_b_id"]), "stock_quantity": 0, "expected_stock_quantity": 8},
            ]
        },
    )
    assert r_ms_ok.status_code == 200, r_ms_ok.text
    assert r_ms_ok.json()["stock_quantity"] == 0


def test_r3_p1_04_spec_toggle_flush_and_delete_last_spec_stock_sync():
    fx = _seed_r9_fixture()
    client = TestClient(app)

    # Disabling spec_a (stock 12) via mobile quick-update MUST flush and immediately drop parent stock 20 -> 8
    r_off = client.post(
        f"/api/v1/merchant/products/{fx['multi_prod_id']}/quick-update",
        headers=fx["owner_h"],
        json={"specs": [{"spec_id": str(fx["spec_a_id"]), "is_active": False}]},
    )
    assert r_off.status_code == 200, r_off.text
    assert r_off.json()["stock_quantity"] == 8

    # Re-enabling spec_a immediately restores parent stock 8 -> 20
    r_on = client.post(
        f"/api/v1/merchant/products/{fx['multi_prod_id']}/quick-update",
        headers=fx["owner_h"],
        json={"specs": [{"spec_id": str(fx["spec_a_id"]), "is_active": True}]},
    )
    assert r_on.status_code == 200, r_on.text
    assert r_on.json()["stock_quantity"] == 20

    # Deleting both specs (last spec removed) must zero parent stock and set off_sale
    assert client.delete(f"/api/v1/merchant/products/{fx['multi_prod_id']}/specs/{fx['spec_a_id']}", headers=fx["owner_h"]).status_code == 204
    assert client.delete(f"/api/v1/merchant/products/{fx['multi_prod_id']}/specs/{fx['spec_b_id']}", headers=fx["owner_h"]).status_code == 204
    with SessionLocal() as db:
        p = db.get(Product, fx["multi_prod_id"])
        assert p.stock_quantity == 0
        assert p.status == "off_sale"


def test_r3_p1_06_and_new_p0_05_pickup_partial_refund_and_verifier_guards():
    fx = _seed_r9_fixture()
    now = datetime.now(timezone.utc)
    pickup_code = f"ZT-R9{fx['suffix'][:5].upper()}"
    with SessionLocal() as db:
        parent = ConsumerOrder(
            user_id=fx["buyer_id"], client_request_id=uuid.uuid4(), request_fingerprint=f"r9-pu-{fx['suffix']}",
            status="paid", fulfillment_mode="pickup", pickup_code=pickup_code,
            pickup_point_name_snapshot="九轮自提点", total_amount=Decimal("150.00"),
            wallet_applied_cents=15000, wallet_principal_cents=15000, wallet_bonus_cents=0,
            expires_at=now + timedelta(minutes=30), paid_at=now,
            recipient_name="自提买家", recipient_phone="13800138999",
            province="四川省", city="宜宾市", district="翠屏区", address_detail="翠屏路9号",
        )
        db.add(parent)
        db.flush()
        child = MerchantOrder(
            consumer_order_id=parent.id, store_id=fx["store_id"], store_name_snapshot="九轮鲜果店",
            status="awaiting_fulfillment", subtotal_amount=Decimal("150.00"), delivery_fee=Decimal("0.00"),
        )
        db.add(child)
        db.flush()
        item = OrderItem(
            merchant_order_id=child.id, product_id=fx["multi_prod_id"], spec_id=fx["spec_a_id"],
            spec_label_snapshot="500g尝鲜装", product_name_snapshot="九轮多规格草莓",
            product_sku_snapshot=f"R9-SA-{fx['suffix']}", unit_snapshot="盒",
            unit_price=Decimal("30.00"), quantity=5, line_total=Decimal("150.00"),
        )
        db.add(item)
        db.flush()
        # Partial refund of 2 boxes already succeeded -> remaining deliverable quantity MUST be 3!
        case = AfterSaleRequest(
            merchant_order_id=child.id, consumer_user_id=fx["buyer_id"], kind="refund_only",
            status="approved_pending_refund", reason="多买退2盒", requested_amount=Decimal("60.00"),
        )
        db.add(case)
        db.flush()
        db.add(AfterSaleItem(request_id=case.id, order_item_id=item.id, quantity=2, amount=Decimal("60.00")))
        db.add(RefundRecord(
            after_sale_request_id=case.id, consumer_order_id=parent.id,
            out_refund_no=f"RF-R9-{fx['suffix']}",
            original_transaction_id=wallet_transaction_ref(parent.id),
            refund_cents=6000, wechat_refund_cents=0, wallet_refund_cents=6000,
            wallet_principal_refund_cents=6000, wallet_bonus_refund_cents=0,
            total_cents=15000, state="succeeded", verified_at=now,
        ))
        db.commit()
        child_id, item_id = child.id, item.id

    client = TestClient(app)

    # 1. Verifier preview: masked phone + deliverable_total_qty == 3 (ordered 5, refunded 2)
    r_prev_v = client.post("/api/v1/merchant/pickup/preview-code", headers=fx["ver_h"], json={"pickup_code": pickup_code})
    assert r_prev_v.status_code == 200, r_prev_v.text
    pv = r_prev_v.json()
    assert pv["ordered_total_qty"] == 5
    assert pv["refunded_total_qty"] == 2
    assert pv["deliverable_total_qty"] == 3
    assert "应交×3" in pv["items_summary"]
    assert pv["recipient_phone"] == "138****8999"

    # 2. Platform preview: also reflects deliverable_total_qty == 3
    r_prev_p = client.post("/api/v1/platform/pickup-preview-code", headers=fx["admin_h"], json={"pickup_code": pickup_code})
    assert r_prev_p.status_code == 200, r_prev_p.text
    pp = r_prev_p.json()
    assert pp["deliverable_total_qty"] == 3
    assert "应交×3" in pp["items_summary"]

    # 3. Verifier cannot append logistics milestones -> 403
    r_log_v = client.post(
        f"/api/v1/merchant/orders/{child_id}/logistics",
        headers=fx["ver_h"],
        json={"event_type": "in_transit", "description": "核销员越权测试"},
    )
    assert r_log_v.status_code == 403

    # 4. Verifier completes pickup verify -> masked phone + shipped_quantity == 3
    r_ver = client.post("/api/v1/merchant/pickup/verify-code", headers=fx["ver_h"], json={"pickup_code": pickup_code})
    assert r_ver.status_code == 200, r_ver.text
    vr = r_ver.json()
    assert vr["recipient_phone"] == "138****8999"
    assert vr["deliverable_total_qty"] == 3
    with SessionLocal() as db:
        assert db.get(OrderItem, item_id).shipped_quantity == 3


def test_r3_p1_05_pickup_reservation_full_intent_idempotency():
    fx = _seed_r9_fixture()
    client = TestClient(app)
    req_id = str(uuid.uuid4())
    base = {
        "pickup_point_id": str(fx["point_id"]),
        "product_id": str(fx["multi_prod_id"]),
        "product_spec_id": str(fx["spec_a_id"]),
        "client_request_id": req_id,
        "quantity": 1,
        "pickup_date": date.today().isoformat(),
        "contact_name": "预约甲",
        "contact_phone": "13800138111",
        "note": "早点取",
    }
    r1 = client.post("/api/v1/consumer/pickup-reservations", headers=fx["buyer_h"], json=base)
    assert r1.status_code == 201, r1.text
    r_same = client.post("/api/v1/consumer/pickup-reservations", headers=fx["buyer_h"], json=base)
    assert r_same.status_code == 201
    assert r_same.json()["id"] == r1.json()["id"]

    # Changing spec, date, or phone with same client_request_id MUST return 409
    assert client.post(
        "/api/v1/consumer/pickup-reservations", headers=fx["buyer_h"],
        json={**base, "product_spec_id": str(fx["spec_b_id"])},
    ).status_code == 409
    assert client.post(
        "/api/v1/consumer/pickup-reservations", headers=fx["buyer_h"],
        json={**base, "pickup_date": (date.today() + timedelta(days=1)).isoformat()},
    ).status_code == 409
    assert client.post(
        "/api/v1/consumer/pickup-reservations", headers=fx["buyer_h"],
        json={**base, "contact_phone": "13800138222"},
    ).status_code == 409


def test_p1_08_and_p0_04_shipping_queue_retire_and_legacy_wallet_split_flag(monkeypatch):
    fx = _seed_r9_fixture()
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        parent = ConsumerOrder(
            user_id=fx["buyer_id"], client_request_id=uuid.uuid4(), request_fingerprint=f"r9-ws-{fx['suffix']}",
            status="paid", fulfillment_mode="delivery", total_amount=Decimal("40.00"),
            wallet_applied_cents=4000, wallet_principal_cents=3000, wallet_bonus_cents=1000,
            expires_at=now + timedelta(minutes=30), paid_at=now,
            recipient_name="储值买家", recipient_phone="13800138999",
            province="四川省", city="宜宾市", district="翠屏区", address_detail="翠屏路9号",
        )
        db.add(parent)
        db.flush()
        child = MerchantOrder(
            consumer_order_id=parent.id, store_id=fx["store_id"], store_name_snapshot="九轮鲜果店",
            status="completed", subtotal_amount=Decimal("40.00"), delivery_fee=Decimal("0.00"),
        )
        db.add(child)
        db.flush()
        line = OrderItem(
            merchant_order_id=child.id, product_id=fx["single_prod_id"],
            product_name_snapshot="九轮单规格番茄", product_sku_snapshot=f"R9-SG-{fx['suffix']}",
            unit_snapshot="斤", unit_price=Decimal("20.00"), quantity=2, line_total=Decimal("40.00"),
        )
        db.add(line)
        # Legacy erroneous shipping queue row for pure-wallet order
        db.add(WechatShippingReport(order_id=parent.id))
        # Legacy succeeded refund record missing principal/bonus split (both 0 while wallet_refund_cents=4000)
        case = AfterSaleRequest(
            merchant_order_id=child.id, consumer_user_id=fx["buyer_id"], kind="refund_only",
            status="approved_pending_refund", reason="历史退款", requested_amount=Decimal("40.00"),
        )
        db.add(case)
        db.flush()
        rec = RefundRecord(
            after_sale_request_id=case.id, consumer_order_id=parent.id,
            out_refund_no=f"RF-LEG-{fx['suffix']}",
            original_transaction_id=wallet_transaction_ref(parent.id),
            refund_cents=4000, wechat_refund_cents=0, wallet_refund_cents=4000,
            wallet_principal_refund_cents=0, wallet_bonus_refund_cents=0,
            total_cents=4000, state="succeeded", verified_at=now,
        )
        db.add(rec)
        db.commit()
        parent_id, child_id, rec_id = parent.id, child.id, rec.id

    # P1-08: Shipping worker retires legacy pure-wallet row as not_applicable without calling WeChat
    monkeypatch.setenv("WECHAT_SHIPPING_ENABLED", "true")
    get_settings.cache_clear()
    try:
        class _FailGateway:
            def get_order(self, *args, **kwargs):
                raise AssertionError("Gateway must never be called for pure-wallet order")
            def upload(self, *args, **kwargs):
                raise AssertionError("Gateway upload must never be called for pure-wallet order")

        counts = report_wechat_shipping.run_once(limit=10, target_order_id=parent_id, gateway=_FailGateway())
        assert counts == {"not_applicable": 1}
        with SessionLocal() as db:
            assert db.get(WechatShippingReport, parent_id) is None
    finally:
        get_settings.cache_clear()

    # P0-04: Reconciliation & refund_snapshot flag missing principal/bonus split
    with SessionLocal() as db:
        parent_row = db.get(ConsumerOrder, parent_id)
        child_row = db.get(MerchantOrder, child_id)
        lines = [db.query(OrderItem).filter(OrderItem.merchant_order_id == child_id).first()]
        recon = reconcile_shop_order(db, parent_row, child_row, lines)
        assert recon["wallet_split_needs_reconciliation"] is True
        assert recon["needs_review"] is True
        snap = refund_snapshot(db, db.get(RefundRecord, rec_id))
        assert snap["wallet_split_needs_reconciliation"] is True

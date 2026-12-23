"""Round 8 P0 closure behavioral regression suite.

Covers:
- R3-P0-01: Cross-version order fingerprint compatibility for legacy no-spec orders (023a86b & bf7876b)
  and mixed None + UUID sorting without TypeError.
- R3-P0-02: Presale quota release strictly reflects presale_reserved_qty; cancelling/expiring legacy
  reservations or orders never steals quota from newer presale orders.
- R3-P0-03: 55+ ambiguous legacy multi-spec reservations transition to expired + manual_review
  and never clog the 50-row expiry batch, allowing later normal SKU-bound reservations to expire
  and recover inventory cleanly; platform admin can filter & resolve manual_review rows.
- 0077/0078 schema guard: RESTRICT FK enforcement on order_items, pickup_reservations, redemption_cards.
"""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
import os
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import text

from app.api.v1.routes.p2_local import expire_overdue_pickup_reservations_detailed
from app.core.consumer_auth import create_consumer_token
from app.core.security import create_platform_access_token, hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.category import Category
from app.models.consumer_address import ConsumerAddress
from app.models.consumer_membership import ConsumerMembership
from app.models.merchant import Merchant
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.phase6_p2 import PickupPoint, PickupReservation
from app.models.product import Product, ProductSpec
from app.models.store import Store
from app.models.user import User
from app.schemas.consumer import CreateOrderIn, OrderLineIn
from app.services.checkout import (
    CheckoutError,
    _build_fingerprint,
    close_unpaid_order,
    create_order,
    fingerprint,
)

pytestmark = pytest.mark.skipif(
    os.environ.get("XIANLINJI_RUN_DB_TESTS") != "1",
    reason="Requires PostgreSQL + Redis (XIANLINJI_RUN_DB_TESTS=1)",
)


def _seed_r8_base():
    suffix = uuid.uuid4().hex[:8]
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        admin = User(
            email=f"r8-admin-{suffix}@example.test",
            password_hash=hash_password("Pass1234!"),
            nickname="八轮平台管理员",
            is_active=True,
            is_platform_admin=True,
        )
        owner = User(
            email=f"r8-owner-{suffix}@example.test",
            password_hash=hash_password("Pass1234!"),
            nickname="八轮店主",
            is_active=True,
        )
        buyer = User(
            wechat_openid=f"wx-r8-buyer-{suffix}",
            nickname="八轮会员",
            is_active=True,
        )
        db.add_all([admin, owner, buyer])
        db.flush()
        db.add(ConsumerMembership(
            user_id=buyer.id, status="active", activated_at=now,
            expires_at=now + timedelta(days=365), invite_quota=5, invites_used=0,
        ))
        addr = ConsumerAddress(
            user_id=buyer.id, recipient_name="八轮买家", recipient_phone="13800138888",
            province="四川省", city="宜宾市", district="翠屏区", detail="翠屏路8号", is_default=True,
        )
        merchant = Merchant(
            owner_user_id=owner.id, business_name=f"八轮农场-{suffix}",
            status="approved", qualification_status="approved",
        )
        db.add_all([addr, merchant])
        db.flush()
        store = Store(merchant_id=merchant.id, name=f"八轮直营店-{suffix}", slug=f"r8-{suffix}", status="active")
        cat = Category(name=f"八轮鲜果-{suffix}", slug=f"r8-cat-{suffix}")
        db.add_all([store, cat])
        db.flush()
        point = PickupPoint(
            store_id=store.id, name="八轮自提点", district="翠屏区", address="翠屏路8号",
            pickup_hours="09:00-19:00", contact_name="张站长", contact_phone="13900008888", is_active=True,
        )
        db.add(point)
        db.commit()
        return {
            "suffix": suffix,
            "admin_id": admin.id,
            "buyer_id": buyer.id,
            "addr_id": addr.id,
            "store_id": store.id,
            "cat_id": cat.id,
            "point_id": point.id,
            "admin_h": {"Authorization": f"Bearer {create_platform_access_token(admin.id)[0]}"},
            "buyer_h": {"Authorization": f"Bearer {create_consumer_token(buyer.id)[0]}"},
        }


def test_r3_p0_01_legacy_no_spec_fingerprint_cross_version_retry():
    fx = _seed_r8_base()
    pid = uuid.uuid4()
    sid = uuid.uuid4()
    addr_id = fx["addr_id"]
    req_id_023 = uuid.uuid4()
    req_id_bf7 = uuid.uuid4()

    # 1. Exact 023a86b hash for legacy no-spec payload
    payload = CreateOrderIn(
        client_request_id=req_id_023,
        address_id=addr_id,
        items=[OrderLineIn(product_id=pid, spec_id=None, quantity=2)],
    )
    legacy_023_data = {
        "address_id": str(addr_id),
        "buyer_note": "",
        "items": [(str(pid), None, 2)],
    }
    legacy_023_hash = hashlib.sha256(
        json.dumps(legacy_023_data, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    assert fingerprint(payload) == legacy_023_hash

    # 2. Mixed None + UUID spec payload sorts cleanly without TypeError
    mixed = CreateOrderIn(
        client_request_id=uuid.uuid4(),
        address_id=addr_id,
        items=[
            OrderLineIn(product_id=pid, spec_id=sid, quantity=1),
            OrderLineIn(product_id=pid, spec_id=None, quantity=2),
        ],
    )
    assert len(fingerprint(mixed)) == 64

    # 3. Cross-version retry against both 023a86b (None) and bf7876b ('') stored fingerprints
    now = datetime.now(timezone.utc)
    payload_bf7 = CreateOrderIn(
        client_request_id=req_id_bf7,
        address_id=addr_id,
        items=[OrderLineIn(product_id=pid, spec_id=None, quantity=2)],
    )
    r6_empty_spec_hash = _build_fingerprint(payload_bf7, legacy_empty_spec=True)
    assert r6_empty_spec_hash != legacy_023_hash

    with SessionLocal() as db:
        ord_023 = ConsumerOrder(
            user_id=fx["buyer_id"], client_request_id=req_id_023, request_fingerprint=legacy_023_hash,
            status="pending_payment", total_amount=Decimal("20.00"), expires_at=now + timedelta(minutes=30),
            recipient_name="八轮买家", recipient_phone="13800138888",
            province="四川省", city="宜宾市", district="翠屏区", address_detail="翠屏路8号",
        )
        ord_bf7 = ConsumerOrder(
            user_id=fx["buyer_id"], client_request_id=req_id_bf7, request_fingerprint=r6_empty_spec_hash,
            status="pending_payment", total_amount=Decimal("20.00"), expires_at=now + timedelta(minutes=30),
            recipient_name="八轮买家", recipient_phone="13800138888",
            province="四川省", city="宜宾市", district="翠屏区", address_detail="翠屏路8号",
        )
        db.add_all([ord_023, ord_bf7])
        db.commit()
        ord_023_id, ord_bf7_id = ord_023.id, ord_bf7.id

    with SessionLocal() as db:
        retried_023 = create_order(db, fx["buyer_id"], payload)
        assert retried_023.id == ord_023_id

        retried_bf7 = create_order(db, fx["buyer_id"], payload_bf7)
        assert retried_bf7.id == ord_bf7_id

        # Mutated payload with same client_request_id MUST still raise 409 request_conflict
        conflict_payload = CreateOrderIn(
            client_request_id=req_id_023,
            address_id=addr_id,
            items=[OrderLineIn(product_id=pid, spec_id=None, quantity=3)],
        )
        with pytest.raises(CheckoutError) as exc:
            create_order(db, fx["buyer_id"], conflict_payload)
        assert exc.value.status_code == 409
        assert exc.value.problem["code"] == "request_conflict"


def test_r3_p0_02_historical_reservation_and_order_never_release_new_presale_quota():
    fx = _seed_r8_base()
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        prod = Product(
            store_id=fx["store_id"], category_id=fx["cat_id"], sku=f"R8-PS-{fx['suffix']}", name="八轮限量预售柑橘",
            unit="箱", price=Decimal("68.00"), stock_quantity=50,
            status="on_sale", review_status="approved",
            is_presale=True, presale_limit=20, presale_sold_count=10,
        )
        db.add(prod)
        db.flush()
        # Legacy pickup reservation created BEFORE presale tracking (presale_reserved_qty = 0)
        legacy_res = PickupReservation(
            user_id=fx["buyer_id"], pickup_point_id=fx["point_id"], product_id=prod.id,
            product_spec_id=None, product_name_snapshot=prod.name,
            unit_price_cents=6800, quantity=5, presale_reserved_qty=0, total_cents=34000,
            pickup_code=f"ZT-L{fx['suffix'][:6].upper()}", pickup_date=date.today(),
            expires_at=now + timedelta(hours=24), contact_name="旧预约人", contact_phone="13800138888",
            status="reserved",
        )
        # Legacy unpaid order created BEFORE presale tracking (presale_reserved_qty = 0)
        legacy_order = ConsumerOrder(
            user_id=fx["buyer_id"], client_request_id=uuid.uuid4(), request_fingerprint=f"r8-lo-{fx['suffix']}",
            status="pending_payment", total_amount=Decimal("272.00"), expires_at=now + timedelta(minutes=30),
            recipient_name="旧买家", recipient_phone="13800138888",
            province="四川省", city="宜宾市", district="翠屏区", address_detail="翠屏路8号",
        )
        db.add_all([legacy_res, legacy_order])
        db.flush()
        legacy_child = MerchantOrder(
            consumer_order_id=legacy_order.id, store_id=fx["store_id"], store_name_snapshot="八轮直营店",
            status="pending_payment", subtotal_amount=Decimal("272.00"), delivery_fee=Decimal("0.00"),
        )
        db.add(legacy_child)
        db.flush()
        db.add(OrderItem(
            merchant_order_id=legacy_child.id, product_id=prod.id, spec_id=None,
            product_name_snapshot=prod.name, product_sku_snapshot=prod.sku, unit_snapshot="箱",
            unit_price=Decimal("68.00"), quantity=4, line_total=Decimal("272.00"),
            presale_reserved_qty=0,
        ))
        db.commit()
        prod_id, legacy_res_id, legacy_order_id = prod.id, legacy_res.id, legacy_order.id

    client = TestClient(app)

    # 1. Cancelling legacy reservation (presale_reserved_qty=0) restores stock (+5) but leaves presale_sold_count at 10!
    r_cancel_legacy = client.post(f"/api/v1/consumer/pickup-reservations/{legacy_res_id}/cancel", headers=fx["buyer_h"])
    assert r_cancel_legacy.status_code == 200, r_cancel_legacy.text
    with SessionLocal() as db:
        p = db.get(Product, prod_id)
        assert p.stock_quantity == 55
        assert p.presale_sold_count == 10

    # 2. Closing legacy unpaid order (presale_reserved_qty=0) restores stock (+4) but leaves presale_sold_count at 10!
    with SessionLocal() as db:
        lo = db.get(ConsumerOrder, legacy_order_id)
        assert close_unpaid_order(db, lo, expired=True) is True
        db.commit()
    with SessionLocal() as db:
        p = db.get(Product, prod_id)
        assert p.stock_quantity == 59
        assert p.presale_sold_count == 10

    # 3. Creating & cancelling a NEW presale reservation DOES increment (+3 -> 13) and restore (-3 -> 10)
    r_new = client.post(
        "/api/v1/consumer/pickup-reservations",
        headers=fx["buyer_h"],
        json={
            "pickup_point_id": str(fx["point_id"]),
            "product_id": str(prod_id),
            "quantity": 3,
            "pickup_date": date.today().isoformat(),
            "contact_name": "新预售买家",
            "contact_phone": "13800138888",
            "client_request_id": str(uuid.uuid4()),
        },
    )
    assert r_new.status_code == 201, r_new.text
    assert r_new.json()["presale_reserved_qty"] == 3
    new_res_id = r_new.json()["id"]
    with SessionLocal() as db:
        assert db.get(Product, prod_id).presale_sold_count == 13

    r_cancel_new = client.post(f"/api/v1/consumer/pickup-reservations/{new_res_id}/cancel", headers=fx["buyer_h"])
    assert r_cancel_new.status_code == 200, r_cancel_new.text
    with SessionLocal() as db:
        assert db.get(Product, prod_id).presale_sold_count == 10


def test_r3_p0_03_ambiguous_legacy_reservations_never_clog_expiry_queue_and_resolve():
    fx = _seed_r8_base()
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        prod = Product(
            store_id=fx["store_id"], category_id=fx["cat_id"], sku=f"R8-MS-{fx['suffix']}", name="八轮多规格红颜草莓",
            unit="盒", price=Decimal("30.00"), stock_quantity=20,
            status="on_sale", review_status="approved",
        )
        db.add(prod)
        db.flush()
        spec_a = ProductSpec(
            product_id=prod.id, sku=f"R8-SA-{fx['suffix']}", label="500g装", unit="盒",
            price=Decimal("30.00"), stock_quantity=10, sort_order=1, is_default=True, is_active=True,
        )
        spec_b = ProductSpec(
            product_id=prod.id, sku=f"R8-SB-{fx['suffix']}", label="1kg装", unit="盒",
            price=Decimal("58.00"), stock_quantity=10, sort_order=2, is_default=False, is_active=True,
        )
        db.add_all([spec_a, spec_b])
        db.flush()

        # 55 older overdue ambiguous legacy rows (exceeds default batch_size=50!)
        ambiguous_ids = []
        for idx in range(55):
            r = PickupReservation(
                user_id=fx["buyer_id"], pickup_point_id=fx["point_id"], product_id=prod.id,
                product_spec_id=None, product_name_snapshot=prod.name,
                unit_price_cents=3000, quantity=1, presale_reserved_qty=0, total_cents=3000,
                pickup_code=f"ZT-A{fx['suffix'][:3].upper()}{idx:03d}",
                pickup_date=date.today() - timedelta(days=2),
                expires_at=now - timedelta(hours=10) + timedelta(minutes=idx),
                contact_name="旧多规格人", contact_phone="13800138888",
                status="reserved", stock_release_status="not_needed",
            )
            db.add(r)
            db.flush()
            ambiguous_ids.append(r.id)

        # 3 newer overdue valid SKU-bound rows that sit AFTER the 55 ambiguous rows
        valid_ids = []
        for idx in range(3):
            r = PickupReservation(
                user_id=fx["buyer_id"], pickup_point_id=fx["point_id"], product_id=prod.id,
                product_spec_id=spec_a.id, product_name_snapshot=f"{prod.name}（500g装）",
                unit_price_cents=3000, quantity=2, presale_reserved_qty=0, total_cents=6000,
                pickup_code=f"ZT-V{fx['suffix'][:3].upper()}{idx:03d}",
                pickup_date=date.today() - timedelta(days=1),
                expires_at=now - timedelta(hours=1) + timedelta(minutes=idx),
                contact_name="正常预约人", contact_phone="13800138888",
                status="reserved", stock_release_status="not_needed",
            )
            db.add(r)
            db.flush()
            valid_ids.append(r.id)
        db.commit()
        prod_id, spec_a_id, spec_b_id = prod.id, spec_a.id, spec_b.id

    # Run with batch_size=50 -> cursor progression drains ALL 58 rows across 2 batches!
    with SessionLocal() as db:
        stats = expire_overdue_pickup_reservations_detailed(db, now=now, batch_size=50)
        db.commit()
    assert stats["expired"] >= 58
    assert stats["manual_review"] >= 55
    assert stats["released"] >= 3

    with SessionLocal() as db:
        # Normal SKU-bound reservations restored exactly +6 to spec_a; spec_b untouched; parent = 16 + 10 = 26
        assert db.get(ProductSpec, spec_a_id).stock_quantity == 16
        assert db.get(ProductSpec, spec_b_id).stock_quantity == 10
        assert db.get(Product, prod_id).stock_quantity == 26
        for aid in ambiguous_ids:
            row = db.get(PickupReservation, aid)
            assert row.status == "expired"
            assert row.stock_release_status == "manual_review"
        for vid in valid_ids:
            row = db.get(PickupReservation, vid)
            assert row.status == "expired"
            assert row.stock_release_status == "released"

        # Subsequent tick sees 0 remaining overdue reserved rows for these records
        stats2 = expire_overdue_pickup_reservations_detailed(db, now=now, batch_size=50)
        assert stats2["expired"] == 0

    # Platform admin can filter manual_review rows and mark one resolved
    client = TestClient(app)
    r_list = client.get(
        f"/api/v1/platform/pickup-reservations?stock_release_status=manual_review&q=ZT-A{fx['suffix'][:3].upper()}&limit=100",
        headers=fx["admin_h"],
    )
    assert r_list.status_code == 200, r_list.text
    items = r_list.json()["items"]
    assert any(it["id"] == str(ambiguous_ids[0]) and it["stock_release_status"] == "manual_review" for it in items)

    r_resolve = client.post(
        f"/api/v1/platform/pickup-reservations/{ambiguous_ids[0]}/resolve-stock-review",
        headers=fx["admin_h"],
        json={"note": "已手工复核库存无误"},
    )
    assert r_resolve.status_code == 200, r_resolve.text
    assert r_resolve.json()["stock_release_status"] == "released"


def test_round8_restrict_fk_constraints_present_in_current_schema():
    """Verify 0077 & 0078 enforced ON DELETE RESTRICT on order_items, pickup_reservations, redemption_cards."""
    with SessionLocal() as db:
        rows = db.execute(
            text(
                """
                SELECT rel.relname, con.conname, con.confdeltype
                FROM pg_constraint con
                JOIN pg_class rel ON rel.oid = con.conrelid
                JOIN pg_namespace nsp ON nsp.oid = rel.relnamespace
                JOIN pg_class ref ON ref.oid = con.confrelid
                WHERE con.contype = 'f'
                  AND nsp.nspname = current_schema()
                  AND ref.relname = 'product_specs'
                  AND rel.relname IN ('order_items', 'pickup_reservations', 'redemption_cards')
                """
            )
        ).all()
    by_table = {r[0]: (r[1], r[2]) for r in rows}
    assert by_table["order_items"][1] == "r"
    assert by_table["pickup_reservations"][1] == "r"
    assert by_table["redemption_cards"][1] == "r"

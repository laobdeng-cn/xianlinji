"""Phase 2 integration tests: multi-SKU product specs, free-shipping threshold + nationwide express, and member concierge."""

import os
import unittest
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import storefront_test_support as affiliate_fixtures
from app.core.consumer_auth import create_consumer_token
from app.db.session import SessionLocal
from app.models.product import Product
from app.models.user import User
from app.services.live import utc_now


@unittest.skipUnless(os.environ.get("XIANLINJI_RUN_DB_TESTS") == "1", "Requires isolated PostgreSQL")
class Phase2SpecsShippingConciergeTests(unittest.TestCase):
    fixture = affiliate_fixtures.AffiliateDatabaseTests
    setUp = fixture.setUp

    def _new_consumer(self, label: str) -> dict[str, str]:
        with SessionLocal() as db:
            user = User(wechat_openid=f"wx-p2-{label}-{uuid4().hex[:10]}", nickname=f"私域会员-{label}")
            db.add(user)
            db.flush()
            token, _ = create_consumer_token(user.id)
            db.commit()
        return {"Authorization": f"Bearer {token}"}

    def _add_address(self, headers: dict[str, str], *, province: str, city: str, district: str) -> str:
        res = self.client.post(
            "/api/v1/consumer/addresses",
            json={
                "recipient_name": "测试会员",
                "recipient_phone": "13800138001",
                "province": province,
                "city": city,
                "district": district,
                "detail": "贡耕庄园 1 号",
                "is_default": True,
            },
            headers=headers,
        )
        self.assertEqual(res.status_code, 201, res.text)
        return res.json()["id"]

    def test_multi_sku_specs_stock_deduction_rollback_and_dual_shipping_free_threshold(self):
        store_id = str(self.stores[0])
        product_id = str(self.products[0])

        # 1. Store updates member concierge info
        prof = self.client.patch(
            f"/api/v1/merchant/stores/{store_id}/profile",
            json={
                "concierge_name": "自戎贡耕 · 专属会员管家",
                "concierge_wechat": "ZRGG_VIP_01",
                "concierge_phone": "400-880-2026",
            },
            headers=self.merchant_headers,
        )
        self.assertEqual(prof.status_code, 200, prof.text)
        store_pub = self.client.get(f"/api/v1/stores/{store_id}").json()
        self.assertEqual(store_pub["concierge_wechat"], "ZRGG_VIP_01")
        self.assertEqual(store_pub["concierge_name"], "自戎贡耕 · 专属会员管家")

        # 2. Merchant configures multi-SKU specs (taste pack + gift box)
        spec_small = self.client.post(
            f"/api/v1/merchant/products/{product_id}/specs",
            json={
                "label": "500g 尝鲜装",
                "sku": f"SPEC-SM-{uuid4().hex[:6]}",
                "unit": "500g",
                "price": "38.00",
                "list_price": "45.00",
                "stock_quantity": 10,
                "sort_order": 0,
                "is_default": True,
            },
            headers=self.merchant_headers,
        )
        self.assertEqual(spec_small.status_code, 201, spec_small.text)
        spec_small_id = spec_small.json()["id"]

        spec_gift = self.client.post(
            f"/api/v1/merchant/products/{product_id}/specs",
            json={
                "label": "5斤 节令礼盒装",
                "sku": f"SPEC-GF-{uuid4().hex[:6]}",
                "unit": "礼盒",
                "price": "128.00",
                "list_price": "158.00",
                "stock_quantity": 4,
                "sort_order": 1,
                "is_default": False,
            },
            headers=self.merchant_headers,
        )
        self.assertEqual(spec_gift.status_code, 201, spec_gift.text)
        spec_gift_id = spec_gift.json()["id"]

        # Adding specs to an approved product triggers re-review; re-approve and put back on_sale
        with SessionLocal() as db:
            p = db.get(Product, self.products[0])
            self.assertEqual(p.review_status, "unsubmitted")
            self.assertEqual(p.status, "off_sale")
            p.review_status = "approved"
            p.status = "on_sale"
            db.commit()

        # Parent product automatically reflects min price (38.00) and total stock (14) and exposes specs publicly
        prod_pub = self.client.get(f"/api/v1/products/{product_id}").json()
        self.assertEqual(Decimal(prod_pub["price"]), Decimal("38.00"))
        self.assertEqual(prod_pub["stock_quantity"], 14)
        self.assertEqual(len(prod_pub["specs"]), 2)

        # 3. Configure local delivery (¥8 fee, free >= ¥99) + nationwide cold-chain express (¥12 fee, free >= ¥120)
        rule_res = self.client.put(
            f"/api/v1/merchant/stores/{store_id}/delivery",
            json={
                "enabled": True,
                "province": "四川省",
                "city": "宜宾市",
                "districts": ["翠屏区"],
                "fee": "8.00",
                "free_shipping_threshold": "99.00",
                "express_enabled": True,
                "express_fee": "12.00",
                "express_free_threshold": "120.00",
            },
            headers=self.merchant_headers,
        )
        self.assertEqual(rule_res.status_code, 200, rule_res.text)

        now = utc_now()
        slot_res = self.client.post(
            f"/api/v1/merchant/stores/{store_id}/delivery/slots",
            json={
                "starts_at": (now + timedelta(hours=2)).isoformat(),
                "ends_at": (now + timedelta(hours=4)).isoformat(),
                "capacity": 20,
            },
            headers=self.merchant_headers,
        )
        self.assertEqual(slot_res.status_code, 201, slot_res.text)
        slot_id = slot_res.json()["id"]

        # Shipping policy public endpoint works
        pol = self.client.get(f"/api/v1/stores/{store_id}/shipping-policy").json()
        self.assertTrue(pol["local_enabled"])
        self.assertEqual(pol["local_free_threshold"], "99.00")
        self.assertTrue(pol["express_enabled"])
        self.assertEqual(pol["express_free_threshold"], "120.00")

        buyer_headers = self._new_consumer("buyer")
        local_addr = self._add_address(buyer_headers, province="四川省", city="宜宾市", district="翠屏区")
        remote_addr = self._add_address(buyer_headers, province="北京市", city="北京市", district="朝阳区")

        # 4a. Local address + small spec (¥38 < ¥99) -> local mode, ¥8 fee
        q_local_paid = self.client.post(
            "/api/v1/consumer/checkout/quote",
            json={
                "address_id": local_addr,
                "items": [{"product_id": product_id, "spec_id": spec_small_id, "quantity": 1}],
                "delivery_slots": {store_id: slot_id},
            },
            headers=buyer_headers,
        )
        self.assertEqual(q_local_paid.status_code, 200, q_local_paid.text)
        s0 = q_local_paid.json()["stores"][0]
        self.assertEqual(s0["mode"], "local")
        self.assertEqual(Decimal(s0["delivery_fee"]), Decimal("8.00"))
        self.assertFalse(s0["free_shipping_applied"])

        # 4b. Local address + gift box (¥128 >= ¥99) -> local mode, FREE shipping!
        q_local_free = self.client.post(
            "/api/v1/consumer/checkout/quote",
            json={
                "address_id": local_addr,
                "items": [{"product_id": product_id, "spec_id": spec_gift_id, "quantity": 1}],
                "delivery_slots": {store_id: slot_id},
            },
            headers=buyer_headers,
        )
        self.assertEqual(q_local_free.status_code, 200, q_local_free.text)
        s1 = q_local_free.json()["stores"][0]
        self.assertEqual(s1["mode"], "local")
        self.assertEqual(Decimal(s1["delivery_fee"]), Decimal("0.00"))
        self.assertTrue(s1["free_shipping_applied"])

        # 4c. Remote Beijing address + small spec (¥38 < ¥120) -> auto-switches to nationwide express, ¥12 fee, no slot needed!
        q_exp_paid = self.client.post(
            "/api/v1/consumer/checkout/quote",
            json={
                "address_id": remote_addr,
                "items": [{"product_id": product_id, "spec_id": spec_small_id, "quantity": 1}],
            },
            headers=buyer_headers,
        )
        self.assertEqual(q_exp_paid.status_code, 200, q_exp_paid.text)
        s2 = q_exp_paid.json()["stores"][0]
        self.assertEqual(s2["mode"], "express")
        self.assertEqual(Decimal(s2["delivery_fee"]), Decimal("12.00"))
        self.assertIsNotNone(q_exp_paid.json()["quote_token"])

        # 4d. Remote Beijing address + gift box (¥128 >= ¥120) -> express FREE shipping + place order + cancel rollback!
        q_exp_free = self.client.post(
            "/api/v1/consumer/checkout/quote",
            json={
                "address_id": remote_addr,
                "items": [{"product_id": product_id, "spec_id": spec_gift_id, "quantity": 2}],
            },
            headers=buyer_headers,
        )
        self.assertEqual(q_exp_free.status_code, 200, q_exp_free.text)
        q_body = q_exp_free.json()
        self.assertEqual(q_body["stores"][0]["mode"], "express")
        self.assertEqual(Decimal(q_body["stores"][0]["delivery_fee"]), Decimal("0.00"))
        self.assertTrue(q_body["stores"][0]["free_shipping_applied"])

        order_res = self.client.post(
            "/api/v1/consumer/orders",
            json={
                "client_request_id": str(uuid4()),
                "address_id": remote_addr,
                "items": [{"product_id": product_id, "spec_id": spec_gift_id, "quantity": 2}],
                "quote_token": q_body["quote_token"],
            },
            headers=buyer_headers,
        )
        self.assertEqual(order_res.status_code, 201, order_res.text)
        order = order_res.json()
        self.assertEqual(Decimal(order["total_amount"]), Decimal("256.00"))
        item0 = order["stores"][0]["items"][0]
        self.assertEqual(item0["spec_id"], spec_gift_id)
        self.assertEqual(item0["spec_label"], "5斤 节令礼盒装")

        # Verify gift box stock dropped from 4 -> 2
        specs_after = self.client.get(f"/api/v1/products/{product_id}").json()["specs"]
        gift_after = next(s for s in specs_after if s["id"] == spec_gift_id)
        self.assertEqual(gift_after["stock_quantity"], 2)

        # Cancel unpaid order -> verify gift box stock rolls back from 2 -> 4!
        cancelled = self.client.post(f"/api/v1/consumer/orders/{order['id']}/cancel", headers=buyer_headers)
        self.assertEqual(cancelled.status_code, 200, cancelled.text)
        specs_restored = self.client.get(f"/api/v1/products/{product_id}").json()["specs"]
        gift_restored = next(s for s in specs_restored if s["id"] == spec_gift_id)
        self.assertEqual(gift_restored["stock_quantity"], 4)

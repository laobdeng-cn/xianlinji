"""Private-domain membership gate, limited invitation codes, instant activation, and points/coupon rewards tests."""

import os
import unittest
from datetime import timedelta
from uuid import uuid4

from starlette.websockets import WebSocketDisconnect

import storefront_test_support as affiliate_fixtures
from app.core.config import get_settings
from app.core.consumer_auth import create_consumer_token
from app.db.session import SessionLocal
from app.models.user import User
from app.services.live import utc_now


@unittest.skipUnless(os.environ.get("XIANLINJI_RUN_DB_TESTS") == "1", "Requires isolated PostgreSQL")
class PrivateMembershipInviteDatabaseTests(unittest.TestCase):
    fixture = affiliate_fixtures.AffiliateDatabaseTests
    setUp = fixture.setUp

    def _new_consumer(self, label: str) -> tuple[str, dict[str, str]]:
        with SessionLocal() as db:
            user = User(wechat_openid=f"wx-private-{label}-{uuid4().hex[:10]}", nickname=f"会员-{label}")
            db.add(user)
            db.flush()
            token, _ = create_consumer_token(user.id)
            uid = str(user.id)
            db.commit()
        return uid, {"Authorization": f"Bearer {token}"}

    def _enable_private_gate(self, enabled: bool = True):
        get_settings.cache_clear()
        os.environ["PRIVATE_MEMBERSHIP_GATE_ENABLED"] = "true" if enabled else "false"
        os.environ["CONSUMER_POINTS_ENABLED"] = "true"
        os.environ["CONSUMER_MEMBERSHIP_OPEN_ENABLED"] = "true"
        get_settings.cache_clear()

    def tearDown(self):
        os.environ.pop("PRIVATE_MEMBERSHIP_GATE_ENABLED", None)
        get_settings.cache_clear()

    def _create_live_session(self) -> str:
        created = self.client.post(
            "/api/v1/merchant/live/sessions",
            json={
                "store_id": str(self.stores[0]),
                "title": "自戎贡耕 · 会员内购专场",
                "description": "私域限额受邀会员专享",
                "product_ids": [str(self.products[0])],
                "featured_product_id": str(self.products[0]),
                "stream_mode": "self_hosted",
            },
            headers=self.merchant_headers,
        )
        self.assertEqual(created.status_code, 201, created.text)
        sid = created.json()["id"]
        started = self.client.post(f"/api/v1/merchant/live/sessions/{sid}/start", headers=self.merchant_headers)
        self.assertEqual(started.status_code, 200, started.text)
        return sid

    def _create_no_threshold_coupon(self, discount_cents: int = 1500) -> str:
        now = utc_now()
        res = self.client.post(
            "/api/v1/platform/coupon-campaigns",
            json={
                "request_id": str(uuid4()),
                "title": "自戎贡耕受邀专享无门槛礼券",
                "coupon_kind": "reduction",
                "scope_type": "all",
                "minimum_cents": 0,
                "discount_cents": discount_cents,
                "quantity_limit": 100,
                "starts_at": (now - timedelta(minutes=5)).isoformat(),
                "ends_at": (now + timedelta(days=30)).isoformat(),
            },
            headers=self.admin_headers,
        )
        self.assertEqual(res.status_code, 201, res.text)
        return res.json()["id"]

    def _add_address(self, headers: dict[str, str]) -> str:
        res = self.client.post(
            "/api/v1/consumer/addresses",
            json={
                "recipient_name": "测试会员",
                "recipient_phone": "13800138000",
                "province": "四川省",
                "city": "宜宾市",
                "district": "翠屏区",
                "detail": "贡耕路 88 号",
                "is_default": True,
            },
            headers=headers,
        )
        self.assertEqual(res.status_code, 201, res.text)
        return res.json()["id"]

    def test_private_gate_allows_browsing_blocks_live_and_checkout_until_invite_redeemed(self):
        self._enable_private_gate(True)
        session_id = self._create_live_session()
        coupon_id = self._create_no_threshold_coupon(discount_cents=1500)

        # 1. Guest can browse products, stores, and live metadata (but playback URLs are stripped)
        self.assertEqual(self.client.get("/api/v1/products").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/stores").status_code, 200)
        live_list = self.client.get("/api/v1/live/sessions")
        self.assertEqual(live_list.status_code, 200)
        self.assertTrue(live_list.json()["items"][0]["member_locked"])
        self.assertIsNone(live_list.json()["items"][0]["playback"])

        live_detail = self.client.get(f"/api/v1/live/sessions/{session_id}")
        self.assertEqual(live_detail.status_code, 200)
        self.assertTrue(live_detail.json()["member_locked"])
        self.assertIsNone(live_detail.json()["playback"])

        # 2. Guest cannot access live room-state, like, or WebSocket
        self.assertEqual(self.client.get(f"/api/v1/live/sessions/{session_id}/room-state").status_code, 401)
        self.assertEqual(self.client.post(f"/api/v1/live/sessions/{session_id}/like", json={"delta": 1}).status_code, 401)
        with self.assertRaises(WebSocketDisconnect):
            with self.client.websocket_connect(f"/api/v1/live/sessions/{session_id}/ws"):
                pass

        # 3. Signed-in non-member A is blocked from free activate, live watching, and checkout
        user_a_id, headers_a = self._new_consumer("member-a")
        token_a = headers_a["Authorization"].split(" ", 1)[1]
        address_a = self._add_address(headers_a)

        free_act = self.client.post("/api/v1/consumer/membership/activate", headers=headers_a)
        self.assertEqual(free_act.status_code, 403)

        rs_a = self.client.get(f"/api/v1/live/sessions/{session_id}/room-state", headers=headers_a)
        self.assertEqual(rs_a.status_code, 403)
        self.assertEqual(rs_a.json()["detail"]["code"], "membership_required")

        quote_a = self.client.post(
            "/api/v1/consumer/checkout/quote",
            json={"address_id": address_a, "items": [{"product_id": str(self.products[0]), "quantity": 1}]},
            headers=headers_a,
        )
        self.assertEqual(quote_a.status_code, 403)
        self.assertEqual(quote_a.json()["detail"]["code"], "membership_required")

        # 4. Platform creates founder invite code with max_uses=1 + points + no-threshold coupon
        founder_code = f"ZRGG-{uuid4().hex[:6].upper()}"
        created_code = self.client.post(
            "/api/v1/platform/membership/invites",
            json={
                "code": founder_code,
                "label": "创始尊享邀请码",
                "max_uses": 1,
                "reward_points": 200,
                "inviter_reward_points": 300,
                "welcome_coupon_campaign_id": coupon_id,
                "inviter_coupon_campaign_id": coupon_id,
                "expires_days": 30,
            },
            headers=self.admin_headers,
        )
        self.assertEqual(created_code.status_code, 201, created_code.text)
        self.assertEqual(created_code.json()["code"], founder_code)

        # Public preview works without login
        preview = self.client.get(f"/api/v1/consumer/membership/invites/preview?code={founder_code.lower()}")
        self.assertEqual(preview.status_code, 200)
        self.assertTrue(preview.json()["valid"])
        self.assertEqual(preview.json()["reward_points"], 200)
        self.assertEqual(preview.json()["welcome_coupon"]["minimum_cents"], 0)

        # 5. Member A redeems founder code -> instant activation + 200 points + ¥15 no-threshold coupon + personal code
        redeem_a = self.client.post(
            "/api/v1/consumer/membership/redeem-invite",
            json={"code": founder_code},
            headers=headers_a,
        )
        self.assertEqual(redeem_a.status_code, 200, redeem_a.text)
        body_a = redeem_a.json()
        self.assertEqual(body_a["membership"]["status"], "active")
        self.assertEqual(body_a["invitee_points_granted"], 200)
        self.assertIsNotNone(body_a["welcome_coupon"])
        personal_code_a = body_a["membership"]["my_invite_code"]
        self.assertTrue(personal_code_a)
        self.assertEqual(body_a["membership"]["invite_quota"], 5)

        # Founder code is now exhausted (max_uses=1) -> Member B gets 409
        _, headers_b = self._new_consumer("member-b")
        exhausted = self.client.post(
            "/api/v1/consumer/membership/redeem-invite",
            json={"code": founder_code},
            headers=headers_b,
        )
        self.assertEqual(exhausted.status_code, 409)

        # 6. Member B redeems Member A's personal code -> instant activation + dual rewards (B: 200pts, A: +300pts)
        redeem_b = self.client.post(
            "/api/v1/consumer/membership/redeem-invite",
            json={"code": personal_code_a},
            headers=headers_b,
        )
        self.assertEqual(redeem_b.status_code, 200, redeem_b.text)
        self.assertEqual(redeem_b.json()["membership"]["status"], "active")
        self.assertEqual(redeem_b.json()["invitee_points_granted"], 200)
        self.assertEqual(redeem_b.json()["inviter_points_granted"], 300)

        # Verify Member A's points balance (200 welcome + 300 referral = 500) and invite stats (1/5)
        pts_a = self.client.get("/api/v1/consumer/membership/points", headers=headers_a).json()
        self.assertEqual(pts_a["balance"], 500)
        inv_a = self.client.get("/api/v1/consumer/membership/invites", headers=headers_a).json()
        self.assertEqual(inv_a["invites_used"], 1)
        self.assertEqual(inv_a["remaining_invites"], 4)
        self.assertEqual(len(inv_a["invited_friends"]), 1)

        # 7. Platform reduces Member A's quota to 1 -> Member C is blocked by limited quota
        patch_a = self.client.patch(
            f"/api/v1/platform/membership/members/{user_a_id}",
            json={"invite_quota": 1},
            headers=self.admin_headers,
        )
        self.assertEqual(patch_a.status_code, 200)
        self.assertEqual(patch_a.json()["remaining_invites"], 0)

        _, headers_c = self._new_consumer("member-c")
        quota_hit = self.client.post(
            "/api/v1/consumer/membership/redeem-invite",
            json={"code": personal_code_a},
            headers=headers_c,
        )
        self.assertEqual(quota_hit.status_code, 409)

        # 8. Active Member A can now watch live (detail playback, room-state, WS, like) & checkout with no-threshold coupon
        live_detail_a = self.client.get(f"/api/v1/live/sessions/{session_id}", headers=headers_a)
        self.assertEqual(live_detail_a.status_code, 200)
        self.assertFalse(live_detail_a.json()["member_locked"])
        self.assertIsNotNone(live_detail_a.json()["playback"])

        rs_a_ok = self.client.get(f"/api/v1/live/sessions/{session_id}/room-state", headers=headers_a)
        self.assertEqual(rs_a_ok.status_code, 200)
        with self.client.websocket_connect(f"/api/v1/live/sessions/{session_id}/ws?token={token_a}") as ws:
            init_msg = ws.receive_json()
            self.assertEqual(init_msg["type"], "init")

        coupons_a = self.client.get("/api/v1/consumer/coupons", headers=headers_a).json()["items"]
        self.assertGreaterEqual(len(coupons_a), 1)
        claim_id_a = coupons_a[0]["id"]
        quote_ok = self.client.post(
            "/api/v1/consumer/checkout/quote",
            json={
                "address_id": address_a,
                "items": [{"product_id": str(self.products[0]), "quantity": 1}],
                "coupon_id": claim_id_a,
            },
            headers=headers_a,
        )
        self.assertEqual(quote_ok.status_code, 200, quote_ok.text)
        self.assertGreater(quote_ok.json()["coupon_discount"], 0)

        # 9. Platform suspends Member A -> immediately blocked from live & checkout
        susp = self.client.patch(
            f"/api/v1/platform/membership/members/{user_a_id}",
            json={"status": "suspended"},
            headers=self.admin_headers,
        )
        self.assertEqual(susp.status_code, 200)
        blocked_live = self.client.get(f"/api/v1/live/sessions/{session_id}/room-state", headers=headers_a)
        self.assertEqual(blocked_live.status_code, 403)
        self.assertEqual(blocked_live.json()["detail"]["code"], "membership_suspended")

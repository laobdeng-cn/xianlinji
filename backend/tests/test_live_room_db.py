"""Dual-mode live streaming, MediaMTX webhooks, and WebSocket room interaction tests."""

import os
import unittest
from datetime import timedelta
from uuid import uuid4

import test_affiliate_db as affiliate_fixtures
from app.db.session import SessionLocal
from app.models.coupon import CouponCampaign
from app.models.product import Product
from app.services.live import utc_now


@unittest.skipUnless(os.environ.get("XIANLINJI_RUN_DB_TESTS") == "1", "Requires isolated PostgreSQL")
class LiveRoomDatabaseTests(unittest.TestCase):
    fixture = affiliate_fixtures.AffiliateDatabaseTests
    setUp = fixture.setUp
    consumer = fixture.consumer
    merchant = fixture.merchant

    session_url = "/api/v1/merchant/live/sessions"
    public_url = "/api/v1/live/sessions"

    def _second_store0_product(self) -> str:
        with SessionLocal() as db:
            first = db.get(Product, self.products[0])
            second = Product(
                store_id=first.store_id,
                category_id=first.category_id,
                sku=f"LIVE-{uuid4().hex[:10]}",
                name="青禾有机甜玉米",
                description="用于直播讲解切换测试",
                price=first.price,
                unit=first.unit,
                stock_quantity=20,
                status="on_sale",
                review_status="approved",
            )
            db.add(second)
            db.commit()
            return str(second.id)

    def create_live_session(self, *, stream_mode="self_hosted", playback_hls_url=None):
        self.second_product_id = self._second_store0_product()
        body = {
            "store_id": str(self.stores[0]),
            "title": "本地果园现摘专场",
            "description": "自建流媒体测试直播",
            "product_ids": [str(self.products[0]), self.second_product_id],
            "featured_product_id": str(self.products[0]),
            "stream_mode": stream_mode,
        }
        if playback_hls_url is not None:
            body["playback_hls_url"] = playback_hls_url
        created = self.client.post(self.session_url, json=body, headers=self.merchant_headers)
        self.assertEqual(created.status_code, 201, created.text)
        session_id = created.json()["id"]
        started = self.client.post(f"{self.session_url}/{session_id}/start", headers=self.merchant_headers)
        self.assertEqual(started.status_code, 200, started.text)
        return started.json()

    def test_dual_mode_stream_config_and_media_webhooks(self):
        session = self.create_live_session(stream_mode="self_hosted")
        session_id = session["id"]
        self.assertEqual(session["stream_mode"], "self_hosted")
        self.assertFalse(session["stream_online"])
        self.assertTrue(session["playback"]["hls_url"].endswith("/index.m3u8"))

        cfg_res = self.client.get(f"{self.session_url}/{session_id}/stream-config", headers=self.merchant_headers)
        self.assertEqual(cfg_res.status_code, 200, cfg_res.text)
        cfg = cfg_res.json()
        stream_key = cfg["stream_key"]
        token = cfg["publish_token"]
        self.assertIn(stream_key, cfg["rtmp_url"])
        self.assertIn(token, cfg["whip_url"])

        # Bad publish token is rejected
        bad = self.client.post(
            "/api/v1/internal/live/media-auth",
            json={"action": "publish", "path": f"live/{stream_key}", "query": "token=wrong"},
        )
        self.assertEqual(bad.status_code, 401)

        # Valid publish token succeeds
        ok_pub = self.client.post(
            "/api/v1/internal/live/media-auth",
            json={"action": "publish", "path": f"live/{stream_key}", "query": f"token={token}"},
        )
        self.assertEqual(ok_pub.status_code, 200)

        # Read allowed for active session
        ok_read = self.client.post(
            "/api/v1/internal/live/media-auth",
            json={"action": "read", "path": f"live/{stream_key}"},
        )
        self.assertEqual(ok_read.status_code, 200)

        # Ready webhook marks stream_online=True
        ev_ready = self.client.post(
            "/api/v1/internal/live/media-event",
            json={"path": f"live/{stream_key}", "event": "ready"},
        )
        self.assertEqual(ev_ready.status_code, 200)
        self.assertTrue(ev_ready.json()["stream_online"])

        pub = self.client.get(f"{self.public_url}/{session_id}")
        self.assertEqual(pub.status_code, 200)
        self.assertTrue(pub.json()["stream_online"])

        # Switch to cloud_cdn seamlessly without touching business data
        cdn_url = "https://live-cdn.example.test/live/farm-01.m3u8"
        switched = self.client.put(
            f"{self.session_url}/{session_id}",
            json={
                "store_id": str(self.stores[0]),
                "title": "云直播切换专场",
                "description": "无缝切换 CDN",
                "product_ids": [str(self.products[0]), self.second_product_id],
                "featured_product_id": str(self.products[0]),
                "stream_mode": "cloud_cdn",
                "playback_hls_url": cdn_url,
            },
            headers=self.merchant_headers,
        )
        self.assertEqual(switched.status_code, 200, switched.text)
        self.assertEqual(switched.json()["playback"]["mode"], "cloud_cdn")
        self.assertEqual(switched.json()["playback"]["hls_url"], cdn_url)

        # Rotate stream key invalidates old key
        rotated = self.client.post(f"{self.session_url}/{session_id}/stream-key/rotate", headers=self.merchant_headers)
        self.assertEqual(rotated.status_code, 200)
        self.assertNotEqual(rotated.json()["stream_key"], stream_key)
        stale_auth = self.client.post(
            "/api/v1/internal/live/media-auth",
            json={"action": "publish", "path": f"live/{stream_key}", "query": f"token={token}"},
        )
        self.assertEqual(stale_auth.status_code, 401)

    def test_live_room_interaction_controls_and_websocket(self):
        session = self.create_live_session()
        session_id = session["id"]

        # Seed a store coupon to push during live stream
        now = utc_now()
        with SessionLocal() as db:
            coupon = CouponCampaign(
                request_id=uuid4(),
                title="直播间专属满30减5",
                coupon_kind="shop",
                scope_type="store",
                store_id=self.stores[0],
                minimum_cents=3000,
                discount_cents=500,
                quantity_limit=100,
                starts_at=now - timedelta(hours=1),
                ends_at=now + timedelta(days=2),
            )
            db.add(coupon)
            db.commit()
            coupon_id = str(coupon.id)

        with self.client.websocket_connect(f"/api/v1/live/sessions/{session_id}/ws") as ws:
            init_msg = ws.receive_json()
            self.assertEqual(init_msg["type"], "init")
            self.assertEqual(init_msg["state"]["session_id"], session_id)
            self.assertGreaterEqual(init_msg["state"]["viewer_count"], 1)

            # Consumer posts a comment
            c_res = self.client.post(
                f"{self.public_url}/{session_id}/comments",
                json={"content": "草莓今天刚摘的吗？"},
                headers=self.headers,
            )
            self.assertEqual(c_res.status_code, 201, c_res.text)
            comment = c_res.json()
            self.assertEqual(comment["sender_role"], "consumer")
            ws_comment = ws.receive_json()
            self.assertEqual(ws_comment["type"], "comment")
            self.assertEqual(ws_comment["comment"]["content"], "草莓今天刚摘的吗？")

            # Like batch
            l_res = self.client.post(f"{self.public_url}/{session_id}/like", json={"delta": 5})
            self.assertEqual(l_res.status_code, 200)
            self.assertEqual(l_res.json()["like_count"], 5)
            ws_like = ws.receive_json()
            self.assertEqual(ws_like["type"], "like")
            self.assertEqual(ws_like["like_count"], 5)

            # Host switches featured product ("正在讲解")
            f_res = self.client.post(
                f"{self.session_url}/{session_id}/featured-product",
                json={"product_id": self.second_product_id},
                headers=self.merchant_headers,
            )
            self.assertEqual(f_res.status_code, 200, f_res.text)
            ws_feat = ws.receive_json()
            self.assertEqual(ws_feat["type"], "featured_product")
            self.assertEqual(ws_feat["featured_product_id"], self.second_product_id)

            # Host pushes live store coupon
            p_res = self.client.post(
                f"{self.session_url}/{session_id}/push-coupon",
                json={"coupon_id": coupon_id},
                headers=self.merchant_headers,
            )
            self.assertEqual(p_res.status_code, 200, p_res.text)
            ws_coupon = ws.receive_json()
            self.assertEqual(ws_coupon["type"], "coupon_pushed")
            self.assertEqual(ws_coupon["coupon"]["id"], coupon_id)

            # Host pins announcement & deletes consumer comment
            h_res = self.client.post(
                f"{self.session_url}/{session_id}/comments",
                json={"content": "今天凌晨5点现摘现发！", "is_pinned": True},
                headers=self.merchant_headers,
            )
            self.assertEqual(h_res.status_code, 201)
            ws_host = ws.receive_json()
            self.assertEqual(ws_host["type"], "comment")
            self.assertTrue(ws_host["comment"]["is_pinned"])

            d_res = self.client.delete(
                f"{self.session_url}/{session_id}/comments/{comment['id']}",
                headers=self.merchant_headers,
            )
            self.assertEqual(d_res.status_code, 204)
            ws_del = ws.receive_json()
            self.assertEqual(ws_del["type"], "comment_deleted")
            self.assertEqual(ws_del["comment_id"], comment["id"])

            # Mute viewer -> next comment returns 403
            mute_res = self.client.post(
                f"{self.session_url}/{session_id}/mutes/{comment['user_id']}",
                headers=self.merchant_headers,
            )
            self.assertEqual(mute_res.status_code, 204)
            blocked = self.client.post(
                f"{self.public_url}/{session_id}/comments",
                json={"content": "还能发吗"},
                headers=self.headers,
            )
            self.assertEqual(blocked.status_code, 403)

            # Unmute viewer -> allowed again
            unmute_res = self.client.delete(
                f"{self.session_url}/{session_id}/mutes/{comment['user_id']}",
                headers=self.merchant_headers,
            )
            self.assertEqual(unmute_res.status_code, 204)
            allowed = self.client.post(
                f"{self.public_url}/{session_id}/comments",
                json={"content": "解禁成功"},
                headers=self.headers,
            )
            self.assertEqual(allowed.status_code, 201)
            ws_allowed = ws.receive_json()
            self.assertEqual(ws_allowed["type"], "comment")

            # Ending session broadcasts session_ended
            end_res = self.client.post(f"{self.session_url}/{session_id}/end", headers=self.merchant_headers)
            self.assertEqual(end_res.status_code, 200)
            ws_end = ws.receive_json()
            self.assertEqual(ws_end["type"], "session_ended")

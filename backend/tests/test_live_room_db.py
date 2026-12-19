"""Dual-mode live streaming, MediaMTX webhooks, and WebSocket room interaction tests."""

import asyncio
import json
import os
import unittest
from datetime import timedelta
from uuid import UUID, uuid4
from unittest.mock import AsyncMock, patch

from redis.exceptions import RedisError

from sqlalchemy import select
from starlette.websockets import WebSocketDisconnect

import storefront_test_support as affiliate_fixtures
from app.db.session import SessionLocal
from app.models.coupon import CouponCampaign, CouponClaim
from app.models.product import Product
from app.models.consumer_library import ConsumerLibraryEntry
from app.models.consumer_message import LiveNotificationJob, WechatSubscribeAuthorization, WechatSubscribeDelivery
from app.models.user import User
from app.services.live_notifications import queue_live_notifications
from app.services.live_room import LiveRoomBroker
from app.services.wechat_subscribe import dispatch_pending_subscribe_deliveries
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

    def test_broker_cross_worker_and_http_only_publisher(self):
        async def exercise():
            a, b, publisher = LiveRoomBroker(), LiveRoomBroker(), LiveRoomBroker()
            room = uuid4()
            one, two = AsyncMock(), AsyncMock()
            try:
                count, first = await a.connect(room, one)
                self.assertEqual(count, 1)
                count, second = await b.connect(room, two)
                self.assertEqual(count, 2)
                self.assertEqual(json.loads(await asyncio.wait_for(first.get(), 2))["viewer_count"], 2)
                self.assertEqual(publisher.viewer_count(room), 2)
                for source, event in ((a, "comment"), (publisher, "like")):
                    await asyncio.to_thread(source.publish_sync, room, {"type": event})
                    for queue in (first, second):
                        self.assertEqual(json.loads(await asyncio.wait_for(queue.get(), 2)), {"type": event})
                await b.disconnect(room, two)
                self.assertEqual(json.loads(await asyncio.wait_for(first.get(), 2))["viewer_count"], 1)
            finally:
                await b.disconnect(room, two)
                await a.disconnect(room, one)
                self.assertEqual(publisher.viewer_count(room), 0)
                for broker in (a, b, publisher):
                    broker._redis.close()
        asyncio.run(exercise())

    def test_broker_redis_failure_keeps_local_delivery(self):
        async def exercise():
            broker = LiveRoomBroker()
            room, socket = uuid4(), AsyncMock()
            with patch.object(broker._redis, "publish", side_effect=RedisError()), \
                    patch.object(broker._redis, "pipeline", side_effect=RedisError()):
                try:
                    count, queue = await broker.connect(room, socket)
                    self.assertEqual(count, 1)
                    self.assertEqual(broker.viewer_count(room), 1)
                    await asyncio.to_thread(broker.publish_sync, room, {"type": "session_ended"})
                    self.assertEqual(json.loads(await asyncio.wait_for(queue.get(), 1))["type"], "session_ended")
                finally:
                    await broker.disconnect(room, socket)
                    broker._redis.close()
        asyncio.run(exercise())

    def test_resubscribe_reloads_one_public_snapshot_per_room(self):
        async def exercise():
            broker = LiveRoomBroker()
            room, one, two = uuid4(), AsyncMock(), AsyncMock()
            restored = asyncio.Event()
            calls = []

            async def messages(pubsub):
                yield {"type": "subscribe"}
                await restored.wait()
                yield {"type": "subscribe"}
                await asyncio.Event().wait()

            def snapshot(session_id):
                calls.append(session_id)
                return {"status": "ended", "like_count": 17, "active_coupon": None}

            with patch("redis.asyncio.client.PubSub.listen", messages):
                try:
                    _, first = await broker.connect(room, one, snapshot=snapshot)
                    _, second = await broker.connect(room, two, snapshot=snapshot)
                    self.assertEqual(json.loads(await asyncio.wait_for(first.get(), 2))["viewer_count"], 2)
                    self.assertFalse(calls)
                    restored.set()
                    for queue in (first, second):
                        data = json.loads(await asyncio.wait_for(queue.get(), 2))
                        self.assertEqual(data, {"type": "init", "state": {
                            "status": "ended", "like_count": 17, "active_coupon": None,
                        }})
                    self.assertEqual(calls, [room])
                finally:
                    await broker.disconnect(room, one)
                    await broker.disconnect(room, two)
                    broker._redis.close()
        asyncio.run(exercise())

    def test_draft_is_not_a_public_socket(self):
        draft = self.client.post(self.session_url, headers=self.merchant_headers, json={
            "store_id": str(self.stores[0]), "title": "未发布的草稿",
        }).json()
        with self.assertRaises(WebSocketDisconnect) as closed:
            with self.client.websocket_connect(f"{self.public_url}/{draft['id']}/ws"):
                self.fail("draft connected")
        self.assertEqual(closed.exception.code, 4404)

    def test_live_notifications_resume_and_deduplicate(self):
        with SessionLocal() as db:
            queue_live_notifications(db, max_batches=100)
        with SessionLocal() as db, db.begin():
            users = [User(nickname=f"订阅用户{i}", is_active=i != 5) for i in range(6)]
            db.add_all(users)
            db.flush()
            for user in users:
                for kind in ("live_follow", "store_follow"):
                    db.add(ConsumerLibraryEntry(user_id=user.id, kind=kind, target_id=self.stores[0], label="关注"))
                db.add(WechatSubscribeAuthorization(user_id=user.id, scene="live_started",
                                                   template_id="LIVE", remaining_count=2))
        sid = UUID(self.create_live_session()["id"])
        query = select(WechatSubscribeDelivery).where(WechatSubscribeDelivery.event_key.like(f"wxsub:live:{sid}:%"))
        with SessionLocal() as db, db.begin():
            self.assertIsNotNone(db.get(LiveNotificationJob, sid))
            self.assertIsNone(db.scalar(query))
        with SessionLocal() as db:
            queue_live_notifications(db, batch_size=2, max_batches=1)
        with SessionLocal() as db, db.begin():
            job = db.get(LiveNotificationJob, sid)
            self.assertIsNotNone(job.last_user_id)
            self.assertIn(len(db.scalars(query).all()), (1, 2))
            job.last_user_id = None
        with SessionLocal() as db:
            queue_live_notifications(db, batch_size=2, max_batches=100)
            self.assertIsNone(db.get(LiveNotificationJob, sid))
            deliveries = db.scalars(query).all()
            self.assertEqual({row.user_id for row in deliveries}, {u.id for u in users[:5]})
            self.assertEqual(len(deliveries), 5)
            for grant in db.scalars(select(WechatSubscribeAuthorization).where(
                WechatSubscribeAuthorization.user_id.in_([u.id for u in users])
            )):
                self.assertEqual(grant.remaining_count, 2 if grant.user_id == users[-1].id else 1)
        ended = self.client.post(f"{self.session_url}/{sid}/end", headers=self.merchant_headers)
        self.assertEqual(ended.status_code, 200)
        with SessionLocal() as db:
            dispatch_pending_subscribe_deliveries(db)
            for row in db.scalars(query):
                self.assertEqual(row.last_error, "live_notification_no_longer_applicable")
            self.assertEqual(set(db.scalars(select(WechatSubscribeAuthorization.remaining_count).where(
                WechatSubscribeAuthorization.user_id.in_([u.id for u in users])
            ))), {2})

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

        self.assertFalse(switched.json()["stream_online"])
        stale = self.client.post("/api/v1/internal/live/media-event",
                                 json={"path": f"live/{stream_key}", "event": "ready"})
        self.assertFalse(stale.json()["stream_online"])
        invalid = self.client.put(f"{self.session_url}/{session_id}", headers=self.merchant_headers, json={
            "store_id": str(self.stores[0]), "title": "清空地址", "product_ids": [self.second_product_id],
            "stream_mode": "cloud_cdn", "playback_hls_url": "",
        })
        self.assertEqual(invalid.status_code, 422)

        # Rotate stream key invalidates old key
        rotated = self.client.post(f"{self.session_url}/{session_id}/stream-key/rotate", headers=self.merchant_headers)
        self.assertEqual(rotated.status_code, 200)
        self.assertNotEqual(rotated.json()["stream_key"], stream_key)
        stale_auth = self.client.post(
            "/api/v1/internal/live/media-auth",
            json={"action": "publish", "path": f"live/{stream_key}", "query": f"token={token}"},
        )
        self.assertEqual(stale_auth.status_code, 401)

    def test_missing_playback_and_late_ready(self):
        draft = self.client.post(self.session_url, headers=self.merchant_headers, json={
            "store_id": str(self.stores[0]), "title": "待配置直播",
            "product_ids": [str(self.products[0])], "stream_mode": "cloud_cdn",
        })
        self.assertEqual(draft.status_code, 201)
        start = self.client.post(f"{self.session_url}/{draft.json()['id']}/start", headers=self.merchant_headers)
        self.assertEqual(start.status_code, 422)
        for bad_url in ("https://", "//cdn.test/unsafe", "/"):
            bad = self.client.post(self.session_url, headers=self.merchant_headers, json={
                "store_id": str(self.stores[0]), "title": "错误地址", "product_ids": [str(self.products[0])],
                "stream_mode": "cloud_cdn", "playback_hls_url": bad_url,
            })
            self.assertEqual(bad.status_code, 422)
        flv_only = self.client.post(self.session_url, headers=self.merchant_headers, json={
            "store_id": str(self.stores[0]), "title": "缺少 HLS", "product_ids": [str(self.products[0])],
            "stream_mode": "cloud_cdn", "playback_flv_url": "https://live.example.test/a.flv",
        })
        start = self.client.post(f"{self.session_url}/{flv_only.json()['id']}/start", headers=self.merchant_headers)
        self.assertEqual(start.status_code, 422)
        session_id = self.create_live_session()["id"]
        url = f"{self.session_url}/{session_id}"
        key = self.client.get(f"{url}/stream-config", headers=self.merchant_headers).json()["stream_key"]
        self.assertEqual(self.client.post(f"{url}/end", headers=self.merchant_headers).status_code, 200)
        event = self.client.post("/api/v1/internal/live/media-event", json={"path": f"live/{key}", "event": "ready"})
        self.assertEqual(event.status_code, 200)
        self.assertFalse(event.json()["stream_online"])
        self.assertFalse(self.client.get(f"{self.public_url}/{session_id}").json()["stream_online"])

    def test_room_rechecks_product_and_coupon_availability(self):
        session_id = self.create_live_session()["id"]
        url = f"{self.session_url}/{session_id}"
        public = f"{self.public_url}/{session_id}"
        now = utc_now()
        with SessionLocal() as db, db.begin():
            db.get(Product, self.products[0]).status = "off_sale"
            coupon = CouponCampaign(
                request_id=uuid4(), title="直播限量券", coupon_kind="shop", scope_type="store",
                store_id=self.stores[0], minimum_cents=3000, discount_cents=500, quantity_limit=1,
                starts_at=now + timedelta(hours=1), ends_at=now + timedelta(days=1),
            )
            db.add(coupon)
            db.flush()
            coupon_id = coupon.id
        res = self.client.post(f"{url}/featured-product", headers=self.merchant_headers,
                               json={"product_id": str(self.products[0])})
        self.assertEqual(res.status_code, 422)
        state = self.client.get(f"{public}/room-state").json()
        self.assertIsNone(state["featured_product"])
        self.assertIsNone(state["featured_product_id"])
        self.assertIsNone(self.client.get(public).json()["featured_product_id"])

        def push():
            return self.client.post(f"{url}/push-coupon", headers=self.merchant_headers,
                                    json={"coupon_id": str(coupon_id)})

        self.assertEqual(push().status_code, 422)
        with SessionLocal() as db, db.begin():
            db.get(CouponCampaign, coupon_id).starts_at = now - timedelta(hours=1)
        self.assertEqual(push().status_code, 200)
        with SessionLocal() as db, db.begin():
            db.add(CouponClaim(campaign_id=coupon_id, user_id=self.user_id))
        self.assertEqual(push().status_code, 422)
        for path in (public, f"{public}/room-state"):
            self.assertIsNone(self.client.get(path).json()["active_coupon"])
        merchant_state = self.client.get(f"{url}/room-state", headers=self.merchant_headers).json()
        self.assertNotIn(str(coupon_id), [c["id"] for c in merchant_state["available_coupons"]])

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

            # Mute viewer -> next comment returns 403 & WS pushes user_muted
            mute_res = self.client.post(
                f"{self.session_url}/{session_id}/mutes/{comment['user_id']}",
                headers=self.merchant_headers,
            )
            self.assertEqual(mute_res.status_code, 204)
            ws_muted = ws.receive_json()
            self.assertEqual(ws_muted["type"], "user_muted")
            self.assertTrue(ws_muted["muted"])
            blocked = self.client.post(
                f"{self.public_url}/{session_id}/comments",
                json={"content": "还能发吗"},
                headers=self.headers,
            )
            self.assertEqual(blocked.status_code, 403)

            # Unmute viewer -> allowed again & WS pushes user_muted=False
            unmute_res = self.client.delete(
                f"{self.session_url}/{session_id}/mutes/{comment['user_id']}",
                headers=self.merchant_headers,
            )
            self.assertEqual(unmute_res.status_code, 204)
            ws_unmuted = ws.receive_json()
            self.assertEqual(ws_unmuted["type"], "user_muted")
            self.assertFalse(ws_unmuted["muted"])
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

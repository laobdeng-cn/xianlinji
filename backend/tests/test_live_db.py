"""Live session visibility and order reporting with real PostgreSQL transactions."""

import json
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID, uuid4
from xml.etree import ElementTree
from zipfile import ZipFile

import httpx
from PIL import Image
import test_affiliate_db as affiliate_fixtures
from sqlalchemy import delete, select

from app.db.session import SessionLocal
from app.core.cache import redis_client
from app.core.security import create_access_token
from app.models.live import LiveSession, WechatShopProductBinding
from app.models.live_replay import LiveReplay, LiveReplayViewing
from app.models.merchant import Merchant
from app.models.product import Product
from app.models.store import Store
from app.models.user import User
from app.models.wechat_shop_period import WechatShopPeriod, WechatShopPeriodCase, WechatShopPeriodFlow
from app.models.wechat_shop_pilot import WechatShopPilotEvent
from app.models.wechat_shop_trade import (
    WechatShopLiveBinding, WechatShopOrder, WechatShopRefund, WechatShopSettlement, WechatShopSettlementJob, WechatShopSync,
)
from app.services.live import live_visit_token, utc_now
from app.services.live_replay_media import playback_token
from app.services.wechat_shop import ShopCredentials, WechatShop
from app.services.wechat_shop_settlement_queue import SETTLEMENT_STREAM, claim_next
from app.services.wechat_shop_snapshots import normalize_order
from app.services.wechat_shop_worker import HEARTBEAT_KEYS, run_due
from app.services.wechat_time import SHANGHAI


@unittest.skipUnless(os.environ.get("XIANLINJI_RUN_DB_TESTS") == "1", "Requires isolated PostgreSQL")
class LiveDatabaseTests(unittest.TestCase):
    fixture = affiliate_fixtures.AffiliateDatabaseTests
    setUp = fixture.setUp
    payload = fixture.payload
    place = fixture.place
    stock = fixture.stock
    quote = fixture.quote
    draft = fixture.draft
    quote_url = fixture.quote_url
    orders_url = fixture.orders_url
    save_rule = fixture.save_rule
    add_slot = fixture.add_slot
    enable_delivery = fixture.enable_delivery
    priced_payload = fixture.priced_payload
    paid_provider_data = fixture.paid_provider_data
    mark_verified_payment = fixture.mark_verified_payment
    confirm_refund = fixture.confirm_refund
    query_refund = fixture.query_refund
    configured = fixture.configured
    refund = fixture.refund
    mchid = fixture.mchid
    ready = fixture.ready
    rate = fixture.rate
    apply = fixture.apply
    approve = fixture.approve
    link = fixture.link
    visit = fixture.visit
    ledger = fixture.ledger
    consumer = fixture.consumer
    merchant = fixture.merchant
    platform = fixture.platform

    public_url = "/api/v1/live/sessions"
    session_url = "/api/v1/merchant/live/sessions"
    report_url = "/api/v1/platform/live/sessions"
    merchant_orders = "/api/v1/merchant/orders"
    shop_appid = "wx0123456789abcdef"
    shop_product_id = "90071992547409931"
    shop_sku_id = "90071992547409932"

    def mock_wechat_shop(self, *, connect=True):
        self.shop_url = f"/api/v1/merchant/live/stores/{self.stores[0]}/wechat-shop"
        self.shop_requests = []
        self.token_requests = 0
        self.shop_error = 0
        self.trade_handler = None
        self.product_status = 5
        self.product_response_code = 0
        self.shop_skus = [{"sku_id": int(self.shop_sku_id), "status": 0, "sku_attrs": [{"attr_value": "1 篮"}]},
                          {"sku_id": "90071992547409937", "status": 5}, {"sku_id": "90071992547409938", "status": 5}]
        self.block_detail = None
        credentials = ShopCredentials(appid=self.shop_appid, appsecret="a" * 32)
        configured = {self.stores[0]: credentials}

        def handler(request):
            path = request.url.path
            payload = json.loads(request.content) if request.content else {}
            self.shop_requests.append((path, payload))
            if path == "/cgi-bin/stable_token":
                self.assertEqual(payload, {"grant_type": "client_credential", "appid": self.shop_appid,
                                           "secret": "a" * 32, "force_refresh": False})
                self.token_requests += 1
                return httpx.Response(200, json={"access_token": "test-token", "expires_in": 7200})
            self.assertEqual(request.url.params["access_token"], "test-token")
            if self.shop_error:
                return httpx.Response(200, json={"errcode": self.shop_error, "errmsg": "private provider debug data"})
            if path == "/channels/ec/basics/info/get":
                return httpx.Response(200, json={"errcode": 0, "info": {"nickname": "青禾测试小店"}})
            if path == "/channels/ec/product/list/get":
                self.assertEqual(payload["status"], 5)
                result = {"errcode": 0, "product_ids": []} if payload.get("next_key") else {
                    "errcode": 0, "product_ids": [int(self.shop_product_id)], "next_key": "b64:next+key/==",
                }
                return httpx.Response(200, json=result)
            if path == "/channels/ec/product/get":
                self.assertEqual(payload["data_type"], 1)
                product_id = payload["product_id"]
                if self.block_detail:
                    self.block_detail[0].set()
                    self.assertTrue(self.block_detail[1].wait(5))
                if self.product_response_code or product_id not in {self.shop_product_id, "SKUSHARED"}:
                    return httpx.Response(200, json={"errcode": self.product_response_code or 10020052})
                return httpx.Response(200, json={"errcode": 0, "product": {
                    "product_id": int(product_id) if product_id.isdecimal() else product_id,
                    "title": "测试鲜蔬", "status": self.product_status, "skus": self.shop_skus,
                }})
            if self.trade_handler:
                return httpx.Response(200, json=self.trade_handler(path, payload))
            self.fail(f"Unexpected WeChat API request {path}")

        http = self.enterContext(httpx.Client(transport=httpx.MockTransport(handler)))
        provider = WechatShop(http)
        self.enterContext(patch("app.api.v1.routes.live.wechat_shop_client", return_value=provider))
        self.enterContext(patch("app.api.v1.routes.wechat_shop_live.wechat_shop_client", return_value=provider))
        self.enterContext(patch("app.services.wechat_shop_sync.wechat_shop_client", return_value=provider))
        self.enterContext(patch("app.services.wechat_shop_settlement.wechat_shop_client", return_value=provider))
        self.enterContext(patch("app.services.wechat_shop_period.wechat_shop_client", return_value=provider))
        self.enterContext(patch("app.api.v1.routes.live.configured_shops", return_value=configured))
        self.enterContext(patch("app.services.wechat_shop_connection.configured_shops", return_value=configured))
        self.enterContext(patch("app.services.wechat_shop_sync.configured_shops", return_value=configured))
        self.configured_registry = configured
        if connect:
            self.connect_wechat_shop()

    def connect_wechat_shop(self):
        response = self.client.put(self.shop_url, headers=self.merchant_headers)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["status"], "connected")
        self.assertEqual(response.json()["shop_name"], "青禾测试小店")

    def session_body(self, *, store_id=None, products=None, **overrides):
        return {
            "store_id": str(store_id or self.stores[0]),
            "title": "鲜邻集测试直播",
            "description": "当季蔬菜",
            "scheduled_at": (utc_now() + timedelta(hours=2)).isoformat(),
            "product_ids": [str(item) for item in (products if products is not None else self.products[:1])],
            **overrides,
        }

    def create_session(self, body=None, headers=None):
        return self.client.post(self.session_url, json=body or self.session_body(),
                                headers=headers or self.merchant_headers)

    def action(self, session_id, action, headers=None):
        return self.client.post(f"{self.session_url}/{session_id}/{action}", headers=headers or self.merchant_headers)

    def click(self, session_id, product_id):
        response = self.client.post("/api/v1/live/visit",
                                    json={"session_id": str(session_id), "product_id": str(product_id)})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["token"]

    def test_replay_publish_and_playback_are_store_scoped_and_revocable(self):
        with TemporaryDirectory() as directory:
            self.enterContext(patch("app.services.live_replay_media.MEDIA_DIR", Path(directory)))
            hidden_product = self.add_product(name="稍后下架的回放挂载商品")
            session = self.create_session(self.session_body(products=[self.products[0], hidden_product])).json()["id"]
            manage = f"{self.session_url}/{session}/replay"
            public = f"/api/v1/live/replays/{session}"
            now = utc_now()
            expiry = now + timedelta(hours=2)
            body = {"duration_seconds": 12, "expires_at": expiry.isoformat()}
            self.assertEqual(self.client.put(manage, json=body, headers=self.merchant_headers).status_code, 409)
            self.assertEqual(self.action(session, "start").status_code, 200)
            self.assertEqual(self.action(session, "end").status_code, 200)
            self.assertEqual(self.client.get(manage, headers=self.merchant_headers).json(), {"replay": None})
            self.assertEqual(self.client.get(manage).status_code, 401)
            self.assertEqual(self.client.get(manage, headers=self.foreign_merchant).status_code, 404)
            self.assertEqual(self.client.put(manage, json=body, headers=self.foreign_merchant).status_code, 404)
            draft = self.client.put(manage, json={**body, "topic": "产地溯源"}, headers=self.merchant_headers)
            self.assertEqual(draft.status_code, 200, draft.text)
            self.assertEqual(draft.json()["replay"]["status"], "draft")
            self.assertEqual(self.client.put(manage, json=body, headers=self.merchant_headers).json()["replay"]["topic"], "产地溯源")
            self.assertEqual(self.client.get(public).status_code, 404)
            self.assertEqual(self.client.post(public + "/playback").status_code, 404)

            def state(action, headers=None):
                return self.client.post(manage + "/state", json={"action": action}, headers=headers or self.merchant_headers)

            def upload(kind, content, mime, headers=None):
                return self.client.put(manage + "/media/" + kind, files={"file": ("upload", content, mime)},
                                       headers=headers or self.merchant_headers)

            self.assertEqual(state("publish").status_code, 422)
            self.assertEqual(state("publish", self.foreign_merchant).status_code, 404)
            clip_path = Path(__file__).resolve().parents[2] / "apps/miniapp/src/pages/replay/static/citrus.mp4"
            clip = clip_path.read_bytes()
            self.assertEqual(upload("video", clip, "video/mp4", self.foreign_merchant).status_code, 404)
            self.assertEqual(upload("video", b"bad source", "video/mp4").status_code, 422)
            self.assertEqual(upload("video", clip[:-30], "video/mp4").status_code, 422)
            with patch("app.services.live_replay_media.MAX_VIDEO_BYTES", 64):
                self.assertEqual(upload("video", clip, "video/mp4").status_code, 413)
            first_video = upload("video", clip, "video/mp4")
            self.assertEqual(first_video.status_code, 200, first_video.text)
            self.assertTrue(first_video.json()["replay"]["has_video"])
            first_path = next(Path(directory).glob("*.mp4"))
            self.assertEqual(upload("video", clip, "video/mp4").status_code, 200)
            self.assertFalse(first_path.exists())
            self.assertEqual(len(list(Path(directory).glob("*.mp4"))), 1)

            image = BytesIO()
            Image.new("RGB", (100, 100), "green").save(image, format="PNG")
            uploaded = upload("cover", image.getvalue(), "image/png")
            self.assertEqual(uploaded.status_code, 200, uploaded.text)
            self.assertTrue(uploaded.json()["replay"]["has_cover"])
            self.assertEqual(self.client.get(public + "/cover").status_code, 404)
            published = state("publish")
            self.assertEqual(published.status_code, 200, published.text)
            self.assertEqual(published.json()["replay"]["status"], "published")
            self.assertEqual(state("publish").json()["replay"]["published_at"], published.json()["replay"]["published_at"])
            self.assertEqual(self.client.put(manage, json=body, headers=self.merchant_headers).status_code, 409)
            self.assertEqual(upload("video", clip, "video/mp4").status_code, 409)

            detail = self.client.get(public)
            self.assertEqual(detail.status_code, 200, detail.text)
            self.assertEqual(detail.json()["duration_seconds"], 12)
            self.assertEqual(detail.json()["topic"], "产地溯源")
            self.assertEqual([item["id"] for item in detail.json()["products"]], [str(self.products[0]), str(hidden_product)])
            with SessionLocal() as db:
                db.get(Product, hidden_product).status = "off_sale"
                db.get(Product, self.products[0]).stock_quantity = 0
                db.commit()
            refreshed = self.client.get(public).json()
            self.assertEqual(refreshed["unavailable_product_count"], 1)
            self.assertEqual([(item["id"], item["stock_quantity"]) for item in refreshed["products"]], [(str(self.products[0]), 0)])
            self.assertNotIn("video_key", detail.json())
            self.assertNotIn("playback_url", detail.json())
            listing = self.client.get("/api/v1/live/replays?limit=100").json()
            self.assertIn(session, [item["id"] for item in listing["items"]])
            cover = self.client.get(detail.json()["cover_url"])
            self.assertEqual((cover.status_code, cover.headers["content-type"]), (200, "image/jpeg"))
            self.assertEqual(self.client.get(public + "/video").status_code, 404)
            grant = self.client.post(public + "/playback")
            self.assertEqual(grant.status_code, 200, grant.text)
            self.assertEqual(grant.headers["cache-control"], "no-store")
            url = grant.json()["playback_url"]
            head = self.client.head(url)
            self.assertEqual((head.status_code, int(head.headers["content-length"])), (200, len(clip)))
            video = self.client.get(url, headers={"Range": "bytes=0-15"})
            self.assertEqual((video.status_code, video.content), (206, clip[:16]))
            self.assertEqual(video.headers["cache-control"], "no-store")
            self.assertEqual(self.client.get(url + "broken").status_code, 404)

            with patch("app.api.v1.routes.live_replays.utc_now", return_value=now + timedelta(hours=3)):
                self.assertEqual(self.client.get(public).status_code, 404)
                self.assertEqual(self.client.post(public + "/playback").status_code, 404)
                self.assertEqual(self.client.get(url).status_code, 404)
            with SessionLocal() as db:
                db.get(Store, self.stores[0]).status = "inactive"
                db.commit()
            self.assertEqual(self.client.post(public + "/playback").status_code, 404)
            self.assertEqual(self.client.get(url).status_code, 404)
            with SessionLocal() as db:
                db.get(Store, self.stores[0]).status = "active"
                db.commit()

            self.assertEqual(state("withdraw").json()["replay"]["status"], "withdrawn")
            self.assertEqual(state("withdraw").status_code, 200)
            self.assertEqual(self.client.get(url).status_code, 404)
            self.assertEqual(self.client.get(public + "/cover").status_code, 404)
            self.assertEqual(self.client.post(public + "/playback").status_code, 404)
            self.assertEqual(state("publish").status_code, 200)
            self.assertEqual(self.client.get(url).status_code, 404)
            fresh = self.client.post(public + "/playback").json()["playback_url"]
            self.assertEqual(self.client.get(fresh).content, clip)

    def test_replay_feed_filters_and_paginates_only_visible_entries(self):
        now = utc_now()
        keyword = "回放筛选" + uuid4().hex[:8]
        ids = []
        with SessionLocal.begin() as db:
            for position, (topic, status, expiry) in enumerate((
                ("产地溯源", "published", now + timedelta(hours=1)),
                ("产地溯源", "published", now + timedelta(hours=1)),
                ("农产直供", "published", now + timedelta(hours=1)),
                ("产地溯源", "withdrawn", now + timedelta(hours=1)),
                ("产地溯源", "published", now - timedelta(minutes=1)),
            )):
                session_id = uuid4()
                ids.append(str(session_id))
                db.add(LiveSession(id=session_id, store_id=self.stores[0], title=f"{keyword}:{position}", status="ended",
                                   ended_at=now - timedelta(hours=1)))
                db.flush()
                db.add(LiveReplay(session_id=session_id, duration_seconds=12, topic=topic, status=status, expires_at=expiry,
                                  publication_id=uuid4(), published_at=now - timedelta(minutes=position + 2),
                                  video_key="0" * 32 + ".mp4", cover_key="0" * 48 + ".webp"))

        path = "/api/v1/live/replays"
        params = {"q": keyword, "topic": "产地溯源", "limit": 1}
        first = self.client.get(path, params=params)
        second = self.client.get(path, params={**params, "offset": 1})
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual(first.json()["total"], 2)
        self.assertEqual([item["id"] for item in first.json()["items"] + second.json()["items"]], ids[:2])
        with SessionLocal.begin() as db:
            db.get(LiveReplay, UUID(ids[0])).status = "withdrawn"
        cursor = first.json()["next_cursor"]
        next_page = self.client.get(path, params={**params, "cursor": cursor})
        self.assertEqual(next_page.status_code, 200, next_page.text)
        self.assertEqual([item["id"] for item in next_page.json()["items"]], [ids[1]])
        self.assertIsNone(next_page.json()["next_cursor"])
        self.assertEqual(self.client.get(path, params={"cursor": "bad"}).status_code, 422)
        self.assertEqual(self.client.get(path, params={"q": keyword + "%"}).json()["total"], 0)
        watched = self.client.get(path, params=[("ids", ids[2]), ("ids", ids[3]), ("ids", ids[4])])
        self.assertEqual([item["id"] for item in watched.json()["items"]], [ids[2]])

    def test_replay_watch_is_account_scoped_handles_stale_updates_and_keeps_unavailable_history(self):
        from app.core.consumer_auth import create_consumer_token

        now = utc_now()
        replay_id, second_id = uuid4(), uuid4()
        with SessionLocal.begin() as db:
            for identifier, title in ((replay_id, "待验证续播的直播"), (second_id, "较早看过的直播")):
                db.add(LiveSession(id=identifier, store_id=self.stores[0], title=title, status="ended", ended_at=now))
                db.flush()
                db.add(LiveReplay(session_id=identifier, duration_seconds=100, topic="产地溯源", status="published",
                                  expires_at=now + timedelta(hours=1), publication_id=uuid4(), published_at=now,
                                  video_key="0" * 32 + ".mp4", cover_key="0" * 48 + ".webp"))
        first_state = self.client.get(f"/api/v1/live/replays/{replay_id}").json()
        other_state = self.client.get(f"/api/v1/live/replays/{second_id}").json()
        second_token, _ = create_consumer_token(self.user_id)
        same_user = {"Authorization": "Bearer " + second_token}
        history = "/api/v1/consumer/replays/history"
        path = f"/api/v1/consumer/replays/{replay_id}/watch"
        self.assertEqual(self.client.get(history).status_code, 401)
        self.assertEqual(self.client.get(path, headers=self.merchant_headers).status_code, 401)
        self.assertEqual(self.client.get(path, headers=self.headers).json()["revision"], 0)

        def mutation(recording_id, rev, seconds, finished=False):
            return {"recording_id": recording_id, "operation_id": str(uuid4()), "expected_revision": rev,
                    "seconds": seconds, "finished": finished}

        self.assertTrue(self.client.put(f"/api/v1/consumer/replays/{second_id}/watch", headers=self.headers,
                                        json=mutation(other_state["recording_id"], 0, 3)).json()["applied"])
        recording_id = first_state["recording_id"]
        seen = mutation(recording_id, 0, 10)
        first = self.client.put(path, headers=self.headers, json=seen)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(self.client.put(path, headers=self.headers, json=seen).json(), first.json())
        read = self.client.get(path, headers=same_user)
        self.assertEqual(read.headers["cache-control"], "private, no-store")
        self.assertEqual((read.json()["revision"], read.json()["watch"]["seconds"]), (1, 10))
        self.assertIsNone(self.client.get(path, headers=self.other_headers).json()["watch"])
        self.assertEqual(self.client.get(history, headers=self.other_headers).json()["items"], [])

        # Exactly one device advances revision 1, even when both report the same playhead.
        with ThreadPoolExecutor(2) as pool:
            responses = list(pool.map(lambda headers: self.client.put(
                path, headers=headers, json=mutation(recording_id, 1, 23)).json(), (self.headers, same_user)))
        self.assertEqual(sum(result["applied"] for result in responses), 1)
        self.assertEqual([result["revision"] for result in responses], [2, 2])
        stale_equal = self.client.put(path, headers=self.headers, json=mutation(recording_id, 1, 23)).json()
        self.assertFalse(stale_equal["applied"])
        stale = self.client.put(path, headers=self.headers, json=mutation(recording_id, 1, 35)).json()
        self.assertEqual(stale["watch"], {"seconds": 23, "finished": False})
        rewind = self.client.put(path, headers=same_user, json=mutation(recording_id, 2, 8)).json()
        self.assertEqual(rewind["watch"]["seconds"], 8)
        ended = self.client.put(path, headers=same_user, json=mutation(recording_id, 3, 78, True)).json()
        self.assertEqual(ended["watch"], {"seconds": 100, "finished": True})

        with SessionLocal.begin() as db:
            db.get(LiveReplay, replay_id).status = "withdrawn"
            db.get(LiveSession, replay_id).title = "撤下后修改的内部标题"
        self.assertEqual(self.client.get(path, headers=self.headers).status_code, 404)
        self.assertEqual(self.client.put(path, headers=self.headers, json=mutation(recording_id, 4, 50)).status_code, 404)
        feed = self.client.get(history, params={"limit": 1, "topic": "产地溯源"}, headers=same_user).json()
        item = feed["items"][0]
        self.assertEqual((item["id"], item["title"], item["availability"]), (str(replay_id), "待验证续播的直播", "withdrawn"))
        self.assertIsNone(item["replay"])
        page = self.client.get(history, params={"cursor": feed["next_cursor"]}, headers=same_user).json()
        self.assertEqual(page["items"][0]["id"], str(second_id))

        with SessionLocal.begin() as db:
            row = db.get(LiveReplay, replay_id)
            row.status = "published"
            row.recording_id = uuid4()
            replaced = str(row.recording_id)
        old_source = self.client.put(path, headers=self.headers, json=mutation(recording_id, 4, 52)).json()
        self.assertFalse(old_source["applied"])
        self.assertIsNone(old_source["watch"])
        updated = self.client.get(history, headers=same_user).json()["items"][0]
        self.assertEqual(updated["availability"], "updated")
        self.assertIsNotNone(updated["replay"])
        self.assertTrue(self.client.put(path, headers=same_user, json=mutation(replaced, 4, 4)).json()["applied"])
        with patch("app.api.v1.routes.consumer_replay_watches.utc_now", return_value=now + timedelta(hours=2)):
            expired = self.client.get(history, headers=same_user).json()["items"][0]
            self.assertEqual(expired["availability"], "expired")
            self.assertIsNone(expired["replay"])

    def test_replay_metrics_deduplicate_plays_and_viewers_and_respect_time_and_role(self):
        from app.core.consumer_auth import create_consumer_token

        now = utc_now()
        replay_id, short_id, pub, short_pub = (uuid4() for _ in range(4))
        with SessionLocal.begin() as db:
            for identifier, publication, seconds in ((replay_id, pub, 12), (short_id, short_pub, 4)):
                db.add(LiveSession(id=identifier, store_id=self.stores[0], title="播放统计样本", status="ended", ended_at=now))
                db.flush()
                db.add(LiveReplay(session_id=identifier, duration_seconds=seconds, status="published",
                                  expires_at=now + timedelta(hours=1), publication_id=publication, published_at=now,
                                  video_key="0" * 32 + ".mp4", cover_key="0" * 48 + ".webp"))
        second_token, _ = create_consumer_token(self.user_id)
        second_device = {"Authorization": "Bearer " + second_token}
        proof = playback_token(replay_id, pub, now + timedelta(minutes=5), now - timedelta(seconds=45))
        other_proof = playback_token(short_id, short_pub, now + timedelta(minutes=5), now - timedelta(seconds=15))
        play, later_play, guest_play_1, guest_play_2, guest = (str(uuid4()) for _ in range(5))
        source = f"/api/v1/live/replays/{replay_id}"
        merchant = f"{self.session_url}/{replay_id}/replay/metrics"
        platform = f"{self.report_url}/{replay_id}/replay/metrics"

        def report(identifier, ms, *, ended=False, visitor=None, headers=None, url=source, grant=proof):
            return self.client.post(url + "/viewing", headers=headers, json={"play_id": identifier,
                "played_ms": ms, "ended": ended, "guest_id": visitor, "grant": grant})

        self.assertEqual(report(play, 500, headers=self.headers, grant=other_proof).status_code, 403)
        self.assertEqual(report(play, 500).status_code, 422)
        self.assertEqual(report(play, 500, headers=self.headers).status_code, 204)
        self.assertEqual(report(play, 11000, ended=True, headers=self.headers).status_code, 204)
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(list(pool.map(lambda _: report(play, 400, headers=self.headers).status_code, range(2))), [204, 204])
        self.assertEqual(report(play, 11000, ended=True, visitor=guest).status_code, 409)
        self.assertEqual(report(later_play, 10000, headers=second_device).status_code, 204)
        self.assertEqual(report(guest_play_1, 1900, ended=True, visitor=guest).status_code, 204)
        self.assertEqual(report(guest_play_2, 249, visitor=guest).status_code, 204)
        self.assertIsNone(self.client.get(f"/api/v1/consumer/replays/{replay_id}/watch", headers=self.headers).json()["watch"])
        short = f"/api/v1/live/replays/{short_id}"
        self.assertEqual(report(str(uuid4()), 3800, ended=True, visitor=guest, url=short, grant=other_proof).status_code, 204)
        short_metric = self.client.get(f"{self.session_url}/{short_id}/replay/metrics", headers=self.merchant_headers).json()
        self.assertEqual((short_metric["effective_plays"], short_metric["completed_plays"], short_metric["completion_bps"]), (1, 1, 10000))

        self.assertEqual(self.client.get(merchant).status_code, 401)
        self.assertEqual(self.client.get(merchant, headers=self.foreign_merchant).status_code, 404)
        self.assertEqual(self.client.get(platform, headers=self.merchant_headers).status_code, 401)
        first = self.client.get(merchant, headers=self.merchant_headers)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.headers["cache-control"], "private, no-store")
        metrics = first.json()
        self.assertEqual((metrics["viewers"], metrics["effective_plays"], metrics["completed_plays"], metrics["completion_bps"]),
                         (2, 2, 1, 5000))
        self.assertEqual(self.client.get(platform, headers=self.admin_headers).json(), metrics)

        with SessionLocal.begin() as db:
            db.get(LiveReplayViewing, UUID(play)).started_at = now - timedelta(days=10)
            db.get(LiveReplay, replay_id).status = "withdrawn"
        self.assertEqual(report(play, 11500, ended=True, headers=self.headers).status_code, 404)
        week = self.client.get(merchant, headers=self.merchant_headers, params={"window": "7d"}).json()
        month = self.client.get(merchant, headers=self.merchant_headers, params={"window": "30d"}).json()
        self.assertEqual((week["viewers"], week["effective_plays"], week["completed_plays"], week["completion_bps"]), (2, 1, 0, 0))
        self.assertEqual(month["effective_plays"], 2)
        self.assertEqual((datetime.fromisoformat(week["last_day"]) - datetime.fromisoformat(week["first_day"])).days, 6)

    def add_product(self, *, name="场次番茄", price="5.00"):
        with SessionLocal() as db:
            product = db.get(Product, self.products[0])
            added = Product(store_id=product.store_id, category_id=product.category_id,
                            sku="LIVE-" + uuid4().hex[:10], name=name, unit="500g", price=Decimal(price),
                            stock_quantity=10, status="on_sale", review_status="approved")
            db.add(added)
            db.commit()
            return added.id

    def start_session(self, body=None):
        response = self.create_session(body)
        self.assertEqual(response.status_code, 201, response.text)
        session_id = response.json()["id"]
        started = self.action(session_id, "start")
        self.assertEqual(started.status_code, 200, started.text)
        return session_id

    def session_metrics(self, session_id):
        result = self.client.get(self.report_url + "?limit=100", headers=self.admin_headers)
        self.assertEqual(result.status_code, 200, result.text)
        return next(row["metrics"] for row in result.json()["items"] if row["id"] == session_id)

    def live_order(self, payload, tokens, **extra):
        result = self.place({**payload, "live_tokens": {str(key): val for key, val in tokens.items()}, **extra})
        self.assertEqual(result.status_code, 201, result.text)
        return result.json()

    def test_store_ownership_lifecycle_product_order_and_public_visibility(self):
        featured = self.products[0]
        extra = self.add_product()
        self.assertEqual(self.create_session(self.session_body(products=self.products)).status_code, 422)
        self.assertEqual(self.create_session(self.session_body(products=[featured, featured])).status_code, 422)
        self.assertEqual(self.create_session(headers=self.foreign_merchant).status_code, 404)
        result = self.create_session(self.session_body(products=[extra, featured], featured_product_id=str(featured)))
        self.assertEqual(result.status_code, 201, result.text)
        row = result.json()
        session_id = row["id"]
        self.assertEqual(row["status"], "draft")
        self.assertEqual(row["featured_product_id"], str(featured))
        self.assertEqual([item["id"] for item in row["products"]], [str(extra), str(featured)])
        self.assertEqual(self.client.get(f"{self.public_url}/{session_id}").status_code, 404)
        self.assertIsNone(self.click(session_id, featured))
        self.assertEqual(self.action(session_id, "start", self.foreign_merchant).status_code, 404)
        self.assertEqual(self.client.get(self.report_url, headers=self.merchant_headers).status_code, 401)
        self.assertEqual(self.client.get(self.session_url, headers=self.foreign_merchant).json()["total"], 0)
        self.assertEqual(self.client.get(f"{self.session_url}/{session_id}",
                                         headers=self.foreign_merchant).status_code, 404)
        published = self.action(session_id, "publish")
        self.assertEqual(published.status_code, 200, published.text)
        self.assertEqual(published.json()["status"], "scheduled")
        public = self.client.get(self.public_url, params={"limit": 100}).json()["items"]
        self.assertTrue(any(item["id"] == session_id for item in public))
        self.assertIsNone(self.click(session_id, featured))
        self.assertEqual(self.action(session_id, "unpublish").json()["status"], "draft")
        self.assertEqual(self.client.get(f"{self.public_url}/{session_id}").status_code, 404)
        self.assertEqual(self.action(session_id, "start").json()["status"], "live")
        response = self.client.get(f"{self.public_url}/{session_id}")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([p["id"] for p in response.json()["products"]], [str(extra), str(featured)])
        self.assertTrue(self.click(session_id, featured))
        self.assertIsNone(self.click(session_id, self.products[1]))
        self.assertEqual(self.action(session_id, "end").json()["status"], "ended")
        self.assertIsNone(self.click(session_id, featured))
        self.assertEqual(self.action(session_id, "start").status_code, 409)
        self.assertEqual(self.client.get(f"{self.public_url}/{session_id}").json()["status"], "ended")
        listed = self.client.get(self.public_url, params={"limit": 100}).json()["items"]
        self.assertFalse(any(item["id"] == session_id for item in listed))

    def test_live_and_affiliate_coexist_and_refund_only_counts_attributed_goods(self):
        first, other = self.products
        extra = self.add_product()
        _, promotion = self.ready(first)
        session_id = self.start_session()
        live_token = self.click(session_id, first)
        self.assertTrue(live_token)
        self.assertEqual(self.action(session_id, "end").status_code, 200)
        slot = self.enable_delivery()
        payload = self.priced_payload(slot, self.payload([
            {"product_id": str(first), "quantity": 2},
            {"product_id": str(other), "quantity": 1},
            {"product_id": str(extra), "quantity": 1},
        ]))
        order = self.live_order(payload, {first: live_token}, promotion_tokens={str(first): promotion})
        self.assertEqual(order["total_amount"], "56.40")
        self.assertEqual(self.session_metrics(session_id), {"orders": 1, "paid_orders": 0,
                         "gross_amount": "0.00", "refund_amount": "0.00"})
        self.assertEqual(self.live_order(payload, {first: "unrelated-retry"})["id"], order["id"])
        orders = self.client.get(self.merchant_orders, params={"live_session_id": session_id},
                                 headers=self.merchant_headers)
        self.assertEqual(orders.status_code, 200, orders.text)
        body = orders.json()
        self.assertEqual(body["total"], 1)
        self.assertEqual(body["live_filter"]["id"], session_id)
        [child] = body["items"]
        self.assertEqual(child["live_sources"], [{"id": session_id, "title": "鲜邻集测试直播"}])
        source_by_product = {item["product_id"]: item["live_session_id"] for item in child["items"]}
        self.assertEqual(source_by_product, {str(first): session_id, str(extra): None})
        self.assertEqual(self.client.get(self.merchant_orders, params={"live_session_id": session_id},
                                         headers=self.foreign_merchant).status_code, 404)

        self.assertEqual(self.mark_verified_payment(order["id"], 5640), "applied")
        self.assertEqual(self.ledger()["pending_amount"], "2.50")
        self.assertEqual(self.session_metrics(session_id), {"orders": 1, "paid_orders": 1,
                         "gross_amount": "25.00", "refund_amount": "0.00"})
        self.confirm_refund(order, child["id"], 3650, 5640)
        self.assertEqual(self.session_metrics(session_id), {"orders": 1, "paid_orders": 1,
                         "gross_amount": "25.00", "refund_amount": "25.00"})
        self.assertEqual(self.ledger()["total"], 2)
        self.assertEqual(self.ledger()["pending_amount"], "0.00")

    def test_same_session_counts_each_parent_once_and_rejects_wrong_or_expired_proof(self):
        first = self.products[0]
        second = self.add_product()
        session_id = self.start_session(self.session_body(products=[first, second]))
        first_token = self.click(session_id, first)
        second_token = self.click(session_id, second)
        expiry = live_visit_token(UUID(session_id), first, utc_now() - timedelta(seconds=5))
        for product, token in ((first, expiry), (first, "invalid"), (second, first_token)):
            payload = self.payload([{"product_id": str(product), "quantity": 1}])
            self.live_order(payload, {product: token})
        self.assertEqual(self.session_metrics(session_id)["orders"], 0)

        both = self.payload([{"product_id": str(product), "quantity": 1} for product in (first, second)])
        paid = self.live_order(both, {first: first_token, second: second_token})
        self.assertEqual(self.mark_verified_payment(paid["id"], 1750), "applied")
        self.assertEqual(self.session_metrics(session_id), {"orders": 1, "paid_orders": 1,
                         "gross_amount": "17.50", "refund_amount": "0.00"})

    def test_unmounted_and_off_sale_products_cannot_issue_new_visit(self):
        first = self.products[0]
        extra = self.add_product()
        session_id = self.start_session(self.session_body(products=[first, extra]))
        first_token = self.click(session_id, first)
        self.assertTrue(first_token)
        edited = self.client.put(f"{self.session_url}/{session_id}",
                                 json=self.session_body(products=[extra]), headers=self.merchant_headers)
        self.assertEqual(edited.status_code, 200, edited.text)
        self.assertIsNone(self.click(session_id, first))
        self.assertTrue(self.click(session_id, extra))
        with SessionLocal() as db, db.begin():
            db.get(Product, extra).status = "off_sale"
        response = self.client.get(f"{self.public_url}/{session_id}")
        self.assertEqual(response.json()["products"], [])
        self.assertIsNone(self.click(session_id, extra))
        self.live_order(self.payload(), {first: first_token})
        self.assertEqual(self.session_metrics(session_id)["orders"], 1)

    def test_channel_entry_and_shop_binding_follow_access_and_catalog_visibility(self):
        self.mock_wechat_shop()
        first = self.products[0]
        binding_url = f"/api/v1/merchant/live/products/{first}/wechat-shop"
        binding = {"shop_appid": "wx0123456789abcdef", "shop_product_id": "90071992547409931",
                   "shop_sku_id": "90071992547409932"}
        channels = {"finder_id": "sphFixture0123", "feed_id": "feed-fixture", "nonce_id": "nonce-fixture"}
        invalid = self.session_body(wechat_channels={"finder_id": channels["finder_id"], "feed_id": "unpaired"})
        self.assertEqual(self.create_session(invalid).status_code, 422)
        self.assertEqual(self.client.put(binding_url, json=binding, headers=self.foreign_merchant).status_code, 404)
        wrong_type = {**binding, "shop_product_id": 90071992547409931}
        self.assertEqual(self.client.put(binding_url, json=wrong_type, headers=self.merchant_headers).status_code, 422)
        saved = self.client.put(binding_url, json=binding, headers=self.merchant_headers)
        self.assertEqual(saved.status_code, 200, saved.text)
        verified = saved.json()
        self.assertEqual({key: verified[key] for key in binding}, binding)
        self.assertEqual(verified["verification_status"], "verified")
        self.assertIsNotNone(verified["checked_at"])

        created = self.create_session(self.session_body(wechat_channels=channels))
        self.assertEqual(created.status_code, 201, created.text)
        session_id = created.json()["id"]
        public_url, platform_url = f"{self.public_url}/{session_id}", f"{self.report_url}/{session_id}"
        self.assertEqual(created.json()["products"][0]["wechat_shop"], verified)
        self.assertEqual(self.client.get(public_url).status_code, 404)
        self.assertEqual(self.client.get(platform_url, headers=self.merchant_headers).status_code, 401)
        admin = self.client.get(platform_url, headers=self.admin_headers).json()
        self.assertEqual(admin["wechat_channels"], channels)
        self.assertEqual(admin["products"][0]["wechat_shop"], verified)
        self.assertEqual(self.action(session_id, "publish").status_code, 200)
        self.assertEqual(self.client.get(public_url).status_code, 404)
        self.assertIsNone(self.click(session_id, first))

        # Older clients can edit a session without clearing the external channel.
        edit_url = f"{self.session_url}/{session_id}"
        legacy = self.client.put(edit_url, json=self.session_body(), headers=self.merchant_headers)
        self.assertEqual(legacy.json()["wechat_channels"], channels)
        extra = self.start_session()
        second_public = self.client.get(f"{self.public_url}/{extra}").json()
        self.assertIsNone(second_public["wechat_channels"])
        self.assertIsNone(second_public["products"][0]["wechat_shop"])
        self.assertEqual(self.client.delete(binding_url, headers=self.merchant_headers).status_code, 204)
        self.assertEqual(self.client.get(public_url).status_code, 404)
        self.assertIsNone(self.client.get(f"{self.public_url}/{extra}").json()["products"][0]["wechat_shop"])
        self.assertTrue(self.click(extra, first))
        self.assertEqual(self.client.put(binding_url, json=binding, headers=self.merchant_headers).status_code, 200)
        with SessionLocal() as db, db.begin():
            db.get(Product, first).status = "off_sale"
        self.assertEqual(self.client.get(public_url).status_code, 404)
        self.assertFalse(self.client.get(platform_url, headers=self.admin_headers).json()["products"][0]["available"])

    def test_competing_wechat_shop_skus_cannot_ambiguously_map_within_store(self):
        self.mock_wechat_shop()
        products = self.products[0], self.add_product()
        shared = {"shop_appid": "wx0123456789abcdef", "shop_product_id": "SKUSHARED", "shop_sku_id": "90071992547409937"}

        def bind(product, data):
            return self.client.put(f"/api/v1/merchant/live/products/{product}/wechat-shop",
                                   headers=self.merchant_headers, json=data)

        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(lambda product: bind(product, shared), products))
        self.assertEqual(sorted(reply.status_code for reply in replies), [200, 409])
        accepted, rejected = products if replies[0].status_code == 200 else products[::-1]
        self.assertEqual(bind(rejected, {**shared, "shop_sku_id": None}).status_code, 409)
        self.assertEqual(bind(rejected, {**shared, "shop_sku_id": "90071992547409938"}).status_code, 200)
        self.assertEqual(bind(accepted, {**shared, "shop_sku_id": None}).status_code, 409)

    def test_shop_connection_catalog_permissions_and_exact_large_identifiers(self):
        self.mock_wechat_shop(connect=False)
        first = self.products[0]
        binding_url = f"/api/v1/merchant/live/products/{first}/wechat-shop"
        binding = {"shop_appid": self.shop_appid, "shop_product_id": self.shop_product_id, "shop_sku_id": self.shop_sku_id}
        self.assertEqual(self.client.put(self.shop_url, headers=self.foreign_merchant).status_code, 404)
        self.assertEqual(self.client.get(self.shop_url + "/products", headers=self.foreign_merchant).status_code, 404)
        self.assertEqual(self.client.get(self.shop_url, headers=self.merchant_headers).json()["status"], "not_connected")
        self.assertEqual(self.client.put(binding_url, json=binding, headers=self.merchant_headers).status_code, 409)
        self.assertEqual(self.shop_requests, [])
        self.connect_wechat_shop()
        listing = self.client.get(self.shop_url + "/products", headers=self.merchant_headers).json()
        item, = listing["items"]
        self.assertEqual(item["id"], self.shop_product_id)
        self.assertEqual(item["skus"][0], {"id": self.shop_sku_id, "label": "1 篮", "on_sale": True})
        self.assertEqual(self.client.get(self.shop_url + "/products", params={"cursor": listing["next_key"]},
                                         headers=self.merchant_headers).json(), {"items": [], "next_key": None})
        self.assertEqual(self.shop_requests[-1][1]["next_key"], "b64:next+key/==")
        self.assertEqual(self.token_requests, 1)
        self.assertEqual(self.client.put(binding_url, json={**binding, "shop_appid": "wx0123456789abcdee"},
                                         headers=self.merchant_headers).status_code, 422)
        self.assertEqual(self.client.put(binding_url, json={**binding, "shop_sku_id": "123456"},
                                         headers=self.merchant_headers).status_code, 422)
        self.assertEqual(self.client.put(binding_url, json={**binding, "shop_product_id": "987654"},
                                         headers=self.merchant_headers).status_code, 422)
        self.assertEqual(self.client.put(binding_url, json=binding, headers=self.merchant_headers).status_code, 200)

        session = self.start_session()
        public = f"{self.public_url}/{session}"
        self.assertIsNone(self.client.get(public).json()["products"][0]["wechat_shop"])
        self.shop_error = 42001
        denied = self.client.get(self.shop_url + "/products", headers=self.merchant_headers)
        self.assertEqual(denied.status_code, 409)
        self.assertNotIn("private provider debug data", denied.text)
        self.assertEqual(self.token_requests, 2)
        admin = self.client.get(f"{self.report_url}/{session}", headers=self.admin_headers).json()
        self.assertEqual(admin["wechat_shop_connection"]["status"], "authorization_failed")
        self.assertIsNotNone(admin["wechat_shop_connection"]["checked_at"])
        self.assertEqual(admin["products"][0]["wechat_shop"]["verification_status"], "authorization_failed")
        self.assertIsNone(self.client.get(public).json()["products"][0]["wechat_shop"])
        self.shop_error = 0
        self.connect_wechat_shop()
        self.assertIsNone(self.client.get(public).json()["products"][0]["wechat_shop"])
        self.client.post(binding_url + "/recheck", headers=self.merchant_headers)
        self.assertIsNone(self.client.get(public).json()["products"][0]["wechat_shop"])
        self.configured_registry.clear()
        self.assertIsNone(self.client.get(public).json()["products"][0]["wechat_shop"])

    def test_legacy_binding_can_be_rechecked_and_invalid_sku_or_product_is_hidden(self):
        self.mock_wechat_shop(connect=False)
        first = self.products[0]
        with SessionLocal() as db, db.begin():
            db.add(WechatShopProductBinding(product_id=first, shop_appid=self.shop_appid,
                                            shop_product_id=self.shop_product_id, shop_sku_id=self.shop_sku_id))
        session = self.start_session()
        public = f"{self.public_url}/{session}"
        admin = f"{self.report_url}/{session}"
        self.assertIsNone(self.client.get(public).json()["products"][0]["wechat_shop"])
        self.connect_wechat_shop()
        initial = self.client.get(admin, headers=self.admin_headers).json()["products"][0]["wechat_shop"]
        self.assertEqual(initial["verification_status"], "unchecked")
        self.assertEqual(initial["shop_sku_id"], self.shop_sku_id)
        binding_url = f"/api/v1/merchant/live/products/{first}/wechat-shop"

        def recheck(expected):
            result = self.client.post(binding_url + "/recheck", headers=self.merchant_headers)
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(result.json()["verification_status"], expected)
            self.assertIsNotNone(result.json()["checked_at"])
            self.assertEqual(self.client.get(admin, headers=self.admin_headers).json()["products"][0]["wechat_shop"],
                             result.json())
            self.assertIsNone(self.client.get(public).json()["products"][0]["wechat_shop"])

        recheck("verified")
        self.shop_skus[0]["status"] = 11
        recheck("sku_off_sale")
        self.shop_skus.pop(0)
        recheck("sku_missing")
        self.product_status = 12
        recheck("product_off_sale")
        self.product_response_code = 10020052
        recheck("product_missing")
        self.product_response_code = 0
        self.shop_error = -1
        recheck("provider_unavailable")
        self.assertIsNotNone(self.click(session, first))

    def test_recheck_cannot_restore_mapping_after_disconnect(self):
        self.mock_wechat_shop()
        binding_url = f"/api/v1/merchant/live/products/{self.products[0]}/wechat-shop"
        saved = self.client.put(binding_url, json={"shop_appid": self.shop_appid, "shop_product_id": self.shop_product_id},
                                headers=self.merchant_headers)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.block_detail = Event(), Event()
        with ThreadPoolExecutor(max_workers=1) as pool:
            recheck = pool.submit(self.client.post, binding_url + "/recheck", headers=self.merchant_headers)
            try:
                self.assertTrue(self.block_detail[0].wait(5))
                disconnected = self.client.delete(self.shop_url, headers=self.merchant_headers)
                self.assertEqual(disconnected.json()["status"], "not_connected")
            finally:
                self.block_detail[1].set()
            self.assertEqual(recheck.result().status_code, 409)
        self.connect_wechat_shop()
        detail = self.create_session().json()
        self.assertEqual(detail["products"][0]["wechat_shop"]["verification_status"], "unchecked")

    def mock_shop_trade(self):
        self.mock_wechat_shop()
        self.trade_now = utc_now().replace(microsecond=0)
        self.enterContext(patch("app.services.wechat_shop_sync.utc_now", side_effect=lambda: self.trade_now))
        self.trade_orders = {}
        self.trade_refunds = {}
        self.trade_page = {}
        self.trade_error = None
        self.trade_prefix = "/api/v1/merchant/wechat-shop"
        self.trade_admin = "/api/v1/platform/wechat-shop"
        self.sync_url = f"{self.trade_prefix}/stores/{self.stores[0]}/sync"
        self.trade_time = int(self.trade_now.timestamp()) - 500

        def respond(path, payload):
            if self.trade_error:
                result = self.trade_error(path, payload)
                if result is not None:
                    return result
            if path == "/channels/ec/order/list/get":
                window = payload["update_time_range"]
                self.assertLessEqual(window["end_time"] - window["start_time"], 86400)
                ids, next_page = self.trade_page.get(payload.get("next_key"), (list(self.trade_orders), None))
                return {"errcode": 0, "order_id_list": ids, "has_more": bool(next_page), "next_key": next_page}
            if path == "/channels/ec/aftersale/getaftersalelist":
                self.assertLessEqual(payload["end_update_time"] - payload["begin_update_time"], 86400)
                return {"errcode": 0, "after_sale_order_id_list": list(self.trade_refunds), "has_more": False}
            if path == "/channels/ec/order/get":
                return {"errcode": 0, "order": self.trade_orders[payload["order_id"]]}
            if path == "/channels/ec/aftersale/getaftersaleorder":
                return {"errcode": 0, "after_sale_order": self.trade_refunds[payload["after_sale_order_id"]]}
            self.fail(f"Unexpected trade path {path}")

        self.trade_handler = respond

    def add_shop_order(self, order_id, *, unmatched=False):
        timestamp = self.trade_time
        items = [{"product_id": int(self.shop_product_id), "sku_id": int(self.shop_sku_id),
                  "title": "鲜蔬礼篮", "sku_cnt": 3, "sale_price": 1000, "finish_aftersale_sku_cnt": 1}]
        if unmatched:
            items.append({"product_id": "999999", "sku_id": "888888", "title": "未绑定时蔬",
                          "sku_cnt": 2, "sale_price": 500})
        self.trade_orders[order_id] = {
            "order_id": int(order_id), "create_time": timestamp - 60, "update_time": timestamp, "status": 100,
            "openid": "buyer-private-openid", "order_detail": {
                "product_infos": items, "price_info": {"order_price": 4000, "freight": 0},
                "pay_info": {"pay_time": timestamp - 30}, "delivery_info": {"address_info": {"detail_info": "private address"}},
            },
        }

    def sync_trade(self, kind, **extra):
        response = self.client.post(self.sync_url, headers=self.merchant_headers, json={"kind": kind, **extra})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_shop_trade_matches_verified_items_and_preserves_partial_refunds_and_privacy(self):
        self.mock_shop_trade()
        first = self.products[0]
        binding = {"shop_appid": self.shop_appid, "shop_product_id": self.shop_product_id, "shop_sku_id": self.shop_sku_id}
        binding_url = f"/api/v1/merchant/live/products/{first}/wechat-shop"
        self.assertEqual(self.client.put(binding_url, headers=self.merchant_headers, json=binding).status_code, 200)
        order_id = "90071992547409935"
        self.add_shop_order(order_id, unmatched=True)
        self.trade_refunds = {
            identifier: {
                "after_sale_order_id": identifier, "order_id": order_id, "type": "RETURN", "status": status,
                "create_time": self.trade_time - 10, "update_time": self.trade_time,
                "product_info": {"product_id": self.shop_product_id, "sku_id": self.shop_sku_id, "count": 1},
                "refund_info": {"amount": amount}, "openid": "buyer-private-openid",
            }
            for identifier, status, amount in (
                ("90071992547409945", "MERCHANT_RETURN_SUCCESS", 1000),
                ("90071992547409946", "MERCHANT_PROCESSING", 700),
            )
        }
        self.assertEqual(self.sync_trade("refunds")["phase"], "idle")
        self.assertEqual(self.sync_trade("orders")["phase"], "idle")
        listed = self.client.get(self.trade_prefix + "/records/orders", params={"unmatched": True, "q": order_id},
                                 headers=self.merchant_headers).json()
        self.assertEqual(listed["total"], 1)
        row, = listed["items"]
        self.assertEqual(row["order_id"], order_id)
        self.assertEqual(row["unmatched_items"], 1)
        url = f"{self.trade_admin}/orders/{row['id']}"
        response = self.client.get(url, headers=self.admin_headers)
        detail = response.json()
        self.assertNotIn("buyer-private-openid", response.text)
        self.assertNotIn("private address", response.text)
        self.assertEqual(detail["items"][0]["local_product_id"], str(first))
        self.assertEqual(detail["items"][0]["refunded_quantity"], 1)
        self.assertEqual(detail["items"][1]["title"], "未绑定时蔬")
        self.assertIsNone(detail["items"][1]["local_product_id"])
        self.assertEqual(detail["confirmed_refund_cents"], 1000)
        self.assertEqual(detail["refund_count"], 2)
        self.assertEqual({item["local_product_id"] for item in detail["refunds"]}, {str(first)})
        self.assertEqual(self.client.get(url, headers=self.merchant_headers).status_code, 401)
        self.assertEqual(self.client.get(f"{self.trade_prefix}/orders/{row['id']}", headers=self.foreign_merchant).status_code, 404)
        result = self.client.get(self.trade_prefix + "/records/orders", headers=self.foreign_merchant)
        self.assertEqual(result.json()["total"], 0)
        self.assertEqual(self.client.post(self.sync_url, headers=self.foreign_merchant, json={"kind": "orders"}).status_code, 404)

        self.trade_orders[order_id]["update_time"] -= 1
        self.trade_orders[order_id]["status"] = 10
        bounds = {"start_at": (self.trade_now - timedelta(days=2)).isoformat(),
                  "end_at": (self.trade_now - timedelta(seconds=5)).isoformat()}
        first_run = self.sync_trade("orders", **bounds)
        self.assertEqual(first_run["phase"], "pending")
        self.assertEqual(self.sync_trade("orders")["phase"], "idle")
        self.assertEqual(self.sync_trade("refunds", **bounds)["phase"], "pending")
        self.assertEqual(self.sync_trade("refunds")["phase"], "idle")
        reread = self.client.get(url, headers=self.admin_headers).json()
        self.assertEqual(reread["id"], detail["id"])
        self.assertEqual(reread["status"], 100)
        self.assertEqual(reread["refund_count"], 2)
        self.assertEqual(reread["confirmed_refund_cents"], 1000)
        with SessionLocal() as db:
            orders = db.query(WechatShopOrder).filter_by(store_id=self.stores[0]).all()
            self.assertEqual(len(orders), 1)
            self.assertEqual(db.query(WechatShopRefund).filter_by(store_id=self.stores[0]).count(), 2)

    def test_shop_trade_resumes_saved_page_and_only_advances_complete_incremental_windows(self):
        self.mock_shop_trade()
        identifiers = [str(90071992547409970 + offset) for offset in range(10)]
        for identifier in identifiers:
            self.add_shop_order(identifier)
        self.trade_page = {None: (identifiers[:9], "b64:page+2/="), "b64:page+2/=": (identifiers[-2:], None)}
        initial = self.sync_trade("orders")
        self.assertEqual(initial["phase"], "pending")
        self.assertEqual(initial["processed"], 8)
        self.assertIsNone(initial["checkpoint"])
        self.trade_error = lambda path, body: {"errcode": -1} if path.endswith("/order/get") else None
        failed = self.sync_trade("orders")
        self.assertEqual(failed["phase"], "failed")
        self.assertEqual(failed["error"], "provider_unavailable")
        self.assertIsNone(failed["checkpoint"])
        [reported] = [row for row in self.client.get(self.trade_admin + "/stores", headers=self.admin_headers).json()
                      if row["id"] == str(self.stores[0])]
        self.assertEqual(reported["sync"]["orders"]["phase"], "failed")
        self.trade_error = None
        resumed = self.sync_trade("orders")
        self.assertEqual(resumed["processed"], 9)
        self.assertEqual(resumed["phase"], "pending")
        completed = self.sync_trade("orders")
        self.assertEqual(completed["phase"], "idle")
        self.assertEqual(completed["processed"], 11)
        checkpoint = self.trade_now - timedelta(minutes=2)
        self.assertEqual(completed["checkpoint"], checkpoint.isoformat())
        result = self.client.get(self.trade_prefix + "/records/orders", headers=self.merchant_headers)
        self.assertEqual(result.json()["total"], 10)
        list_requests = [body for path, body in self.shop_requests if path.endswith("/order/list/get")]
        self.assertEqual(len(list_requests), 2)
        self.assertEqual(list_requests[1]["next_key"], "b64:page+2/=")
        self.assertEqual(list_requests[0]["update_time_range"], list_requests[1]["update_time_range"])
        self.trade_now += timedelta(minutes=10)
        self.trade_page = {None: ([], None)}
        self.sync_trade("orders")
        self.assertEqual(self.shop_requests[-1][1]["update_time_range"]["start_time"],
                         int((checkpoint - timedelta(minutes=5)).timestamp()))

    def test_shop_trade_never_writes_batch_that_lost_connection(self):
        self.mock_shop_trade()
        order_id = "90071992547409989"
        self.add_shop_order(order_id)
        started, finished = Event(), Event()

        def wait_for_disconnect(path, payload):
            if path.endswith("/order/get"):
                started.set()
                self.assertTrue(finished.wait(5))

        self.trade_error = wait_for_disconnect
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(self.sync_trade, "orders")
            try:
                self.assertTrue(started.wait(5))
                self.assertEqual(self.client.post(self.sync_url, json={"kind": "orders"},
                                                  headers=self.merchant_headers).status_code, 409)
                result = self.client.delete(self.shop_url, headers=self.merchant_headers)
                self.assertEqual(result.json()["status"], "not_connected")
            finally:
                finished.set()
            stopped = pending.result()
        self.assertEqual(stopped["phase"], "failed")
        self.assertEqual(stopped["error"], "connection_changed")
        self.assertIsNone(stopped["checkpoint"])
        self.assertEqual(self.client.get(self.trade_prefix + "/records/orders", headers=self.merchant_headers).json()["total"], 0)

    def test_shop_live_attribution_requires_verified_exact_source_and_totals_confirmed_refunds(self):
        self.mock_shop_trade()
        finder = "sphQingheFixture"
        live_a, live_b = "export/first-broadcast-123", "export/second-broadcast-456"
        channels = {"finder_id": finder, "feed_id": "public-feed", "nonce_id": "public-nonce"}
        session_a = self.start_session(self.session_body(wechat_channels=channels))
        self.assertEqual(self.action(session_a, "end").status_code, 200)
        session_b = self.start_session(self.session_body(wechat_channels=channels))
        a_url, b_url = (f"{self.session_url}/{sid}/wechat-shop-attribution" for sid in (session_a, session_b))

        ids = [str(90071992547410100 + offset) for offset in range(7)]
        for identifier in ids:
            self.add_shop_order(identifier)
        for index, scene, account, live_id in (
            (0, 2, finder, live_a), (1, 2, finder, live_b), (2, 2, finder, None),
            (3, 3, finder, live_a), (4, 2, "sphOtherFixture", live_a), (5, 2, finder, live_b),
        ):
            self.trade_orders[ids[index]]["order_detail"]["ext_info"] = {
                "order_scene": scene, "finder_id": account, "live_id": live_id, "customer_notes": "private note",
            }
        for index in (0, 1):
            self.trade_orders[ids[index]]["order_detail"]["pay_info"]["transaction_id"] = f"cash-proof-{index}"
        self.trade_orders[ids[5]]["order_detail"]["pay_info"]["payment_method"] = 2

        for offset, status, amount in (
            (0, "MERCHANT_REFUND_SUCCESS", 200), (1, "MERCHANT_RETURN_SUCCESS", 350), (2, "MERCHANT_PROCESSING", 900),
        ):
            refund_id = str(90071992547410200 + offset)
            self.trade_refunds[refund_id] = {
                "after_sale_order_id": refund_id, "order_id": ids[0], "status": status, "type": "RETURN",
                "create_time": self.trade_time, "update_time": self.trade_time,
                "product_info": {"product_id": self.shop_product_id, "sku_id": self.shop_sku_id, "count": 1},
                "refund_info": {"amount": amount},
            }

        def compass(path, body):
            if path == "/channels/ec/compass/shop/live/list/get":
                self.assertEqual(body, {"ds": "20261121", "finder_id": finder})
                return {"errcode": 0, "live_list": [
                    {"live_id": live_a, "live_title": "第一场直播", "live_time": str(self.trade_time - 60)},
                    {"live_id": live_b, "live_title": "第二场直播", "live_time": str(self.trade_time)},
                ]}

        self.trade_error = compass
        self.assertEqual(self.sync_trade("orders")["phase"], "idle")
        self.assertEqual(self.sync_trade("refunds")["phase"], "idle")
        listed = self.client.get(self.trade_prefix + "/records/orders", headers=self.merchant_headers).json()
        self.assertEqual({row["attribution"]["status"] for row in listed["items"]}, {"other_channel", "pending"})
        with SessionLocal.begin() as db:
            foreign_snapshot = normalize_order(self.trade_orders[ids[0]])
            db.add(WechatShopOrder(store_id=self.stores[1], shop_appid=self.shop_appid, unmatched_items=1, **foreign_snapshot))
            db.add(WechatShopRefund(
                store_id=self.stores[0], shop_appid="wxabcdabcdabcdabcd", refund_id="90071992547410299",
                order_id=ids[0], status="MERCHANT_REFUND_SUCCESS", amount_cents=9000,
                wechat_created_at=self.trade_now, wechat_updated_at=self.trade_now,
            ))
        self.assertEqual(self.client.get(a_url + "/candidates", params={"day": "2026-11-21"},
                                         headers=self.foreign_merchant).status_code, 404)
        returned = self.client.get(a_url + "/candidates", params={"day": "2026-11-21"}, headers=self.merchant_headers)
        self.assertEqual([item["live_id"] for item in returned.json()["items"]], [live_a, live_b])

        def save(url, body):
            return self.client.put(url, headers=self.merchant_headers, json=body)

        self.assertEqual(save(a_url, {"day": "2026-11-21", "live_id": "public-feed"}).status_code, 422)
        bound = save(a_url, {"day": "2026-11-21", "live_id": live_a})
        self.assertEqual(bound.status_code, 200, bound.text)
        self.assertEqual(bound.json()["shop_metrics"], {"orders": 1, "paid_orders": 1, "gross_cents": 4000, "refund_cents": 550})
        self.assertEqual(save(b_url, {"day": "2026-11-21", "live_id": live_a}).status_code, 409)
        self.assertEqual(save(b_url, {"order_id": ids[3], "live_id": live_a}).status_code, 422)
        self.assertEqual(save(b_url, {"order_id": ids[4], "live_id": live_a}).status_code, 422)
        second = save(b_url, {"order_id": ids[1], "live_id": live_b})
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual(second.json()["wechat_shop_attribution"]["evidence_order_id"], ids[1])
        self.assertEqual(second.json()["shop_metrics"], {"orders": 2, "paid_orders": 1, "gross_cents": 4000, "refund_cents": 0})
        self.assertEqual(second.json()["metrics"]["orders"], 0)
        self.assertEqual(self.client.get(f"{self.public_url}/{session_b}").status_code, 404)

        params = {"live_session_id": session_a}
        scoped = self.client.get(self.trade_admin + "/records/orders", params=params, headers=self.admin_headers).json()
        self.assertEqual(scoped["live_filter"]["id"], session_a)
        [record] = scoped["items"]
        self.assertEqual(record["order_id"], ids[0])
        self.assertEqual(record["attribution"]["session_id"], session_a)
        detail = self.client.get(f"{self.trade_admin}/orders/{record['id']}", headers=self.admin_headers)
        self.assertEqual(detail.json()["attribution"]["live_id"], live_a)
        self.assertNotIn("private note", detail.text)
        refunds = self.client.get(self.trade_admin + "/records/refunds", params=params, headers=self.admin_headers).json()
        self.assertEqual(refunds["total"], 3)
        self.assertTrue(all(row["attribution"]["session_id"] == session_a for row in refunds["items"]))
        self.assertEqual(self.client.get(self.trade_prefix + "/records/orders", params=params,
                                         headers=self.foreign_merchant).status_code, 404)

        pending = self.client.get(self.trade_admin + "/records/orders", params={"attribution": "pending"},
                                  headers=self.admin_headers).json()
        self.assertTrue({ids[2], ids[4], ids[6]} <= {record["order_id"] for record in pending["items"]})
        self.assertNotIn(ids[3], {record["order_id"] for record in pending["items"]})
        cleared = self.client.delete(a_url, headers=self.merchant_headers).json()
        self.assertEqual(cleared["shop_metrics"]["orders"], 0)
        self.assertEqual(self.client.get(self.trade_admin + "/records/orders", params=params,
                                         headers=self.admin_headers).json()["total"], 0)

    def test_live_shop_report_reconciles_cross_day_funds_and_excludes_ambiguous_amounts(self):
        self.mock_shop_trade()
        session = self.start_session()
        shop_id = self.shop_appid
        finder, live = "sphReportFixture", "export/report-broadcast"
        ids = ("190300000000092201", "190300000000092202", "190300000000092203", "190300000000092204")
        today = self.trade_now.astimezone(SHANGHAI).replace(hour=0, minute=0, second=0)
        first = today - timedelta(days=3)
        second = first + timedelta(days=1)

        def order_snapshot(external, amount, *, paid=True, in_scene=True):
            self.add_shop_order(external)
            raw = self.trade_orders[external]
            raw["order_detail"]["price_info"]["order_price"] = amount
            raw["order_detail"]["pay_info"] = ({"pay_time": int(first.timestamp()) - 600, "transaction_id": "private-tx-" + external}
                                                        if paid else {})
            raw["order_detail"]["ext_info"] = {"order_scene": 2, "finder_id": finder, "live_id": live if in_scene else "export/other"}
            raw["create_time"] = int(first.timestamp()) - 700
            return normalize_order(raw)

        def funds(flow_id, kind, direction, cents, day):
            return {"id": flow_id, "kind": kind, "direction": direction, "cents": cents,
                    "booked_at": (day + timedelta(hours=5)).isoformat(), "refund_ids": []}

        with SessionLocal.begin() as db:
            rows = [
                WechatShopOrder(store_id=self.stores[0], shop_appid=shop_id, unmatched_items=0, **snapshot)
                for snapshot in (order_snapshot(ids[0], 19800), order_snapshot(ids[1], 5000),
                                 order_snapshot(ids[2], 1200, paid=False), order_snapshot(ids[3], 9600, in_scene=False))
            ]
            # A same-number order under another AppID must never enter this report.
            rows.append(WechatShopOrder(store_id=self.stores[0], shop_appid="wxabcdabcdabcdabcd", unmatched_items=0,
                                        **order_snapshot(ids[0], 900000)))
            db.add_all(rows)
            main_scene = db.get(LiveSession, UUID(session))
            main_scene.started_at = first
            next_scene = LiveSession(store_id=self.stores[0], title="=1+1", status="ended", started_at=second,
                                     ended_at=second + timedelta(hours=1))
            other_user = User(nickname="场次对比隔壁农场")
            db.add(other_user)
            db.flush()
            other_merchant = Merchant(owner_user_id=other_user.id, business_name="场次对比隔壁农场", status="approved",
                                      qualification_status="approved")
            db.add(other_merchant)
            db.flush()
            other_store = Store(name="场次对比隔壁农场", slug=f"report-test-{uuid4().hex}", merchant_id=other_merchant.id)
            db.add(other_store)
            db.flush()
            other_token, _ = create_access_token(other_user.id, other_merchant.id)
            other_headers = {"Authorization": f"Bearer {other_token}"}
            foreign_scene = LiveSession(store_id=other_store.id, title="隔壁农场的直播", status="ended", started_at=second)
            db.add_all([next_scene, foreign_scene])
            db.flush()
            second_session = str(next_scene.id)
            foreign_session = str(foreign_scene.id)
            db.add_all([
                WechatShopLiveBinding(session_id=next_scene.id, store_id=self.stores[0], shop_appid=shop_id,
                                      finder_id=finder, live_id="export/other", verified_at=self.trade_now),
                WechatShopLiveBinding(session_id=foreign_scene.id, store_id=other_store.id, shop_appid=shop_id,
                                      finder_id=finder, live_id=live, verified_at=self.trade_now),
            ])
            db.add(WechatShopLiveBinding(session_id=UUID(session), store_id=self.stores[0], shop_appid=shop_id,
                                         finder_id=finder, live_id=live, verified_at=self.trade_now))
            db.flush()
            for index, (amount, status, appid) in enumerate((
                (2500, "MERCHANT_REFUND_SUCCESS", shop_id), (1000, "MERCHANT_RETURN_SUCCESS", shop_id),
                (600, "MERCHANT_PROCESSING", shop_id), (9000, "MERCHANT_REFUND_SUCCESS", "wxabcdabcdabcdabcd"),
            )):
                db.add(WechatShopRefund(store_id=self.stores[0], shop_appid=appid, order_id=ids[0], refund_id=f"8100{index}",
                                        status=status, amount_cents=amount, wechat_created_at=first, wechat_updated_at=second))
            order_evidence = {
                "order_revision": rows[0].wechat_updated_at.isoformat(), "refund_revision": second.isoformat(), "refund_count": 3,
                "flows": [funds("501", 1, 1, 19900, first), funds("502", 11, 2, 998, first), funds("503", 10, 2, 1200, first),
                          funds("504", 10, 1, 300, second), funds("505", 3, 2, 3500, second), funds("506", 1, 1, 700, first),
                          funds("507", 1, 1, 9000, first), funds("510", 1, 1, 123, second)],
            }
            db.add(WechatShopSettlement(order_snapshot_id=rows[0].id, checked_at=self.trade_now,
                                        status="amount_mismatch", settlement_day=first.date(), evidence=order_evidence))
            db.add(WechatShopSettlement(order_snapshot_id=rows[1].id, checked_at=self.trade_now, status="pending_settlement",
                                        evidence={"order_revision": rows[1].wechat_updated_at.isoformat(), "refund_count": 0,
                                                  "flows": [funds("510", 1, 1, 123, second)]}))
            period = WechatShopPeriod(store_id=self.stores[0], shop_appid=shop_id, day=first.date(), published_generation=1,
                                      generation=2, published_at=self.trade_now)
            foreign_period = WechatShopPeriod(store_id=self.stores[0], shop_appid="wxabcdabcdabcdabcd", day=first.date(),
                                              published_generation=1, published_at=self.trade_now)
            db.add_all([period, foreign_period])
            db.flush()

            def add_flow(key, kind, direction, cents, order, *, refs=None, outcome="matched", version=1, ledger=period):
                db.add(WechatShopPeriodFlow(
                    period_id=ledger.id, generation=version, flow_id=key, kind=kind, direction=direction, cents=cents,
                    booked_at=first + timedelta(hours=5), order_refs=refs if refs is not None else [order.order_id], refund_refs=[],
                    resolved_order=order.order_id if order else None, order_snapshot_id=order.id if order else None,
                    imported_at=self.trade_now, outcome=outcome, dirty=False,
                ))

            add_flow("501", 1, 1, 19800, rows[0])
            add_flow("503", 10, 2, 1200, rows[0])
            add_flow("506", 1, 1, 700, None, refs=list(ids[:2]), outcome="unassigned")
            add_flow("507", 1, 1, 9000, rows[3])
            add_flow("508", 11, 2, 400, rows[0])
            add_flow("501", 1, 1, 999000, rows[0], version=2)
            add_flow("501", 1, 1, 900000, rows[-1], ledger=foreign_period)
            db.add(WechatShopPeriodCase(period_id=period.id, flow_id="506", status="unhandled", outcome="unassigned",
                                        revision=1, evidence_hash="0" * 64, updated_at=self.trade_now))
            period_key = str(period.id)

        merchant = f"{self.session_url}/{session}/wechat-shop-report"
        platform = f"{self.report_url}/{session}/wechat-shop-report"

        def read(url, headers, **params):
            result = self.client.get(url, headers=headers, params=params)
            self.assertEqual(result.status_code, 200, result.text)
            self.assertNotIn("private-tx", result.text)
            return result.json()

        self.assertEqual(self.client.get(merchant, headers=self.foreign_merchant).status_code, 404)
        self.assertEqual(self.client.get(platform, headers=self.merchant_headers).status_code, 401)
        self.assertEqual(self.client.get(f"{self.public_url}/{session}/wechat-shop-report").status_code, 404)

        report = read(merchant, self.merchant_headers, tab="orders", order_filter="paid")
        self.assertEqual(report["total"], 2)
        self.assertEqual(sum(row["order_amount_cents"] for row in report["items"]), 24800)
        summary = report["summary"]
        self.assertEqual((summary["orders"], summary["paid_orders"], summary["refunds"], summary["refund_cents"]), (3, 2, 2, 3500))
        self.assertEqual((summary["paid_cents"], summary["waiting"], summary["open_order_reviews"]), (24800, 1, 1))
        self.assertEqual((summary["booked_flows"], summary["unassigned_flows"], summary["open_fund_reviews"]), (5, 4, 1))
        refunds = read(platform, self.admin_headers, tab="refunds")
        self.assertEqual({row["amount_cents"] for row in refunds["items"]}, {1000, 2500})
        funds_result = read(platform, self.admin_headers, tab="funds", limit=2)
        self.assertEqual(funds_result["total"], 5)
        flows = read(platform, self.admin_headers, tab="funds")["items"]
        expected = {(1, 1): 19800, (3, 2): 3500, (10, 2): 1200, (10, 1): 300, (11, 2): 400}
        self.assertEqual({(item["kind"], item["direction"]): item["cents"] for item in summary["funds"]}, expected)
        self.assertEqual({(item["kind"], item["direction"]): item["cents"] for item in flows}, expected)
        receipt = read(platform, self.admin_headers, tab="funds", kind=1, direction=1)["items"][0]
        self.assertEqual((receipt["source"], receipt["period_id"]), ("statement", period_key))
        self.assertEqual({row["booked_day"] for row in flows}, {first.date().isoformat(), second.date().isoformat()})
        excluded = {row["flow_id"]: row["issue"] for row in read(platform, self.admin_headers, tab="unassigned")["items"]}
        self.assertEqual(excluded, {"502": "statement_missing", "506": "unassigned", "507": "unassigned", "510": "ambiguous_flow"})

        comparison = "/api/v1/merchant/live/shop-comparison"
        admin_comparison = "/api/v1/platform/live/shop-comparison"
        window = {"start_day": first.date().isoformat(), "end_day": second.date().isoformat()}
        peer = read(comparison, self.merchant_headers, **window)
        self.assertEqual(peer["total"], 2)
        peer_rows = {row["session_id"]: row for row in peer["items"]}
        self.assertEqual(list(peer_rows), [second_session, session])
        self.assertEqual(peer_rows[session]["summary"], summary)
        self.assertEqual(peer_rows[session]["refund_rate"], 0.1411)
        self.assertEqual(peer_rows[session]["promoter_net_cents"], 900)
        self.assertEqual(peer_rows[second_session]["receipt_cents"], 9000)
        self.assertEqual(read(admin_comparison, self.admin_headers, **window)["total"], 3)
        admin_filtered = read(admin_comparison, self.admin_headers, store_id=str(self.stores[0]), **window)
        self.assertEqual([row["session_id"] for row in admin_filtered["items"]], [second_session, session])
        only_first = read(comparison, self.merchant_headers, end_day=first.date().isoformat())
        self.assertEqual([row["session_id"] for row in only_first["items"]], [session])
        self.assertEqual([row["session_id"] for row in read(comparison, other_headers, **window)["items"]], [foreign_session])
        self.assertEqual(self.client.get(comparison, headers=self.merchant_headers,
                                         params={"start_day": second.date().isoformat(), "end_day": first.date().isoformat()}).status_code, 422)
        self.assertEqual(self.client.get(comparison + "/export").status_code, 401)

        export = self.client.get(comparison + "/export", headers=self.merchant_headers, params={**window, "limit": 1})
        self.assertEqual(export.status_code, 200, export.text[:200] if export.status_code != 200 else "")
        self.assertEqual(export.headers["content-type"], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        self.assertEqual(export.headers["cache-control"], "no-store")

        def read_sheet(workbook, index):
            ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
            root = ElementTree.fromstring(workbook.read(f"xl/worksheets/sheet{index}.xml"))
            self.assertIsNone(root.find(".//m:f", ns))
            table = []
            for row in root.findall(".//m:sheetData/m:row", ns):
                cells = {}
                for cell in row.findall("m:c", ns):
                    address = cell.attrib["r"]
                    column = address.rstrip("0123456789")
                    text = cell.findtext("m:is/m:t", namespaces=ns)
                    value = cell.findtext("m:v", namespaces=ns)
                    cells[column] = text if text is not None else Decimal(value) if value is not None else None
                table.append(cells)
            header = next(index for index, cells in enumerate(table) if cells.get("A") == "场次编号")
            return [{label: row.get(col) for col, label in table[header].items()} for row in table[header + 1:]]

        with ZipFile(BytesIO(export.content)) as workbook:
            self.assertIn("资金流水", workbook.read("xl/workbook.xml").decode())
            stats, trade, booked = [read_sheet(workbook, idx) for idx in range(1, 4)]
        self.assertEqual([row["场次编号"] for row in stats], [second_session, session])
        self.assertEqual(stats[0]["直播场次"], "=1+1")
        self.assertNotIn(foreign_session, {row["场次编号"] for row in trade + booked})
        settlements = [row for row in booked if row["场次编号"] == session and row["计入场次汇总"] == "是"]
        included_orders = [row for row in trade if row["场次编号"] == session]
        self.assertEqual(sum(row["实付成交额（元）"] or 0 for row in included_orders), stats[1]["实付成交额（元）"])
        self.assertEqual(sum(row["成功退款（元）"] or 0 for row in included_orders), stats[1]["成功退款（元）"])
        self.assertEqual(stats[1]["退款率"], Decimal("0.1411"))
        self.assertIn(ids[0], {row["微信小店订单号"] for row in included_orders})
        self.assertEqual(sum((row["收入（元）"] or 0) - (row["支出（元）"] or 0) for row in settlements
                             if row["资金类型"] == "订单收入"), stats[1]["订单实收净额（元）"])
        self.assertEqual(sum((row["支出（元）"] or 0) - (row["收入（元）"] or 0) for row in settlements
                             if row["资金类型"] == "达人佣金"), stats[1]["达人佣金净支出（元）"])
        self.assertEqual(sum(row["资金流水号"] == "501" for row in settlements), 1)
        self.assertEqual(len({row["记账日"] for row in settlements}), 2)
        self.assertIn("506", {row["资金流水号"] for row in booked if row["计入场次汇总"] == "否"})

    def test_live_product_review_scopes_sku_refunds_and_exports_auditable_rows(self):
        self.mock_shop_trade()
        first = self.trade_now.astimezone(SHANGHAI).replace(hour=23, minute=50, second=0, microsecond=0) - timedelta(days=10)
        second = first + timedelta(minutes=20)
        appid, old_appid = self.shop_appid, "wxabcdabcdabcdabcd"
        product, other, sku_a, sku_b = "190300000000002001", "190300000000002002", "190300000000003001", "190300000000003002"
        order_id = "190300000000090001"

        def item(product_id, sku_id, count):
            return {"product_id": product_id, "sku_id": sku_id, "quantity": count, "title": "=商品标题" if product_id == product else "土豆",
                    "sku_label": "小篮" if sku_id == sku_a else "大篮" if sku_id == sku_b else "", "refunded_quantity": 99}

        with SessionLocal.begin() as db:
            shows = [LiveSession(store_id=self.stores[0], title=title, started_at=started, status="ended")
                     for title, started in (("夜场", first), ("次日场", second), ("历史小店场", first), ("尚未关联", first))]
            db.add_all(shows)
            db.flush()
            first_id, second_id, old_id, unbound_id = [str(show.id) for show in shows]
            sources = [(shows[0], appid, "export/product-first"), (shows[1], appid, "export/product-next"),
                       (shows[2], old_appid, "export/product-first")]
            for show, connection, live_id in sources:
                db.add(WechatShopLiveBinding(session_id=show.id, store_id=show.store_id, shop_appid=connection,
                                             finder_id="sphProductReview", live_id=live_id, verified_at=self.trade_now))

            def order(external, items, *, connection=appid, live="export/product-first", paid=True, scene=2):
                db.add(WechatShopOrder(store_id=self.stores[0], shop_appid=connection, order_id=external, status=20,
                                       source_scene=scene, source_finder_id="sphProductReview", source_live_id=live,
                                       wechat_created_at=first, wechat_updated_at=second, paid_at=first if paid else None,
                                       order_amount_cents=19900, cash_paid=paid, items=items, unmatched_items=0))

            order(order_id, [item(product, sku_a, 1), item(product, sku_a, 2), item(product, sku_b, 2), item(other, None, 1)])
            order("190300000000090002", [item(product, sku_a, 5)], live="export/product-next")
            order("190300000000090003", [item(product, sku_a, 80)], paid=False)
            order("190300000000090004", [item(product, sku_a, 90)], scene=3)
            order(order_id, [item(product, sku_a, 50)], connection=old_appid)

            for index, (key, sku, quantity, amount, status, connection) in enumerate((
                (product, sku_a, 1, 600, "MERCHANT_RETURN_SUCCESS", appid),
                (product, sku_a, None, 100, "MERCHANT_REFUND_SUCCESS", appid),
                (product, sku_b, 1, None, "MERCHANT_REFUND_SUCCESS", appid),
                (product, None, 1, 250, "MERCHANT_REFUND_SUCCESS", appid),
                (product, "MISMATCH", 1, 300, "MERCHANT_REFUND_SUCCESS", appid),
                (None, None, None, 125, "MERCHANT_REFUND_SUCCESS", appid),
                ("NONMATCH", sku_a, 1, None, "MERCHANT_REFUND_SUCCESS", appid),
                (product, sku_b, 1, 500, "MERCHANT_PROCESSING", appid),
                (product, sku_a, 1, 800, "MERCHANT_REFUND_SUCCESS", old_appid),
            )):
                db.add(WechatShopRefund(store_id=self.stores[0], shop_appid=connection, order_id=order_id,
                                        refund_id=f"19031000000000000{index}", status=status, amount_cents=amount,
                                        product_id=key, sku_id=sku, quantity=quantity,
                                        wechat_created_at=first, wechat_updated_at=second))

        base = "/api/v1/merchant/live/shop-products"
        admin = "/api/v1/platform/live/shop-products"
        selection = {"product_id": product, "product_store_id": str(self.stores[0]), "shop_appid": appid}
        scope = {"start_day": first.date().isoformat(), "end_day": second.date().isoformat()}

        def read(path=base, headers=self.merchant_headers, **params):
            response = self.client.get(path, headers=headers, params=params)
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()

        first_report = read(session_id=first_id)
        self.assertEqual(first_report["total"], 2)
        row = first_report["items"][0]
        self.assertEqual((row["product_id"], row["paid_quantity"], row["paid_orders"], row["refunds"]), (product, 5, 1, 5))
        self.assertEqual((row["refund_quantity"], row["refund_cents"], row["unknown_refund_quantity"], row["unknown_refund_cents"]),
                         (4, 1250, 1, 1))
        self.assertEqual(first_report["quality"], {"unassigned_refunds": 2, "unassigned_unknown_cents": 1,
                                                  "unassigned_refund_cents": 125, "product_only_refunds": 2})
        sku_report = read(session_id=first_id, level="sku")
        skus = {row["sku_id"]: row for row in sku_report["items"]}
        self.assertEqual((skus[sku_a]["paid_quantity"], skus[sku_a]["refunds"], skus[sku_a]["refund_cents"]), (3, 2, 700))
        self.assertIsNone(skus[sku_b]["refund_cents"])
        self.assertEqual(skus[None]["paid_quantity"], 1)
        self.assertEqual(read(session_id=first_id, view="orders", level="sku", sku_id="", **{
            **selection, "product_id": other,
        })["items"][0]["quantity"], 1)
        refunds = read(session_id=first_id, view="refunds", **selection)["items"]
        self.assertEqual([row["attribution"] for row in refunds].count("product"), 2)
        self.assertEqual(sum(row["amount_cents"] or 0 for row in refunds), 1250)
        self.assertEqual(read(session_id=first_id, view="refunds", level="sku", sku_id=sku_a, **selection)["total"], 2)
        self.assertEqual(read(session_id=first_id, view="unassigned")["total"], 2)

        grouped = read(**scope)
        app_rows = {item["shop_appid"]: item for item in grouped["items"] if item["product_id"] == product}
        self.assertEqual((app_rows[appid]["paid_quantity"], app_rows[appid]["paid_orders"], app_rows[appid]["session_count"]), (10, 2, 2))
        self.assertEqual(app_rows[old_appid]["paid_quantity"], 50)
        per_show = read(view="sessions", **selection, **scope)["items"]
        self.assertEqual([(row["session_id"], row["paid_quantity"]) for row in per_show], [(second_id, 5), (first_id, 5)])
        self.assertEqual(read(start_day=second.date().isoformat(), end_day=second.date().isoformat())["total"], 1)
        self.assertEqual(read(admin, self.admin_headers, session_id=first_id), first_report)
        self.assertEqual(self.client.get(admin, headers=self.merchant_headers).status_code, 401)
        self.assertEqual(self.client.get(base, headers=self.foreign_merchant, params={"session_id": first_id}).status_code, 404)
        self.assertEqual(self.client.get(base, headers=self.merchant_headers, params={"session_id": unbound_id}).status_code, 409)
        self.assertEqual(self.client.get(base, headers=self.merchant_headers, params={"view": "refunds"}).status_code, 422)

        export = self.client.get(base + "/export", headers=self.merchant_headers, params={"session_id": first_id})
        self.assertEqual(export.status_code, 200, export.text[:300] if export.status_code != 200 else "")
        self.assertEqual(export.headers["cache-control"], "no-store")
        ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        with ZipFile(BytesIO(export.content)) as book:
            workbook = ElementTree.fromstring(book.read("xl/workbook.xml"))
            self.assertEqual([node.get("name") for node in workbook.findall("m:sheets/m:sheet", ns)],
                             ["场次商品", "场次 SKU", "订单商品与售后"])
            sales, sku_sheet, orders_sheet = [ElementTree.fromstring(book.read(f"xl/worksheets/sheet{i}.xml")) for i in (1, 2, 3)]
            self.assertIsNone(sales.find(".//m:f", ns))
            self.assertIn("=商品标题", "".join(sales.itertext()))
            self.assertIn("12.5", "".join(sales.itertext()))
            self.assertIn(sku_a, "".join(sku_sheet.itertext()))
            self.assertIn(order_id, "".join(orders_sheet.itertext()))
            self.assertIn("留在订单层", "".join(orders_sheet.itertext()))
            self.assertNotIn(second_id, "".join(orders_sheet.itertext()))
            self.assertNotIn(old_id, "".join(orders_sheet.itertext()))

    def test_shop_settlement_tracks_published_flows_and_scopes_evidence(self):
        self.mock_shop_trade()
        order_id, refund_id = "90071992547410501", "90071992547410502"
        payment_id = "not-returned-shop-payment-0001"
        self.add_shop_order(order_id)
        self.add_shop_order("90071992547410503")
        local_day = self.trade_now.astimezone(SHANGHAI).date()
        settled = datetime.combine(local_day - timedelta(days=1), datetime.min.time(), tzinfo=SHANGHAI)
        paid = int((settled - timedelta(hours=2)).timestamp())
        order = self.trade_orders[order_id]
        order["create_time"] = paid - 30
        order["order_detail"]["pay_info"] = {"pay_time": paid, "transaction_id": payment_id}
        finder, remote_live = "sphSettlementFixture", "export/settlement-live"
        order["order_detail"]["ext_info"] = {"order_scene": 2, "finder_id": finder, "live_id": remote_live}
        for external_id, status, amount in ((refund_id, "MERCHANT_REFUND_SUCCESS", 600),
                                            ("90071992547410504", "MERCHANT_PROCESSING", 400)):
            self.trade_refunds[external_id] = {
                "after_sale_order_id": external_id, "order_id": order_id, "status": status,
                "create_time": int(settled.timestamp()), "update_time": int(settled.timestamp()),
                "refund_info": {"amount": amount},
            }
        self.sync_trade("orders")
        self.sync_trade("refunds")
        session_id = self.start_session()
        with SessionLocal.begin() as db:
            db.add(WechatShopLiveBinding(session_id=UUID(session_id), store_id=self.stores[0], shop_appid=self.shop_appid,
                                         finder_id=finder, live_id=remote_live, verified_at=self.trade_now))
            db.add(WechatShopRefund(
                store_id=self.stores[0], shop_appid="wxabcdabcdabcdabcd", order_id=order_id, refund_id="41000",
                status="MERCHANT_REFUND_SUCCESS", amount_cents=9900, wechat_created_at=self.trade_now,
                wechat_updated_at=self.trade_now,
            ))
        terms = {
            "order_id": int(order_id), "order_settle_state": 60, "mch_settle_time": int(settled.timestamp()),
            "mch_received_amount": 4000, "mch_settle_amount": 3070, "buyer_paid_amount": 4000,
            "buyer_refund_amount": 600, "refund_before_settlement": 0,
            "post_settlement_expense": {"buyer_refund_amount": 600, "promoter_refund_amount": 30},
            "original_platform_commission_amount": 120, "platform_commission_amount": 100,
            "platform_commission_settle_state": 60, "promoter_commission_amount": 200,
            "promoter_commission_settle_state": 60, "supplier_commission_amount": 40,
            "supplier_commission_settle_state": 60,
        }
        rows = {}
        for index, kind, direction, amount in (
            (1, 1, 1, 4000), (2, 3, 2, 650), (3, 3, 1, 50), (4, 10, 2, 200), (5, 10, 1, 30),
            (6, 11, 2, 100), (7, 12, 2, 60), (8, 12, 1, 20),
        ):
            rows[str(index)] = {"flow_id": str(index), "funds_type": kind, "flow_type": direction, "amount": amount,
                                "bookkeeping_time": settled.isoformat(), "balance": 9999, "remark": "private fund note",
                                "related_info_list": [{"related_type": 2, "aftersale_id": refund_id} if kind == 3 else
                                                      {"related_type": 1, "order_id": order_id}]}
        group = {**rows["1"], "flow_id": "9", "related_info_list": [
            {"related_type": 7, "group_present_sub_order_id_list": f"{order_id},9999999999999999"},
        ]}
        include_unassigned = False
        fail_provider = False
        has_order_flow = True

        def fund_api(path, body):
            if path.endswith("/listorderflow"):
                self.assertEqual(body["order_id"], order_id)
                self.assertEqual(body["order_settle_state"], 0)
                self.assertTrue(body["pagination_info"]["use_page_ctx"])
                return {"data_list": [terms] if has_order_flow else [], "page_ctx": ""}  # Official example omits errcode.
            if path.endswith("/getfundsflowlist"):
                self.assertEqual(body["transaction_id"], payment_id)
                self.assertLessEqual(body["start_time"], paid)
                if body["end_time"] < int(settled.timestamp()):
                    return {"errcode": 0, "flow_ids": [], "has_more": False}
                if body["page"] == 1:
                    return {"errcode": 0, "flow_ids": ["1", "2", "3", "4"], "has_more": True, "next_key": "next"}
                self.assertEqual(body["next_key"], "next")
                return {"errcode": 0, "flow_ids": ["4", "5", "6", "7", "8"] + (["9", "10"] if include_unassigned else []),
                        "has_more": False}
            if path.endswith("/getfundsflowdetail"):
                if fail_provider:
                    return {"errcode": 48001, "errmsg": "private provider message"}
                identifier = body["flow_id"]
                if identifier == "10":
                    return {"errcode": 10021302}
                return {"errcode": 0, "funds_flow": group if identifier == "9" else rows[identifier]}

        self.trade_error = fund_api
        merchant = self.trade_prefix + "/settlements"
        platform = self.trade_admin + "/settlements"
        scoped = self.client.get(platform, params={"live_session_id": session_id}, headers=self.admin_headers).json()
        self.assertEqual(scoped["live_filter"]["id"], session_id)
        [snapshot] = scoped["items"]
        self.assertEqual(scoped["total"], 1)
        self.assertEqual(snapshot["status"], "unchecked")
        self.assertEqual(snapshot["order_id"], order_id)
        key = snapshot["id"]
        for method, path in ((self.client.get, merchant + f"/{key}"), (self.client.post, merchant + f"/{key}/refresh")):
            self.assertEqual(method(path, headers=self.foreign_merchant).status_code, 404)
        self.assertEqual(self.client.get(merchant, params={"live_session_id": session_id},
                                         headers=self.foreign_merchant).status_code, 404)

        cutoff = self.enterContext(patch("app.services.wechat_shop_settlement.published_through", return_value=settled))
        def refresh(prefix=merchant, headers=self.merchant_headers):
            result = self.client.post(prefix + f"/{key}/refresh", headers=headers)
            self.assertEqual(result.status_code, 200, result.text)
            return result

        recent = refresh().json()
        self.assertEqual(recent["status"], "awaiting_statement")
        self.assertEqual(recent["evidence"]["flows"], [])
        cutoff.return_value = settled + timedelta(days=1)
        terms["order_settle_state"] = 1
        self.assertEqual(refresh().json()["status"], "pending_settlement")
        terms["order_settle_state"] = 100
        self.assertEqual(refresh().json()["status"], "partial_settlement")
        terms["order_settle_state"] = 60
        has_order_flow = False
        self.assertEqual(refresh().json()["status"], "missing_order_flow")
        has_order_flow = True
        settled_result = refresh(platform, self.admin_headers)
        matched = settled_result.json()
        self.assertEqual(matched["status"], "matched", matched)
        evidence = matched["evidence"]
        self.assertEqual(len(evidence["flows"]), 8)
        self.assertEqual(matched["synced_refund_cents"], 600)
        self.assertEqual(matched["amounts"]["mch_settle_amount"], 3070)
        self.assertEqual({check["key"]: check["actual_cents"] for check in evidence["checks"]}["promoter_reversal"], 30)
        for private in (payment_id, "private", "balance", '"remark"', "openid"):
            self.assertNotIn(private, settled_result.text)
        self.assertEqual(len(refresh().json()["evidence"]["flows"]), 8)

        rows["6"]["amount"] = 110
        self.assertEqual(refresh().json()["status"], "amount_mismatch")
        differences = self.client.get(merchant, params={"triage": "differences", "q": order_id},
                                      headers=self.merchant_headers).json()
        self.assertEqual(differences["total"], 1)
        self.assertEqual(differences["items"][0]["status"], "amount_mismatch")
        include_unassigned = True
        incomplete = refresh().json()
        self.assertEqual(incomplete["status"], "incomplete")
        self.assertEqual(incomplete["evidence"]["skipped_flows"], 2)
        self.assertFalse(any(row["id"] in ("9", "10") for row in incomplete["evidence"]["flows"]))

        fail_provider = True
        failed = self.client.post(merchant + f"/{key}/refresh", headers=self.merchant_headers)
        self.assertEqual(failed.status_code, 409, failed.text)
        self.assertIn("资金接口", failed.json()["detail"])
        self.assertNotIn("private", failed.text)
        with SessionLocal.begin() as db:
            persisted = db.get(WechatShopSettlement, UUID(key))
            self.assertEqual(persisted.status, "incomplete")
            db.add(WechatShopRefund(
                store_id=self.stores[0], shop_appid=self.shop_appid, order_id=order_id, refund_id="41001",
                status="MERCHANT_REFUND_SUCCESS", amount_cents=50, wechat_created_at=self.trade_now,
                wechat_updated_at=self.trade_now,
            ))
        stale = self.client.get(merchant + f"/{key}", headers=self.merchant_headers).json()
        self.assertTrue(stale["stale"])
        [stale_row] = self.client.get(merchant, params={"q": order_id}, headers=self.merchant_headers).json()["items"]
        self.assertTrue(stale_row["stale"])

    def test_shop_fund_cutoff_uses_shanghai_calendar_and_next_day_publication(self):
        from app.services.wechat_shop_settlement import published_through

        day = datetime(2026, 11, 22, tzinfo=SHANGHAI)
        self.assertEqual(published_through(day + timedelta(hours=15, minutes=59)), day - timedelta(days=1))
        self.assertEqual(published_through(day + timedelta(hours=16)), day)

    def mock_automatic_trade(self):
        self.mock_shop_trade()
        self.enterContext(patch("app.services.wechat_shop_worker.utc_now", side_effect=lambda: self.trade_now))
        self.enterContext(patch("app.services.wechat_shop_connection.utc_now", side_effect=lambda: self.trade_now))
        redis_client.delete(*HEARTBEAT_KEYS.values())
        self.addCleanup(redis_client.delete, *HEARTBEAT_KEYS.values())

    def tick_shop_worker(self, *kinds, batches=2):
        return run_due(kinds=kinds, interval=300, max_batches=batches, poll_seconds=15)

    def shop_sync_status(self, kind):
        response = self.client.get(self.trade_admin + "/stores", headers=self.admin_headers)
        self.assertEqual(response.status_code, 200, response.text)
        store = next(row for row in response.json() if row["id"] == str(self.stores[0]))
        return store["sync"][kind], store["worker_heartbeats"][kind]

    def test_automatic_settlement_backfill_and_platform_review_reopens_for_new_refund(self):
        self.mock_automatic_trade()
        for module in ("app.services.wechat_shop_snapshots", "app.services.wechat_shop_settlement",
                       "app.api.v1.routes.wechat_shop_settlement"):
            self.enterContext(patch(f"{module}.utc_now", side_effect=lambda: self.trade_now))
        midnight = self.trade_now.astimezone(SHANGHAI).replace(hour=0, minute=0, second=0, microsecond=0)
        published_at = midnight + timedelta(hours=16)
        self.trade_now = published_at - timedelta(minutes=1)
        paid_at = published_at - timedelta(days=1, hours=3)
        settled_at = paid_at + timedelta(hours=6)
        order_id, refund_id = "190300000000069001", "190500000000069001"
        self.add_shop_order(order_id)
        order = self.trade_orders[order_id]
        order.update(create_time=int(paid_at.timestamp()) - 60, update_time=int(paid_at.timestamp()) + 60)
        order["order_detail"]["pay_info"] = {"pay_time": int(paid_at.timestamp()), "transaction_id": "test-queue-payment"}
        terms = {
            "order_id": order_id, "order_settle_state": 60, "mch_settle_time": int(settled_at.timestamp()),
            "mch_received_amount": 4000, "mch_settle_amount": 3900, "buyer_paid_amount": 4000, "buyer_refund_amount": 0,
            "refund_before_settlement": 0, "post_settlement_expense": {"buyer_refund_amount": 0},
            "platform_commission_amount": 100, "platform_commission_settle_state": 60,
            "promoter_commission_settle_state": 2, "supplier_commission_settle_state": 2,
        }
        flows = {
            "301": {"flow_id": "301", "funds_type": 1, "flow_type": 1, "amount": 4000},
            "302": {"flow_id": "302", "funds_type": 11, "flow_type": 2, "amount": 120},
        }
        failed = True

        def provider(path, payload):
            if path.endswith("/listorderflow"):
                return {"errcode": -1} if failed else {"data_list": [terms], "page_ctx": ""}
            if path.endswith("/getfundsflowlist"):
                return {"errcode": 0, "flow_ids": list(flows), "has_more": False}
            if path.endswith("/getfundsflowdetail"):
                flow = flows[payload["flow_id"]]
                return {"errcode": 0, "funds_flow": {
                    "bookkeeping_time": settled_at.isoformat(),
                    "related_info_list": [{"related_type": 1, "order_id": order_id}], **flow,
                }}

        self.trade_error = provider
        self.sync_trade("orders")
        merchant = self.trade_prefix + "/settlements"
        platform = self.trade_admin + "/settlements"
        row = self.client.get(merchant, headers=self.merchant_headers).json()["items"][0]
        key = row["id"]
        self.assertEqual(row["job"]["phase"], "scheduled")
        self.assertEqual(datetime.fromisoformat(row["job"]["due_at"]), published_at)
        self.assertEqual(self.tick_shop_worker(SETTLEMENT_STREAM)["batches"], 0)
        backfill = {"store_id": str(self.stores[0]), "start_day": paid_at.date().isoformat(), "end_day": paid_at.date().isoformat()}
        self.assertEqual(self.client.post(merchant + "/backfill", headers=self.foreign_merchant, json=backfill).status_code, 404)
        duplicate = self.client.post(merchant + "/backfill", headers=self.merchant_headers, json=backfill)
        self.assertEqual(duplicate.status_code, 202, duplicate.text)
        self.assertEqual(duplicate.json(), {"eligible": 1, "queued": 0})

        self.trade_now = published_at
        self.assertEqual(self.tick_shop_worker(SETTLEMENT_STREAM), {"batches": 1, "failed": 1})
        retry = self.client.get(merchant + f"/{key}", headers=self.merchant_headers).json()
        self.assertEqual(retry["job"]["phase"], "retrying")
        self.assertEqual(retry["job"]["error"], "provider_unavailable")
        self.assertIsNone(retry["evidence"])
        self.assertEqual(self.tick_shop_worker(SETTLEMENT_STREAM)["batches"], 0)
        failed = False
        self.trade_now += timedelta(minutes=1)
        self.assertEqual(self.tick_shop_worker(SETTLEMENT_STREAM), {"batches": 1, "failed": 0})
        review_url = platform + f"/{key}/review"

        def detail():
            result = self.client.get(platform + f"/{key}", headers=self.admin_headers)
            self.assertEqual(result.status_code, 200, result.text)
            return result.json()

        def decision(snapshot, action, note=""):
            facts = snapshot["review"]
            return self.client.post(review_url, headers=self.admin_headers, json={
                "action": action, "note": note, "revision": facts["revision"], "evidence_hash": facts["evidence_hash"],
            })

        first = detail()
        self.assertEqual(first["status"], "amount_mismatch")
        self.assertEqual(first["review"]["actions"], ["claim"])
        self.assertEqual(self.client.post(review_url, headers=self.merchant_headers, json={}).status_code, 401)
        with ThreadPoolExecutor(max_workers=2) as pool:
            claims = [future.result() for future in [pool.submit(decision, first, "claim") for _ in range(2)]]
        self.assertEqual(sorted(result.status_code for result in claims), [200, 409])
        claimed = next(result.json() for result in claims if result.status_code == 200)
        noted = decision(claimed, "note", "模拟技术服务费差异")
        self.assertEqual(noted.status_code, 200, noted.text)
        self.assertEqual(decision(claimed, "close", "旧版本").status_code, 409)
        self.assertEqual(decision(noted.json(), "close", " ").status_code, 422)
        closed = decision(noted.json(), "close", "平台已复核费用原单")
        self.assertEqual(closed.status_code, 200, closed.text)
        closed = closed.json()
        self.assertEqual(closed["review_status"], "closed")
        self.assertEqual(closed["review"]["revision"], 3)
        merchant_read = self.client.get(merchant + f"/{key}", headers=self.merchant_headers)
        self.assertNotIn("平台已复核费用原单", merchant_read.text)
        self.assertIsNone(merchant_read.json()["review"])

        request = self.client.post(platform + "/backfill", headers=self.admin_headers, json=backfill)
        self.assertEqual(request.json(), {"eligible": 1, "queued": 1}, request.text)
        self.assertEqual(self.client.post(platform + "/backfill", headers=self.admin_headers, json=backfill).json()["queued"], 0)
        self.assertEqual(self.tick_shop_worker(SETTLEMENT_STREAM)["batches"], 1)
        self.assertEqual(detail()["review"]["revision"], 3)

        self.trade_refunds[refund_id] = {
            "after_sale_order_id": refund_id, "order_id": order_id, "status": "MERCHANT_REFUND_SUCCESS",
            "create_time": int(settled_at.timestamp()), "update_time": int(settled_at.timestamp()) + 60,
            "refund_info": {"amount": 300},
        }
        terms["buyer_refund_amount"] = terms["post_settlement_expense"]["buyer_refund_amount"] = 300
        flows["303"] = {"flow_id": "303", "funds_type": 3, "flow_type": 2, "amount": 300}
        self.trade_now += timedelta(minutes=1)
        self.sync_trade("refunds")
        self.assertTrue(detail()["stale"])
        self.assertEqual(self.tick_shop_worker(SETTLEMENT_STREAM)["batches"], 1)
        reopened = detail()
        self.assertEqual(reopened["status"], "amount_mismatch")
        self.assertEqual(reopened["synced_refund_cents"], 300)
        self.assertEqual(reopened["review_status"], "reopened")
        self.assertEqual(reopened["review"]["actions"], ["claim"])
        self.assertIsNone(reopened["review"]["owner"])
        self.assertEqual(reopened["review"]["history"][0]["action"], "reopen")
        self.assertEqual([event["action"] for event in reopened["review"]["history"]], ["reopen", "close", "note", "claim"])
        day = settled_at.date().isoformat()
        triage = {"date_basis": "settled", "start_day": day, "end_day": day, "triage": "open_reviews",
                  "q": order_id, "store_id": str(self.stores[0])}
        result = self.client.get(platform, params=triage, headers=self.admin_headers).json()
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["summary"]["open_reviews"], 1)
        self.assertEqual(result["items"][0]["settlement_day"], day)
        self.assertEqual(result["worker_heartbeat"], self.trade_now.isoformat())
        history = self.client.get(review_url, params={"offset": 2, "limit": 2}, headers=self.admin_headers).json()
        self.assertEqual([row["action"] for row in history["items"]], ["note", "claim"])

    def test_shop_period_reverse_reconciliation_resumes_deduplicates_and_repairs_sources(self):
        self.mock_automatic_trade()
        self.enterContext(patch("app.services.wechat_shop_period.utc_now", side_effect=lambda: self.trade_now))
        self.enterContext(patch("app.services.wechat_shop_settlement.utc_now", side_effect=lambda: self.trade_now))
        shop_day = (self.trade_now.astimezone(SHANGHAI) - timedelta(days=3)).replace(hour=0, minute=0, second=0)
        # The purchase predates the statement day. A day-wide request must not filter by payment.
        paid = shop_day - timedelta(hours=20)
        booked = shop_day + timedelta(hours=5)
        order_id, refund_id = "190300000000074301", "190500000000074301"
        self.add_shop_order(order_id)
        self.trade_orders[order_id].update(create_time=int(paid.timestamp()) - 60, update_time=int(paid.timestamp()) + 60)
        self.trade_orders[order_id]["order_detail"]["pay_info"] = {"pay_time": int(paid.timestamp()), "transaction_id": "synthetic-tx"}
        self.trade_refunds[refund_id] = {
            "after_sale_order_id": refund_id, "order_id": order_id, "status": "MERCHANT_REFUND_SUCCESS",
            "create_time": int(booked.timestamp()), "update_time": int(booked.timestamp()), "refund_info": {"amount": 600},
        }
        terms = {
            "order_id": order_id, "order_settle_state": 60, "mch_settle_time": int(booked.timestamp()),
            "mch_received_amount": 4000, "mch_settle_amount": 3100, "buyer_paid_amount": 4000, "buyer_refund_amount": 600,
            "refund_before_settlement": 0, "post_settlement_expense": {"buyer_refund_amount": 600, "promoter_refund_amount": 30},
            "promoter_commission_amount": 200, "promoter_commission_settle_state": 60,
            "supplier_commission_settle_state": 2, "platform_commission_amount": 100, "platform_commission_settle_state": 60,
        }
        order_link = {"related_type": 1, "order_id": order_id}
        flows = {}
        for key, kind, direction, amount, link in (
            ("601", 1, 1, 4000, order_link), ("602", 3, 2, 600, {"related_type": 2, "aftersale_id": refund_id}),
            ("603", 10, 2, 200, order_link), ("604", 10, 1, 30, order_link), ("605", 4, 2, 9000, {"related_type": 3}),
            ("606", 1, 1, 555, {"related_type": 7, "group_present_sub_order_id_list": f"{order_id},190300000000074302"}),
            ("608", 1, 1, 9900, order_link), ("609", 11, 2, 120, order_link),
        ):
            moment = booked + (timedelta(days=1) if key == "608" else timedelta())
            flows[key] = {"flow_id": key, "funds_type": kind, "flow_type": direction, "amount": amount,
                          "related_info_list": [{**link, "bookkeeping_time": moment.isoformat(), "transaction_id": "hidden-tx"}],
                          "balance": 88000, "remark": "private message"}
        fail_page = True
        drop_missing_detail = False
        full_pages = []

        def provider(path, payload):
            if path.endswith("/listorderflow"):
                return {"data_list": [terms], "page_ctx": ""}
            if path.endswith("/getfundsflowlist"):
                if "transaction_id" in payload:
                    self.assertEqual(payload["transaction_id"], "synthetic-tx")
                    return {"errcode": 0, "flow_ids": ["601", "602", "603", "604", "609"], "has_more": False}
                self.assertEqual(payload["start_time"], int(shop_day.timestamp()))
                self.assertEqual(payload["end_time"], int((shop_day + timedelta(days=1)).timestamp()) - 1)
                full_pages.append(payload["page"])
                if payload["page"] == 1:
                    return {"errcode": 0, "flow_ids": ["601", "602", "603", "603"], "has_more": True, "next_key": "resume-day"}
                self.assertEqual(payload["next_key"], "resume-day")
                if fail_page:
                    return {"errcode": -1}
                return {"errcode": 0, "flow_ids": ["603", "604", "605", "606", "608", "609"]
                        + ([] if drop_missing_detail else ["607"]), "has_more": False}
            if path.endswith("/getfundsflowdetail"):
                key = payload["flow_id"]
                return {"errcode": 10021302} if key == "607" else {"errcode": 0, "funds_flow": flows[key]}

        self.trade_error = provider
        platform, merchant = self.trade_admin + "/fund-periods", self.trade_prefix + "/fund-periods"
        params = {"store_id": str(self.stores[0]), "day": shop_day.date().isoformat()}
        self.assertEqual(self.client.post(merchant, json=params, headers=self.foreign_merchant).status_code, 404)
        unpublished = {**params, "day": self.trade_now.astimezone(SHANGHAI).date().isoformat()}
        self.assertEqual(self.client.post(merchant, json=unpublished, headers=self.merchant_headers).status_code, 409)
        accepted = self.client.post(merchant, json=params, headers=self.merchant_headers)
        self.assertEqual(accepted.status_code, 202, accepted.text)
        key = accepted.json()["id"]
        self.assertEqual(self.client.post(merchant, json=params, headers=self.merchant_headers).json()["id"], key)
        self.assertEqual(self.client.get(f"{merchant}/{key}", headers=self.foreign_merchant).status_code, 404)

        def batch():
            return self.tick_shop_worker(SETTLEMENT_STREAM, batches=1)

        def detail(triage="all"):
            result = self.client.get(f"{platform}/{key}", params={"triage": triage}, headers=self.admin_headers)
            self.assertEqual(result.status_code, 200, result.text)
            return result.json()

        def flow(identifier):
            result = self.client.get(f"{platform}/{key}/flow", params={"flow_id": identifier}, headers=self.admin_headers)
            self.assertEqual(result.status_code, 200, result.text)
            return result.json()

        self.assertEqual(batch()["batches"], 1)
        self.assertIsNone(detail()["summary"])
        self.assertEqual(detail()["next_page"], 2)
        batch()
        self.assertEqual(detail()["phase"], "retrying")
        self.assertIsNone(detail()["summary"])
        self.assertEqual(full_pages, [1, 2])
        self.assertEqual(batch()["batches"], 0)
        fail_page = False
        self.trade_now += timedelta(minutes=1)
        batch()
        self.assertEqual(full_pages, [1, 2, 2])
        report = detail()
        self.assertEqual(report["summary"]["flows"], 9)
        self.assertEqual(report["summary"]["excluded"], 2)
        totals = {(item["kind"], item["direction"]): item["cents"] for item in report["summary"]["totals"]}
        self.assertEqual(totals[(1, 1)], 4555)
        self.assertEqual(totals[(10, 2)], 200)
        self.assertEqual(totals[(10, 1)], 30)
        findings = {item["flow_id"]: item["outcome"] for item in report["items"]}
        self.assertEqual(findings["601"], "missing_order")
        self.assertEqual(findings["602"], "missing_refund")
        self.assertEqual(findings["605"], "other")
        self.assertEqual(findings["606"], "unassigned")
        self.assertEqual(findings["607"], "detail_missing")
        self.assertEqual(findings["608"], "outside_day")

        def review(identifier, action, note=""):
            audit = flow(identifier)["audit"]
            return self.client.post(f"{platform}/{key}/review", params={"flow_id": identifier}, headers=self.admin_headers, json={
                "action": action, "note": note, "revision": audit["revision"], "evidence_hash": audit["evidence_hash"],
            })

        self.assertEqual(review("601", "claim").status_code, 200)
        self.assertEqual(review("601", "close", "模拟人工记录，待原单补齐").status_code, 200)
        for identifier in ("601", "602"):
            repair = self.client.post(f"{merchant}/{key}/repair", params={"flow_id": identifier}, headers=self.merchant_headers)
            self.assertEqual(repair.status_code, 200, repair.text)
            self.assertEqual(repair.json()["outcome"], "pending_check")
            self.assertIsNone(repair.json()["audit"])
        self.trade_now += timedelta(minutes=1)
        batch()
        self.assertEqual(flow("601")["outcome"], "matched")
        self.assertEqual(flow("602")["outcome"], "matched")
        self.assertEqual(flow("609")["outcome"], "amount_difference")
        resolved = flow("601")["audit"]
        self.assertEqual([event["action"] for event in resolved["history"]][:2], ["resolved", "recheck"])
        self.assertEqual(resolved["history"][2]["note"], "模拟人工记录，待原单补齐")
        self.assertNotIn("hidden-tx", str(detail()))
        self.assertNotIn("private message", str(detail()))
        self.assertNotIn("88000", str(detail()))

        # A repeat starts a fresh checkpoint and preserves the current dashboard until the last page.
        self.assertEqual(self.client.post(platform, json={**params, "restart": True},
                                          headers=self.admin_headers).status_code, 202)
        drop_missing_detail = True
        batch()
        self.assertEqual(detail()["summary"]["flows"], 9)
        batch()
        self.assertEqual(detail()["summary"]["flows"], 8)
        self.assertEqual(flow("601")["audit"]["revision"], resolved["revision"])
        self.assertEqual(flow("607")["outcome"], "withdrawn")
        self.assertEqual(flow("607")["audit"]["history"][0]["action"], "resolved")

    def test_settlement_queue_lease_excludes_another_worker_and_expires(self):
        self.mock_automatic_trade()
        identifier = "190300000000069002"
        self.add_shop_order(identifier)
        paid_at = self.trade_now - timedelta(days=3)
        raw = self.trade_orders[identifier]
        raw["order_detail"]["pay_info"] = {"pay_time": int(paid_at.timestamp()), "transaction_id": "test-lease"}
        self.sync_trade("orders")
        now = utc_now() + timedelta(seconds=1)

        def claim(moment):
            with SessionLocal() as db:
                return claim_next(db, self.stores[0], self.shop_appid, moment)

        with ThreadPoolExecutor(max_workers=2) as pool:
            claims = [result for result in pool.map(claim, [now, now]) if result]
        self.assertEqual(len(claims), 1)
        self.assertIsNone(claim(now + timedelta(minutes=1)))
        recovered = claim(now + timedelta(minutes=6))
        self.assertEqual(recovered.order_id, claims[0].order_id)
        self.assertNotEqual(recovered.lease, claims[0].lease)
        with SessionLocal() as db:
            self.assertEqual(db.get(WechatShopSettlementJob, recovered.order_id).lease, recovered.lease)

    def test_shop_worker_keeps_separate_checkpoints_and_updates_a_finished_live_refund(self):
        self.mock_automatic_trade()
        order_id = "90071992547420101"
        finder = "sphAutoSyncFixture"
        live_id = "export/automatic-refund-fixture"
        self.add_shop_order(order_id)
        self.trade_orders[order_id]["order_detail"]["pay_info"]["transaction_id"] = "payment-fixture"
        self.trade_orders[order_id]["order_detail"]["ext_info"] = {
            "order_scene": 2, "finder_id": finder, "live_id": live_id,
        }
        session_id = self.start_session(self.session_body(wechat_channels={"finder_id": finder}))
        self.assertEqual(self.action(session_id, "end").status_code, 200)
        self.assertEqual(self.tick_shop_worker("orders", "refunds"), {"batches": 2, "failed": 0})
        status, heartbeat = self.shop_sync_status("orders")
        self.assertEqual(heartbeat, self.trade_now.isoformat())
        self.assertEqual(status["last_success_at"], heartbeat)
        self.assertEqual(status["last_automatic_at"], heartbeat)
        self.assertEqual(status["checkpoint"], (self.trade_now - timedelta(minutes=2)).isoformat())
        self.assertEqual(status["next_automatic_at"], (self.trade_now + timedelta(minutes=5)).isoformat())

        binding = self.client.put(f"{self.session_url}/{session_id}/wechat-shop-attribution", headers=self.merchant_headers,
                                  json={"live_id": live_id, "order_id": order_id})
        self.assertEqual(binding.status_code, 200, binding.text)
        self.assertEqual(binding.json()["shop_metrics"]["refund_cents"], 0)
        self.trade_now += timedelta(minutes=4)
        requests = len(self.shop_requests)
        self.assertEqual(self.tick_shop_worker("orders", "refunds")["batches"], 0)
        self.assertEqual(len(self.shop_requests), requests)

        self.trade_now += timedelta(minutes=1)
        refund_id = "90071992547420102"
        changed_at = int((self.trade_now - timedelta(minutes=2)).timestamp())
        self.trade_refunds[refund_id] = {
            "after_sale_order_id": refund_id, "order_id": order_id, "type": "REFUND",
            "status": "MERCHANT_REFUND_SUCCESS", "refund_info": {"amount": 650},
            "product_info": {"product_id": self.shop_product_id, "sku_id": self.shop_sku_id, "count": 1},
            "create_time": changed_at, "update_time": changed_at,
        }
        self.assertEqual(self.tick_shop_worker("refunds"), {"batches": 1, "failed": 0})
        retained, _ = self.shop_sync_status("orders")
        self.assertEqual(retained, status)
        metrics = self.client.get(f"{self.report_url}/{session_id}", headers=self.admin_headers).json()["shop_metrics"]
        self.assertEqual(metrics, {"orders": 1, "paid_orders": 1, "gross_cents": 4000, "refund_cents": 650})
        self.trade_now += timedelta(minutes=5)
        self.assertEqual(self.tick_shop_worker("orders", "refunds"), {"batches": 2, "failed": 0})
        self.assertEqual(self.client.get(f"{self.report_url}/{session_id}",
                                         headers=self.admin_headers).json()["shop_metrics"], metrics)

    def test_shop_worker_backs_off_on_limits_and_resumes_after_reverification(self):
        self.mock_automatic_trade()
        self.add_shop_order("90071992547420201")
        self.assertEqual(self.tick_shop_worker("orders", "refunds")["batches"], 2)
        starting_checkpoint = self.shop_sync_status("orders")[0]["checkpoint"]
        self.trade_now += timedelta(minutes=5)

        def timeout(path, payload):
            if path.endswith("/order/list/get"):
                raise httpx.ReadTimeout("synthetic remote timeout")

        self.trade_error = timeout
        self.assertEqual(self.tick_shop_worker("orders", "refunds"), {"batches": 2, "failed": 1})
        unavailable, _ = self.shop_sync_status("orders")
        self.assertEqual(unavailable["error"], "provider_unavailable")
        self.assertEqual(unavailable["checkpoint"], starting_checkpoint)
        self.assertEqual(unavailable["next_automatic_at"], (self.trade_now + timedelta(seconds=30)).isoformat())
        self.trade_now += timedelta(seconds=30)
        self.trade_error = lambda path, payload: {"errcode": 45011} if path.endswith("/order/list/get") else None
        self.assertEqual(self.tick_shop_worker("orders", "refunds"), {"batches": 1, "failed": 1})
        limited, _ = self.shop_sync_status("orders")
        self.assertEqual(limited["error"], "rate_limited")
        self.assertEqual(limited["checkpoint"], starting_checkpoint)
        self.assertEqual(limited["next_automatic_at"], (self.trade_now + timedelta(minutes=1)).isoformat())

        self.trade_now += timedelta(seconds=59)
        self.assertEqual(self.tick_shop_worker("orders", "refunds")["batches"], 0)
        self.trade_now += timedelta(seconds=1)
        self.trade_error = lambda path, payload: {"errcode": 42001} if path.endswith("/order/list/get") else None
        token_requests = self.token_requests
        self.assertEqual(self.tick_shop_worker("orders", "refunds"), {"batches": 1, "failed": 1})
        self.assertEqual(self.token_requests, token_requests + 1)
        blocked, _ = self.shop_sync_status("orders")
        self.assertTrue(blocked["authorization_blocked"])
        self.assertEqual(blocked["checkpoint"], starting_checkpoint)
        self.assertIsNone(blocked["next_automatic_at"])
        self.assertEqual(blocked["run_start"], limited["run_start"])

        self.trade_now += timedelta(hours=3)
        previous_orders = sum(path.endswith("/order/list/get") for path, _ in self.shop_requests)
        self.assertEqual(self.tick_shop_worker("orders", "refunds"), {"batches": 1, "failed": 0})
        self.assertEqual(sum(path.endswith("/order/list/get") for path, _ in self.shop_requests), previous_orders)
        self.trade_error = None
        self.connect_wechat_shop()
        self.assertFalse(self.shop_sync_status("orders")[0]["authorization_blocked"])
        self.assertEqual(self.tick_shop_worker("orders", "refunds"), {"batches": 1, "failed": 0})
        recovered, _ = self.shop_sync_status("orders")
        self.assertEqual(recovered["checkpoint"], limited["run_end"])
        self.assertIsNone(recovered["error"])
        self.assertEqual(recovered["last_success_at"], self.trade_now.isoformat())

    def test_shop_operations_tracks_problems_recovery_and_live_report_readiness(self):
        self.mock_automatic_trade()
        self.enterContext(patch("app.services.wechat_shop_operations.utc_now", side_effect=lambda: self.trade_now))
        self.configured_registry[self.stores[1]] = ShopCredentials(appid="wx0987654321abcdef", appsecret="b" * 32)
        store_id = str(self.stores[0])
        old_appid = "wxabcdabcdabcdabcd"
        finder, live = "sphOpsFixture", "export/ops-fixture"
        order_id, unknown_id, other_id = ("90071992547420401", "90071992547420402", "90071992547420403")
        for order in (order_id, unknown_id, other_id):
            self.add_shop_order(order)
        order = self.trade_orders[order_id]["order_detail"]
        order["ext_info"] = {"order_scene": 2, "finder_id": finder, "live_id": live}
        order["pay_info"]["transaction_id"] = "private-payment-ops"
        self.trade_orders[other_id]["order_detail"]["ext_info"] = {"order_scene": 3}
        scene = self.start_session(self.session_body(wechat_channels={"finder_id": finder}))
        self.assertEqual(self.action(scene, "end").status_code, 200)

        base = self.trade_prefix + "/operations"
        platform_url = self.trade_admin + "/operations"

        def fetch(url=base, headers=self.merchant_headers, **params):
            response = self.client.get(url, headers=headers, params=params)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertNotIn("private-payment-ops", response.text)
            return response.json()

        def focus():
            return fetch(store_id=store_id)["items"][0]

        self.assertEqual(focus()["trade"]["orders"]["state"], "worker_unseen")
        self.assertEqual(fetch(base + "/live/" + scene)["bound"], False)
        self.assertEqual(self.client.get(base + "/live/" + scene, headers=self.foreign_merchant).status_code, 404)
        self.assertEqual(fetch(base, self.foreign_merchant, store_id=store_id)["total"], 0)
        self.assertEqual(self.client.get(platform_url, headers=self.merchant_headers).status_code, 401)
        preflight = fetch(platform_url, self.admin_headers, store_id=str(self.stores[1]))["items"][0]
        self.assertEqual(preflight["connection"]["status"], "not_connected")
        self.assertEqual(preflight["attention"], True)
        self.assertEqual(fetch(q="nomatch-%_")["total"], 0)

        self.assertEqual(self.tick_shop_worker("orders")["failed"], 0)
        past = self.trade_now.astimezone(SHANGHAI).date() - timedelta(days=5)
        with SessionLocal.begin() as db:
            published = WechatShopPeriod(store_id=self.stores[0], shop_appid=self.shop_appid, day=past,
                                          published_generation=1, published_at=self.trade_now)
            failing = WechatShopPeriod(store_id=self.stores[0], shop_appid=self.shop_appid, day=past + timedelta(days=1),
                                        due_at=self.trade_now, last_error="rate_limited")
            db.add_all([published, failing])
            db.flush()
            failing_id = str(failing.id)
            db.add(WechatShopPeriodCase(period_id=published.id, flow_id="ops-review", status="unhandled",
                                        outcome="missing_order", revision=1, evidence_hash="0" * 64, updated_at=self.trade_now))
            history = LiveSession(store_id=self.stores[0], title="历史小店", status="ended", wechat_finder_id=finder,
                                  started_at=self.trade_now - timedelta(days=1), ended_at=self.trade_now - timedelta(hours=23))
            db.add(history)
            db.flush()
            history_id = str(history.id)
            db.add(WechatShopLiveBinding(session_id=history.id, store_id=self.stores[0], shop_appid=old_appid,
                                         finder_id=finder, live_id=live, verified_at=self.trade_now))

        state = focus()
        self.assertEqual(state["trade"]["orders"]["state"], "ready")
        self.assertIsNotNone(state["trade"]["orders"]["checkpoint"])
        self.assertEqual(state["trade"]["refunds"]["state"], "worker_unseen")
        self.assertEqual(state["period"]["latest_day"], past.isoformat())
        self.assertEqual(state["period"]["last_failure"], {"id": failing_id, "day": (past + timedelta(days=1)).isoformat(),
                                                           "error": "rate_limited"})
        self.assertEqual((state["period"]["pending"], state["period"]["failed"], state["period"]["reviews"]), (1, 1, 1))
        self.assertEqual(state["attribution"]["unlinked_session"]["id"], scene)
        self.assertEqual((state["attribution"]["pending_live_orders"], state["attribution"]["unknown_source_orders"]), (1, 1))
        self.assertTrue(fetch(base + "/live/" + history_id)["historical"])
        self.assertEqual(fetch(issues_only=True, limit=1)["summary"]["attention"], 2)
        for group, external_id in (("live_pending", order_id), ("unknown_source", unknown_id)):
            response = fetch(self.trade_prefix + "/records/orders", attribution=group, shop_appid=self.shop_appid,
                             store_id=store_id)
            self.assertEqual([item["order_id"] for item in response["items"]], [external_id])

        self.trade_now += timedelta(seconds=3)
        self.trade_error = lambda path, payload: {"errcode": 48001} if path.endswith("/getaftersalelist") else None
        self.assertEqual(self.tick_shop_worker("refunds")["failed"], 1)
        self.assertEqual(focus()["trade"]["refunds"]["state"], "blocked")
        result = self.client.put(f"{self.session_url}/{scene}/wechat-shop-attribution", headers=self.merchant_headers,
                                 json={"live_id": live, "order_id": order_id})
        self.assertEqual(result.status_code, 200, result.text)
        report = fetch(base + "/live/" + scene)
        self.assertTrue(report["bound"])
        self.assertEqual(report["trade"]["refunds"]["state"], "blocked")
        self.assertTrue(report["trade"]["orders"]["behind_end"])
        self.assertEqual(focus()["attribution"]["pending_live_orders"], 0)
        self.assertIsNone(focus()["attribution"]["unlinked_session"])

        self.trade_error = None
        self.trade_now += timedelta(minutes=5)
        self.connect_wechat_shop()
        self.assertEqual(focus()["trade"]["refunds"]["state"], "pending")
        self.assertEqual(self.tick_shop_worker("orders", "refunds"), {"batches": 2, "failed": 0})
        report = fetch(platform_url + "/live/" + scene, self.admin_headers)
        self.assertEqual({key: row["state"] for key, row in report["trade"].items()}, {"orders": "ready", "refunds": "ready"})
        self.assertTrue(report["trade"]["refunds"]["behind_end"])
        self.trade_now += timedelta(minutes=5)
        self.assertEqual(self.tick_shop_worker("refunds"), {"batches": 1, "failed": 0})
        report = fetch(platform_url + "/live/" + scene, self.admin_headers)
        self.assertFalse(any(row["behind_end"] for row in report["trade"].values()))

    def test_shop_alerts_deduplicate_preserve_assignment_and_wait_for_source_recovery(self):
        from app.services.wechat_shop_alerts import scan_alerts
        from app.services.wechat_shop_connection import save_connection

        self.mock_automatic_trade()
        now = self.trade_now
        store_id = str(self.stores[0])
        other_appid = "wx0987654321abcdef"
        second_shop = ShopCredentials(appid=other_appid, appsecret="b" * 32)
        self.configured_registry[self.stores[1]] = second_shop
        with SessionLocal.begin() as db:
            save_connection(db, self.stores[1], second_shop, "connected", "试点二店").checked_at = now
            db.add_all(WechatShopSync(store_id=self.stores[1], shop_appid=other_appid, kind=kind,
                                      next_automatic_at=now + timedelta(hours=1)) for kind in ("orders", "refunds"))
        self.assertEqual(self.tick_shop_worker("orders", "refunds")["failed"], 0)
        original_checkpoint = self.shop_sync_status("refunds")[0]["checkpoint"]

        def inspect(beats=True):
            heartbeats = {kind: self.trade_now for kind in HEARTBEAT_KEYS} if beats is True else beats
            with SessionLocal.begin() as db:
                return scan_alerts(db, self.trade_now, heartbeats)

        self.trade_now += timedelta(minutes=5)
        self.trade_error = lambda path, payload: {"errcode": 48001} if path.endswith("/getaftersalelist") else None
        self.assertEqual(self.tick_shop_worker("refunds")["failed"], 1)
        self.assertEqual(inspect()["created"], 1)
        self.assertEqual(inspect()["created"], 0)
        merchant_url = self.trade_prefix + "/operations/alerts"
        admin_url = self.trade_admin + "/operations/alerts"

        def get(url=merchant_url, headers=self.merchant_headers, **params):
            response = self.client.get(url, headers=headers, params=params)
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()

        [row] = get(store_id=store_id)["items"]
        self.assertEqual((row["status"], row["subject"], row["reason"]), ("open", "refunds", "permission_denied"))
        self.assertEqual(get(store_id=str(self.stores[1]))["total"], 0)
        self.assertEqual(get(merchant_url, self.foreign_merchant, store_id=store_id)["total"], 0)
        self.assertEqual(self.client.get(admin_url, headers=self.merchant_headers).status_code, 401)
        incident = row["id"]
        detail_path = merchant_url + "/" + incident
        admin_detail = admin_url + "/" + incident
        action_url = admin_detail + "/action"
        self.assertEqual(self.client.get(detail_path, headers=self.foreign_merchant).status_code, 404)
        self.assertEqual(get(detail_path)["event_total"], 1)
        initial = {"action": "claim", "revision": get(detail_path)["revision"]}
        self.assertEqual(self.client.post(action_url, headers=self.merchant_headers, json=initial).status_code, 401)
        claim = self.client.post(action_url, headers=self.admin_headers, json=initial)
        self.assertEqual(claim.status_code, 200, claim.text)
        self.assertEqual(claim.json()["status"], "handling")
        self.assertEqual(self.client.post(action_url, headers=self.admin_headers, json=initial).status_code, 409)
        progress = self.client.post(action_url, headers=self.admin_headers, json={
            "action": "note", "revision": claim.json()["revision"], "note": "仅平台可见的核查记录",
        })
        self.assertEqual(progress.status_code, 200, progress.text)
        self.assertEqual(get(detail_path)["event_total"], 2)
        self.assertIsNone(get(detail_path)["owner"])
        self.assertEqual(get(admin_detail, self.admin_headers)["events"][0]["note"], "仅平台可见的核查记录")

        self.trade_now += timedelta(seconds=10)
        self.trade_error = None
        self.connect_wechat_shop()
        self.assertEqual(inspect()["recovered"], 0)
        self.assertEqual(get(detail_path)["status"], "handling")
        self.assertEqual(self.client.post(self.sync_url + "/refunds/cancel", headers=self.merchant_headers).status_code, 200)
        bounds = {"start_at": (self.trade_now - timedelta(hours=2)).isoformat(),
                  "end_at": (self.trade_now - timedelta(hours=1)).isoformat()}
        self.assertEqual(self.sync_trade("refunds", **bounds)["phase"], "idle")
        self.assertEqual(inspect()["recovered"], 0)
        self.trade_now += timedelta(minutes=5)
        self.assertEqual(self.tick_shop_worker("refunds")["failed"], 0)
        self.assertGreater(self.shop_sync_status("refunds")[0]["checkpoint"], original_checkpoint)
        self.assertEqual(inspect()["recovered"], 1)
        finished = get(detail_path)
        self.assertEqual(finished["status"], "recovered")
        self.assertIsNotNone(finished["ended_at"])
        self.assertEqual(finished["events"][0]["action"], "recovered")

        self.trade_now += timedelta(minutes=6)
        self.trade_error = lambda path, payload: {"errcode": 48001} if path.endswith("/getaftersalelist") else None
        self.assertEqual(self.tick_shop_worker("refunds")["failed"], 1)
        self.assertEqual(inspect()["created"], 1)
        [new] = get(store_id=store_id)["items"]
        self.assertNotEqual(new["id"], incident)
        self.assertEqual(get(store_id=store_id, status="all")["total"], 2)

    def test_shop_alerts_merge_periods_debounce_retries_and_verify_worker_liveness(self):
        from app.services.wechat_shop_alerts import scan_alerts

        self.mock_automatic_trade()
        month_day = self.trade_now.astimezone(SHANGHAI).date() - timedelta(days=10)
        store_id = str(self.stores[0])
        base = self.trade_admin + "/operations/alerts"

        with SessionLocal.begin() as db:
            periods = [WechatShopPeriod(store_id=self.stores[0], shop_appid=self.shop_appid, day=month_day + timedelta(days=i),
                                        generation=2, published_generation=1, published_at=self.trade_now - timedelta(days=1),
                                        due_at=self.trade_now, failures=2, last_error="rate_limited", last_failure_at=self.trade_now)
                       for i in range(2)]
            db.add_all(periods)
            db.flush()
            first, second = [row.id for row in periods]

        def scan(beats):
            with SessionLocal.begin() as db:
                return scan_alerts(db, self.trade_now, beats)

        def get(**params):
            response = self.client.get(base, headers=self.admin_headers, params={**params, "store_id": store_id})
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()["items"]

        self.assertEqual(scan(None)["created"], 0)
        self.trade_now += timedelta(minutes=11)
        with SessionLocal.begin() as db:
            for key in (first, second):
                period = db.get(WechatShopPeriod, key)
                period.failures, period.last_failure_at = 3, self.trade_now
        self.assertEqual(scan(None)["created"], 1)
        [fund] = get(kind="period")
        self.assertEqual(fund["period_count"], 2)
        beats = {kind: self.trade_now for kind in HEARTBEAT_KEYS}
        self.assertEqual(scan({**beats, "orders": None})["created"], 1)
        self.assertEqual(scan(None)["recovered"], 0)
        self.assertEqual(len(get(kind="worker")), 1)

        self.trade_now += timedelta(minutes=1)
        with SessionLocal.begin() as db:
            published = db.get(WechatShopPeriod, first)
            published.due_at = published.last_error = None
            published.published_at, published.published_generation = self.trade_now, 2
            db.get(WechatShopPeriod, second).last_error = None
        beats["orders"] = self.trade_now
        self.assertEqual(scan(beats)["recovered"], 1)
        self.assertEqual(len(get(kind="period")), 1)
        self.assertEqual(len(get(kind="worker", status="recovered")), 1)

        self.trade_now += timedelta(minutes=1)
        with SessionLocal.begin() as db:
            row = db.get(WechatShopPeriod, second)
            row.due_at = None
            row.published_at, row.published_generation = self.trade_now, 2
        self.assertEqual(scan(beats)["recovered"], 1)
        [closed] = get(kind="period", status="recovered")
        self.assertEqual(closed["id"], fund["id"])

    def test_shop_pilot_end_to_end_acceptance(self):
        from app.services.wechat_shop_alerts import scan_alerts

        self.mock_automatic_trade()
        for module in ("app.api.v1.routes.live", "app.services.wechat_shop_snapshots", "app.services.wechat_shop_settlement",
                       "app.services.wechat_shop_period", "app.api.v1.routes.wechat_shop_settlement"):
            self.enterContext(patch(f"{module}.utc_now", side_effect=lambda: self.trade_now))
        first_day = self.trade_now.astimezone(SHANGHAI).replace(hour=0, minute=0, second=0)
        self.trade_now = first_day + timedelta(hours=18)
        booked = first_day + timedelta(days=1, hours=10)
        refunded = booked + timedelta(days=1)
        finder = "sphPilotAcceptance"
        order_ids = ("190300000000090901", "190300000000090902")
        refund_id = "190500000000090901"
        live_keys = ("export/pilot-first", "export/pilot-second")
        ids = []
        mapping = {"shop_appid": self.shop_appid, "shop_product_id": self.shop_product_id, "shop_sku_id": self.shop_sku_id}
        response = self.client.put(f"/api/v1/merchant/live/products/{self.products[0]}/wechat-shop",
                                   headers=self.merchant_headers, json=mapping)
        self.assertEqual(response.status_code, 200, response.text)

        def read(path, headers=None, **params):
            reply = self.client.get(path, headers=headers, params=params)
            self.assertEqual(reply.status_code, 200, reply.text)
            return reply.json()

        for index, (order_id, live_key) in enumerate(zip(order_ids, live_keys, strict=True)):
            title = f"试点同款专场 {index + 1}"
            scene = self.start_session(self.session_body(title=title, wechat_channels={
                "finder_id": finder, "feed_id": "pilot-feed", "nonce_id": "pilot-nonce",
            }))
            ids.append(scene)
            paid = int(self.trade_now.timestamp()) - 300
            self.add_shop_order(order_id)
            order = self.trade_orders[order_id]
            order.update(create_time=paid - 30, update_time=paid)
            raw = order["order_detail"]
            raw["pay_info"] = {"pay_time": paid, "transaction_id": f"pilot-synthetic-payment-{index}"}
            raw["ext_info"] = {"order_scene": 2, "finder_id": finder, "live_id": live_key}
            managed = read(f"{self.session_url}/{scene}", self.merchant_headers)
            self.assertEqual(managed["wechat_channels"]["finder_id"], finder)
            self.assertEqual(managed["products"][0]["wechat_shop"]["shop_product_id"], self.shop_product_id)
            self.assertEqual(self.client.get(f"{self.public_url}/{scene}").status_code, 404)
            self.assertEqual(self.action(scene, "end").status_code, 200)
            self.trade_now += timedelta(minutes=1)

        self.assertEqual(self.tick_shop_worker("orders", "refunds")["failed"], 0)
        for scene, order_id, live_key in zip(ids, order_ids, live_keys, strict=True):
            route = f"{self.session_url}/{scene}/wechat-shop-attribution"
            result = self.client.put(route, json={"order_id": order_id, "live_id": live_key}, headers=self.merchant_headers)
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(result.json()["shop_metrics"]["gross_cents"], 4000)

        # A second trial merchant can have matching source strings and an identical WeChat order number.
        with SessionLocal.begin() as db:
            owner = User(nickname="试点二店负责人")
            db.add(owner)
            db.flush()
            merchant = Merchant(owner_user_id=owner.id, business_name="试点二店", status="approved",
                                qualification_status="approved")
            db.add(merchant)
            db.flush()
            peer = Store(merchant_id=merchant.id, name="试点二店", slug=f"pilot-peer-{uuid4().hex}", status="active")
            db.add(peer)
            db.flush()
            peer_scene = LiveSession(store_id=peer.id, title="试点二店直播", status="ended", started_at=self.trade_now)
            db.add(peer_scene)
            db.flush()
            peer_token, _ = create_access_token(owner.id, merchant.id)
            peer_headers = {"Authorization": f"Bearer {peer_token}"}
            peer_id, peer_scene_id = str(peer.id), str(peer_scene.id)
            peer_appid = "wxabcdabcdabcdabcd"
            db.add(WechatShopLiveBinding(session_id=peer_scene.id, store_id=peer.id, shop_appid=peer_appid,
                                         finder_id=finder, live_id=live_keys[0], verified_at=self.trade_now))
            db.add(WechatShopOrder(store_id=peer.id, shop_appid=peer_appid, unmatched_items=0,
                                   **normalize_order(self.trade_orders[order_ids[0]])))

        self.trade_now = refunded + timedelta(minutes=10)
        self.trade_refunds[refund_id] = {"after_sale_order_id": refund_id, "order_id": order_ids[0],
                                        "status": "MERCHANT_RETURN_SUCCESS", "type": "RETURN",
                                        "create_time": int(refunded.timestamp()), "update_time": int(refunded.timestamp()),
                                        "product_info": {"product_id": self.shop_product_id, "sku_id": self.shop_sku_id, "count": 1},
                                        "refund_info": {"amount": 500}}
        self.trade_error = lambda path, _: {"errcode": 48001} if path.endswith("/getaftersalelist") else None

        def scan():
            with SessionLocal.begin() as db:
                return scan_alerts(db, self.trade_now, {key: self.trade_now for key in HEARTBEAT_KEYS})

        self.assertEqual(self.tick_shop_worker("refunds")["failed"], 1)
        self.assertEqual(scan()["created"], 1)
        self.assertEqual(scan()["created"], 0)
        alerts = self.trade_prefix + "/operations/alerts"
        [alert] = read(alerts, self.merchant_headers)["items"]
        self.assertEqual(alert["subject"], "refunds")
        self.assertEqual(read(alerts, peer_headers)["total"], 0)
        self.trade_error = None
        self.trade_now += timedelta(minutes=5)
        self.connect_wechat_shop()
        self.assertEqual(scan()["recovered"], 0)
        self.assertEqual(self.tick_shop_worker("refunds")["failed"], 0)
        self.assertEqual(scan()["recovered"], 1)
        self.assertEqual(read(f"{alerts}/{alert['id']}", self.merchant_headers)["status"], "recovered")

        flows = {
            "pilot-receipt-a": (order_ids[0], 1, 1, 4000, booked),
            "pilot-receipt-b": (order_ids[1], 1, 1, 4000, booked),
            "pilot-refund": (order_ids[0], 3, 2, 500, refunded),
        }

        def provider(path, body):
            if path.endswith("/listorderflow"):
                order_id = body["order_id"]
                refund = 500 if order_id == order_ids[0] else 0
                return {"data_list": [{"order_id": order_id, "order_settle_state": 60, "mch_received_amount": 4000,
                                      "mch_settle_amount": 4000 - refund, "mch_settle_time": int(booked.timestamp()),
                                      "buyer_paid_amount": 4000, "buyer_refund_amount": refund,
                                      "refund_before_settlement": 0, "post_settlement_expense": {"buyer_refund_amount": refund},
                                      "platform_commission_settle_state": 2, "promoter_commission_settle_state": 2,
                                      "supplier_commission_settle_state": 2}], "page_ctx": ""}
            if path.endswith("/getfundsflowlist"):
                if "transaction_id" in body:
                    index = int(body["transaction_id"][-1])
                    keys = [key for key, row in flows.items() if row[0] == order_ids[index]]
                else:
                    day = datetime.fromtimestamp(body["start_time"], tz=SHANGHAI).date()
                    keys = [key for key, row in flows.items() if row[4].date() == day]
                return {"errcode": 0, "flow_ids": keys, "has_more": False}
            if path.endswith("/getfundsflowdetail"):
                key = str(body["flow_id"])
                order_id, kind, direction, cents, moment = flows[key]
                refs = [{"related_type": 2, "aftersale_id": refund_id}] if kind == 3 else [{"related_type": 1, "order_id": order_id}]
                return {"errcode": 0, "funds_flow": {"flow_id": key, "funds_type": kind, "flow_type": direction, "amount": cents,
                                       "bookkeeping_time": moment.isoformat(), "related_info_list": refs}}

        self.trade_error = provider
        self.trade_now = refunded + timedelta(days=1, hours=8)
        periods_url = self.trade_prefix + "/fund-periods"
        for moment in (booked, refunded):
            params = {"store_id": str(self.stores[0]), "day": moment.date().isoformat()}
            added = self.client.post(periods_url, headers=self.merchant_headers, json=params)
            self.assertEqual(added.status_code, 202, added.text)
        self.assertEqual(self.tick_shop_worker(SETTLEMENT_STREAM, batches=8)["failed"], 0)

        merchant_report = f"{self.session_url}/{ids[0]}/wechat-shop-report"
        platform_report = f"{self.report_url}/{ids[0]}/wechat-shop-report"
        report = read(merchant_report, self.merchant_headers, tab="funds")
        self.assertEqual(report["summary"]["refund_cents"], 500)
        self.assertEqual(report["summary"], read(platform_report, self.admin_headers)["summary"])
        self.assertEqual({row["booked_day"] for row in report["items"]}, {booked.date().isoformat(), refunded.date().isoformat()})
        self.assertEqual(self.client.get(merchant_report, headers=peer_headers).status_code, 404)

        merchant_compare = "/api/v1/merchant/live/shop-comparison"
        self.assertEqual({row["session_id"] for row in read(merchant_compare, self.merchant_headers)["items"]}, set(ids))
        self.assertEqual([row["session_id"] for row in read(merchant_compare, peer_headers)["items"]], [peer_scene_id])
        platform_compare = "/api/v1/platform/live/shop-comparison"
        self.assertEqual([row["session_id"] for row in read(platform_compare, self.admin_headers, store_id=peer_id)["items"]],
                         [peer_scene_id])
        products = "/api/v1/merchant/live/shop-products"
        [sku] = read(products, self.merchant_headers, level="sku")["items"]
        self.assertEqual((sku["sku_id"], sku["session_count"], sku["paid_quantity"], sku["refund_quantity"], sku["refund_cents"]),
                         (self.shop_sku_id, 2, 6, 1, 500))
        for url, sheet, index, expected in ((merchant_compare, "场次汇总", 1, "<v>5</v>"),
                                            (products, "场次 SKU", 2, self.shop_sku_id)):
            export = self.client.get(url + "/export", headers=self.merchant_headers)
            self.assertEqual(export.status_code, 200)
            with ZipFile(BytesIO(export.content)) as book:
                self.assertIn(sheet, book.read("xl/workbook.xml").decode())
                joined = book.read(f"xl/worksheets/sheet{index}.xml").decode()
                self.assertIn(expected, joined)
                self.assertTrue(all(scene in joined for scene in ids))
                self.assertNotIn(peer_scene_id, joined)

        self.assertEqual(self.tick_shop_worker("orders", "refunds")["failed"], 0)
        with patch("app.services.wechat_shop_readiness.utc_now", return_value=self.trade_now), patch(
            "app.services.wechat_shop_readiness.monitor_heartbeat", return_value=self.trade_now.isoformat(),
        ):
            readiness = read(f"{self.trade_prefix}/operations/readiness/{self.stores[0]}", self.merchant_headers,
                             session_id=ids[0], day=refunded.date().isoformat())
        self.assertEqual(readiness["status"], "manual", readiness["automatic"])
        self.assertEqual(readiness["summary"], {"passed": 9, "blocked": 0, "manual": 4})

    def test_first_shop_pilot_isolates_stores_and_pauses_only_the_entry(self):
        from app.core.config import get_settings
        from app.scripts.check_wechat_shop_real import sample_checks
        from app.services.wechat_shop_connection import save_connection
        from app.services.wechat_shop_settlement import published_through

        self.mock_automatic_trade()
        self.addCleanup(self.clear_pilot_decisions)
        self.enterContext(patch.object(get_settings(), "wechat_shop_pilot_test_consumer_ids", [self.user_id]))
        self.enterContext(patch("app.services.wechat_shop_readiness.monitor_heartbeat", return_value=utc_now().isoformat()))
        self.assertEqual(self.tick_shop_worker("orders", "refunds")["failed"], 0)
        redis_client.set(HEARTBEAT_KEYS["settlement"], utc_now().isoformat(), ex=300)

        day = published_through(self.trade_now).date() - timedelta(days=1)
        store_1, store_2 = self.stores
        product_1, product_2 = self.products
        finder = "sphFirstPilot"
        mapping = {"shop_appid": self.shop_appid, "shop_product_id": self.shop_product_id, "shop_sku_id": self.shop_sku_id}
        binding = f"/api/v1/merchant/live/products/{product_1}/wechat-shop"
        verified = self.client.put(binding, headers=self.merchant_headers, json=mapping)
        self.assertEqual(verified.status_code, 200, verified.text)
        scene = self.start_session(self.session_body(wechat_channels={"finder_id": finder}))
        native = self.start_session()
        peer_credentials = ShopCredentials(appid="wxabcdef0123456789", appsecret="b" * 32)
        with SessionLocal.begin() as db:
            owner = User(nickname="灰度演练第二店商家")
            db.add(owner)
            db.flush()
            merchant = Merchant(owner_user_id=owner.id, business_name="灰度演练第二店", status="approved",
                                qualification_status="approved")
            db.add(merchant)
            db.flush()
            db.get(Store, store_2).merchant_id = merchant.id
            token, _ = create_access_token(owner.id, merchant.id)
            peer_headers = {"Authorization": "Bearer " + token}
            peer_connection = save_connection(db, store_2, peer_credentials, "connected", "第二试点小店")
            db.add(WechatShopProductBinding(product_id=product_2, shop_appid=peer_credentials.appid,
                                            shop_product_id=self.shop_product_id, shop_sku_id=self.shop_sku_id,
                                            verification_status="verified", verification_generation=peer_connection.generation))
            db.add(WechatShopLiveBinding(session_id=UUID(scene), store_id=store_1, shop_appid=self.shop_appid,
                                         finder_id=finder, live_id="export/first-pilot", verified_at=self.trade_now))
            db.add(WechatShopPeriod(store_id=store_1, shop_appid=self.shop_appid, day=day,
                                    generation=1, published_generation=1, published_at=self.trade_now))
        peer_created = self.create_session(self.session_body(store_id=store_2, products=[product_2],
                                           wechat_channels={"finder_id": "sphPeerPilot"}), headers=peer_headers)
        self.assertEqual(peer_created.status_code, 201, peer_created.text)
        peer = peer_created.json()["id"]
        self.assertEqual(self.action(peer, "start", headers=peer_headers).status_code, 200)
        self.configured_registry[store_2] = peer_credentials

        pilot = self.trade_admin + "/operations/pilot"
        direct = f"{self.public_url}/{scene}"
        private = direct + "/pilot-preview"
        readiness = self.trade_admin + f"/operations/readiness/{store_1}"
        target = {"store_id": str(store_1), "session_id": scene, "day": day.isoformat()}
        params = {"session_id": scene, "day": day.isoformat()}

        def decision(action, revision, scope=target, headers=self.admin_headers):
            return self.client.post(pilot, headers=headers, json={
                "action": action, "revision": revision, "note": "双店自动化演练", **scope,
            })

        def admin_state():
            response = self.client.get(pilot, headers=self.admin_headers)
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()

        def listed():
            response = self.client.get(self.public_url, params={"limit": 100})
            self.assertEqual(response.headers["cache-control"], "no-store")
            return {row["id"] for row in response.json()["items"]}

        def expect(response, status):
            self.assertEqual(response.status_code, status, response.text)
            return response

        self.assertEqual(admin_state()["revision"], 0)
        self.assertIn(native, listed())
        self.assertTrue({scene, peer}.isdisjoint(listed()))
        expect(self.client.get(direct), 404)
        expect(decision("preview", 0, headers=peer_headers), 401)
        expect(decision("open", 0), 409)
        expect(decision("preview", 0, {**target, "session_id": peer}), 404)
        expect(decision("preview", 0), 204)
        expect(decision("preview", 0), 409)
        expect(decision("open", 1), 409)
        expect(self.client.get(private), 401)
        expect(self.client.get(private, headers=self.other_headers), 404)
        expect(self.client.get(f"{self.public_url}/{peer}/pilot-preview", headers=self.headers), 404)
        previewed = expect(self.client.get(private, headers=self.headers), 200)
        self.assertEqual(previewed.headers["cache-control"], "no-store")
        self.assertEqual(previewed.json()["products"][0]["wechat_shop"]["shop_product_id"], self.shop_product_id)
        expect(self.client.get(direct), 404)
        self.assertIsNone(self.click(scene, product_1))

        checklist = expect(self.client.get(readiness, headers=self.admin_headers, params=params), 200).json()
        for item in checklist["manual"]:
            expect(self.client.put(readiness + "/manual", headers=self.admin_headers, params=params, json={
                "kind": item["id"], "status": "passed", "scope": item["scope"], "note": "隔离环境的模拟验收证据",
            }), 204)
        expect(decision("open", 1), 204)
        self.assertTrue({native, scene} <= listed())
        self.assertNotIn(peer, listed())
        expect(self.client.get(f"{self.public_url}/{peer}"), 404)
        public = expect(self.client.get(direct), 200)
        self.assertNotIn("wechat_shop_attribution", public.json())
        self.assertTrue(self.click(scene, product_1))
        expect(decision("preview", 2, {**target, "store_id": str(store_2), "session_id": peer}), 409)

        with SessionLocal.begin() as db:
            db.get(WechatShopProductBinding, product_1).shop_sku_id = "90071992547409937"
        expect(self.client.get(direct), 404)
        self.assertFalse(admin_state()["watch"]["eligible"])
        with SessionLocal.begin() as db:
            db.get(WechatShopProductBinding, product_1).shop_sku_id = self.shop_sku_id
        expect(self.client.get(direct), 200)

        expect(decision("pause", 2, {}), 204)
        expect(self.client.get(direct), 404)
        expect(self.client.get(private, headers=self.headers), 404)
        self.assertNotIn(scene, listed())
        self.assertIsNone(self.click(scene, product_1))
        self.assertTrue(self.click(native, product_1))
        with SessionLocal.begin() as db:
            db.get(LiveSession, UUID(scene)).wechat_finder_id = None
        expect(self.client.get(direct), 404)
        with SessionLocal.begin() as db:
            db.get(LiveSession, UUID(scene)).wechat_finder_id = finder

        self.configured_registry.pop(store_2)
        self.trade_now += timedelta(minutes=10)
        self.trade_time = int(self.trade_now.timestamp()) - 180
        order_id, refund_id = "190300000000091701", "190500000000091701"
        self.add_shop_order(order_id)
        paid = self.trade_orders[order_id]["order_detail"]
        paid["pay_info"]["transaction_id"] = "simulated-pilot-transaction"
        paid["ext_info"] = {
            "order_scene": 2, "finder_id": finder, "live_id": "export/first-pilot",
        }
        self.trade_refunds[refund_id] = {
            "after_sale_order_id": refund_id, "order_id": order_id, "status": "MERCHANT_REFUND_SUCCESS",
            "create_time": self.trade_time, "update_time": self.trade_time, "refund_info": {"amount": 500},
        }
        self.assertEqual(self.tick_shop_worker("orders", "refunds")["failed"], 0)
        with SessionLocal() as db:
            order = db.query(WechatShopOrder).filter_by(store_id=store_1, order_id=order_id).one()
            self.assertEqual(db.query(WechatShopRefund).filter_by(store_id=store_1, refund_id=refund_id).count(), 1)
            snapshot_id = order.id
            job = db.get(WechatShopSettlementJob, snapshot_id)
            self.assertIsNotNone(job)
            self.trade_now = max(self.trade_now, job.due_at)

        def settlement_provider(path, payload):
            if path.endswith("/listorderflow"):
                return {"errcode": 0, "data_list": [{"order_id": order_id, "order_settle_state": 1}], "page_ctx": ""}
            if path.endswith("/getfundsflowlist"):
                return {"errcode": 0, "flow_ids": [], "has_more": False}

        self.trade_error = settlement_provider
        with patch("app.services.wechat_shop_settlement.utc_now", return_value=self.trade_now):
            self.assertEqual(self.tick_shop_worker("settlement")["failed"], 0)
        with SessionLocal() as db:
            self.assertIsNotNone(db.get(WechatShopSettlement, snapshot_id))
        workbench = admin_state()
        self.assertEqual([event["state"] for event in workbench["history"]], ["paused", "open", "preview"])
        self.assertEqual(workbench["watch"]["metrics"]["paid_orders"], 1)
        self.assertIsNotNone(workbench["watch"]["period_id"])
        evidence = SimpleNamespace(shop_order=order_id, shop_refund=refund_id, native_order=None, day=day)
        with SessionLocal.begin() as db:
            room = db.get(LiveSession, UUID(scene))
            self.assertEqual([row["status"] for row in sample_checks(db, evidence, room, self.shop_appid)],
                             ["passed", "passed", "blocked"])
            period = db.scalar(select(WechatShopPeriod).where(
                WechatShopPeriod.store_id == store_1, WechatShopPeriod.shop_appid == self.shop_appid, WechatShopPeriod.day == day,
            ))
            db.add(WechatShopPeriodFlow(period_id=period.id, generation=period.published_generation, flow_id="pilot-refund",
                                        order_refs=[order_id], refund_refs=[refund_id], order_snapshot_id=snapshot_id,
                                        outcome="matched", imported_at=self.trade_now, dirty=False))
            db.flush()
            self.assertEqual([row["status"] for row in sample_checks(db, evidence, room, self.shop_appid)],
                             ["passed", "passed", "passed"])
            unrelated = db.get(LiveSession, UUID(peer))
            self.assertTrue(all(row["status"] == "blocked" for row in sample_checks(db, evidence, unrelated, self.shop_appid)))

    @staticmethod
    def clear_pilot_decisions():
        with SessionLocal.begin() as db:
            db.execute(delete(WechatShopPilotEvent))

    def test_real_trial_evidence_rejects_a_refund_from_another_store_in_the_same_order(self):
        from app.core.config import get_settings
        from app.models.after_sales import AfterSaleRequest
        from app.models.order import ConsumerOrder, MerchantOrder
        from app.models.refund import RefundEvent, RefundRecord
        from app.scripts.check_wechat_shop_real import sample_checks

        payload = self.payload(items=[{"product_id": str(product), "quantity": 1} for product in self.products])
        response = self.place(payload)
        self.assertEqual(response.status_code, 201, response.text)
        paid = response.json()
        total = int(Decimal(paid["total_amount"]) * 100)
        self.assertEqual(self.mark_verified_payment(paid["id"], total), "applied")
        scene_id = UUID(self.start_session())
        self.enterContext(patch.object(get_settings(), "wechat_appid", "CI_APP"))
        self.enterContext(patch.object(get_settings(), "wechat_pay_mchid", "CI_MCH"))
        with SessionLocal.begin() as db:
            order = db.get(ConsumerOrder, UUID(paid["id"]))
            room = db.get(LiveSession, scene_id)
            refs = {}
            for child in db.scalars(select(MerchantOrder).where(MerchantOrder.consumer_order_id == order.id)):
                request = AfterSaleRequest(merchant_order_id=child.id, consumer_user_id=order.user_id,
                                           requested_amount=Decimal("1.00"), reason="模拟退款")
                db.add(request)
                db.flush()
                record = RefundRecord(consumer_order_id=order.id, after_sale_request_id=request.id,
                                      out_refund_no=uuid4().hex, original_transaction_id=order.wx_transaction_id,
                                      total_cents=total, refund_cents=100, state="succeeded", verified_at=utc_now())
                db.add(record)
                db.flush()
                db.add(RefundEvent(refund_id=record.id, source="callback", action="succeeded", provider_event_id=uuid4().hex))
                refs[child.store_id] = record.out_refund_no
            db.flush()
            evidence = SimpleNamespace(shop_order=None, native_order=order.id, native_refund=refs[self.stores[0]])
            self.assertEqual([row["status"] for row in sample_checks(db, evidence, room, None)], ["passed", "passed"])
            evidence.native_refund = refs[self.stores[1]]
            self.assertEqual([row["status"] for row in sample_checks(db, evidence, room, None)], ["passed", "blocked"])

    def test_shop_pilot_readiness_checks_scopes_and_manual_results(self):
        self.mock_automatic_trade()
        store = str(self.stores[0])
        finder = "sphReadinessPilot"
        scene = self.start_session(self.session_body(wechat_channels={"finder_id": finder}))
        empty_scene = self.create_session(self.session_body(title="另一个验收场次")).json()["id"]
        path = self.trade_prefix + "/operations/readiness"
        admin = self.trade_admin + "/operations/readiness"
        url = path + "/" + store

        def fetch(url, headers=self.merchant_headers, **params):
            reply = self.client.get(url, params=params, headers=headers)
            self.assertEqual(reply.status_code, 200, reply.text)
            return reply.json()

        def check(checklist, key):
            return next(item for item in checklist if item["id"] == key)

        self.assertIn(store, [row["id"] for row in fetch(path + "/stores")])
        self.assertIn(store, [row["id"] for row in fetch(admin + "/stores", self.admin_headers)])
        workbench = fetch(self.trade_admin + "/operations", self.admin_headers, store_id=store)
        self.assertEqual([row["id"] for row in workbench["items"]], [store])
        self.assertEqual(self.client.get(url, headers=self.foreign_merchant).status_code, 404)
        self.assertEqual(self.client.get(admin + "/" + store, headers=self.merchant_headers).status_code, 401)
        initial = fetch(url, session_id=scene)
        self.assertEqual(initial["status"], "blocked")
        self.assertEqual(check(initial["automatic"], "connection")["status"], "passed")
        self.assertEqual(check(initial["automatic"], "mapping")["status"], "blocked")
        self.assertEqual(check(initial["automatic"], "scene")["status"], "blocked")
        self.assertEqual(initial["summary"]["manual"], 4)

        item = check(initial["manual"], "channels")
        decision = {"kind": item["id"], "status": "passed", "note": "隔离模拟的人工记录", "scope": item["scope"]}
        manual = url + "/manual"
        self.assertEqual(self.client.put(manual, headers=self.foreign_merchant, params={"session_id": scene}, json=decision).status_code, 404)
        self.assertEqual(self.client.put(manual, headers=self.merchant_headers, params={"session_id": empty_scene},
                                         json=decision).status_code, 409)
        recorded = self.client.put(manual, headers=self.merchant_headers, params={"session_id": scene}, json=decision)
        self.assertEqual(recorded.status_code, 204, recorded.text)
        self.assertEqual(self.client.put(manual, headers=self.merchant_headers, params={"session_id": scene},
                                         json=decision).status_code, 409)
        platform = fetch(admin + "/" + store, self.admin_headers, session_id=scene)
        actual = check(platform["manual"], "channels")
        self.assertEqual((actual["status"], actual["result"]["note"]), ("passed", "隔离模拟的人工记录"))
        self.assertEqual(check(fetch(url, session_id=empty_scene)["manual"], "channels")["status"], "manual")
        day_changed = fetch(url, session_id=scene, day=(self.trade_now.astimezone(SHANGHAI).date() - timedelta(days=10)).isoformat())
        self.assertNotEqual(check(day_changed["manual"], "shop_trade")["scope"], check(initial["manual"], "shop_trade")["scope"])
        self.assertEqual(check(day_changed["manual"], "channels")["status"], "passed")

    def test_shop_worker_resumes_an_interrupted_manual_page_under_the_same_lease(self):
        self.mock_automatic_trade()
        for offset in range(9):
            self.add_shop_order(str(90071992547420300 + offset))
        bounds = {"start_at": (self.trade_now - timedelta(hours=1)).isoformat(),
                  "end_at": (self.trade_now - timedelta(minutes=1)).isoformat()}
        first = self.sync_trade("orders", **bounds)
        self.assertEqual(first["processed"], 8)
        self.assertEqual(self.tick_shop_worker("orders")["batches"], 0)
        with SessionLocal.begin() as db:
            state = db.get(WechatShopSync, (self.stores[0], self.shop_appid, "orders"))
            state.lease, state.lease_until = uuid4(), self.trade_now + timedelta(minutes=2)
        self.trade_now += timedelta(minutes=1)
        self.assertEqual(self.tick_shop_worker("orders")["batches"], 0)
        competing = self.client.post(self.sync_url, headers=self.merchant_headers, json={"kind": "orders"})
        self.assertEqual(competing.status_code, 409)
        self.trade_now += timedelta(minutes=1)
        self.assertEqual(self.tick_shop_worker("orders"), {"batches": 1, "failed": 0})
        resumed, _ = self.shop_sync_status("orders")
        self.assertEqual(resumed["processed"], 9)
        self.assertIsNone(resumed["checkpoint"])
        self.assertEqual(resumed["last_success_at"], self.trade_now.isoformat())
        order_calls = [body for path, body in self.shop_requests if path.endswith("/order/list/get")]
        self.assertEqual(len(order_calls), 1)
        self.assertEqual(self.client.get(self.trade_prefix + "/records/orders", headers=self.merchant_headers).json()["total"], 9)

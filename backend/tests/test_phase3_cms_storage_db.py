"""Phase 3 tests: S3/OSS/COS SigV4 object storage abstraction, Home CMS banners/settings, and production readiness."""

import os
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from pydantic import SecretStr

import storefront_test_support as affiliate_fixtures
from app.core import object_storage
from app.core.config import get_settings


class ObjectStorageSigV4UnitTests(unittest.TestCase):
    def test_sign_s3_v4_headers_produces_valid_authorization_header(self):
        fixed_now = datetime(2026, 12, 18, 12, 0, 0, tzinfo=timezone.utc)
        headers = object_storage.sign_s3_v4_headers(
            "PUT",
            "https://oss-cn-chengdu.aliyuncs.com/zrgg-bucket/media/sample.webp",
            region="cn-chengdu",
            access_key="AKIA_TEST_KEY",
            secret_key="SECRET_TEST_VALUE",
            payload=b"webp-binary-data",
            content_type="image/webp",
            now=fixed_now,
        )
        self.assertEqual(headers["x-amz-date"], "20261218T120000Z")
        self.assertEqual(headers["Content-Type"], "image/webp")
        self.assertIn("AWS4-HMAC-SHA256 Credential=AKIA_TEST_KEY/20261218/cn-chengdu/s3/aws4_request", headers["Authorization"])
        self.assertIn("SignedHeaders=content-type;host;x-amz-content-sha256;x-amz-date", headers["Authorization"])

    def test_s3_put_and_cdn_url_when_enabled(self):
        fake = get_settings().model_copy(update={
            "media_storage_backend": "s3",
            "media_s3_endpoint": "https://cos.ap-chengdu.myqcloud.com",
            "media_s3_bucket": "zrgg-prod",
            "media_s3_region": "ap-chengdu",
            "media_s3_access_key": "AK_DEMO",
            "media_s3_secret_key": SecretStr("SK_DEMO"),
            "media_s3_prefix": "catalog",
            "media_public_base_url": "https://cdn.zrgg.example",
        })
        with patch.object(object_storage, "get_settings", return_value=fake):
            self.assertTrue(object_storage.is_s3_enabled())
            self.assertEqual(
                object_storage.public_cdn_url("abc.webp"),
                "https://cdn.zrgg.example/catalog/abc.webp",
            )
            summary = object_storage.s3_configured_summary()
            self.assertTrue(summary["s3_active"])
            self.assertEqual(summary["bucket"], "zrgg-prod")


@unittest.skipUnless(os.environ.get("XIANLINJI_RUN_DB_TESTS") == "1", "Requires isolated PostgreSQL")
class Phase3HomeCmsAndReadinessTests(unittest.TestCase):
    fixture = affiliate_fixtures.AffiliateDatabaseTests
    setUp = fixture.setUp

    def test_home_cms_banners_hot_searches_and_readiness(self):
        # 1. Create active & inactive banners
        b1 = self.client.post(
            "/api/v1/platform/storefront/banners",
            json={
                "kicker": "冬至贡耕",
                "title": "川南高山现采专场",
                "headline": "受邀会员尊享包邮",
                "caption": "海拔 680 米山泉灌溉，清晨采摘冷链直达",
                "image_url": "/static/storefront/strawberry-gallery-banner.jpg",
                "link_type": "membership",
                "link_target": "",
                "sort_order": 0,
                "is_active": True,
            },
            headers=self.admin_headers,
        )
        self.assertEqual(b1.status_code, 201, b1.text)
        b1_id = b1.json()["id"]

        b2 = self.client.post(
            "/api/v1/platform/storefront/banners",
            json={
                "kicker": "下线草稿",
                "title": "草稿活动",
                "headline": "",
                "caption": "",
                "link_type": "none",
                "link_target": "",
                "sort_order": 1,
                "is_active": False,
            },
            headers=self.admin_headers,
        )
        self.assertEqual(b2.status_code, 201, b2.text)

        # 2. Save hot searches & private club copy
        cfg = self.client.put(
            "/api/v1/platform/storefront/settings",
            json={
                "hot_searches": ["贡耕甜玉米", "霜打青菜", "冬至礼盒"],
                "club_banner_copy": "自戎贡耕会员邀请制 · 凭码立得 200 积分与 ¥15 无门槛礼券",
            },
            headers=self.admin_headers,
        )
        self.assertEqual(cfg.status_code, 200, cfg.text)

        # 3. Public home-config only returns active banners + updated hot searches
        pub = self.client.get("/api/v1/storefront/home-config")
        self.assertEqual(pub.status_code, 200, pub.text)
        data = pub.json()
        banner_ids = [item["id"] for item in data["banners"]]
        self.assertIn(b1_id, banner_ids)
        self.assertNotIn(b2.json()["id"], banner_ids)
        self.assertEqual(data["hot_searches"], ["贡耕甜玉米", "霜打青菜", "冬至礼盒"])
        self.assertIn("200 积分", data["club_banner_copy"])

        # 4. Patch & delete banner cleanly
        patched = self.client.patch(
            f"/api/v1/platform/storefront/banners/{b1_id}",
            json={"headline": "满99包邮直达"},
            headers=self.admin_headers,
        )
        self.assertEqual(patched.status_code, 200)
        self.assertEqual(patched.json()["headline"], "满99包邮直达")

        deleted = self.client.delete(f"/api/v1/platform/storefront/banners/{b1_id}", headers=self.admin_headers)
        self.assertEqual(deleted.status_code, 204)

        # 5. Readiness check endpoint returns full checklist
        ready = self.client.get("/api/v1/platform/readiness", headers=self.admin_headers)
        self.assertEqual(ready.status_code, 200, ready.text)
        body = ready.json()
        keys = {item["key"] for item in body["checks"]}
        self.assertTrue({"database_redis", "private_membership_gate", "object_storage", "wechat_pay_v3", "live_streaming"}.issubset(keys))

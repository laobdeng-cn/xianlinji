"""The real-account checks must preserve the configured TLS target and perform GET only."""

from unittest import TestCase
from unittest.mock import patch

import httpx

from app.scripts.check_wechat_shop_real import PAY_NOTIFY, REFUND_NOTIFY, check_tls, public_https


class RealShopPreflightTests(TestCase):
    def test_https_root_and_callbacks(self):
        root = "https://trial.example.test"
        self.assertEqual(public_https(root + "/"), root)
        self.assertEqual(public_https(root + REFUND_NOTIFY, REFUND_NOTIFY), root + REFUND_NOTIFY)
        for url in (None, "http://trial.example.test", "https://127.0.0.1",
                    "https://user@trial.example.test", root + ":8443", root + "/health", root + "?x=1"):
            with self.subTest(url=url):
                self.assertIsNone(public_https(url))
        self.assertIsNone(public_https(root + "/refund-notify", REFUND_NOTIFY))

    def test_tls_checks_get_the_expected_paths_and_keep_payment_mismatch_visible(self):
        root = "https://trial.example.test"
        seen = []

        def handler(request):
            seen.append((request.method, request.url.path))
            if request.url.path == "/health/dependencies":
                return httpx.Response(200, json={"services": {"postgres": "ok", "redis": "ok"}})
            if request.url.path == "/api/v1/payments/capabilities":
                return httpx.Response(200, json={"wechat_pay_enabled": False})
            if request.url.path == PAY_NOTIFY:
                return httpx.Response(405, headers={"Allow": "PUT,POST"})
            return httpx.Response(302, headers={"Location": root + REFUND_NOTIFY})

        client = httpx.Client(transport=httpx.MockTransport(handler))
        with patch("app.scripts.check_wechat_shop_real.httpx.Client", return_value=client):
            checks = check_tls(root, root + PAY_NOTIFY, root + REFUND_NOTIFY, enabled=True)
        self.assertEqual([check["status"] for check in checks], ["blocked", "passed", "blocked"])
        self.assertEqual(seen, [("GET", path) for path in (
            "/health/dependencies", "/api/v1/payments/capabilities", PAY_NOTIFY, REFUND_NOTIFY,
        )])

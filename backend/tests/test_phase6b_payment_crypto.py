"""Synthetic cryptography-only verification; never generates real payment state."""
import base64
import json
import secrets
import time
import unittest
from unittest.mock import patch
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.services.wechatpay import GatewayError, WechatPay


class PaymentCryptoTests(unittest.TestCase):
    def setUp(self):
        self.private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.key_id = "PUB_KEY_ID_CI"
        self.key = secrets.token_bytes(32)
        self.gateway = object.__new__(WechatPay)
        self.gateway.public = self.private.public_key()
        self.gateway.private = self.private
        self.gateway.key_id = self.key_id
        self.gateway.aes = AESGCM(self.key)
        self.gateway.appid = "wx-test-only"
        self.gateway.mchid = "1900000001"
        self.gateway.serial = "CI-merchant-serial"

    def sign_headers(self, body: bytes, *, timestamp: str | None = None, serial: str | None = None):
        stamp = timestamp or str(int(time.time()))
        nonce = "ci-nonce-unique-12345"
        payload = stamp.encode() + b"\n" + nonce.encode() + b"\n" + body + b"\n"
        sig = self.private.sign(payload, padding.PKCS1v15(), hashes.SHA256())
        return {
            "wechatpay-timestamp": stamp,
            "wechatpay-nonce": nonce,
            "wechatpay-serial": serial or self.key_id,
            "wechatpay-signature": base64.b64encode(sig).decode(),
        }

    def callback(self, *, result: dict | None = None):
        data = result or {"trade_state": "SUCCESS", "out_trade_no": "a" * 32}
        nonce = secrets.token_urlsafe(9)[:12]
        associated_data = "payment"
        ciphertext = self.gateway.aes.encrypt(nonce.encode(), json.dumps(data).encode(), associated_data.encode())
        envelope = {
            "id": "EVT_CI_0001", "event_type": "TRANSACTION.SUCCESS",
            "resource": {
                "algorithm": "AEAD_AES_256_GCM",
                "ciphertext": base64.b64encode(ciphertext).decode(),
                "nonce": nonce, "associated_data": associated_data,
            },
        }
        raw = json.dumps(envelope, separators=(",", ":")).encode()
        return self.sign_headers(raw), raw

    def test_verified_decryption(self):
        headers, raw = self.callback()
        event_id, data = self.gateway.decode_callback(headers, raw)
        self.assertEqual(event_id, "EVT_CI_0001")
        self.assertEqual(data["trade_state"], "SUCCESS")

    def test_tamper_rejected(self):
        headers, raw = self.callback()
        with self.assertRaises(GatewayError):
            self.gateway.decode_callback(headers, raw + b"x")

    def test_wrong_public_key_id_rejected(self):
        headers, raw = self.callback()
        headers["wechatpay-serial"] = "PUB_KEY_ID_WRONG"
        with self.assertRaises(GatewayError):
            self.gateway.decode_callback(headers, raw)

    def test_stale_timestamp_rejected(self):
        headers, raw = self.callback()
        headers = self.sign_headers(raw, timestamp=str(int(time.time()) - 900))
        with self.assertRaises(GatewayError):
            self.gateway.decode_callback(headers, raw)

    def test_invalid_encrypted_payload_rejected(self):
        headers, raw = self.callback()
        envelope = json.loads(raw)
        envelope["resource"]["ciphertext"] = base64.b64encode(b"invalid ciphertext").decode()
        tampered = json.dumps(envelope).encode()
        with self.assertRaises(GatewayError):
            self.gateway.decode_callback(self.sign_headers(tampered), tampered)

    def test_request_signature_validates_with_rsa(self):
        message = "POST\n/v3/pay/transactions/jsapi\n1111111111\nnonce\n{}\n"
        signature = base64.b64decode(self.gateway.sign(message))
        self.private.public_key().verify(signature, message.encode(), padding.PKCS1v15(), hashes.SHA256())


if __name__ == "__main__":
    unittest.main()

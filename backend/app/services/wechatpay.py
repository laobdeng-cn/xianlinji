"""WeChat Pay API v3 direct merchant client, signature verification and AES-GCM.

Never trust the miniapp's requestPayment callback as proof of settlement.
Requires explicit activation, merchant RSA key and pinned WeChat Pay public key.
"""
import base64
import binascii
import json
import re
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import httpx
from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import HTTPException

from app.core.config import get_settings


API_HOST = "https://api.mch.weixin.qq.com"
MAX_PAYLOAD_BYTES = 64 * 1024


def merchant_credentials_configured() -> bool:
    s = get_settings()
    return all((
        s.wechat_appid, s.wechat_pay_mchid, s.wechat_pay_merchant_serial, s.wechat_pay_private_key_path,
        s.wechat_pay_public_key_id, s.wechat_pay_public_key_path, s.wechat_pay_apiv3_key,
    ))


def configured() -> bool:
    s = get_settings()
    return s.wechat_pay_enabled and bool(s.wechat_pay_notify_url) and merchant_credentials_configured()


class GatewayError(Exception):
    """Payment gateway unavailable, malformed response, or unverified signature."""


class WechatPayV3Client:
    def __init__(self):
        s = get_settings()
        if not merchant_credentials_configured():
            raise HTTPException(503, "微信支付商户 API 凭证尚未配置")
        self.appid = str(s.wechat_appid)
        self.mchid = str(s.wechat_pay_mchid)
        self.serial = str(s.wechat_pay_merchant_serial)
        self.key_id = str(s.wechat_pay_public_key_id)
        if not re.fullmatch(r"PUB_KEY_ID_[0-9A-Za-z]+", self.key_id):
            raise HTTPException(503, "微信支付公钥 ID 配置错误")
        key = s.wechat_pay_apiv3_key.get_secret_value().encode()
        if len(key) != 32:
            raise HTTPException(503, "微信 API v3 对称密钥必须是 32 字节")
        self.aes = AESGCM(key)
        try:
            private = serialization.load_pem_private_key(Path(str(s.wechat_pay_private_key_path)).read_bytes(), password=None)
            public = serialization.load_pem_public_key(Path(str(s.wechat_pay_public_key_path)).read_bytes())
        except (ValueError, OSError) as exc:
            raise HTTPException(503, "微信支付证书或密钥文件无法读取") from exc
        if not isinstance(private, rsa.RSAPrivateKey) or not isinstance(public, rsa.RSAPublicKey):
            raise HTTPException(503, "微信支付需要 RSA 私钥与公钥")
        self.private = private
        self.public = public

    def sign(self, message: str) -> str:
        signature = self.private.sign(message.encode("utf-8"), padding.PKCS1v15(), hashes.SHA256())
        return base64.b64encode(signature).decode("ascii")

    def verify(self, serial: str, timestamp: str, nonce: str, signature: str, raw: bytes) -> None:
        if serial != self.key_id:
            raise GatewayError("Unknown WeChat Pay public key identifier")
        try:
            timestamp_value = int(timestamp)
            if abs(time.time() - timestamp_value) > 300 or not 1 <= len(nonce) <= 64:
                raise GatewayError("Expired or malformed WeChat Pay signature")
            signed = f"{timestamp}\n{nonce}\n".encode() + raw + b"\n"
            self.public.verify(base64.b64decode(signature, validate=True), signed, padding.PKCS1v15(), hashes.SHA256())
        except (ValueError, binascii.Error, InvalidSignature, TypeError) as exc:
            raise GatewayError("Invalid WeChat Pay signature") from exc

    def verify_response(self, response: httpx.Response) -> None:
        headers = response.headers
        self.verify(
            headers.get("wechatpay-serial", ""), headers.get("wechatpay-timestamp", ""),
            headers.get("wechatpay-nonce", ""), headers.get("wechatpay-signature", ""),
            response.content,
        )

    def request(self, method: str, path: str, payload: dict | None = None) -> dict:
        body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False) if payload is not None else ""
        timestamp = str(int(time.time()))
        nonce = secrets.token_hex(16)
        message = f"{method}\n{path}\n{timestamp}\n{nonce}\n{body}\n"
        auth = (f'WECHATPAY2-SHA256-RSA2048 mchid="{self.mchid}",'
                f'nonce_str="{nonce}",timestamp="{timestamp}",'
                f'serial_no="{self.serial}",signature="{self.sign(message)}"')
        headers = {
            "Authorization": auth,
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Wechatpay-Serial": self.key_id,
        }
        try:
            with httpx.Client(timeout=8.0, follow_redirects=False) as client:
                resp = client.request(method, API_HOST + path, content=body.encode("utf-8") if payload is not None else None, headers=headers)
        except httpx.HTTPError as exc:
            raise GatewayError("WeChat Pay network failure; keep stock reserved") from exc
        if len(resp.content) > MAX_PAYLOAD_BYTES:
            raise GatewayError("Oversized WeChat Pay response")
        # Do not trust an unsigned success response or use an unsuccessful API result.
        if 200 <= resp.status_code < 300:
            self.verify_response(resp)
        else:
            raise GatewayError(f"WeChat Pay returned HTTP {resp.status_code}; keep stock reserved")
        if resp.status_code == 204:
            return {}
        try:
            value = resp.json()
        except ValueError as exc:
            raise GatewayError("Invalid WeChat Pay JSON response") from exc
        if not isinstance(value, dict):
            raise GatewayError("Invalid WeChat Pay response payload")
        return value


class WechatPay(WechatPayV3Client):
    def __init__(self):
        s = get_settings()
        if not configured():
            raise HTTPException(status_code=503, detail="微信支付尚未配置，当前无法发起真实付款")
        self.notify_url = str(s.wechat_pay_notify_url)
        parsed = urlparse(self.notify_url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.fragment or parsed.query or parsed.port:
            raise HTTPException(503, "支付回调必须使用独立的公开 HTTPS 地址")
        if parsed.hostname in ("localhost", "127.0.0.1", "::1") or parsed.hostname.endswith(".local"):
            raise HTTPException(503, "支付回调不能使用本机地址")
        if not parsed.path.endswith("/api/v1/payments/wechat/notify"):
            raise HTTPException(503, "支付回调路径必须是 /api/v1/payments/wechat/notify")
        super().__init__()

    def prepay(self, out_trade_no: str, total_cents: int, openid: str, expires_at: datetime) -> dict:
        if not 0 < total_cents <= 999999999999:
            raise GatewayError("Invalid amount")
        payload = {
            "appid": self.appid, "mchid": self.mchid, "description": "自戎贡耕农产品",
            "out_trade_no": out_trade_no,
            "time_expire": expires_at.astimezone(timezone.utc).isoformat(timespec="seconds"),
            "notify_url": self.notify_url,
            "amount": {"total": total_cents, "currency": "CNY"},
            "payer": {"openid": openid},
        }
        result = self.request("POST", "/v3/pay/transactions/jsapi", payload)
        prepay_id = result.get("prepay_id")
        if not isinstance(prepay_id, str) or not 1 <= len(prepay_id) <= 128:
            raise GatewayError("Missing WeChat Pay prepay_id")
        nonce = secrets.token_hex(16)
        timestamp = str(int(time.time()))
        package = f"prepay_id={prepay_id}"
        signature = self.sign(f"{self.appid}\n{timestamp}\n{nonce}\n{package}\n")
        return {"timeStamp": timestamp, "nonceStr": nonce, "package": package,
                "signType": "RSA", "paySign": signature}

    def query(self, out_trade_no: str) -> dict:
        return self.request("GET", f"/v3/pay/transactions/out-trade-no/{out_trade_no}?mchid={self.mchid}")

    def close(self, out_trade_no: str) -> None:
        self.request("POST", f"/v3/pay/transactions/out-trade-no/{out_trade_no}/close", {"mchid": self.mchid})

    def refund(self, out_refund_no: str, transaction_id: str, refund_cents: int, total_cents: int, notify_url: str) -> dict:
        """Issue a real partial/full refund with a previously persisted idempotency key."""
        if not 0 < refund_cents <= total_cents or total_cents > 999999999999:
            raise GatewayError("Invalid refund amount")
        parsed = urlparse(notify_url)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.query or parsed.fragment
                or parsed.username or parsed.password or parsed.port
                or parsed.path != "/api/v1/payments/wechat/refund-notify"
                or parsed.hostname in ("localhost", "127.0.0.1", "::1")
                or parsed.hostname.endswith(".local")):
            raise HTTPException(503, "退款结果回调必须是独立的公开 HTTPS /api/v1/payments/wechat/refund-notify")
        return self.request("POST", "/v3/refund/domestic/refunds", {
            "transaction_id": transaction_id, "out_refund_no": out_refund_no,
            "reason": "自戎贡耕售后申请",
            "notify_url": notify_url,
            "amount": {"refund": refund_cents, "total": total_cents, "currency": "CNY"},
        })

    def query_refund(self, out_refund_no: str) -> dict:
        return self.request("GET", f"/v3/refund/domestic/refunds/{out_refund_no}")

    def decode_refund_callback(self, headers, raw: bytes) -> tuple[str, dict]:
        """Validate WeChat response signature, timestamp and AES-GCM resource."""
        if not 0 < len(raw) <= MAX_PAYLOAD_BYTES:
            raise GatewayError("Invalid refund callback size")
        self.verify(
            headers.get("wechatpay-serial", ""), headers.get("wechatpay-timestamp", ""),
            headers.get("wechatpay-nonce", ""), headers.get("wechatpay-signature", ""), raw,
        )
        try:
            envelope = json.loads(raw)
            if not isinstance(envelope, dict) or envelope.get("event_type") not in (
                "REFUND.SUCCESS", "REFUND.CLOSED", "REFUND.ABNORMAL",
            ):
                raise GatewayError("Unsupported refund callback event")
            event_id = envelope["id"]
            resource = envelope["resource"]
            if not isinstance(event_id, str) or not 1 <= len(event_id) <= 100:
                raise GatewayError("Invalid refund callback event identifier")
            if resource["algorithm"] != "AEAD_AES_256_GCM":
                raise GatewayError("Unsupported refund callback cipher")
            plaintext = self.aes.decrypt(
                resource["nonce"].encode(),
                base64.b64decode(resource["ciphertext"], validate=True),
                (resource.get("associated_data") or "").encode(),
            )
            data = json.loads(plaintext)
            if not isinstance(data, dict):
                raise GatewayError("Invalid decrypted refund callback")
            if envelope["event_type"] != "REFUND." + str(data.get("refund_status")):
                raise GatewayError("Refund callback event and state disagree")
            return event_id, data
        except (ValueError, KeyError, TypeError, binascii.Error, InvalidTag) as exc:
            raise GatewayError("Invalid refund callback envelope") from exc

    def decode_callback(self, headers, raw: bytes) -> tuple[str, dict]:
        if not 0 < len(raw) <= MAX_PAYLOAD_BYTES:
            raise GatewayError("Invalid callback size")
        self.verify(headers.get("wechatpay-serial", ""), headers.get("wechatpay-timestamp", ""),
                    headers.get("wechatpay-nonce", ""), headers.get("wechatpay-signature", ""), raw)
        try:
            envelope = json.loads(raw)
            if envelope.get("event_type") != "TRANSACTION.SUCCESS":
                raise GatewayError("Unsupported callback event")
            event_id = envelope["id"]
            resource = envelope["resource"]
            if not isinstance(event_id, str) or not 1 <= len(event_id) <= 100:
                raise GatewayError("Invalid callback event id")
            if resource["algorithm"] != "AEAD_AES_256_GCM":
                raise GatewayError("Unsupported callback cipher")
            plaintext = self.aes.decrypt(
                resource["nonce"].encode(),
                base64.b64decode(resource["ciphertext"], validate=True),
                (resource.get("associated_data") or "").encode(),
            )
            decoded = json.loads(plaintext)
            if not isinstance(decoded, dict):
                raise GatewayError("Invalid callback payload")
            return event_id, decoded
        except (ValueError, binascii.Error, TypeError, KeyError, InvalidTag) as exc:
            raise GatewayError("Invalid encrypted WeChat Pay callback") from exc

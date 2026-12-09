"""Verify WeChat merchant transfer notifications and query existing bills."""

import base64
import json
import os
from hashlib import sha256
from uuid import UUID

from cryptography.exceptions import InvalidTag
from fastapi import HTTPException
from pydantic import AwareDatetime, BaseModel, Field, StrictInt, ValidationError

from app.core.config import get_settings
from app.services.commission_channel import CHANNEL_ID, MAX_RESPONSE_BYTES, ChannelResult
from app.services.wechatpay import GatewayError, WechatPayV3Client, merchant_credentials_configured

TERMINAL_STATES = {"SUCCESS": "succeeded", "FAIL": "failed", "CANCELLED": "failed"}
PENDING_STATES = {"ACCEPTED", "PROCESSING", "WAIT_USER_CONFIRM", "TRANSFERING", "CANCELING"}


def verification_enabled() -> bool:
    return (get_settings().affiliate_wechat_payout_verify_enabled
            and os.environ.get("XIANLINJI_PREPROD_SIMULATED") != "1" and merchant_credentials_configured())


def verification_gateway() -> WechatPayV3Client:
    if not verification_enabled():
        raise HTTPException(404, "当前环境未开放微信商家转账核验")
    return WechatPayV3Client()


def recipient_reference(appid: str, openid: str) -> str:
    return sha256(f"wechat:{appid}:{openid}".encode()).hexdigest()


class TransferBill(BaseModel):
    out_bill_no: str = Field(pattern=r"^[a-f0-9]{32}$")
    transfer_bill_no: str = Field(min_length=6, max_length=64, pattern=CHANNEL_ID)
    mch_id: str = Field(max_length=32, pattern=CHANNEL_ID)
    appid: str | None = Field(default=None, max_length=64, pattern=CHANNEL_ID)
    openid: str | None = Field(default=None, min_length=1, max_length=64)
    transfer_amount: StrictInt = Field(gt=0, le=999999999999)
    state: str
    update_time: AwareDatetime

    def evidence(self, *, event_id: str, appid: str) -> ChannelResult:
        return ChannelResult(
            attempt_id=UUID(hex=self.out_bill_no), account=self.mch_id, channel_appid=appid,
            recipient_ref=recipient_reference(appid, self.openid) if self.openid else "unavailable",
            amount_cents=self.transfer_amount, currency="CNY", reference=self.transfer_bill_no,
            event_id=event_id, channel_state=self.state, status=TERMINAL_STATES.get(self.state, "pending"),
            occurred_at=self.update_time,
        )


def verify_notification(gateway: WechatPayV3Client, headers, raw: bytes) -> ChannelResult:
    if not 0 < len(raw) <= MAX_RESPONSE_BYTES:
        raise GatewayError("Invalid transfer callback size")
    gateway.verify(headers.get("wechatpay-serial", ""), headers.get("wechatpay-timestamp", ""),
                   headers.get("wechatpay-nonce", ""), headers.get("wechatpay-signature", ""), raw)
    try:
        envelope = json.loads(raw)
        if (envelope["event_type"] != "MCHTRANSFER.BILL.FINISHED"
                or envelope["resource_type"] != "encrypt-resource"):
            raise GatewayError("Unsupported transfer callback event")
        resource = envelope["resource"]
        if resource["original_type"] != "mch_payment" or resource["algorithm"] != "AEAD_AES_256_GCM":
            raise GatewayError("Unsupported transfer callback resource")
        decrypted = gateway.aes.decrypt(
            resource["nonce"].encode(),
            base64.b64decode(resource["ciphertext"], validate=True),
            (resource.get("associated_data") or "").encode(),
        )
        bill = TransferBill.model_validate_json(decrypted)
        if bill.state not in TERMINAL_STATES or not bill.openid or bill.mch_id != gateway.mchid:
            raise GatewayError("Invalid transfer callback state, recipient or merchant")
        return bill.evidence(event_id=envelope["id"], appid=gateway.appid)
    except (ValueError, KeyError, TypeError, AttributeError, InvalidTag) as exc:
        raise GatewayError("Invalid transfer callback envelope") from exc


def query_wechat(gateway: WechatPayV3Client, attempt_id: UUID) -> ChannelResult:
    data = gateway.request("GET", f"/v3/fund-app/mch-transfer/transfer-bills/out-bill-no/{attempt_id.hex}")
    try:
        bill = TransferBill.model_validate(data)
        if (bill.out_bill_no != attempt_id.hex or not bill.appid
                or bill.state not in TERMINAL_STATES.keys() | PENDING_STATES):
            raise GatewayError("Unexpected WeChat transfer lookup result")
        fingerprint = sha256(bill.model_dump_json().encode()).hexdigest()
        return bill.evidence(event_id=f"query-{fingerprint}", appid=bill.appid)
    except ValidationError as exc:
        raise GatewayError("Invalid WeChat transfer lookup result") from exc

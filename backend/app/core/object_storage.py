"""S3-compatible object storage client (Aliyun OSS / Tencent COS / Cloudflare R2 / MinIO) using stdlib SigV4 + httpx."""

from __future__ import annotations

import hashlib
import hmac
import logging
from datetime import datetime, timezone
from urllib.parse import quote, urlsplit

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _hmac_sha256(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def _signing_key(secret_key: str, date_stamp: str, region: str, service: str = "s3") -> bytes:
    k_date = _hmac_sha256(("AWS4" + secret_key).encode("utf-8"), date_stamp)
    k_region = _hmac_sha256(k_date, region)
    k_service = _hmac_sha256(k_region, service)
    return _hmac_sha256(k_service, "aws4_request")


def is_s3_enabled() -> bool:
    s = get_settings()
    if s.media_storage_backend != "s3":
        return False
    secret = s.media_s3_secret_key.get_secret_value() if s.media_s3_secret_key else ""
    return bool(s.media_s3_endpoint and s.media_s3_bucket and s.media_s3_access_key and secret)


def s3_configured_summary() -> dict:
    s = get_settings()
    secret = s.media_s3_secret_key.get_secret_value() if s.media_s3_secret_key else ""
    ready = is_s3_enabled()
    missing = []
    if s.media_storage_backend == "s3":
        if not s.media_s3_endpoint:
            missing.append("MEDIA_S3_ENDPOINT")
        if not s.media_s3_bucket:
            missing.append("MEDIA_S3_BUCKET")
        if not s.media_s3_access_key:
            missing.append("MEDIA_S3_ACCESS_KEY")
        if not secret:
            missing.append("MEDIA_S3_SECRET_KEY")
    return {
        "backend": s.media_storage_backend,
        "ready": ready if s.media_storage_backend == "s3" else True,
        "s3_active": ready,
        "bucket": s.media_s3_bucket if ready else None,
        "addressing_style": s.media_s3_addressing_style,
        "cdn_base_url": s.media_public_base_url or None,
        "missing": missing,
    }


def normalize_object_key(filename: str) -> str:
    prefix = (get_settings().media_s3_prefix or "").strip("/")
    clean = filename.lstrip("/")
    return f"{prefix}/{clean}" if prefix else clean


def public_cdn_url(filename: str) -> str | None:
    base = (get_settings().media_public_base_url or "").strip().rstrip("/")
    if not base or not is_s3_enabled():
        return None
    obj_key = normalize_object_key(filename)
    return f"{base}/{quote(obj_key, safe='/')}"


def _is_ip_or_local(host: str) -> bool:
    bare = host.split(":")[0].strip("[]").lower()
    if bare in ("localhost", "127.0.0.1", "::1"):
        return True
    parts = bare.split(".")
    return len(parts) == 4 and all(p.isdigit() for p in parts)


def _object_url(object_key: str) -> str:
    s = get_settings()
    endpoint = (s.media_s3_endpoint or "").strip().rstrip("/")
    bucket = (s.media_s3_bucket or "").strip("/")
    encoded_key = quote(object_key.lstrip("/"), safe="/")
    if s.media_s3_addressing_style == "virtual" and bucket:
        parsed = urlsplit(endpoint)
        if parsed.scheme and parsed.netloc and not _is_ip_or_local(parsed.netloc):
            host = parsed.netloc if parsed.netloc.lower().startswith(f"{bucket.lower()}.") else f"{bucket}.{parsed.netloc}"
            base_path = parsed.path.rstrip("/")
            return f"{parsed.scheme}://{host}{base_path}/{encoded_key}"
    return f"{endpoint}/{bucket}/{encoded_key}"


def sign_s3_v4_headers(
    method: str,
    url: str,
    *,
    region: str,
    access_key: str,
    secret_key: str,
    payload: bytes = b"",
    content_type: str | None = None,
    now: datetime | None = None,
) -> dict[str, str]:
    """Generate AWS Signature Version 4 headers compatible with OSS/COS/R2/MinIO/S3."""
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now.strftime("%Y%m%d")

    parsed = urlsplit(url)
    host = parsed.netloc
    canonical_uri = parsed.path or "/"
    canonical_query = parsed.query
    payload_hash = _sha256_hex(payload)

    headers_to_sign: dict[str, str] = {
        "host": host,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
    }
    if content_type:
        headers_to_sign["content-type"] = content_type

    sorted_keys = sorted(headers_to_sign.keys())
    canonical_headers = "".join(f"{k}:{headers_to_sign[k].strip()}\n" for k in sorted_keys)
    signed_headers = ";".join(sorted_keys)

    canonical_request = "\n".join([
        method.upper(),
        canonical_uri,
        canonical_query,
        canonical_headers,
        signed_headers,
        payload_hash,
    ])
    credential_scope = f"{date_stamp}/{region}/s3/aws4_request"
    string_to_sign = "\n".join([
        "AWS4-HMAC-SHA256",
        amz_date,
        credential_scope,
        _sha256_hex(canonical_request.encode("utf-8")),
    ])
    signature = hmac.new(
        _signing_key(secret_key, date_stamp, region, "s3"),
        string_to_sign.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    result = {
        "x-amz-date": amz_date,
        "x-amz-content-sha256": payload_hash,
        "Authorization": (
            f"AWS4-HMAC-SHA256 Credential={access_key}/{credential_scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        ),
    }
    if content_type:
        result["Content-Type"] = content_type
    return result


def put_object(filename: str, payload: bytes, content_type: str = "application/octet-stream") -> str:
    s = get_settings()
    if not is_s3_enabled():
        raise RuntimeError("S3/OSS/COS object storage is not enabled")
    object_key = normalize_object_key(filename)
    url = _object_url(object_key)
    headers = sign_s3_v4_headers(
        "PUT",
        url,
        region=s.media_s3_region,
        access_key=s.media_s3_access_key or "",
        secret_key=s.media_s3_secret_key.get_secret_value() if s.media_s3_secret_key else "",
        payload=payload,
        content_type=content_type,
    )
    resp = httpx.put(url, content=payload, headers=headers, timeout=15.0)
    resp.raise_for_status()
    return object_key


def get_object(filename: str) -> bytes | None:
    s = get_settings()
    if not is_s3_enabled():
        return None
    object_key = normalize_object_key(filename)
    url = _object_url(object_key)
    headers = sign_s3_v4_headers(
        "GET",
        url,
        region=s.media_s3_region,
        access_key=s.media_s3_access_key or "",
        secret_key=s.media_s3_secret_key.get_secret_value() if s.media_s3_secret_key else "",
    )
    try:
        resp = httpx.get(url, headers=headers, timeout=12.0)
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        return resp.content
    except httpx.HTTPError:
        logger.warning("Failed to fetch object %s from remote S3 storage", object_key, exc_info=True)
        return None


def delete_object(filename: str) -> None:
    s = get_settings()
    if not is_s3_enabled():
        return
    object_key = normalize_object_key(filename)
    url = _object_url(object_key)
    headers = sign_s3_v4_headers(
        "DELETE",
        url,
        region=s.media_s3_region,
        access_key=s.media_s3_access_key or "",
        secret_key=s.media_s3_secret_key.get_secret_value() if s.media_s3_secret_key else "",
    )
    try:
        httpx.delete(url, headers=headers, timeout=10.0)
    except httpx.HTTPError:
        logger.warning("Failed to delete object %s from remote S3 storage", object_key, exc_info=True)

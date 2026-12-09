"""Storage and playback grants for recordings served through the API."""

import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from shutil import copyfileobj
from typing import BinaryIO
from uuid import UUID, uuid4

import jwt
from fastapi import HTTPException, UploadFile

from app.core.config import BACKEND_DIR
from app.core.product_images import KEY_PATTERN
from app.core.security import TOKEN_ISSUER, jwt_key

MEDIA_DIR = BACKEND_DIR / ".private" / "live-replays"
MAX_VIDEO_BYTES = 48 * 1024 * 1024
PLAYBACK_TTL = timedelta(minutes=15)
PLAYBACK_AUDIENCE = "xianlinji-live-replay"
VIDEO_KEY = re.compile(r"[0-9a-f]{32}\.mp4")
NO_STORE = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
logger = logging.getLogger(__name__)


def validate_video(stream: BinaryIO) -> None:
    size = stream.seek(0, 2)
    if size > MAX_VIDEO_BYTES:
        raise HTTPException(413, "回放视频不能超过 48 MB")
    stream.seek(0)
    header = stream.read(8)
    if len(header) != 8 or header[4:] != b"ftyp" or not 16 <= int.from_bytes(header[:4], "big") <= size:
        raise HTTPException(422, "请选择有效的 MP4 视频")

    offset = int.from_bytes(header[:4], "big")
    required = {b"moov", b"mdat"}
    for _ in range(4096):
        if offset == size and not required:
            stream.seek(0)
            return
        if size - offset < 8:
            break
        stream.seek(offset)
        box = stream.read(8)
        length = int.from_bytes(box[:4], "big")
        header_size = 8
        if length == 1:
            header_size = 16
            length = int.from_bytes(stream.read(8), "big")
        elif length == 0:
            length = size - offset
        if not header_size <= length <= size - offset:
            break
        if length > header_size:
            required.discard(box[4:])
        offset += length
    raise HTTPException(422, "MP4 视频文件不完整")


def save_video(file: UploadFile) -> str:
    validate_video(file.file)
    key = uuid4().hex + ".mp4"
    try:
        MEDIA_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (MEDIA_DIR / key).open("xb") as stream:
            copyfileobj(file.file, stream, length=1024 * 1024)
    except OSError as exc:
        discard(key)
        logger.exception("Unable to save a replay video")
        raise HTTPException(503, "暂时无法保存回放视频，请稍后重试") from exc
    return key


def media_path(key: str | None, *, video: bool) -> Path | None:
    if not key or not (VIDEO_KEY if video else KEY_PATTERN).fullmatch(key):
        return None
    path = MEDIA_DIR / key
    return path if path.is_file() else None


def discard(key: str | None) -> None:
    if key and (VIDEO_KEY.fullmatch(key) or KEY_PATTERN.fullmatch(key)):
        try:
            (MEDIA_DIR / key).unlink(missing_ok=True)
        except OSError:
            logger.warning("Unable to remove an unused replay upload", exc_info=True)


def playback_token(session_id: UUID, publication_id: UUID, expires_at: datetime, issued_at: datetime) -> str:
    return jwt.encode(
        {"sub": str(session_id), "publication": str(publication_id),
         "iss": TOKEN_ISSUER, "aud": PLAYBACK_AUDIENCE, "exp": expires_at, "iat": issued_at},
        jwt_key(), algorithm="HS256",
    )


def playback_claims(token: str, session_id: UUID, publication_id: UUID) -> dict | None:
    try:
        claims = jwt.decode(token, jwt_key(), algorithms=["HS256"], issuer=TOKEN_ISSUER,
                            audience=PLAYBACK_AUDIENCE, options={"require": ["sub", "exp", "publication"]})
        return claims if claims["sub"] == str(session_id) and claims["publication"] == str(publication_id) else None
    except jwt.InvalidTokenError:
        return None


def grant_started_at(claims: dict) -> datetime | None:
    issued_at = claims.get("iat")
    return datetime.fromtimestamp(issued_at, timezone.utc) if isinstance(issued_at, int) else None

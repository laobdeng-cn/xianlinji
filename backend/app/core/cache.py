"""Shared Redis client; connections are made on demand."""

from redis import Redis

from app.core.config import get_settings


redis_client = Redis.from_url(
    get_settings().redis_url,
    decode_responses=True,
    socket_connect_timeout=3,
    socket_timeout=3,
)

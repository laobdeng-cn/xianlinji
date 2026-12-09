"""Server HTTP client with safe logging for WeChat API query credentials."""

import logging

import httpx


class _WechatLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        return "api.weixin.qq.com" not in message or "access_token=" not in message


logging.getLogger("httpx").addFilter(_WechatLogFilter())


def wechat_http_client() -> httpx.Client:
    return httpx.Client(timeout=6.0, follow_redirects=False)

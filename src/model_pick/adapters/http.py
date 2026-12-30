"""Lightweight stdlib HTTP helpers."""

from __future__ import annotations

import http.client
import json
import ssl
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

DEFAULT_USER_AGENT = "model-pick/0.1 (+https://127.0.0.1:3425)"


def _is_transient_transport_error(exc: BaseException) -> bool:
    """判断是否为可重试的瞬时传输层异常（排除服务端明确的 HTTP 4xx/5xx 响应）。"""
    if isinstance(exc, urllib.error.HTTPError):
        return False
    return isinstance(
        exc,
        (
            urllib.error.URLError,
            TimeoutError,
            ssl.SSLError,
            ConnectionError,
            http.client.HTTPException,
        ),
    )


def fetch_text(
    url: str,
    timeout: int = 20,
    headers: dict[str, str] | None = None,
    *,
    retries: int = 1,
    retry_backoff_seconds: float = 0.5,
    retry_http_statuses: tuple[int, ...] = (),
    sleep_fn: Callable[[float], None] = time.sleep,
) -> str:
    """执行幂等 GET 请求；仅在遇到 SSL EOF / 代理断连 / 超时等瞬时传输异常（或显式允许的 HTTP 状态码）时轻量重试。"""
    req_headers = {"User-Agent": DEFAULT_USER_AGENT}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers, method="GET")
    max_retries = max(0, retries)
    for attempt in range(max_retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", "replace")
        except Exception as exc:
            retryable_http = (
                isinstance(exc, urllib.error.HTTPError)
                and exc.code in retry_http_statuses
            )
            if attempt < max_retries and (
                retryable_http or _is_transient_transport_error(exc)
            ):
                sleep_fn(retry_backoff_seconds * (attempt + 1))
                continue
            raise
    raise AssertionError("unreachable")


def fetch_json(
    url: str,
    timeout: int = 20,
    headers: dict[str, str] | None = None,
) -> Any:
    return json.loads(fetch_text(url, timeout=timeout, headers=headers))


def _open_url(req: urllib.request.Request, timeout: int, proxy: str | None) -> Any:
    """打开请求；显式传入 proxy 时由 ProxyHandler 完全接管代理，不再读取 HTTP(S)_PROXY 环境变量。"""
    if not proxy:
        return urllib.request.urlopen(req, timeout=timeout)
    handler = urllib.request.ProxyHandler({"http": proxy, "https": proxy})
    return urllib.request.build_opener(handler).open(req, timeout=timeout)


def post_json(
    url: str,
    payload: dict[str, Any],
    timeout: int = 15,
    headers: dict[str, str] | None = None,
    proxy: str | None = None,
) -> tuple[int, Any]:
    req_headers = {
        "User-Agent": DEFAULT_USER_AGENT,
        "Content-Type": "application/json",
    }
    if headers:
        req_headers.update(headers)
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=req_headers, method="POST")
    try:
        with _open_url(req, timeout, proxy) as resp:
            raw = resp.read().decode("utf-8", "replace")
            try:
                return resp.status, json.loads(raw)
            except json.JSONDecodeError:
                return resp.status, raw
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8", "replace")
        try:
            return err.code, json.loads(raw)
        except json.JSONDecodeError:
            return err.code, raw

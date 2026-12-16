"""Loopback binding and CSRF/Origin verification helpers."""

from __future__ import annotations

from collections.abc import Mapping
from urllib.parse import urlparse


def is_loopback_host(host: str) -> bool:
    return host in ("127.0.0.1", "localhost", "::1")


def _strip_host_port(netloc: str) -> tuple[str, int | None]:
    raw = netloc.strip()
    if raw.startswith("[") and "]" in raw:
        end = raw.index("]")
        host = raw[1:end]
        rest = raw[end + 1 :]
        port = int(rest[1:]) if rest.startswith(":") and rest[1:].isdigit() else None
        return host.lower(), port
    if ":" in raw:
        host, port_s = raw.rsplit(":", 1)
        if port_s.isdigit():
            return host.lower(), int(port_s)
    return raw.lower(), None


def validate_csrf_headers(
    headers: Mapping[str, str],
    server_port: int,
) -> tuple[bool, str]:
    """Verify Host and Origin/Referer belong to the local loopback Control Plane."""
    host_hdr = headers.get("Host") or headers.get("host") or ""
    host_name, host_port = _strip_host_port(host_hdr)
    if not is_loopback_host(host_name):
        return False, f"forbidden_host:{host_name}"
    if host_port is not None and host_port != server_port:
        return False, f"forbidden_host_port:{host_port}"

    origin = headers.get("Origin") or headers.get("origin")
    referer = headers.get("Referer") or headers.get("referer")
    source = origin or referer
    if not source:
        return False, "missing_origin_or_referer"

    parsed = urlparse(source)
    if parsed.scheme not in ("http", "https"):
        return False, "invalid_origin_scheme"
    src_host = (parsed.hostname or "").lower()
    src_port = parsed.port
    if not is_loopback_host(src_host):
        return False, f"cross_site_origin:{src_host}"
    if src_port is not None and src_port != server_port:
        return False, f"origin_port_mismatch:{src_port}"

    return True, "ok"

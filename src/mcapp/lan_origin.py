"""Which web origins may talk to the API (review finding P-02).

The API has no authentication and the box sits on a LAN, so the browser's Origin header is the only
thing keeping a foreign web page from sending commands through the operator's browser. Rule: an
Origin is trusted when it is absent, names a LAN host, is the Host the request itself was sent to
(only when that host is a LAN name or the box's public TLS name, which refuses DNS rebinding) or
is listed in `MCAPP_TRUSTED_ORIGINS`.

Everything here is pure ASGI (never `BaseHTTPMiddleware`: it would buffer `/events`).
"""

from __future__ import annotations

import contextvars
import ipaddress
import json
import logging
import os
import socket
import time
from collections.abc import Awaitable, Callable, Collection, MutableMapping
from typing import Any
from urllib.parse import urlsplit

from .config_loader import Config
from .weblite import CORSMiddleware

logger = logging.getLogger(__name__)

# Name suffixes `Caddyfile.mcapp` serves a LAN box under (`@@HOST@@.<suffix>`).
_LAN_SUFFIXES = ("local", "fritz.box", "home.arpa", "lan", "home")
_ALWAYS_NAMES = ("localhost", "mcapp")
TRUSTED_ORIGINS_ENV = "MCAPP_TRUSTED_ORIGINS"
_STATE_CHANGING = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_PASSTHROUGH_EXACT = frozenset({"/update-stream", "/health"})
_PASSTHROUGH_PREFIX = "/events"
_FORBIDDEN = 403
_REFUSAL_LOG_INTERVAL_S = 60.0
_REFUSAL_LOG_MAX_KEYS = 256
_last_refusal_log: dict[tuple[str, str], float] = {}

Scope = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[MutableMapping[str, Any]]]
Send = Callable[[MutableMapping[str, Any]], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]


def _split_host(host_header: str | None) -> str | None:
    """Host header -> lower-cased host without port (and without IPv6 brackets)."""
    if not host_header:
        return None
    host = host_header.strip().lower()
    if host.startswith("["):
        end = host.find("]")
        if end == -1:
            return None
        host = host[1:end]
    elif host.count(":") == 1:
        host = host.rsplit(":", 1)[0]
    host = host.rstrip(".")
    return host or None


def _lan_names(hostname: str) -> set[str]:
    names: set[str] = set()
    for base in (*_ALWAYS_NAMES, hostname):
        if not base:
            continue
        names.add(base)
        names.update(f"{base}.{suffix}" for suffix in _LAN_SUFFIXES)
    return names


def _private_literal(host: str) -> bool:
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return (ip.is_loopback or ip.is_private or ip.is_link_local) and not ip.is_unspecified


def host_allowed(host_header: str | None, hostname: str | None = None) -> bool:
    """True for LAN-only names: localhost, this box under the Caddyfile names,
    or a loopback/private IP literal. Any other name, a public TLS hostname
    included, is refused on purpose."""
    host = _split_host(host_header)
    if host is None:
        return False
    short = (hostname if hostname is not None else socket.gethostname()).split(".")[0].lower()
    if host in _lan_names(short):
        return True
    return _private_literal(host)


def lan_name(host: str) -> bool:
    """A LAN-looking host: localhost, a dotless name, a LAN suffix or a private IP literal."""
    name = _split_host(host)
    if name is None:
        return False
    if _private_literal(name):
        return True
    try:
        ipaddress.ip_address(name)
    except ValueError:
        pass
    else:
        return False  # a public IP literal
    if name == "localhost" or name.endswith(".localhost") or "." not in name:
        return True  # RFC 6761: *.localhost is loopback-only
    return any(name == suffix or name.endswith(f".{suffix}") for suffix in _LAN_SUFFIXES)


def _origin_host(origin: str) -> str | None:
    try:
        host = urlsplit(origin).hostname
    except ValueError:
        return None
    return host.rstrip(".").lower() if host else None


def origin_trusted(
    origin: str | None,
    host: str | None,
    public_name: str | None,
    extra: Collection[str],
) -> bool:
    """See the module docstring. Ports and schemes are ignored, case is ignored."""
    if origin is None:
        return True
    if origin.strip().lower() in {e.strip().lower() for e in extra}:
        return True
    origin_host = _origin_host(origin)
    if origin_host is None:
        return False
    if lan_name(origin_host):
        return True
    request_host = _split_host(host)
    if request_host is None or origin_host != request_host:
        return False
    return lan_name(request_host) or (
        public_name is not None and request_host == public_name.strip().lower().rstrip(".")
    )


def trusted_origins_from_env() -> frozenset[str]:
    raw = os.environ.get(TRUSTED_ORIGINS_ENV, "")
    return frozenset(part.strip() for part in raw.split(",") if part.strip())


def configured_public_name() -> str | None:
    """`TLS_HOSTNAME` of config.json (a public-TLS box); None on a LAN box."""
    try:
        value = Config.load()._raw.get("TLS_HOSTNAME")  # noqa: SLF001  # only raw-config accessor
    except (OSError, ValueError):
        logger.warning("config unreadable; no public TLS name for the origin rule")
        return None
    return value.strip().lower() if isinstance(value, str) and value.strip() else None


def _header(scope: Scope, name: bytes) -> str | None:
    for key, value in scope.get("headers", ()):
        if key == name:
            return str(value.decode("latin-1"))
    return None


def _log_refusal(scope: Scope, host: str | None, origin: str | None) -> None:
    """One WARNING per (host, origin) pair per 60 s: names no secret, only what was refused."""
    key = (host or "", origin or "")
    now = time.monotonic()
    last = _last_refusal_log.get(key)
    if last is not None and now - last < _REFUSAL_LOG_INTERVAL_S:
        return
    if len(_last_refusal_log) >= _REFUSAL_LOG_MAX_KEYS:
        _last_refusal_log.clear()
    _last_refusal_log[key] = now
    logger.warning(
        "origin guard refused %s %s (Host=%r, Origin=%r)",
        scope.get("method"),
        scope.get("path", ""),
        host,
        origin,
    )


class OriginGuardMiddleware:
    """403 for a state-changing request whose Origin is not trusted, before the body is read."""

    def __init__(
        self,
        app: ASGIApp,
        public_name: str | None = None,
        extra: Collection[str] = (),
    ) -> None:
        self.app = app
        self.public_name = public_name
        self.extra = frozenset(extra)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] not in _STATE_CHANGING:
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        if path.startswith(_PASSTHROUGH_PREFIX) or path in _PASSTHROUGH_EXACT:
            await self.app(scope, receive, send)
            return
        origin = _header(scope, b"origin")
        host = _header(scope, b"host")
        if origin_trusted(origin, host, self.public_name, self.extra):
            await self.app(scope, receive, send)
            return
        _log_refusal(scope, host, origin)
        body = json.dumps({"detail": "Cross-origin request refused"}).encode()
        await send(
            {
                "type": "http.response.start",
                "status": _FORBIDDEN,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})


_request_host: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "lan_origin_request_host", default=None
)


class TrustedOriginCORSMiddleware(CORSMiddleware):
    """CORS that reflects the Origin only when `origin_trusted`; never allows credentials."""

    def __init__(
        self,
        app: ASGIApp,
        public_name: str | None = None,
        extra: Collection[str] = (),
    ) -> None:
        super().__init__(
            app,
            allow_origins=(),
            allow_credentials=False,
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=["*"],
        )
        self.public_name = public_name
        self.extra = frozenset(extra)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        token = _request_host.set(_header(scope, b"host") if scope["type"] == "http" else None)
        try:
            await super().__call__(scope, receive, send)
        finally:
            _request_host.reset(token)

    def is_allowed_origin(self, origin: str) -> bool:
        return origin_trusted(origin, _request_host.get(), self.public_name, self.extra)

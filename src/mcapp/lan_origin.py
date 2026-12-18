"""LAN host helpers and the CORS origin rule.

`origin_trusted` decides only which foreign origins may READ responses through CORS: an Origin
that is absent, names a LAN host, is the request's own Host (a LAN name or the public TLS name) or
is listed in `MCAPP_TRUSTED_ORIGINS`. It does not gate writes: a write guard on this rule (v2.2.0)
refused every write behind an operator's reverse proxy and was removed as an accepted security
exception (ADR-0024). Do not add it back. LAN-only routers use `host_allowed` on their own.

Everything here is pure ASGI (never `BaseHTTPMiddleware`: it would buffer `/events`).
"""

from __future__ import annotations

import contextvars
import ipaddress
import logging
import os
import socket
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

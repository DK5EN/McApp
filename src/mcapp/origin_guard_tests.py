"""Origin rule: `lan_origin` pure table plus the REAL `_create_app()` behaviour.

The pure rows are the shared table with mc-chat. The app rows build the real app (as
`route_table_tests` does) and check CORS reflection, that a write is never refused because of its
Origin (ADR-0024: McApp behind an operator's reverse proxy) and that `/events` still streams.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any
from unittest.mock import patch

from starlette.testclient import TestClient

from . import lan_origin
from .main import MessageRouter
from .sqlite_storage import create_sqlite_storage
from .sse_handler import SSEManager

_FORBIDDEN = 403
_EVIL = "https://evil.example"
_PROXY = "https://mcapp.example.org"
_VITE = "http://localhost:5173"
_PUBLIC = "mybox.duckdns.org"

# Rows: label, origin, host, public name, extra origins, expected verdict.
_TABLE: list[tuple[str, str | None, str | None, str | None, tuple[str, ...], bool]] = [
    ("no Origin", None, "mcapp.local", None, (), True),
    ("evil vs mcapp.local", _EVIL, "mcapp.local", None, (), False),
    ("rebinding Origin=Host=evil", _EVIL, "evil.example", None, (), False),
    ("other-box.local vs mcapp.local", "https://other-box.local", "mcapp.local", None, (), True),
    ("fritz.box vs other fritz.box", "https://mcapp.fritz.box", "other.fritz.box", None, (), True),
    ("private IPv4", "http://192.168.1.10", "mcapp.local", None, (), True),
    ("private IPv6", "http://[fd00::1]:8080", "mcapp.local", None, (), True),
    ("loopback IPv6", "http://[::1]", "mcapp.local", None, (), True),
    ("public IPv4", "http://8.8.8.8", "mcapp.local", None, (), False),
    ("public name vs itself", f"https://{_PUBLIC}", _PUBLIC, _PUBLIC, (), True),
    ("public name, not configured", f"https://{_PUBLIC}", _PUBLIC, None, (), False),
    ("public name, case/port", f"https://{_PUBLIC.upper()}:8443", _PUBLIC, _PUBLIC, (), True),
    ("public name origin vs LAN host", f"https://{_PUBLIC}", "mcapp.local", _PUBLIC, (), False),
    ("Vite dev origin", _VITE, "mcapp.local", None, (), True),
    ("null", "null", "mcapp.local", None, (), False),
    ("garbage", "::::not a url", "mcapp.local", None, (), False),
    ("garbage 2", "http://[bad", "mcapp.local", None, (), False),
    ("extra origin", "https://dev.example", "mcapp.local", None, ("https://dev.example",), True),
    ("extra does not widen", _EVIL, "mcapp.local", None, ("https://dev.example",), False),
]


def _pure(results: list[tuple[str, bool]]) -> None:
    for label, origin, host, public, extra, expected in _TABLE:
        got = lan_origin.origin_trusted(origin, host, public, extra)
        results.append((f"table: {label} -> {expected}", got is expected))
    names = {
        "localhost": True,
        "mcapp": True,
        "mcapp.local": True,
        "a.fritz.box": True,
        "x.home.arpa": True,
        "box.lan": True,
        "mc-chat.localhost": True,
        "fritz.box": True,
        "192.168.1.1": True,
        "evil.example": False,
        "8.8.8.8": False,
        "": False,
    }
    for name, expected in names.items():
        results.append((f"lan_name({name!r}) is {expected}", lan_origin.lan_name(name) is expected))


def _any_credentials(resp: Any) -> bool:
    return "access-control-allow-credentials" in resp.headers


def _preflight(client: TestClient, origin: str) -> Any:
    return client.options(
        "/api/send",
        headers={
            "origin": origin,
            "access-control-request-method": "POST",
            "access-control-request-headers": "content-type",
            "host": "mcapp.local",
        },
    )


def _app_checks(client: TestClient, results: list[tuple[str, bool]]) -> None:
    evil = _preflight(client, _EVIL)
    results.append(
        ("preflight evil: no allow-origin", "access-control-allow-origin" not in evil.headers)
    )
    for origin in ("http://other-box.local", _VITE):
        ok = _preflight(client, origin)
        results.append(
            (
                f"preflight {origin}: reflected",
                ok.headers.get("access-control-allow-origin") == origin,
            )
        )
        results.append((f"preflight {origin}: no credentials", not _any_credentials(ok)))
    results.append(("preflight evil: no credentials", not _any_credentials(evil)))

    # ADR-0024: no write is refused because of its Origin. A proxy with a public name that is not
    # TLS_HOSTNAME, with the Host header kept or rewritten, gets the answer a LAN client gets.
    bare = client.post("/api/stalls/client", content=b"[]", headers={"host": "mcapp.local"})
    results.append(("POST without Origin not refused", bare.status_code != _FORBIDDEN))
    for label, host, origin in (
        ("LAN name", "mcapp.local", "https://mcapp.local"),
        ("TLS_HOSTNAME", _PUBLIC, f"https://{_PUBLIC}"),
        ("proxy, Host kept", "mcapp.example.org", _PROXY),
        ("proxy, Host rewritten", "192.168.1.10", _PROXY),
        ("proxy, Host is loopback", "127.0.0.1:2981", _PROXY),
    ):
        resp = client.post(
            "/api/stalls/client",
            content=b"[]",
            headers={"origin": origin, "host": host, "content-type": "application/json"},
        )
        results.append((f"write via {label} answered", resp.status_code == bare.status_code))
        for method in ("PUT", "PATCH", "DELETE"):
            other = client.request(
                method, "/api/no-such-route", headers={"origin": origin, "host": host}
            )
            results.append((f"{method} via {label} not refused", other.status_code != _FORBIDDEN))
    evil_get = client.get("/health", headers={"origin": _EVIL, "host": "mcapp.local"})
    results.append(("foreign GET /health answered", evil_get.status_code != _FORBIDDEN))

    with client.stream("GET", "/events", headers={"origin": _EVIL, "host": "mcapp.local"}) as resp:
        first = next(resp.iter_lines(), None)
        results.append(
            ("/events streams a first line", resp.status_code == 200 and first is not None)
        )


async def run_origin_guard_tests() -> bool:
    results: list[tuple[str, bool]] = []
    _pure(results)
    with (
        tempfile.TemporaryDirectory() as raw,
        patch.dict(os.environ, {"MESHCOM_VAPID_PATH": str(Path(raw) / "vapid.json")}),
        patch.object(lan_origin, "configured_public_name", return_value=_PUBLIC),
    ):
        storage = await create_sqlite_storage(str(Path(raw) / "m.db"))
        router = MessageRouter(storage)
        router.set_callsign("DK5EN-98")
        manager = SSEManager("127.0.0.1", 0, message_router=router)
        app = manager._create_app()
        with TestClient(app, raise_server_exceptions=False) as client:
            _app_checks(client, results)
        await storage.close()

    failed = [name for name, ok in results if not ok]
    for name in failed:
        print("FAIL: " + name)
    print(f"origin_guard: {len(results) - len(failed)}/{len(results)} passed")
    return not failed

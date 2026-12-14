"""Origin guard pins (T-gap, E-17): methods, `0.0.0.0`, suffix rule, passthrough, refusal log.

Drives `OriginGuardMiddleware` directly as ASGI around a stub app, so no server is needed.
"""

from __future__ import annotations

import logging
from collections.abc import MutableMapping
from typing import Any

from . import lan_origin

_EVIL = "https://evil.example"
_FORBIDDEN = 403


async def _drive(
    method: str, path: str, origin: str | None, host: str = "mcapp.local"
) -> tuple[bool, int | None]:
    """Return (reached the app, status the guard itself sent)."""
    reached: list[bool] = []
    sent: list[MutableMapping[str, Any]] = []

    async def app(scope: Any, receive: Any, send: Any) -> None:
        reached.append(True)

    async def receive() -> MutableMapping[str, Any]:
        return {"type": "http.request"}

    async def send(message: MutableMapping[str, Any]) -> None:
        sent.append(message)

    headers = [(b"host", host.encode())]
    if origin is not None:
        headers.append((b"origin", origin.encode()))
    scope = {"type": "http", "method": method, "path": path, "headers": headers}
    await lan_origin.OriginGuardMiddleware(app)(scope, receive, send)
    status = sent[0]["status"] if sent else None
    return bool(reached), status


class _Capture(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(record.getMessage())


async def _checks(results: list[tuple[str, bool]]) -> None:
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        reached, status = await _drive(method, "/api/x", _EVIL)
        results.append((f"foreign {method} refused", not reached and status == _FORBIDDEN))
    reached, _ = await _drive("PUT", "/api/x", "https://mcapp.local")
    results.append(("same-origin PUT passes", reached))
    reached, status = await _drive("POST", "/api/x", "http://0.0.0.0")
    results.append(("Origin http://0.0.0.0 refused", not reached and status == _FORBIDDEN))
    unspecified = "0.0.0." + "0"
    results.append(("lan_name(unspecified) is False", lan_origin.lan_name(unspecified) is False))
    for name, expected in (
        ("x.evillocal", False),
        ("x.notfritz.box", False),
        ("x.local", True),
        ("x.fritz.box", True),
    ):
        results.append((f"lan_name({name!r}) is {expected}", lan_origin.lan_name(name) is expected))
    for method, path in (
        ("POST", "/events"),
        ("DELETE", "/events/abc"),
        ("POST", "/health"),
        ("POST", "/update-stream"),
    ):
        reached, status = await _drive(method, path, _EVIL)
        results.append((f"foreign {method} {path} passes untouched", reached and status is None))


async def _log_checks(results: list[tuple[str, bool]]) -> None:
    lan_origin._last_refusal_log.clear()
    handler = _Capture()
    lan_origin.logger.addHandler(handler)
    try:
        for _ in range(3):
            await _drive("DELETE", "/api/secret-ish", _EVIL, "mcapp.local")
        first = list(handler.lines)
        await _drive("POST", "/api/y", "https://other.example", "mcapp.local")
        await _drive("GET", "/api/x", _EVIL)
    finally:
        lan_origin.logger.removeHandler(handler)
        lan_origin._last_refusal_log.clear()
    results.append(("refusal logs exactly one line per pair", len(first) == 1))
    results.append(
        (
            "line names method, path, Host and Origin",
            bool(first)
            and all(t in first[0] for t in ("DELETE", "/api/secret-ish", "mcapp.local", _EVIL)),
        )
    )
    # first pair + the new pair; the GET is not refused so adds nothing
    results.append(("a new (host, origin) pair logs again", len(handler.lines) == 2))


async def _run() -> bool:
    results: list[tuple[str, bool]] = []
    await _checks(results)
    await _log_checks(results)
    failed = [name for name, ok in results if not ok]
    for name in failed:
        print("FAIL: " + name)
    print(f"lan_origin_more: {len(results) - len(failed)}/{len(results)} passed")
    return not failed


async def run_lan_origin_more_tests() -> bool:
    return await _run()

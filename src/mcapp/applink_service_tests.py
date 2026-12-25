"""Regression suite for App Link password handling (W5b).

Plan: doc/plans/2026-12-11_1500-applink-transport-plan.md sections 2, 6, 7.
Fully offline: a stub BLE client, a temp DB, the REAL routers and the REAL
`StallMiddleware` with a fake recorder.

Cases: password rules (parity with ble_service's `password_refused`), encrypted
at rest and bound to its associated data, ble_service refusal / unreachable,
push of the decrypted value, unreadable ciphertext, PUT/GET/DELETE routes and
the 400 that never echoes, Host/Origin guard on every route and on
ensure_connected with transport applink, address rules, push-before-forward,
the byte-identical BLE body, withheld stall bodies, and no password in any log.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import tempfile
from pathlib import Path
from typing import Any, cast

import httpx

from mcapp.weblite import FastAPI

from .applink_service import AAD, ApplinkService, normalize_password
from .ble_client import BLEStatus
from .ble_client_applink import ApplinkClientMixin
from .ble_client_disabled import BLEClientDisabled
from .commands.constants import has_console
from .secret_box import SecretBox, SecretBoxError
from .sqlite_storage import create_sqlite_storage
from .sse_routes.applink import build_applink_router, is_applink_address
from .sse_routes.deploy import build_deploy_router
from .stall_middleware import StallMiddleware

SECRET = "Zq7!distinct~9"  # 14 chars, printable ASCII, unlikely to occur by accident
_VECTORS = Path(__file__).resolve().parents[2] / "ble_service" / "src" / "applink_vectors.json"
_BASE = "http://localhost"
_EVIL = {"host": "evil.example.com"}
_NODE_IP = "192.168.1.50"


class _StubClient:
    """Stands in for BLEClientRemote: records calls, push result is configurable."""

    def __init__(self) -> None:
        self.push_result: bool | None = True
        self.pushed: list[str] = []
        self.cleared = 0
        self.events: list[str] = []
        self.ensure_calls: list[tuple[Any, ...]] = []

    async def push_applink_credentials(self, password: str) -> bool | None:
        self.pushed.append(password)
        self.events.append("push")
        return self.push_result

    async def clear_applink_credentials(self) -> bool:
        self.cleared += 1
        return True

    async def discover_applink(self, timeout: float) -> dict[str, Any]:  # noqa: ASYNC109 - mirrors client
        return {"nodes": [], "error": None, "timeout": timeout}

    async def ensure_connected(self, *args: Any) -> dict[str, Any]:
        self.events.append("ensure")
        self.ensure_calls.append(args)
        return {"success": False, "message": "x", "error_code": None}


class _Router:
    def __init__(self, client: _StubClient) -> None:
        self._client = client

    def get_protocol(self, name: str) -> Any:
        return self._client

    def schedule_ble_register_hydration(self, **kwargs: Any) -> None:
        return None


class _Manager:
    def __init__(self, client: _StubClient, service: ApplinkService) -> None:
        self.message_router = _Router(client)
        self.node_admin_allowed_origins: list[str] = []
        self.applink_service = service


class _Cfg:
    body_cap_bytes = 16


class _Recorder:
    config = _Cfg()

    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []

    def severity_for(self, duration_ms: float) -> str | None:
        return "stall"

    def record(self, **kwargs: Any) -> None:
        self.records.append(kwargs)


class _Capture(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(record.getMessage())
        if record.exc_text or record.exc_info:
            self.lines.append(self.format(record))


class _Env:
    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.client = _StubClient()
        self.box = SecretBox(key_path=tmp / "secret.key", binding=b"board:TEST")
        self.storage: Any = None
        self.service: ApplinkService = None  # type: ignore[assignment]

    async def open(self) -> None:
        self.storage = await create_sqlite_storage(self.tmp / "applink.db")
        self.service = ApplinkService(
            storage=self.storage, secret_box=self.box, ble_client_getter=lambda: self.client
        )

    def raw_token(self) -> str | None:
        with sqlite3.connect(self.storage.db_path) as conn:
            row = conn.execute("SELECT password_enc FROM applink_credentials").fetchone()
        return None if row is None else str(row[0])

    def app(self, recorder: _Recorder | None = None) -> Any:
        app = FastAPI()
        app.include_router(build_applink_router(self.service, lambda: self.client))
        app.include_router(build_deploy_router(cast(Any, _Manager(self.client, self.service))))
        return StallMiddleware(app, cast(Any, recorder)) if recorder else app


def _client(app: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=_BASE)


async def _retry_cases(env: _Env, rec: Any) -> None:
    svc = env.service

    # F14: while ble_service still says awaiting_credentials, a failed push is retried.
    class _St:
        awaiting_credentials = True

    env.client.status = _St()  # type: ignore[attr-defined]  # test attribute
    svc.retry_delays = (0.0, 0.0, 0.0)
    results = iter([None, True])

    async def _flaky(password: str) -> bool | None:
        env.client.pushed.append(password)
        return next(results)

    env.client.pushed.clear()
    env.client.push_applink_credentials = _flaky  # type: ignore[method-assign]  # test seam
    rec(
        "F14 push retried after one failure while awaiting_credentials",
        await svc.push_to_ble_service() and env.client.pushed == [SECRET, SECRET],
    )
    env.client.pushed.clear()

    async def _never(password: str) -> bool | None:
        env.client.pushed.append(password)
        return None

    env.client.push_applink_credentials = _never  # type: ignore[method-assign]  # test seam
    rec(
        "F14 retry is bounded (1 + len(retry_delays) attempts)",
        not await svc.push_to_ble_service() and len(env.client.pushed) == 4,
    )
    env.client.pushed.clear()
    _St.awaiting_credentials = False
    rec(
        "F14 no retry once status no longer awaits credentials",
        not await svc.push_to_ble_service() and len(env.client.pushed) == 1,
    )
    del env.client.push_applink_credentials
    del env.client.status  # type: ignore[attr-defined]  # test attribute
    svc.retry_delays = ()


async def _service_cases(env: _Env, rec: Any) -> None:
    svc = env.service
    # password rules, parity with ble_service
    vectors = json.loads(_VECTORS.read_text(encoding="utf-8"))
    refused = 0
    for bad in vectors["password_refused"]:
        try:
            normalize_password(bad)
        except ValueError:
            refused += 1
    rec(
        "rules: every ble_service password_refused vector is refused here",
        refused == len(vectors["password_refused"]),
    )
    rec("rules: non-ASCII refused", _raises(lambda: normalize_password("pässword")))
    rec("rules: trailing spaces stripped", normalize_password("abc  ") == "abc")
    rec("rules: 14 chars accepted", normalize_password("a" * 14) == "a" * 14)

    # refused by ble_service: nothing stored
    env.client.push_result = False
    try:
        await svc.set_password(SECRET)
        refused_ok = False
    except ValueError as exc:
        refused_ok = SECRET not in str(exc)
    rec("ble_service rejects -> ValueError, nothing stored", refused_ok and env.raw_token() is None)

    # unreachable: stored anyway
    env.client.push_result = None
    await svc.set_password(SECRET)
    token = env.raw_token()
    rec("ble_service unreachable -> stored", token is not None and await svc.is_set())

    # encrypted at rest, bound to its associated data
    wrong_aad = False
    try:
        env.box.decrypt(token or "", "applink.other")
    except SecretBoxError:
        wrong_aad = True
    rec(
        "encrypted at rest: ciphertext != password, decrypts only with the right AD",
        token is not None
        and SECRET not in token
        and env.box.decrypt(token, AAD) == SECRET
        and wrong_aad,
    )

    # push sends the decrypted value
    env.client.pushed.clear()
    env.client.push_result = True
    rec(
        "push_to_ble_service sends the decrypted value",
        await svc.push_to_ble_service() and env.client.pushed == [SECRET],
    )
    env.client.push_result = None
    rec("push_to_ble_service False when unreachable", not await svc.push_to_ble_service())

    await _retry_cases(env, rec)

    # decrypt failure -> not set
    other = ApplinkService(
        storage=env.storage,
        secret_box=SecretBox(key_path=env.tmp / "other.key", binding=b"board:OTHER"),
        ble_client_getter=lambda: env.client,
    )
    rec(
        "decrypt failure -> not set, push False",
        not await other.is_set() and not await other.push_to_ble_service(),
    )

    # The disabled stub (ble_service unreachable at startup) has no push/clear methods.
    stub = BLEClientDisabled()
    on_stub = ApplinkService(
        storage=env.storage, secret_box=env.box, ble_client_getter=lambda: stub
    )
    try:
        await on_stub.set_password(SECRET)
        stored = await on_stub.is_set()
        await on_stub.clear_password()
        stub_ok = stored and not await on_stub.is_set()
    except AttributeError:
        stub_ok = False
    rec("disabled stub client: set stores, clear clears, no AttributeError", stub_ok)

    # clear
    await svc.clear_password()
    rec(
        "clear deletes the row and the ble_service copy",
        env.raw_token() is None and env.client.cleared == 1 and not await svc.is_set(),
    )


def _raises(fn: Any) -> bool:
    try:
        fn()
    except ValueError:
        return True
    return False


async def _route_cases(env: _Env, rec: Any) -> None:
    client = env.client
    client.push_result = True
    async with _client(env.app()) as c:
        r = await c.put("/api/applink/password", json={"password": SECRET})
        rec("PUT 200 {set: true}", r.status_code == 200 and r.json() == {"set": True})
        r = await c.get("/api/applink/password")
        rec("GET reports set", r.json() == {"set": True} and SECRET not in r.text)

        bad_bodies: list[Any] = [
            {"json": {"password": SECRET + "toolong"}},
            {"json": {"password": SECRET, "extra": 1}},
            {"json": {"password": 5}},
            {"content": b"{" + SECRET.encode()},
            {"content": ("[" + SECRET * 100 + "]").encode()},
            {"json": {"password": "café" + SECRET}},
        ]
        leaks = 0
        statuses_ok = True
        for kw in bad_bodies:
            r = await c.put("/api/applink/password", **kw)
            statuses_ok &= r.status_code == 400
            leaks += SECRET in r.text
        rec(
            "PUT 400 on bad bodies and the response never echoes the value",
            statuses_ok and leaks == 0,
        )

        r = await c.get("/api/applink/discover?timeout=99")
        rec("discover clamps timeout to 10", r.status_code == 200 and r.json()["timeout"] == 10.0)
        r = await c.get("/api/applink/discover?timeout=0")
        rec("discover clamps timeout to 0.5", r.json()["timeout"] == 0.5)

        r = await c.delete("/api/applink/password")
        rec("DELETE -> {set: false}", r.json() == {"set": False} and env.raw_token() is None)

    # guard: foreign Host and foreign Origin on every route
    routes: list[tuple[str, str, Any]] = [
        ("PUT", "/api/applink/password", {"password": "abc"}),
        ("GET", "/api/applink/password", None),
        ("DELETE", "/api/applink/password", None),
        ("GET", "/api/applink/discover", None),
        (
            "POST",
            "/api/ble/ensure_connected",
            {"device_address": _NODE_IP, "transport": "applink"},
        ),
    ]
    client.events.clear()
    refused = True
    async with _client(env.app()) as c:
        for method, path, body in routes:
            for headers in (_EVIL, {"origin": "https://evil.example.com"}):
                r = await c.request(method, path, json=body, headers=headers)
                refused &= r.status_code == 403
    rec(
        "foreign Host and Origin refused on every route, nothing forwarded",
        refused and not client.events,
    )

    async with _client(env.app()) as c:
        r = await c.post(
            "/api/ble/ensure_connected", json={"device_address": "AA:BB:CC:DD:EE:FF"}, headers=_EVIL
        )
        rec(
            "BLE transport is NOT newly guarded",
            r.status_code == 200 and client.ensure_calls[-1] == ("AA:BB:CC:DD:EE:FF", None),
        )

        client.events.clear()
        for addr in ("8.8.8.8", "node.local", "127.0.0.1", "192.168.1", "172.32.0.1"):
            r = await c.post(
                "/api/ble/ensure_connected", json={"device_address": addr, "transport": "applink"}
            )
            refused &= r.status_code == 400
        rec("public IPv4, hostname, loopback refused for applink", refused and not client.events)
        rec(
            "private and link-local literals accepted",
            all(
                is_applink_address(a)
                for a in ("10.1.2.3", "172.16.0.1", "192.168.0.9", "169.254.1.1")
            ),
        )

        await env.service.set_password(SECRET)
        await env.service.save_node(_NODE_IP, {}, SECRET)
        client.events.clear()
        client.pushed.clear()
        r = await c.post(
            "/api/ble/ensure_connected", json={"device_address": _NODE_IP, "transport": "applink"}
        )
        rec(
            "applink: password pushed before the forward",
            r.status_code == 200
            # The stub refuses the connect, so the active password is put back afterwards.
            and client.events == ["push", "ensure", "push"]
            and client.pushed == [SECRET, SECRET]
            and client.ensure_calls[-1] == (_NODE_IP, None, "applink"),
        )


async def _client_cases(rec: Any) -> None:
    # BLE body is byte-identical for an old ble_service
    sent: list[dict[str, Any] | None] = []

    class _Fake(ApplinkClientMixin):
        def __init__(self) -> None:
            self._status = cast(Any, type("S", (), {})())
            self._last_connect_attempt = 0.0

        async def _request(self, method: str, endpoint: str, data: Any = None, **_: Any) -> Any:
            sent.append(data)
            return {"success": False, "message": "", "error_code": None}

        async def _publish_status(self, *a: Any, **k: Any) -> None:
            return None

        def _arm_ble_register_reconciler(self, *, reason: str) -> None:
            return None

    fake = _Fake()
    await fake.ensure_connected("AA:BB", 123456)
    await fake.ensure_connected(_NODE_IP, None, "applink")
    rec(
        "ble body has no transport key; applink body has",
        sent
        == [
            {"device_address": "AA:BB", "pin": 123456},
            {"device_address": _NODE_IP, "transport": "applink"},
        ],
    )

    # A successful connect publishes no stale stop from the cached status.
    seen: list[dict[str, Any]] = []

    class _Stale(ApplinkClientMixin):
        def __init__(self) -> None:
            self._status = BLEStatus(stop_reason="auth_failed", stop_detail=None)
            self._last_connect_attempt = 0.0

        async def _request(self, method: str, endpoint: str, data: Any = None, **_: Any) -> Any:
            return {"success": True, "message": "ok", "error_code": None}

        async def _publish_status(self, *a: Any, **k: Any) -> None:
            seen.append(self._status.transport_fields())

        def _arm_ble_register_reconciler(self, *, reason: str) -> None:
            return None

    await _Stale().ensure_connected(_NODE_IP, None, "applink")
    rec(
        "connect ok clears a cached stop and names the App Link peer",
        seen[-1:]
        == [
            {
                "transport": "applink",
                "peer": _NODE_IP,
                "stop_reason": None,
                "stop_detail": None,
                "awaiting_credentials": False,
            }
        ],
    )


async def _stall_cases(env: _Env, rec: Any) -> None:
    recorder = _Recorder()
    async with _client(env.app(recorder)) as c:
        await c.put(
            "/api/applink/password",
            content=f'{{"password": "{SECRET}", "pad": "{"x" * 200}"}}',
            headers={"content-type": "application/json"},
        )
        await c.put("/api/applink/password", content=SECRET, headers={"content-type": "text/plain"})
        await c.post(
            "/api/ble/ensure_connected",
            content=f'{{"device_address": "{_NODE_IP}", "pin": 123456, "pad": "{"x" * 200}"',
            headers={"content-type": "application/json"},
        )
        await c.post(
            "/api/ble/ensure_connected",
            content="pin=123456",
            headers={"content-type": "text/plain"},
        )
    dumped = json.dumps(recorder.records, default=str)
    rec(
        "stall_events withhold both bodies (truncated and non-JSON)",
        len(recorder.records) >= 4
        and SECRET not in dumped
        and "123456" not in dumped
        and "xxxx" not in dumped,
    )


async def _run_all(rec: Any) -> None:
    capture = _Capture()
    root = logging.getLogger()
    old_level = root.level
    root.addHandler(capture)
    root.setLevel(logging.DEBUG)
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            env = _Env(Path(tmp))
            await env.open()
            try:
                await _service_cases(env, rec)
                await _route_cases(env, rec)
                await _client_cases(rec)
                await _stall_cases(env, rec)
            finally:
                await env.storage.close()
    finally:
        root.removeHandler(capture)
        root.setLevel(old_level)
    rec(
        "no captured log record contains the password",
        not any(SECRET in line for line in capture.lines),
    )


async def run_applink_service_tests() -> bool:
    """Return True iff every App Link password case passes."""
    if has_console:
        print("\n🧪 Testing App Link password handling:")
        print("=" * 55)
    results: list[tuple[str, bool]] = []

    def _record(label: str, ok: Any) -> None:
        results.append((label, bool(ok)))
        if has_console:
            print(f"{'✅ PASS' if ok else '❌ FAIL'} | {label}")

    await _run_all(_record)
    passed = sum(1 for _, ok in results if ok)
    if has_console or passed != len(results):
        for label, ok in results:
            if not ok:
                print(f"❌ FAIL | {label}")
        print(f"\n🧪 App Link Summary: {passed}/{len(results)} tests passed")
    return passed == len(results)


if __name__ == "__main__":
    _ok = asyncio.run(run_applink_service_tests())
    print(f"applink_service: {'PASS' if _ok else 'FAIL'}")
    raise SystemExit(0 if _ok else 1)

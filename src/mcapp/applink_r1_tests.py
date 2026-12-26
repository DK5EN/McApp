"""App Link review fix wave R1 rework: scan refusal code, inline push attempts, DISABLED start.

Fully offline (loopback only): a stub BLE client, httpx's MockTransport and a closed
loopback port. Registered by the orchestrator in `scripts/run_startup_tests.py`.
"""

from __future__ import annotations

import asyncio
import logging
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx

from .applink_service_tests import _NODE_IP, SECRET, _client, _Env
from .ble_client import BLEMode
from .ble_client_remote import BLEClientRemote
from .commands.constants import has_console

APPLINK_ACTIVE_TEXT = (
    "App Link is the active connection; disconnect it to scan for Bluetooth devices"
)
_START_BUDGET_S = 2.0


class _Router:
    def __init__(self) -> None:
        self.published: list[dict[str, Any]] = []

    async def publish(self, _src: str, _kind: str, payload: dict[str, Any]) -> None:
        self.published.append(payload)


class _Records(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


def _remote(router: _Router, handler: Any = None) -> BLEClientRemote:
    client = BLEClientRemote(remote_url="http://127.0.0.1:1", message_router=router)
    client._arm_ble_register_reconciler = lambda **_kw: None  # type: ignore[method-assign]  # test stub
    if handler is not None:
        client._running = True
        client._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        real = client._request

        async def _fast(*a: Any, **k: Any) -> dict[str, Any]:
            return await real(*a, **{**k, "retry_delay": 0.0})

        client._request = _fast  # type: ignore[method-assign]  # no real 409 backoff in tests
    return client


async def _scan_cases(rec: Any) -> None:
    def _applink(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(409, json={"detail": "applink_active"})

    router = _Router()
    client = _remote(router, _applink)
    devices = await client.scan(1.0)
    last = router.published[-1]
    rec(
        "F17 scan refused with applink_active: frame carries error_code and honest text",
        devices == []
        and last["command"] == "scan BLE result"
        and last["result"] == "error"
        and last.get("error_code") == "applink_active"
        and last["msg"] == APPLINK_ACTIVE_TEXT,
    )
    await client._client.aclose() if client._client else None

    def _reconnecting(_request: httpx.Request) -> httpx.Response:
        detail = {"message": "Cannot scan: auto-reconnect in progress", "reason": "reconnecting"}
        return httpx.Response(409, json={"detail": detail})

    router2 = _Router()
    client2 = _remote(router2, _reconnecting)
    await client2.scan(1.0)
    last2 = router2.published[-1]
    rec(
        "F17 real reconnect 409 keeps the reconnecting text and no error_code",
        "reconnecting" in last2["msg"] and "error_code" not in last2,
    )
    await client2._client.aclose() if client2._client else None


async def _push_cases(rec: Any) -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        env = _Env(Path(tmp))
        await env.open()
        try:
            svc = env.service
            await svc.set_password(SECRET)
            await svc.save_node(_NODE_IP, {}, SECRET)

            class _St:
                awaiting_credentials = True

            env.client.status = _St()  # type: ignore[attr-defined]  # test attribute
            svc.retry_delays = (0.0, 0.0, 0.0)
            env.client.push_result = None
            env.client.pushed.clear()
            async with _client(env.app()) as c:
                r = await c.post(
                    "/api/ble/ensure_connected",
                    json={"device_address": _NODE_IP, "transport": "applink"},
                )
            rec(
                "F14 inline connect with a failing push makes ONE attempt and still forwards",
                r.status_code == 200 and env.client.pushed == [SECRET],
            )
            env.client.pushed.clear()
            await svc.set_password(SECRET)
            rec("F14 password PUT makes ONE push attempt", env.client.pushed == [SECRET])
            env.client.pushed.clear()
            rec(
                "F14 the status hook still retries (1 + len(retry_delays) attempts)",
                not await svc.push_to_ble_service() and len(env.client.pushed) == 4,
            )
        finally:
            await env.storage.close()


async def _stop_cases(rec: Any) -> None:
    client = _remote(_Router())
    task = asyncio.create_task(asyncio.sleep(60))
    client._credentials_task = task
    await client.stop()
    rec("F14 stop() cancels a pending credentials retry task", task.cancelled())


async def _disabled_cases(rec: Any) -> None:
    handler = _Records()
    root = logging.getLogger()
    old_level = root.level
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    try:
        router = _Router()
        client = _remote(router)
        client.status.mode = BLEMode.DISABLED
        began = time.monotonic()
        await client.start()
        took = time.monotonic() - began
        await asyncio.sleep(0.3)  # let the SSE loop make its first (refused) attempt
        await client.stop()
        loud = [
            r
            for r in handler.records
            if r.levelno >= logging.INFO
            and r.getMessage().split()[0] not in {"Starting", "Stopping"}
        ]
        rec(
            "F6 DISABLED + unreachable service publishes no 'Cannot reach' frame",
            not any("Cannot reach" in p["msg"] for p in router.published),
        )
        rec(
            "F6 DISABLED + unreachable service logs nothing above DEBUG",
            not loud,
        )
        rec(f"F6 DISABLED start waits at most {_START_BUDGET_S} s", took <= _START_BUDGET_S)

        router2 = _Router()
        remote = _remote(router2)
        remote._status.mode = BLEMode.REMOTE
        remote._request = _refused  # type: ignore[method-assign]  # skip the 6 s retry wait
        await remote.start()
        await remote.stop()
        rec(
            "F6 REMOTE mode still reports an unreachable service",
            any("Cannot reach" in p["msg"] for p in router2.published),
        )
    finally:
        root.removeHandler(handler)
        root.setLevel(old_level)


async def _refused(*_a: Any, **_k: Any) -> dict[str, Any]:
    raise RuntimeError("Connection error: refused")


async def run_applink_r1_tests() -> bool:
    """Return True iff every R1 rework case passes."""
    if has_console:
        print("\n🧪 Testing App Link R1 rework:")
        print("=" * 55)
    results: list[tuple[str, bool]] = []

    def _record(label: str, ok: Any) -> None:
        results.append((label, bool(ok)))
        if has_console:
            print(f"{'✅ PASS' if ok else '❌ FAIL'} | {label}")

    await _scan_cases(_record)
    await _push_cases(_record)
    await _stop_cases(_record)
    await _disabled_cases(_record)
    passed = sum(1 for _, ok in results if ok)
    if has_console or passed != len(results):
        for label, ok in results:
            if not ok:
                print(f"❌ FAIL | {label}")
        print(f"\n🧪 App Link R1 Summary: {passed}/{len(results)} tests passed")
    return passed == len(results)


if __name__ == "__main__":
    _ok = asyncio.run(run_applink_r1_tests())
    print(f"applink_r1: {'PASS' if _ok else 'FAIL'}")
    raise SystemExit(0 if _ok else 1)

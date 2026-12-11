"""Startup test suite for the App Link HTTP routes (`ble_service/src/applink_routes.py`).

Fully offline: a bare weblite app with only this router, a stub API-key dependency
and a stub `discover_fn`. The key property is that no response and no log record
ever contains the submitted password.
"""

from __future__ import annotations

import asyncio
import logging
import pathlib
import sys
from collections.abc import Awaitable, Callable
from typing import Annotated, Any

_REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
    sys.path.insert(0, str(_REPO_ROOT / "src"))

from starlette.testclient import TestClient  # noqa: E402 - needs the sys.path bootstrap above

from ble_service.src.applink_discovery import (  # noqa: E402 - same
    ApplinkNode,
    DiscoverResult,
)
from ble_service.src.applink_routes import (  # noqa: E402 - same
    CredentialStore,
    build_applink_router,
)
from ble_service.src.weblite import FastAPI, Header, HTTPException  # noqa: E402 - same
from mcapp.commands.constants import has_console  # noqa: E402 - same

Record = Callable[[str, bool], None]

KEY = {"x-api-key": "k"}
SECRET = "Zq9#distinct"  # 12 chars, valid
BAD_SECRET = "Zq9#distinctXXXXXX"  # 18 chars, too long


async def _stub_key(x_api_key: Annotated[str | None, Header()] = None) -> bool:
    if x_api_key != "k":
        raise HTTPException(status_code=401, detail="Invalid API key")
    return True


class _Harness:
    def __init__(self, *, raising: bool = False) -> None:
        self.store = CredentialStore()
        self.calls = 0
        self.timeouts: list[float] = []
        self.result = DiscoverResult([], None)
        self.raising = raising

        async def on_set() -> None:
            self.calls += 1
            if self.raising:
                raise RuntimeError("boom")

        async def fake_discover(timeout_s: float) -> DiscoverResult:
            self.timeouts.append(timeout_s)
            return self.result

        app = FastAPI()
        app.include_router(
            build_applink_router(
                credentials=self.store,
                api_key_dep=_stub_key,
                discover_fn=fake_discover,
                on_credentials_set=on_set,
            )
        )
        self.client = TestClient(app)


class _Capture(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.text: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.text.append(record.getMessage())
        if record.exc_text:
            self.text.append(record.exc_text)


async def _test_auth(record: Record) -> None:
    h = _Harness()
    c = h.client
    codes = [
        c.post("/api/applink/credentials", json={"password": SECRET}).status_code,
        c.get("/api/applink/credentials").status_code,
        c.delete("/api/applink/credentials").status_code,
        c.get("/api/applink/discover").status_code,
        c.get("/api/applink/discover", headers={"x-api-key": "bad"}).status_code,
    ]
    record("every route refuses without a valid key", codes == [401] * 5)
    record("refused POST stored nothing and fired no callback", not h.store.is_set and h.calls == 0)


async def _test_credentials(record: Record) -> None:
    h = _Harness()
    c = h.client
    record(
        "GET credentials unset",
        c.get("/api/applink/credentials", headers=KEY).json() == {"set": False},
    )
    r = c.post("/api/applink/credentials", json={"password": SECRET + "  "}, headers=KEY)
    record("POST ok", r.status_code == 200 and r.json() == {"ok": True})
    record("password stored normalized", h.store.get() == SECRET)
    g = c.get("/api/applink/credentials", headers=KEY)
    record("GET set true and no value", g.json() == {"set": True} and SECRET not in g.text)
    record("callback awaited once", h.calls == 1)
    d = c.delete("/api/applink/credentials", headers=KEY)
    record("DELETE clears", d.json() == {"ok": True} and not h.store.is_set)
    record("repr hides value", SECRET not in repr(h.store))


async def _test_invalid_bodies(record: Record) -> None:
    h = _Harness()
    c = h.client
    cases: list[tuple[str, dict[str, Any]]] = [
        ("non-json", {"content": SECRET}),
        ("list", {"json": [SECRET]}),
        ("number", {"json": 12345}),
        ("missing", {"json": {"other": SECRET}}),
        ("non-str", {"json": {"password": 123456, "x": SECRET}}),
        ("umlaut", {"json": {"password": SECRET + "ä"}}),
        ("15 chars", {"json": {"password": BAD_SECRET}}),
        ("empty", {"json": {"password": ""}}),
        ("spaces only", {"json": {"password": "   "}}),
    ]
    for label, kw in cases:
        r = c.post("/api/applink/credentials", headers=KEY, **kw)
        ok = r.status_code == 400 and "detail" in r.json() and SECRET not in r.text
        record(f"invalid body {label}: 400 without echo", ok and BAD_SECRET not in r.text)
    record("failures stored nothing, no callback", not h.store.is_set and h.calls == 0)


async def _test_callback_failure(record: Record) -> None:
    h = _Harness(raising=True)
    r = h.client.post("/api/applink/credentials", json={"password": SECRET}, headers=KEY)
    record("raising callback does not fail the request", r.status_code == 200 and h.calls == 1)
    record("password still stored", h.store.get() == SECRET)


async def _test_discover(record: Record) -> None:
    h = _Harness()
    c = h.client
    h.result = DiscoverResult(
        [
            ApplinkNode("10.0.0.2", 1800, "DK5EN-1", "4.35", "tbeam", "1"),
            ApplinkNode("10.0.0.3", 1801, None, None, None, None),
        ],
        None,
    )
    r = c.get("/api/applink/discover?timeout=2", headers=KEY).json()
    record("two nodes mapped", len(r["nodes"]) == 2 and r["error"] is None)
    record(
        "node fields",
        r["nodes"][0]
        == {
            "host": "10.0.0.2",
            "port": 1800,
            "call": "DK5EN-1",
            "fw": "4.35",
            "hw": "tbeam",
            "al": "1",
        }
        and r["nodes"][1]["call"] is None,
    )
    h.result = DiscoverResult([], "avahi_unavailable")
    r = c.get("/api/applink/discover", headers=KEY).json()
    record("avahi_unavailable passthrough", r == {"nodes": [], "error": "avahi_unavailable"})
    h.timeouts.clear()
    for q in ("", "?timeout=0", "?timeout=99", "?timeout=2.5"):
        c.get("/api/applink/discover" + q, headers=KEY)
    record("timeout default and clamping", h.timeouts == [3.0, 0.5, 10.0, 2.5])
    bad = [
        c.get(f"/api/applink/discover?timeout={v}", headers=KEY).status_code for v in ("abc", "nan")
    ]
    record("non-number timeout is 400", bad == [400, 400])


async def _test_no_password_in_logs(record: Record) -> None:
    cap = _Capture()
    log = logging.getLogger("ble_service.src.applink_routes")
    old = log.level
    log.addHandler(cap)
    log.setLevel(logging.DEBUG)
    try:
        h = _Harness(raising=True)
        c = h.client
        c.post("/api/applink/credentials", json={"password": SECRET}, headers=KEY)
        c.post("/api/applink/credentials", json={"password": BAD_SECRET}, headers=KEY)
        c.post("/api/applink/credentials", content=SECRET, headers=KEY)
        c.delete("/api/applink/credentials", headers=KEY)
    finally:
        log.removeHandler(cap)
        log.setLevel(old)
    joined = "\n".join(cap.text)
    record("callback failure was logged", "on_credentials_set" in joined)
    record("no log record contains the password", SECRET not in joined and BAD_SECRET not in joined)


async def run_applink_routes_tests() -> bool:
    """Run the App Link routes suite. True iff every case passed."""
    if has_console:
        print("\n🧪 Testing applink_routes:")
        print("=" * 55)
    results: list[tuple[str, bool]] = []

    def _record(label: str, ok: bool) -> None:
        results.append((label, ok))
        if has_console:
            print(f"{'✅ PASS' if ok else '❌ FAIL'} | {label}")

    cases: list[Callable[[Record], Awaitable[None]]] = [
        _test_auth,
        _test_credentials,
        _test_invalid_bodies,
        _test_callback_failure,
        _test_discover,
        _test_no_password_in_logs,
    ]
    for case in cases:
        try:
            await case(_record)
        except Exception as e:  # a crashing case is a failed case, not a dead suite
            _record(f"{case.__name__} raised {type(e).__name__}: {e}", False)

    passed = sum(1 for _, ok in results if ok)
    if has_console:
        print(f"\n🧪 applink_routes Summary: {passed}/{len(results)} tests passed")
        print("=" * 55)
    return passed == len(results)


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(run_applink_routes_tests()) else 1)

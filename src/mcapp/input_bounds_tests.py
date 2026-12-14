"""Regression suite for the wave-4D input-bound fixes.

P-09 `!kb CALL-SSID del` with a bare entry present, P-20 read-cursor `ts`/`key`
bounds, P-22 duplicate entries in an identifier list, P-31 first-use race in
`secret_box`. Runner: `run_input_bounds_tests()` is ASYNC.
"""

from __future__ import annotations

import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import httpx

from mcapp.weblite import FastAPI

from .commands.admin_commands import AdminCommandsMixin
from .commands.constants import has_console
from .secret_box import SecretBox
from .sqlite_storage import create_sqlite_storage
from .sse_handler import SSEManager
from .sse_routes.prefs import build_prefs_router

_YEAR_MS = 365 * 24 * 3600 * 1000


class _Harness(AdminCommandsMixin):
    def __init__(self) -> None:
        self.admin_callsign_base = "DK5EN"
        self.blocked_callsigns: set[str] = set()
        self.storage_handler = None

    def _is_admin(self, _requester: str) -> bool:
        return True

    async def _broadcast_blocked_callsigns(self) -> None:
        return


class _Router:
    def __init__(self, storage: Any) -> None:
        self.storage_handler = storage
        self.my_callsign = "DK5EN"
        self.filter_history_row = None

    def subscribe(self, _topic: str, _handler: Any) -> None:
        return

    def get_protocol(self, _name: str) -> Any:
        return None


def _secret_box_race(tmp: str) -> bool:
    """True iff 2 threads hitting a fresh key path all succeed with one key."""
    ok = True
    for i in range(150):
        path = Path(tmp) / f"k{i}.key"
        boxes = [SecretBox(key_path=path, binding=b"x") for _ in range(2)]
        barrier = threading.Barrier(2)
        tokens: list[str] = []
        errors: list[BaseException] = []

        def work(
            box: SecretBox,
            tokens: list[str] = tokens,
            errors: list[BaseException] = errors,
            barrier: threading.Barrier = barrier,
        ) -> None:
            barrier.wait()
            try:
                tokens.append(box.encrypt("s", "ad"))
            except BaseException as exc:
                errors.append(exc)

        threads = [threading.Thread(target=work, args=(b,)) for b in boxes]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        same_key = not errors and all(boxes[0].decrypt(t, "ad") == "s" for t in tokens)
        same_key = same_key and all(boxes[1].decrypt(t, "ad") == "s" for t in tokens)
        ok = ok and same_key and len(tokens) == 2
        if not ok:
            print(f"race iteration {i}: errors={errors!r}")
            break
    return ok


async def _run(record: Any) -> None:
    h = _Harness()  # type: ignore[abstract]  # partial test double for CommandHandler mixins
    h.blocked_callsigns = {"NF0JN"}
    msg = await h.handle_kickban({"callsign": "NF0JN-13", "action": "del"}, "DK5EN")
    record(
        "P-09 del of an SSID with a bare entry: says still blocked",
        "still blocked" in msg and "unblocked" not in msg and "NF0JN" in h.blocked_callsigns,
    )
    h.blocked_callsigns = {"NF0JN", "NF0JN-13"}
    msg = await h.handle_kickban({"callsign": "NF0JN-13", "action": "del"}, "DK5EN")
    record("P-09 exact entry removed, bare remains: still blocked", "still blocked" in msg)
    h.blocked_callsigns = {"DL2JA-2"}
    msg = await h.handle_kickban({"callsign": "DL2JA-2", "action": "del"}, "DK5EN")
    record("P-09 plain exact entry: unblocked", msg.endswith("unblocked"))

    with tempfile.TemporaryDirectory() as tmp:
        storage = await create_sqlite_storage(Path(tmp) / "bounds.db")
        try:
            mgr = SSEManager(host="127.0.0.1", port=0, message_router=_Router(storage))
            app = FastAPI()
            app.include_router(build_prefs_router(mgr))
            http = httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://localhost"
            )
            now = int(time.time() * 1000)
            r = await http.post("/api/read_cursor", json={"key": "262", "ts": now + _YEAR_MS})
            stored = r.json().get("ts", 0)
            after = int(time.time() * 1000)
            record(
                "P-20 cursor a year ahead is stored as now",
                r.status_code == 200 and now <= stored <= after,
            )
            r = await http.post("/api/read_cursor", json={"key": "x" * 500, "ts": 1})
            record("P-20 over-long key is a 422", r.status_code == 422)
            r = await http.post("/api/read_cursor", json={"key": "263", "ts": 1234})
            record("P-20 ordinary cursor stored verbatim", r.json().get("ts") == 1234)

            await storage.set_hidden_destinations(["A", "B", "A"])
            hidden = await storage.get_hidden_destinations()
            record("P-22 duplicate identifier saved once", sorted(hidden) == ["A", "B"])
        finally:
            await storage.close() if hasattr(storage, "close") else None

    with tempfile.TemporaryDirectory() as tmp:
        record("P-31 two threads at first secret_box use agree on one key", _secret_box_race(tmp))


async def run_input_bounds_tests() -> bool:
    """Return True iff every input-bound case passes (async)."""
    if has_console:
        print("\n🧪 Testing input bounds:")
        print("=" * 55)
    results: list[tuple[str, bool]] = []

    def record(label: str, ok: Any) -> None:
        results.append((label, bool(ok)))
        if has_console:
            print(f"{'✅ PASS' if ok else '❌ FAIL'} | {label}")

    await _run(record)
    passed = sum(1 for _, ok in results if ok)
    if has_console or passed != len(results):
        for label, ok in results:
            if not ok:
                print(f"❌ FAIL | {label}")
        print(f"\n🧪 Input Bounds Summary: {passed}/{len(results)} tests passed")
    return passed == len(results)

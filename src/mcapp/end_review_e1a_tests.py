"""Regression suite for end-review findings E-01..E-06, E-08 (MCProxy side)."""

from __future__ import annotations

import asyncio
import pathlib
import tempfile
import time
from typing import Any, cast

from .inbound_clamp import FUTURE_SLACK_MESSAGE_S, clamp_page_bounds
from .internet_feed import map_feed_message
from .push_endpoint import endpoint_accepted, upsert_capped
from .schemas import ReadCursorRequest
from .sqlite_storage import create_sqlite_storage
from .sse_routes.prefs import build_prefs_router
from .storage.prefs import conversation_key_for_sidebar_key
from .util import now_ms


class _Router:
    my_callsign = "DK5EN-99"
    filter_history_row = None


class _Manager:
    def __init__(self, storage: Any) -> None:
        self.storage = storage
        self.message_router = _Router()
        self.events: list[tuple[str, dict[str, Any]]] = []

    def require_storage(self) -> Any:
        return self.storage

    async def broadcast_event(self, name: str, payload: dict[str, Any]) -> None:
        self.events.append((name, payload))


class _CommitCounter:
    """Wraps the writer connection; counts commits and widens the evict/insert window."""

    def __init__(self, conn: Any, widen: bool) -> None:
        self._conn = conn
        self.commits = 0
        self._widen = widen

    def execute(self, *args: Any) -> Any:
        res = self._conn.execute(*args)
        if self._widen and args[0].lstrip().startswith("DELETE"):
            time.sleep(0.05)  # a racing writer gets a full window if the code leaves one
        return res

    def commit(self) -> None:
        self.commits += 1
        self._conn.commit()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._conn, name)


async def _e04_rounds(storage: Any, rec: Any) -> None:
    """Deterministic E-04 proof: commits per call, then racing subscribes in 10 rounds.

    The old code committed the evict DELETE on its own, so a second subscriber could
    read the same row count in that window and both inserted past the cap. The
    wrapper counts commits (old code: 2 per call, new: 1) and sleeps after the DELETE
    so the old window is wide open in every round, not one run in five."""
    real = storage._get_writer_conn  # test seam on the writer connection
    wrapper = _CommitCounter(real(), widen=True)
    storage._get_writer_conn = lambda: wrapper
    try:
        await upsert_capped(storage, "https://p.example.org/probe", {}, {})
        rec(f"E-04 one upsert_capped is one commit (got {wrapper.commits})", wrapper.commits == 1)
        await storage.upsert_push_subscription("https://p.example.org/probe2", {}, {})
        rec("E-04 upsert_push_subscription uses the single-commit path", wrapper.commits == 2)
        for rnd in range(10):
            await asyncio.gather(
                *(
                    storage.upsert_push_subscription(f"https://p.example.org/r{rnd}-{i}", {}, {})
                    for i in range(8)
                )
            )
            n = len(await storage.list_push_subscriptions())
            rec(f"E-04 round {rnd}: cap holds under 8 racing new subscribes (got {n})", n <= 20)
    finally:
        storage._get_writer_conn = real


async def run_end_review_e1a_tests() -> bool:
    results: list[tuple[str, bool]] = []

    def rec(name: str, ok: bool) -> None:
        results.append((name, ok))
        if not ok:
            print(f"  FAIL: {name}")

    # E-01 / E-02 / E-03: host charset, LAN suffixes, length.
    for url in (
        "https://127.0.0.1\\.fcm.googleapis.com/x",
        "https://a;b.example.org/x",
        "https://a%2e.example.org/x",
        "https://nas.fritz.box/x",
        "https://x.home.arpa/x",
        "https://x.lan/x",
        "https://x.localhost/x",
        "https://fcm.googleapis.com/" + "a" * 2100,
        # M2: the ICANN private-use TLD (push check only; lan_origin stays untouched).
        "https://x.internal/x",
        "https://internal/x",
        "https://a.b.INTERNAL/x",
        "https://x.internal./x",
        # S1: whitespace and control characters anywhere in the raw string.
        "https://fcm.goo\tgleapis.com/x",
        "https://fcm.googleapis.com/x\n",
        "https://fcm.googleapis.com/x\r",
        "  https://fcm.googleapis.com/x",
        "https://fcm.googleapis.com/a b",
        "https://fcm.googleapis.com/a\x00b",
        "https://fcm.googleapis.com/a\x7fb",
    ):
        rec(f"refused {url[:50]!r}", not endpoint_accepted(url))
    rec("internal-ish host still fine", endpoint_accepted("https://internalfoo.example.org/x"))
    rec("plain endpoint accepted", endpoint_accepted("https://fcm.googleapis.com/fcm/send/abc"))
    rec(
        "2048-char endpoint accepted", endpoint_accepted("https://fcm.googleapis.com/" + "a" * 2000)
    )

    # E-05: future timeUnix is stored at arrival time.
    now_s = now_ms() // 1000
    base = {"msgId": "0000002A", "from": "DK5EN-1", "to": "*", "text": "hi"}
    before = now_ms()
    mapped = map_feed_message({**base, "timeUnix": now_s + FUTURE_SLACK_MESSAGE_S - 60})
    rec(
        "E-05 future message clamped to arrival",
        mapped is not None and mapped["timestamp"] <= now_ms() and mapped["timestamp"] >= before,
    )
    mapped = map_feed_message({**base, "timeUnix": now_s - 100})
    rec(
        "E-05 past message keeps its time",
        mapped is not None and mapped["timestamp"] == (now_s - 100) * 1000,
    )

    # E-08: paging `before` bounds.
    for bad in (2**63, 2**70, -1, "5", 1.5, True, None):
        b, _ = clamp_page_bounds({"before": bad}, 50, 200)
        rec(
            f"E-08 before {bad!r} treated as absent",
            isinstance(b, int) and 0 <= b < 2**63 and b != bad,
        )
    rec("E-08 valid before kept", clamp_page_bounds({"before": 12345}, 50, 200)[0] == 12345)

    with tempfile.TemporaryDirectory() as tmp:
        storage = await create_sqlite_storage(pathlib.Path(tmp) / "e1a.db")
        try:
            # E-04: one upsert_capped call is ONE commit (no window between evict and
            # insert), and concurrent new subscribes at 19 rows give exactly 20.
            for i in range(19):
                await storage.upsert_push_subscription(f"https://p.example.org/{i}", {}, {})
            await _e04_rounds(storage, rec)
            rows = await storage.list_push_subscriptions()
            rec(f"E-04 19 rows + 8 concurrent keep 20 (got {len(rows)})", len(rows) == 20)

            # S2: the shared key function (seed / repair / route) passes the aliases through.
            for key in ("ALL", "all", "TIME", "Time", "time", "*"):
                rec(
                    f"S2 shared key function leaves {key!r} unchanged",
                    conversation_key_for_sidebar_key(key, "DK5EN") == key,
                )
            rec(
                "S2 shared key function still pairs a partner",
                conversation_key_for_sidebar_key("DL1ABC", "DK5EN") == "DK5EN<>DL1ABC",
            )

            # E-06: ALL / TIME cursor keys pass through unchanged.
            mgr = _Manager(storage)
            route = next(
                cast("Any", r).endpoint
                for r in build_prefs_router(cast("Any", mgr)).routes
                if getattr(r, "path", "") == "/api/read_cursor"
            )
            for key in ("ALL", "TIME"):
                await route(ReadCursorRequest(key=key, ts=1))
                rec(f"E-06 {key} key unchanged", mgr.events[-1][1]["key"] == key)
            await route(ReadCursorRequest(key="DL1ABC", ts=1))
            rec("E-06 partner still paired", mgr.events[-1][1]["key"] == "DK5EN<>DL1ABC")
        finally:
            await storage.close()

    failed = [n for n, ok in results if not ok]
    print(f"end review e1a tests: {len(results) - len(failed)}/{len(results)} passed")
    return not failed

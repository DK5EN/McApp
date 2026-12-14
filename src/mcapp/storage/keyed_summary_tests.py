"""Regression suite for P-06 part 2: the keyed unread recount uses its index.

`get_conversation_summary(key=k)` must (a) equal the full scan's entry for `k`
for every key of the migration-49 fixture shapes, and (b) plan through
`idx_messages_convkey_ts` for a DM, a group and `*`.
"""

import sqlite3
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from ..sqlite_storage import create_sqlite_storage
from . import query as query_mod
from .constants import compute_conversation_key, db_write
from .convkey_backfill_tests import _SHAPES
from .summary_key_route import is_producible_key

_TS = 1_790_000_000_000
_ME = "DK5EN-98"
_EXTRA = [("DL1ABC-1", _ME), ("DL1ABC-1", "232"), ("DL1ABC-1", "*"), ("DL1ABC-1", "262")]
_PLAN_KEYS = ["DK5EN<>DL1ABC", "232", "*"]


async def _seed(db_path: Path) -> None:
    storage = await create_sqlite_storage(db_path)
    await storage.close()
    shapes = [(("DL9XYZ-1", d) if s == _ME else (s, d)) for s, d in _SHAPES] + _EXTRA
    with db_write(db_path) as conn:
        for i, (src, dst) in enumerate(shapes):
            for j in range(2):
                conn.execute(
                    "INSERT INTO messages (msg_id, src, dst, msg, type, timestamp,"
                    " conversation_key) VALUES (?, ?, ?, 'x', 'msg', ?, ?)",
                    (
                        f"{i * 4 + j:08X}",
                        src,
                        dst,
                        _TS + i * 7_200_000 + j * 7_200_000 * 100,
                        compute_conversation_key(src, dst),
                    ),
                )
        conn.commit()


async def _test_equivalence(results: list[tuple[str, bool]]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "keyed.db"
        await _seed(db_path)
        storage = await create_sqlite_storage(db_path)
        try:
            full = await storage.get_conversation_summary(_ME)
            keys = sorted(set(full) | {"0", "100000", "nokey"})
            bad = []
            for k in keys:
                one = await storage.get_conversation_summary(_ME, key=k)
                if one.get(k) != full.get(k):
                    bad.append((k, one.get(k), full.get(k)))
            print("  keys:", keys)
            for b in bad:
                print("  mismatch", b)
            results.append(("keyed summary equals full scan for every key", not bad))
            results.append(("fixture covers legit-NULL keys", {"0", "100000"} <= set(full)))
            results.append(
                (
                    "route: producible vs not",
                    is_producible_key("*")
                    and is_producible_key("262")
                    and is_producible_key("#OE-SOTA")
                    and is_producible_key("A<>B")
                    and not is_producible_key("0")
                    and not is_producible_key("100000")
                    and not is_producible_key("#OE_SOTA")
                    and not is_producible_key("DL1ABC-1"),
                )
            )
        finally:
            await storage.close()


async def _test_plan(results: list[tuple[str, bool]]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "plan.db"
        await _seed(db_path)
        storage = await create_sqlite_storage(db_path)
        captured: list[str] = []
        real = query_mod.db_read  # type: ignore[attr-defined]  # not re-exported

        @contextmanager
        def _spy(path: Any) -> Iterator[sqlite3.Connection]:
            with real(path) as conn:
                conn.set_trace_callback(captured.append)
                yield conn

        vars(query_mod)["db_read"] = _spy  # capture the real SQL
        try:
            for k in _PLAN_KEYS:
                captured.clear()
                await storage.get_conversation_summary(_ME, key=k)
                agg = [s for s in captured if "GROUP BY 1, d.src" in s]
                plan = ""
                if agg:
                    with sqlite3.connect(db_path) as conn:
                        plan = " ".join(
                            str(r[3]) for r in conn.execute("EXPLAIN QUERY PLAN " + agg[0])
                        )
                ok = "idx_messages_convkey_ts" in plan
                if not ok:
                    print(f"  plan for {k!r}: {plan}")
                results.append((f"plan names idx_messages_convkey_ts for {k!r}", ok))
        finally:
            vars(query_mod)["db_read"] = real
            await storage.close()


async def run_keyed_summary_tests() -> bool:
    results: list[tuple[str, bool]] = []
    await _test_equivalence(results)
    await _test_plan(results)
    for name, ok in results:
        print(f"  {'PASS' if ok else 'FAIL'}: {name}")
    return all(ok for _, ok in results)

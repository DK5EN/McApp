"""Regression suite for migration 49 (conversation_key backfill) and load_dump's key.

Invariant: after the chain a `type='msg'` row's key is NULL exactly when
`compute_conversation_key(src, dst)` is None; the asserted value is the computed one.
"""

import asyncio
import json
import tempfile
from pathlib import Path
from typing import Any

from ..sqlite_storage import create_sqlite_storage
from .constants import LATEST_SCHEMA_VERSION, compute_conversation_key, db_write

_TS = 1_790_000_000_000
_SHAPES = [
    ("DK5EN-98", "0"),
    ("DK5EN-98", "100000"),
    ("DK5EN-98", "#OE-SOTA"),
    ("DK5EN-98", "#OE_SOTA"),
    ("OE1KBC-12,DB0XYZ", "DL1ABC-1"),
    ("DK5EN-98", "OE1KBC-12,DL1ABC-1"),
    ("DK5EN-98", "OE1KBC-12,232"),
    ("DK5EN-98", "*"),
    ("DK5EN-98", "262"),
    ("DK5EN-98", "DL1ABC-1"),
    ("DK5EN-98", "ALL"),
    ("DK5EN-98", ""),
]


async def _test_backfill(results: list[tuple[str, bool]]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "convkey.db"
        storage = await create_sqlite_storage(db_path)
        await storage.close()

        def _seed() -> None:
            with db_write(db_path) as conn:
                for i, (src, dst) in enumerate(_SHAPES):
                    conn.execute(
                        "INSERT INTO messages (msg_id, src, dst, msg, type, timestamp,"
                        " conversation_key) VALUES (?, ?, ?, 'x', 'msg', ?, NULL)",
                        (f"{i:08X}", src, dst, _TS + i),
                    )
                conn.execute(
                    "INSERT INTO messages (msg_id, src, dst, msg, type, timestamp)"
                    " VALUES ('AAAAAAAA', 'DK5EN-98', 'DL1ABC-1', 'p', 'pos', ?)",
                    (_TS,),
                )
                conn.execute("UPDATE schema_version SET version = 48")
                conn.commit()

        await asyncio.to_thread(_seed)
        storage = await create_sqlite_storage(db_path)
        try:
            ver = await storage._query("SELECT version FROM schema_version")
            results.append(
                ("v49: schema marker is latest", ver[0]["version"] == LATEST_SCHEMA_VERSION)
            )
            results.append(("v49: latest schema is at least 49", LATEST_SCHEMA_VERSION >= 49))
            rows = await storage._query(
                "SELECT src, dst, type, conversation_key FROM messages ORDER BY id"
            )
            ok = True
            for r in rows:
                if r["type"] != "msg":
                    ok = ok and r["conversation_key"] is None
                    continue
                want = compute_conversation_key(r["src"] or "", r["dst"] or "")
                if r["conversation_key"] != want:
                    ok = False
                    print(
                        f"  mismatch {r['src']!r}->{r['dst']!r}:"
                        f" {r['conversation_key']!r} != {want!r}"
                    )
            results.append(("v49: key NULL exactly when compute is None, else computed", ok))
            nonnull = sum(1 for r in rows if r["conversation_key"] is not None)
            expected = sum(1 for s, d in _SHAPES if compute_conversation_key(s, d) is not None)
            results.append(("v49: filled count matches", nonnull == expected and expected > 0))
        finally:
            await storage.close()


async def _test_load_dump(results: list[tuple[str, bool]]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        storage: Any = await create_sqlite_storage(Path(tmp) / "dump.db")
        try:
            frames = [
                {
                    "msg_id": "0000AA01",
                    "src": "DL1ABC-1",
                    "dst": "DK5EN-98",
                    "msg": "hi",
                    "type": "msg",
                    "timestamp": _TS,
                },
                {
                    "msg_id": "0000AA02",
                    "src": "DL1ABC-1",
                    "dst": "100000",
                    "msg": "no",
                    "type": "msg",
                    "timestamp": _TS + 1,
                },
                {
                    "msg_id": "0000AA03",
                    "src": "DL1ABC-1",
                    "dst": "232",
                    "msg": "grp",
                    "type": "msg",
                    "timestamp": _TS + 2,
                },
            ]
            dump = Path(tmp) / "dump.json"
            dump.write_text(
                json.dumps([{"raw": json.dumps(f), "timestamp": "2026-12-14"} for f in frames])
            )
            await storage.load_dump(str(dump))
            rows = await storage._query("SELECT msg_id, conversation_key FROM messages")
            got = {r["msg_id"]: r["conversation_key"] for r in rows}
            results.append(
                ("load_dump: DM gets its pair key", got.get("0000AA01") == "DK5EN<>DL1ABC")
            )
            results.append(
                ("load_dump: refused shape stays NULL", got.get("0000AA02", "x") is None)
            )
            results.append(("load_dump: group gets its key", got.get("0000AA03") == "232"))
        finally:
            await storage.close()


async def run_convkey_backfill_tests() -> bool:
    results: list[tuple[str, bool]] = []
    await _test_backfill(results)
    await _test_load_dump(results)
    for name, ok in results:
        print(f"  {'PASS' if ok else 'FAIL'}: {name}")
    return all(ok for _, ok in results)

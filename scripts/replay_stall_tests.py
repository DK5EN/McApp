"""Regression suite for scripts/replay_stall.py (review finding P-30).

A stall row can be planted through `POST /api/stalls/client`, so replaying it
must not re-issue a mutating request (e.g. `POST /api/send`, which transmits)
unless the operator passes `--allow-mutating`. `httpx.request` is patched, so
nothing reaches a host. The row comes from a temp SQLite DB built with the
real `STALL_EVENTS_DDL`.
"""

from __future__ import annotations

import contextlib
import io
import json
import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Any
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import httpx
import replay_stall

from mcapp.stalls import STALL_EVENTS_DDL


class _Resp:
    status_code = 200


def _record_row(db: Path, method: str, path: str, body: str | None) -> dict[str, Any]:
    conn = sqlite3.connect(db)
    try:
        conn.executescript(STALL_EVENTS_DDL)
        conn.execute(
            "INSERT INTO stall_events (ts_ms, origin, kind, severity, method, path, body,"
            " status, duration_ms) VALUES (1, 'client', 'client_http', 'stall', ?, ?, ?, 200, 900)",
            (method, path, body),
        )
        conn.commit()
        conn.row_factory = sqlite3.Row
        return dict(conn.execute("SELECT * FROM stall_events ORDER BY id DESC").fetchone())
    finally:
        conn.close()


def _run(tmp: Path, row: dict[str, Any], extra: list[str]) -> tuple[int, int]:
    saved = tmp / "row.json"
    saved.write_text(json.dumps(row), encoding="utf-8")
    calls: list[Any] = []

    def fake(*args: Any, **kwargs: Any) -> _Resp:
        calls.append(args)
        return _Resp()

    out = io.StringIO()
    with (
        mock.patch.object(httpx, "request", fake),
        contextlib.redirect_stdout(out),
        contextlib.redirect_stderr(out),
    ):
        rc = replay_stall.main(["--base", "http://127.0.0.1:9", "--json", str(saved), *extra])
    return rc, len(calls)


def run_replay_stall_tests() -> bool:
    ok = True

    def check(name: str, cond: bool) -> None:
        nonlocal ok
        print(f"{'PASS' if cond else 'FAIL'}  {name}")
        ok = ok and cond

    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        post = _record_row(tmp / "a.db", "POST", "/api/send", '{"msg": "x", "dst": "*"}')
        rc, n = _run(tmp, post, [])
        check(f"POST without flag: refused, nothing sent (rc={rc}, sent={n})", rc != 0 and n == 0)

        rc, n = _run(tmp, post, ["--allow-mutating"])
        check(
            f"POST with --allow-mutating: sent once by default (rc={rc}, sent={n})",
            rc == 0 and n == 1,
        )

        rc, n = _run(tmp, post, ["--allow-mutating", "--repeat", "3"])
        check(f"POST with explicit --repeat 3 (rc={rc}, sent={n})", rc == 0 and n == 3)

        get = _record_row(tmp / "b.db", "GET", "/api/stalls", None)
        rc, n = _run(tmp, get, [])
        check(f"GET: sent 10x by default (rc={rc}, sent={n})", rc == 0 and n == 10)

        bad = _record_row(tmp / "c.db", "GET", "//evil.example/x", None)
        rc, n = _run(tmp, bad, [])
        check(f"foreign-host path refused (rc={rc}, sent={n})", rc != 0 and n == 0)

    return ok


if __name__ == "__main__":
    raise SystemExit(0 if run_replay_stall_tests() else 1)

"""Regression suite for the history-page cursor (storage/page_cursor.py).

Findings P-23 / W-02: `get_messages_page` pages by `timestamp < before`, so
rows sharing one timestamp across a page edge were skipped, and a page whose
rows were all blocklisted gave the client nothing to continue from. The page
now carries `next_before` (oldest RAW timestamp read) and always ends on a
whole timestamp value.

Cases: same-timestamp rows across the edge arrive once; 60 blocklisted rows
are crossed in two requests; an all-blocked page still returns the cursor;
the empty page after an extended page reports `has_more: false`; more
same-timestamp rows than the limit terminates; no rows -> no key.

Ephemeral tempfile SQLite DB per scenario, rows seeded through the real
`store_message`. All timestamps are milliseconds.
"""

import json
import tempfile
import time
from pathlib import Path
from typing import Any

from ..sqlite_storage import create_sqlite_storage

_T = 1_790_000_000_000
_BLOCKED = "DL9BLK-1"
_CLEAN = "DL1OK-1"
_FAR_FUTURE = _T + 10_000_000


def _blocklist(row: dict[str, Any]) -> dict[str, Any] | None:
    return None if row.get("src") == _BLOCKED else row


async def _seed(storage: Any, specs: list[tuple[int, str]]) -> None:
    """specs: (timestamp, src) per row; every row gets a unique msg and msg_id."""
    for idx, (ts, src) in enumerate(specs):
        frame = {
            "src": src,
            "dst": "*",
            "msg": f"row {idx}",
            "type": "msg",
            "timestamp": ts,
            "src_type": "lora",
            "msg_id": f"{idx + 1:08X}",
        }
        await storage.store_message(frame, "{}")


async def _follow(
    storage: Any, limit: int, blocklist: Any = None, max_requests: int = 30
) -> tuple[list[str], list[dict[str, Any]]]:
    """Walk back like a client following next_before; returns (texts, pages)."""
    before = _FAR_FUTURE
    texts: list[str] = []
    pages: list[dict[str, Any]] = []
    for _ in range(max_requests):
        page = await storage.get_messages_page(
            "*", before_timestamp=before, limit=limit, blocklist_filter=blocklist
        )
        pages.append(page)
        texts.extend(row for row in page["messages"])
        if "next_before" not in page or (not page["has_more"] and not page["messages"]):
            break
        before = page["next_before"]
    return texts, pages


async def _with_storage(
    specs: list[tuple[int, str]],
) -> tuple[Any, tempfile.TemporaryDirectory[str]]:
    tmp = tempfile.TemporaryDirectory()
    storage = await create_sqlite_storage(str(Path(tmp.name) / "messages.db"))
    await _seed(storage, specs)
    return storage, tmp


async def _case_same_timestamp_edge(results: list[tuple[str, bool]]) -> None:
    specs = [(_T - 2000, _CLEAN), (_T - 1000, _CLEAN)] + [(_T, _CLEAN)] * 5
    storage, tmp = await _with_storage(specs)
    try:
        texts, _ = await _follow(storage, limit=3)
        ids = sorted(t for t in texts)
        results.append(
            (
                "five rows sharing one timestamp across the page edge arrive exactly once",
                len(texts) == 7 and len(set(ids)) == 7,
            )
        )
    finally:
        await storage.close()
        tmp.cleanup()


async def _case_blocklisted_run(results: list[tuple[str, bool]]) -> None:
    specs = [(_T, _CLEAN)] + [(_T + 1000 * (i + 1), _BLOCKED) for i in range(60)]
    storage, tmp = await _with_storage(specs)
    try:
        first = await storage.get_messages_page(
            "*", before_timestamp=_FAR_FUTURE, limit=50, blocklist_filter=_blocklist
        )
        results.append(
            (
                "all-blocklisted page returns next_before and an empty list",
                first["messages"] == [] and isinstance(first.get("next_before"), int),
            )
        )
        second = await storage.get_messages_page(
            "*", before_timestamp=first.get("next_before", 0), limit=50, blocklist_filter=_blocklist
        )
        results.append(
            (
                "60 blocklisted rows: the row behind them is reached in two requests",
                len(second["messages"]) == 1 and "row 0" in second["messages"][0],
            )
        )
    finally:
        await storage.close()
        tmp.cleanup()


async def _case_empty_page_after_extension(results: list[tuple[str, bool]]) -> None:
    storage, tmp = await _with_storage([(_T, _CLEAN)] * 5)
    try:
        first = await storage.get_messages_page("*", before_timestamp=_FAR_FUTURE, limit=3)
        second = await storage.get_messages_page(
            "*", before_timestamp=first.get("next_before", 0), limit=3
        )
        results.append(
            (
                "extended page takes all 5 rows and keeps has_more true",
                len(first["messages"]) == 5 and first["has_more"] is True,
            )
        )
        results.append(
            (
                "the page after an extended page is empty with has_more false, no next_before",
                second["messages"] == []
                and second["has_more"] is False
                and "next_before" not in second,
            )
        )
    finally:
        await storage.close()
        tmp.cleanup()


async def _case_more_than_limit(results: list[tuple[str, bool]]) -> None:
    storage, tmp = await _with_storage([(_T, _CLEAN)] * 8)
    try:
        texts, pages = await _follow(storage, limit=2)
        results.append(
            (
                "more same-timestamp rows than the limit: one page takes all, no loop",
                len(texts) == 8 and len(set(texts)) == 8 and len(pages) <= 2,
            )
        )
    finally:
        await storage.close()
        tmp.cleanup()


async def _case_no_rows(results: list[tuple[str, bool]]) -> None:
    storage, tmp = await _with_storage([])
    try:
        page = await storage.get_messages_page("*", before_timestamp=_FAR_FUTURE, limit=5)
        results.append(
            (
                "no rows: no next_before key",
                page["messages"] == [] and "next_before" not in page,
            )
        )
    finally:
        await storage.close()
        tmp.cleanup()


def _text(item: Any) -> str:
    row = json.loads(item) if isinstance(item, str) else item
    return str(row.get("msg"))


async def _case_initial_window_seam(results: list[tuple[str, bool]]) -> None:
    # 25 rows in one millisecond, initial window 20: the client's first page
    # cursor is its oldest held message; the other 5 must still arrive.
    ts = int(time.time() * 1000) - 60_000
    storage, tmp = await _with_storage([(ts, _CLEAN)] * 25)
    try:
        initial, _ = await storage.get_smart_initial_with_summary(limit_per_dst=20)
        held = initial["messages"]
        cursor = min((json.loads(m) if isinstance(m, str) else m)["timestamp"] for m in held)
        page = await storage.get_messages_page("*", before_timestamp=cursor, limit=20)
        got = {_text(m) for m in held} | {_text(m) for m in page["messages"]}
        results.append(
            ("initial window ends on a whole timestamp (no rows lost at the seam)", len(got) == 25)
        )
    finally:
        await storage.close()
        tmp.cleanup()


async def run_page_cursor_tests() -> bool:
    """Run the history-page cursor suite. Returns True iff all pass."""
    results: list[tuple[str, bool]] = []
    await _case_same_timestamp_edge(results)
    await _case_blocklisted_run(results)
    await _case_empty_page_after_extension(results)
    await _case_more_than_limit(results)
    await _case_no_rows(results)
    await _case_initial_window_seam(results)

    for label, ok in results:
        print(f"    {'✅ PASS' if ok else '❌ FAIL'} | {label}")
    all_ok = all(ok for _, ok in results)
    print(f"    page_cursor: {'PASS' if all_ok else 'FAIL'}")
    return all_ok

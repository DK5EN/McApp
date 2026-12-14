"""Conversation-key backfill (migration 49) and the dump-import row builder.

`store_message` writes `messages.conversation_key` for every `type='msg'` row
(`compute_conversation_key`; NULL means a refused destination shape). Dump imports
and rows that predate the column left it NULL, which forced readers into
`COALESCE(conversation_key, dst)` and kept `idx_messages_convkey_ts` unusable.
"""

import sqlite3
from typing import Any

from .constants import compute_conversation_key


def backfill_conversation_keys(conn: sqlite3.Connection) -> tuple[int, int]:
    """Set the key on every NULL-key `type='msg'` row; return (filled, refused).

    `refused` counts rows whose `compute_conversation_key` is None (they stay NULL).
    """
    if not any(c[1] == "conversation_key" for c in conn.execute("PRAGMA table_info(messages)")):
        return 0, 0  # hand-built pre-v4 fixture; a real chain adds the column at v4
    rows = conn.execute(
        "SELECT id, src, dst FROM messages WHERE type = 'msg' AND conversation_key IS NULL"
    ).fetchall()
    updates = []
    for row_id, src, dst in rows:
        key = compute_conversation_key(src or "", dst or "")
        if key is not None:
            updates.append((key, row_id))
    conn.executemany("UPDATE messages SET conversation_key = ? WHERE id = ?", updates)
    return len(updates), len(rows) - len(updates)


def dump_row_params(parsed: dict[str, Any], raw: str, created_at: str) -> tuple[Any, ...]:
    """Parameters for `load_dump`'s INSERT (column order: see `query.load_dump`)."""
    src = parsed.get("src", "")
    dst = parsed.get("dst", "")
    msg_type = parsed.get("type", "msg")
    key = compute_conversation_key(src, dst) if msg_type == "msg" else None
    return (
        parsed.get("msg_id"),
        src,
        dst,
        parsed.get("msg", ""),
        msg_type,
        parsed.get("timestamp", 0),
        parsed.get("rssi"),
        parsed.get("snr"),
        parsed.get("src_type", ""),
        raw,
        created_at,
        key,
    )


__all__ = ["backfill_conversation_keys", "dump_row_params"]

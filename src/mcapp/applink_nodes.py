"""Saved App Link nodes (`applink_nodes`): address, what the node says about itself, password.

Blocking SQLite; `ApplinkService` calls it off the event loop. The password column holds the
SecretBox token, never the value. A node keeps its callsign when DHCP gives it a new address,
so a row is found by address first and by callsign second.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from . import util
from .storage.constants import db_read, db_write

NODES_MAX = 32
_TEXT_MAX = 40
INFO_FIELDS = ("call", "hw", "fw")


def clean_info(info: dict[str, Any]) -> dict[str, str]:
    """The non-empty `call`/`hw`/`fw` texts, printable and cut to a sane length."""
    out: dict[str, str] = {}
    for key in INFO_FIELDS:
        value = info.get(key)
        if isinstance(value, str) and value.strip() and value.isprintable():
            out[key] = value.strip()[:_TEXT_MAX]
    if "call" in out:
        out["call"] = out["call"].upper()
    return out


def _forget_other(conn: sqlite3.Connection, host: str, call: str) -> None:
    """Another node answers at `host` now: its predecessor's password must not be tried on it."""
    row = conn.execute("SELECT call, active FROM applink_nodes WHERE host = ?", (host,)).fetchone()
    if row is None or row[0] is None or row[0] == call:
        return
    conn.execute("DELETE FROM applink_nodes WHERE host = ?", (host,))
    if row[1]:
        conn.execute("DELETE FROM applink_credentials WHERE id = 1")


def _upsert(conn: sqlite3.Connection, host: str, info: dict[str, str]) -> None:
    now = util.now_ms()
    call = info.get("call")
    if call:
        _forget_other(conn, host, call)
        old = conn.execute(
            "SELECT host FROM applink_nodes WHERE call = ? AND host != ?", (call, host)
        ).fetchone()
        if old:
            # Same node, new address: the row moves along with its password.
            conn.execute("DELETE FROM applink_nodes WHERE host = ?", (host,))
            conn.execute("UPDATE applink_nodes SET host = ? WHERE host = ?", (host, old[0]))
    conn.execute(
        "INSERT INTO applink_nodes (host, call, hw, fw, updated_at) VALUES (?, ?, ?, ?, ?)"
        " ON CONFLICT(host) DO UPDATE SET call = COALESCE(excluded.call, call),"
        " hw = COALESCE(excluded.hw, hw), fw = COALESCE(excluded.fw, fw),"
        " updated_at = excluded.updated_at",
        (host, call, info.get("hw"), info.get("fw"), now),
    )


def _activate(conn: sqlite3.Connection, host: str, token: str) -> None:
    conn.execute("UPDATE applink_nodes SET active = (host = ?)", (host,))
    conn.execute("UPDATE applink_nodes SET password_enc = ? WHERE host = ?", (token, host))
    conn.execute(
        "INSERT INTO applink_credentials (id, password_enc, updated_at) VALUES (1, ?, ?)"
        " ON CONFLICT(id) DO UPDATE SET password_enc = excluded.password_enc,"
        " updated_at = excluded.updated_at",
        (token, util.now_ms()),
    )


def list_nodes(db: Path) -> list[dict[str, Any]]:
    with db_read(db) as conn:
        rows = conn.execute(
            "SELECT host, call, hw, fw, password_enc IS NOT NULL, active FROM applink_nodes"
            " ORDER BY call IS NULL, call, host"
        ).fetchall()
    return [
        {
            "host": r[0],
            "call": r[1],
            "hw": r[2],
            "fw": r[3],
            "password_set": bool(r[4]),
            "active": bool(r[5]),
        }
        for r in rows
    ]


def save_node(db: Path, host: str, info: dict[str, str], token: str | None) -> None:
    """Insert or update one node; `token` None keeps its password. ValueError when full."""
    with db_write(db) as conn:
        _upsert(conn, host, info)
        if token is not None:
            conn.execute("UPDATE applink_nodes SET password_enc = ? WHERE host = ?", (token, host))
            conn.execute(
                "UPDATE applink_credentials SET password_enc = ? WHERE id = 1 AND EXISTS"
                " (SELECT 1 FROM applink_nodes WHERE host = ? AND active = 1)",
                (token, host),
            )
        if conn.execute("SELECT COUNT(*) FROM applink_nodes").fetchone()[0] > NODES_MAX:
            msg = f"at most {NODES_MAX} saved nodes"
            raise ValueError(msg)


def activate_node(db: Path, host: str, token: str) -> None:
    """The connect to `host` with this password worked: it is the node to return to."""
    with db_write(db) as conn:
        _upsert(conn, host, {})
        _activate(conn, host, token)


def node_token(db: Path, host: str) -> tuple[str | None, bool]:
    """(password token of this node, whether another node is the active one)."""
    with db_read(db) as conn:
        row = conn.execute(
            "SELECT password_enc FROM applink_nodes WHERE host = ?", (host,)
        ).fetchone()
        other = conn.execute(
            "SELECT 1 FROM applink_nodes WHERE active = 1 AND host != ?", (host,)
        ).fetchone()
    return (row[0] if row else None), other is not None


def console_token(db: Path, host: str) -> str | None:
    """Password token of the node behind a console address (`<ip>` or `<call>.local`)."""
    name = host.lower().removesuffix(".local")
    with db_read(db) as conn:
        row = conn.execute(
            "SELECT password_enc FROM applink_nodes WHERE password_enc IS NOT NULL"
            " AND (host = ? OR LOWER(call) = ?)",
            (host, name),
        ).fetchone()
    return row[0] if row else None


def has_active(db: Path) -> bool:
    with db_read(db) as conn:
        return conn.execute("SELECT 1 FROM applink_nodes WHERE active = 1").fetchone() is not None


def delete_node(db: Path, host: str) -> bool:
    """Remove a node with its password; True when it was the active one."""
    with db_write(db) as conn:
        row = conn.execute("SELECT active FROM applink_nodes WHERE host = ?", (host,)).fetchone()
        conn.execute("DELETE FROM applink_nodes WHERE host = ?", (host,))
        if row and row[0]:
            conn.execute("DELETE FROM applink_credentials WHERE id = 1")
        return bool(row and row[0])


def set_active_token(db: Path, token: str | None) -> None:
    """Password of the active node (both places); None clears it."""
    with db_write(db) as conn:
        conn.execute("UPDATE applink_nodes SET password_enc = ? WHERE active = 1", (token,))
        if token is None:
            conn.execute("DELETE FROM applink_credentials WHERE id = 1")
        else:
            conn.execute(
                "INSERT INTO applink_credentials (id, password_enc, updated_at) VALUES (1, ?, ?)"
                " ON CONFLICT(id) DO UPDATE SET password_enc = excluded.password_enc,"
                " updated_at = excluded.updated_at",
                (token, util.now_ms()),
            )

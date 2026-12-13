"""Why a deployed slot must not be activated (D-08 and the schema rule)."""

from __future__ import annotations

import pathlib


def slot_blocked_reason(
    n: int, schema: int | None, db_schema: int | None, slot_dir: pathlib.Path
) -> str | None:
    """Why activating slot ``n`` would crash-loop, else None.

    A slot without ``.venv/bin/mcapp`` has no entry point (a failed deploy
    leaves one); older code on a newer DB schema crash-loops on dropped tables.
    """
    if not (slot_dir / ".venv" / "bin" / "mcapp").exists():
        return f"slot-{n} has no .venv/bin/mcapp (deploy incomplete)"
    if schema is None:
        return f"slot-{n} schema version unreadable"
    if db_schema is not None and schema < db_schema:
        return f"slot-{n} schema {schema} is older than the database schema {db_schema}"
    return None

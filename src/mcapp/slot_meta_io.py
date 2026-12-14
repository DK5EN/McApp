"""Tolerant reader for ``meta/slot-N.json`` (D-11).

Writers replace the file atomically (temp file + rename), but a file written by
an older deploy can still be truncated or empty. Such a file must read as an
empty slot (no version, so it cannot be activated), never raise. So does anything that
is not an object or whose version is not a non-empty string.
"""

import json
import pathlib
from typing import Any


def empty_slot_meta(slot_id: int) -> dict[str, Any]:
    return {"slot": slot_id, "version": None, "status": "empty", "deployed_at": None}


def read_slot_meta(meta_file: pathlib.Path, slot_id: int) -> dict[str, Any]:
    """Return the slot's metadata, or an empty slot if absent, unreadable or versionless."""
    try:
        meta = json.loads(meta_file.read_text())
    except (OSError, ValueError, RecursionError):  # RecursionError: absurdly nested JSON
        return empty_slot_meta(slot_id)
    version = meta.get("version") if isinstance(meta, dict) else None
    return meta if isinstance(version, str) and version else empty_slot_meta(slot_id)

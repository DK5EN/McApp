"""Key clause of `get_conversation_summary`, built once for both of its queries.

`COALESCE(m.conversation_key, m.dst) = ?` cannot use `idx_messages_convkey_ts`
(P-06). `m.conversation_key = ?` can, and is equivalent for every key that
`compute_conversation_key` can produce: migration 49 and `load_dump` fill the
column for every computable row, so a NULL key means "compute returned None".
A requested key that is NOT a producible shape (`0`, `100000`, `#OE_SOTA`, a
bare callsign) can only match such NULL-key rows through their `dst`, so it
keeps the COALESCE form.
"""

from typing import Any

from .constants import compute_conversation_key

_PROBE_SRC = "DK5EN-98"
_KEYED = " AND m.conversation_key = ?"
_COALESCED = " AND COALESCE(m.conversation_key, m.dst) = ?"


def is_producible_key(key: str) -> bool:
    """True when `compute_conversation_key` can yield `key` (a stored key)."""
    if "<>" in key:
        return True
    return compute_conversation_key(_PROBE_SRC, key) == key


def key_route(
    key: str | None, window_cutoff_ms: int, spam_group: str
) -> tuple[str, tuple[Any, ...]]:
    """Return `(key_clause, params)` for the dedup subquery and both queries."""
    if key is None:
        return "", (window_cutoff_ms, spam_group)
    clause = _KEYED if is_producible_key(key) else _COALESCED
    return clause, (window_cutoff_ms, key, spam_group)

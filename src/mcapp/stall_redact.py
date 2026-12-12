"""Redaction of stall records (split out of `stalls.py`): the VALUES of
sensitive keys become "[redacted]", and command text on any string leaf has
its secret arguments masked (`secret_redact.redact_command_text`)."""

from __future__ import annotations

from typing import Any

from .secret_redact import redact_command_text

# Redaction: exact key names (case-insensitive) plus a substring rule for the
# many api-key spellings and any `*password*` key (the QRZ credentials PUT).
# "auth" and "authorization" are both listed because real payloads use both
# ("Authorization" headers, push subscriptions' "auth" secret) and neither is
# a substring of the other.
_REDACT_EXACT_KEYS = frozenset(
    {"endpoint", "keys", "p256dh", "auth", "authorization", "api_key", "x-api-key", "token"}
)
_REDACTED = "[redacted]"


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return (
        lowered in _REDACT_EXACT_KEYS
        or "api_key" in lowered
        or "apikey" in lowered
        or "password" in lowered
        or lowered == "pin"
        or lowered.endswith("_pin")  # the BLE PIN: PATCH /api/ble/pin, /api/send BLE_Pin
    )


def redact(obj: Any) -> Any:
    """Recursively replace the VALUES of sensitive keys in a dict/list
    structure with "[redacted]". Pure — never mutates `obj`. Non-dict/list
    leaves (including anything that can't be JSON-serialised) pass through
    unchanged; serialisation, if any, is the caller's job.
    """
    if isinstance(obj, dict):
        return {
            key: (_REDACTED if isinstance(key, str) and _is_sensitive_key(key) else redact(value))
            for key, value in obj.items()
        }
    if isinstance(obj, list):
        return [redact(item) for item in obj]
    if isinstance(obj, str):
        # Command text (`--passwd x`, `--webpwd x` ...) can ride any string leaf.
        return redact_command_text(obj)
    return obj

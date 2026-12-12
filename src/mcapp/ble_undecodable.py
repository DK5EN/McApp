"""Bookkeeping for BLE notifications ble_client_remote cannot decode (M1).

Split out of `ble_client_remote` (size ratchet); that module re-exports the
names, so `ble_client_remote.undecodable_notification_counts` is this Counter.
"""

from __future__ import annotations

import base64
import logging
from collections import Counter
from typing import Any

logger = logging.getLogger("mcapp.ble_client_remote")  # journal greps keep working

# Cap on the hex excerpt logged for a dropped, undecodable notification (M1) —
# enough to fingerprint a frame shape without flooding the log with an entire
# register dump.
_UNDECODABLE_EXCERPT_MAX_BYTES = 64

# Module-level tally of dropped, undecodable BLE notifications, keyed by a
# short human-readable reason string (e.g. "binary decode raised ValueError",
# "unrecognized format 'raw'"). Never published, never blocks anything — it
# exists purely so a field diagnosis ("are we silently dropping traffic?")
# doesn't require re-adding logging first. Read via
# `ble_client_remote.undecodable_notification_counts`.
undecodable_notification_counts: Counter[str] = Counter()


def _payload_excerpt(notification: dict[str, Any]) -> str:
    """Best-effort hex excerpt of a notification's raw payload, capped at
    _UNDECODABLE_EXCERPT_MAX_BYTES, for the one-warning-per-drop log line."""
    raw_hex = notification.get("raw_hex")
    if isinstance(raw_hex, str) and raw_hex:
        return raw_hex[: _UNDECODABLE_EXCERPT_MAX_BYTES * 2]
    raw_b64 = notification.get("raw_base64")
    if isinstance(raw_b64, str) and raw_b64:
        try:
            raw_bytes = base64.b64decode(raw_b64)
        except Exception:
            return raw_b64[:_UNDECODABLE_EXCERPT_MAX_BYTES]
        return raw_bytes[:_UNDECODABLE_EXCERPT_MAX_BYTES].hex()
    return "<no payload>"


def _drop_notification(reason: str, notification: dict[str, Any]) -> None:
    """Record an undecodable BLE notification that must NOT be published on
    "ble_notification" (M1): a notification neither JSON-dispatched nor
    binary-decoded used to fall through to a raw-passthrough dict with no
    `type`/`src`/`msg`, which every downstream filter waved through as a
    sender-less, text-less chat row. Every drop path in
    `_transform_notification` funnels through here instead: one WARNING (with
    the format, the reason, and a capped hex excerpt) plus a bump of
    `undecodable_notification_counts`, so field diagnosis stays possible
    without the junk row.
    """
    undecodable_notification_counts[reason] += 1
    logger.warning(
        "Dropping undecodable BLE notification (format=%s, reason=%s): %s",
        notification.get("format", "?"),
        reason,
        _payload_excerpt(notification),
    )

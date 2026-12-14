"""Plausibility clamps for untrusted inbound fields (review P-10, P-15, P-21).

Shared by the internet feed ingress and the Extern-UDP ingress so each pinned
caller needs only a call site.
"""

import math
from typing import Any

from .util import FEET_TO_METERS, now_ms

# A feed timestamp this far ahead of the local clock is clock skew at worst.
FUTURE_SLACK_POSITION_S = 300
FUTURE_SLACK_MESSAGE_S = 86400


def is_future_unix(ts_s: int, slack_s: int, now: int | None = None) -> bool:
    """True when `ts_s` (unix seconds) lies more than `slack_s` ahead of now."""
    return ts_s * 1000 > (now_ms() if now is None else now) + slack_s * 1000


def bad_message_time(time_unix: Any) -> bool:
    """True when a feed `timeUnix` is not a non-negative int or is over a day ahead."""
    if isinstance(time_unix, bool) or not isinstance(time_unix, int) or time_unix < 0:
        return True
    return is_future_unix(time_unix, FUTURE_SLACK_MESSAGE_S)


def message_time_ms(time_unix: int | None, now: int | None = None) -> int:
    """Stored timestamp (ms) of a feed message: a `timeUnix` ahead of the clock (within
    the accepted slack) is clamped to arrival so a read cursor, itself clamped to
    now + 60 s, can clear it (E-05)."""
    return min(int(time_unix or 0) * 1000, now_ms() if now is None else now)


def clamp_page_bounds(
    params: dict[str, Any], default_limit: int, max_limit: int
) -> tuple[int, int]:
    """`(before, limit)` of a messages_page request. A `before` that is not an int
    in 0..2^63-1 is treated as absent (SQLite would raise OverflowError, E-08)."""
    before = params.get("before")
    if isinstance(before, bool) or not isinstance(before, int) or not 0 <= before < 2**63:
        before = now_ms()
    try:
        limit = max(1, min(int(params.get("limit", default_limit)), max_limit))
    except (TypeError, ValueError):
        limit = default_limit
    return before, limit


def normalize_altitude_feet(message: dict[str, Any]) -> None:
    """Convert an APRS `alt` from feet to meters in place.

    A present but non-numeric `alt` (port 1799 is unauthenticated) is removed
    rather than raised on: the frame is still stored."""
    alt = message.get("alt")
    if not alt:
        return
    if isinstance(alt, bool) or not isinstance(alt, (int, float)) or not math.isfinite(alt):
        del message["alt"]
        return
    message["alt"] = round(alt * FEET_TO_METERS)

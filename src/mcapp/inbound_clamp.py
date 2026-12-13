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

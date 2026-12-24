"""State one console session keeps between new-format (`~1`) lines: lost and late
lines, reboots and the node's wall clock.

Reference algorithm: firmware `docs/log-format.md` sections 3.4, 3.5 and `read()`
in 4.1. The parser stays stateless; one tracker per session, fed with its output.
`now` is the caller's monotonic time in seconds, this module reads no clock.
"""

from __future__ import annotations

import contextlib
import math
from datetime import datetime, timedelta

from .console_types import ConsoleParsed

NUMBERS = 65536
# How far back a line may arrive and still count as overtaken rather than as a reboot.
LATE_WINDOW = 16
LATE_UPTIME_S = 2.0
LOSS_NOTICE_INTERVAL_S = 5.0
REBOOT_NOTICE = "node restarted"


def _seconds(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        seconds = float(value)
    except OverflowError:
        return None
    return seconds if math.isfinite(seconds) else None


class ConsoleStreamTracker:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        """Forget everything, for a new session."""
        self._number: int | None = None  # newest line, late lines do not replace it
        self._uptime = 0.0
        self._boot: datetime | None = None
        self._missing: set[int] = set()  # numbers counted as lost, near the newest
        self._unreported: set[int] = set()  # those of them still in `_pending`
        self._pending = 0
        self._reported_at: float | None = None
        self._version_reported = False

    def feed(self, parsed: ConsoleParsed, now: float) -> list[str]:
        """Notices to show before this line; sets `parsed["node_time"]` when known."""
        notices: list[str] = []
        version = parsed.get("format")
        if version == 1:
            notices += self._feed_line(parsed, now)
        elif version is not None and not self._version_reported:
            self._version_reported = True
            notices.append(f"unknown log format ~{version}, lines are shown as they are")
        return notices + self.tick(now)

    def tick(self, now: float) -> list[str]:
        """The held-back lost-lines total, once it is due."""
        if self._reported_at is not None and now - self._reported_at < LOSS_NOTICE_INTERVAL_S:
            return []
        return self.flush(now)

    def flush(self, now: float) -> list[str]:
        """The held-back total now, whatever the throttle says."""
        if not self._pending:
            return []
        count, self._pending = self._pending, 0
        self._unreported.clear()
        self._reported_at = now
        return [f"{count} log line{'' if count == 1 else 's'} lost"]

    def _feed_line(self, parsed: ConsoleParsed, now: float) -> list[str]:
        uptime = _seconds(parsed.get("uptime"))
        if uptime is None:  # a broken head
            return []
        notices: list[str] = []
        number = parsed.get("number")
        if isinstance(number, int) and 0 <= number < NUMBERS:
            notices = self._count(number, uptime, now)
        self._apply_clock(parsed, uptime)
        return notices

    def _count(self, number: int, uptime: float, now: float) -> list[str]:
        last = self._number
        if last is not None:
            step = (number - last) % NUMBERS
            lower = round(self._uptime - uptime, 3)
            if (
                0 < -step % NUMBERS <= LATE_WINDOW
                and number in self._missing
                and 0 <= lower <= LATE_UPTIME_S
            ):
                self._missing.discard(number)
                if number in self._unreported:
                    self._unreported.discard(number)
                    self._pending -= 1
                return []
            if uptime < self._uptime or step > NUMBERS // 2:
                # The total of the old run goes out first, whatever the throttle says.
                notices = [*self.flush(now), REBOOT_NOTICE]
                self._boot = None
                self._missing.clear()
                self._number, self._uptime = number, uptime
                return notices
            self._note_gap(number, step)
        self._number, self._uptime = number, uptime
        return []

    def _note_gap(self, number: int, step: int) -> None:
        recent = {(number - k) % NUMBERS for k in range(1, LATE_WINDOW + 1)}
        lost = {(number - k) % NUMBERS for k in range(1, min(step, LATE_WINDOW + 1))}
        self._missing = (self._missing & recent) | lost
        self._unreported = (self._unreported & recent) | lost
        self._pending += max(step - 1, 0)

    def _apply_clock(self, parsed: ConsoleParsed, uptime: float) -> None:
        is_clock = parsed.get("family") == "sys" and parsed.get("kind") == "clock"
        if is_clock and not parsed.get("broken"):
            value = (parsed.get("fields") or {}).get("time")
            # `12:00:00` without a date (converted recordings) gives no wall time.
            if isinstance(value, str) and "T" in value:
                try:
                    node_now = datetime.fromisoformat(value.rstrip("Z"))
                    self._boot = node_now - timedelta(seconds=uptime)
                except (ValueError, OverflowError):
                    pass
        if self._boot is not None:
            with contextlib.suppress(OverflowError):
                parsed["node_time"] = f"{self._boot + timedelta(seconds=uptime):%H:%M:%S}"

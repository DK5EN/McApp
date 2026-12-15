"""Reconnect policy for `main._retry_connect`: pure, no I/O (INC-148).

A reconnect has three phases. `fast` is the historic ladder (5, 10, 20, 60 s). `slow`
follows it and never ends on its own (60, 120, 240, then 300 s repeating) until the link
is back or something stops the loop. `network_wait` is held while the LAST failure was
this host's own network being down (ENETUNREACH / ENETDOWN): probe every 10 s, spend no
attempt, do not advance the schedule. EHOSTUNREACH is not in that class: on a LAN it is
ARP failing, i.e. the node is off, and runs the normal schedule.
"""

from __future__ import annotations

import asyncio
import errno
from contextvars import ContextVar
from dataclasses import dataclass

FAST_DELAYS_S = (5, 10, 20, 60)
SLOW_DELAYS_S = (60, 120, 240, 300)  # the last value repeats forever
NETWORK_WAIT_S = 10

PHASE_FAST = "fast"
PHASE_SLOW = "slow"
PHASE_NETWORK_WAIT = "network_wait"

SLOW_NOTICE = "%s: fast attempts used up, retrying every %d-%d s (%s)"
NET_UNREACHABLE_CODE = "net_unreachable"  # DisconnectInfo.code for a local-network failure

_LOCAL_NETWORK_ERRNOS = frozenset({errno.ENETUNREACH, errno.ENETDOWN})


def is_local_network_error(exc: BaseException) -> bool:
    """True when `exc` (or anything in its cause/context chain) is an OSError saying this
    host has no route out at all: ENETUNREACH or ENETDOWN. Not EHOSTUNREACH."""
    seen: set[int] = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        if isinstance(cur, OSError) and cur.errno in _LOCAL_NETWORK_ERRNOS:
            return True
        cur = cur.__cause__ or cur.__context__
    return False


def _alive(task: asyncio.Task[None] | None) -> bool:
    return task is not None and not task.done()


# Set for the whole of `_retry_connect`. A ContextVar, not task identity: on Python 3.11
# `asyncio.wait_for` runs the connect in a child task (it inherits the context, not the
# task), so an identity check made the startup loop cancel itself (INC-148 review).
IN_RETRY_LOOP: ContextVar[bool] = ContextVar("ble_in_retry_loop", default=False)


def should_preempt(
    reconnect: asyncio.Task[None] | None, startup: asyncio.Task[None] | None
) -> bool:
    """True when a caller OUTSIDE the retry loops should cancel them first. A loop calling
    `_connect_and_initialize` must never cancel itself (the cancel would also await itself)."""
    if IN_RETRY_LOOP.get():
        return False
    return _alive(reconnect) or _alive(startup)


def may_spawn_reconnect(
    reconnect: asyncio.Task[None] | None, startup: asyncio.Task[None] | None
) -> bool:
    """A disconnect starts the reconnect loop only when neither endless loop is running."""
    return not _alive(reconnect) and not _alive(startup)


class ReconnectSchedule:
    """(phase, delay) for each counted attempt: `fast` once each, then `slow`.

    With no `slow` delays the schedule ends after `fast` (`next()` returns None), which is
    the pre-INC-148 behaviour for a caller that passes only `delays`.
    """

    def __init__(self, fast: tuple[int, ...], slow: tuple[int, ...] | None = ()) -> None:
        self.fast = fast
        if slow is None:  # the production ladder continues; a custom `fast` stays bounded
            slow = SLOW_DELAYS_S if fast == FAST_DELAYS_S else ()
        self.slow = slow
        self.unbounded = bool(slow)
        self._index = 0  # counted attempts handed out so far

    def entered_slow(self) -> bool:
        """True right after `next()` handed out the first `slow` step."""
        return self.unbounded and self._index == len(self.fast) + 1

    def _step(self, index: int) -> tuple[str, int] | None:
        if index < len(self.fast):
            return PHASE_FAST, self.fast[index]
        if not self.slow:
            return None
        return PHASE_SLOW, self.slow[min(index - len(self.fast), len(self.slow) - 1)]

    def next(self) -> tuple[str, int] | None:
        step = self._step(self._index)
        if step is not None:
            self._index += 1
        return step

    def has_next(self) -> bool:
        return self._step(self._index) is not None


@dataclass(frozen=True)
class _RetryProfile:
    """Per-caller behavior/wording for `_retry_connect` (BLE-02).

    Only `sleep_before_attempt`/`connect_timeout` change control flow; the
    rest vary the exact wording/level of the log lines and activity-log
    entries. Those are wire-facing — the webapp's BLE activity log
    (`BtActivityLog.vue`) renders `action` as text and color-codes rows by
    `level` — so they're preserved verbatim per caller rather than unified;
    do not change them without a coordinated webapp change.
    """

    label: str
    sleep_before_attempt: bool
    connect_timeout: float | None
    attempt_action: str
    attempt_log_level: str
    failed_action: str
    success_action: str
    success_detail: str
    log_cancel_activity: bool
    log_cancel_info: bool
    exhausted_detail: str
    exhausted_log_count: bool


_AUTO_RECONNECT_PROFILE = _RetryProfile(
    label="Auto-reconnect",
    sleep_before_attempt=True,
    connect_timeout=None,
    attempt_action="reconnect_attempt",
    attempt_log_level="warn",
    failed_action="reconnect_failed",
    success_action="reconnect_success",
    success_detail="Reconnected to",
    log_cancel_activity=True,
    log_cancel_info=True,
    exhausted_detail=" attempts",
    exhausted_log_count=True,
)

_STARTUP_CONNECT_PROFILE = _RetryProfile(
    label="Startup auto-connect",
    sleep_before_attempt=False,
    connect_timeout=30.0,
    attempt_action="startup_connect_attempt",
    attempt_log_level="info",
    failed_action="connect_failed",
    success_action="connect_success",
    success_detail="Connected to",
    log_cancel_activity=False,
    log_cancel_info=True,
    exhausted_detail=" startup attempts",
    exhausted_log_count=False,
)

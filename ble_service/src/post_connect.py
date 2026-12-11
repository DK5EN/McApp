"""Post-connect clock sync (backlog B29).

Every successful connect (BLE and App Link) ends in `query_extended_registers()`.
`query_and_sync_clock()` replaces that call: it runs the query, then starts ONE
background `set_time()`. The sync can wait several seconds for the node's SN1, so it
must never sit inside a connect path or the POST_CONNECT_INIT_DEADLINE_S budget.

`set_time()` also (re)arms the adapter's hourly DST watcher via `_last_utc_offset`.

`set_time()` is single-flight per adapter: two concurrent runs both arm SN1 / send
`--nodeset`, and one can read "not fresh", return UNKNOWN and clear `_last_utc_offset`.
Every caller we control (this background task and `/api/ble/settime`) goes through
`set_time_locked()`. Residual: the hourly DST watcher in `ble_session.py` calls
`set_time()` directly (only on a DST change; that file is size-pinned).

The lock and the task live in a WeakKeyDictionary keyed by the adapter object, so an
adapter swap (transport switch) never inherits the old adapter's state.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from weakref import WeakKeyDictionary

from .ble_types import BleBackend

logger = logging.getLogger(__name__)


@dataclass
class _ClockSync:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    task: asyncio.Task[None] | None = None


_STATE: WeakKeyDictionary[BleBackend, _ClockSync] = WeakKeyDictionary()


def _state(adapter: BleBackend) -> _ClockSync:
    state = _STATE.get(adapter)
    if state is None:
        state = _STATE[adapter] = _ClockSync()
    return state


async def set_time_locked(adapter: BleBackend) -> bool:
    """`adapter.set_time()`, never concurrent with another locked call on the same adapter."""
    async with _state(adapter).lock:
        return await adapter.set_time()


async def _run_sync(adapter: BleBackend) -> None:
    try:
        if not adapter.is_connected:
            return
        await set_time_locked(adapter)
    except asyncio.CancelledError:
        raise
    except Exception:
        if adapter.is_connected:
            logger.warning("Post-connect time sync failed", exc_info=True)
        else:
            logger.debug("Post-connect time sync stopped: link dropped", exc_info=True)


def cancel_clock_sync(adapter: BleBackend) -> None:
    """Cancel a still-running sync task of `adapter` (no-op when none)."""
    state = _STATE.get(adapter)
    if state is None:
        return
    if state.task is not None and not state.task.done():
        state.task.cancel()
    state.task = None


def clock_sync_task(adapter: BleBackend) -> asyncio.Task[None] | None:
    """The adapter's current background sync task, if any (for tests and diagnostics)."""
    state = _STATE.get(adapter)
    return None if state is None else state.task


async def query_and_sync_clock(adapter: BleBackend) -> None:
    """`query_extended_registers()`, then start a background `set_time()` once.

    The task is scheduled even when the query is cancelled (the connect deadline) or
    raises: the connect itself succeeded, and the task checks `is_connected` itself.
    """
    cancel_clock_sync(adapter)
    try:
        await adapter.query_extended_registers()
    finally:
        cancel_clock_sync(adapter)
        _state(adapter).task = asyncio.create_task(_run_sync(adapter), name="post-connect-set-time")

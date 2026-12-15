"""INC-148: the ble_service reconnect loop never gives up for a transient failure.

Plan: doc/plans/2026-12-15_0850-reconnect-recovery-plan.md (required tests 1-8).
Offline and instant: `asyncio.sleep` is replaced for the duration of a case by a
recorder (no real wait), `_connect_and_initialize` by a scripted stub, and the
state file is redirected into a temp dir. No BlueZ, no network.
"""

from __future__ import annotations

import asyncio
import errno
import pathlib
import sys
import tempfile
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

_HERE = pathlib.Path(__file__).resolve().parent
_REPO_ROOT = _HERE.parent
for _p in (str(_REPO_ROOT), str(_HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from ble_service_tests import _restore_state, _snapshot_side_effects, _snapshot_state  # noqa: E402

from ble_service.src import (  # noqa: E402 - needs the sys.path bootstrap above
    ble_state,
    transport_manager,
)
from ble_service.src import main as ble_main  # noqa: E402 - same
from ble_service.src.ble_adapter_applink import ApplinkAdapter  # noqa: E402 - same
from ble_service.src.ble_types import DISCONNECT_LOST, DisconnectInfo  # noqa: E402 - same
from ble_service.src.reconnect_policy import (  # noqa: E402 - same
    FAST_DELAYS_S,
    NET_UNREACHABLE_CODE,
    SLOW_DELAYS_S,
    ReconnectSchedule,
    is_local_network_error,
)
from ble_service.src.transport_manager import pop_last_disconnect  # noqa: E402 - same
from mcapp.commands.constants import has_console  # noqa: E402 - same

Record = Callable[[str, bool], None]
MAC = "AA:BB:CC:DD:EE:FF"
_STATE_FIELDS = (
    "manager",
    "reconnect_phase",
    "last_failure_code",
    "user_disconnected",
    "reconnecting",
    "reconnect_attempt",
    "reconnect_max_attempts",
    "retry_floor_s",
    "stop_reason",
    "stop_detail",
    "last_connected_mac",
    "last_connected_name",
    "reconnect_task",
    "auto_connect_task",
)
_REAL_SLEEP = asyncio.sleep
_REAL_CONNECT_AND_INITIALIZE = ble_main._connect_and_initialize


class _Adapter:
    """The slice of a backend `_retry_connect` reads."""

    name = "applink"
    is_busy = False

    def __init__(self) -> None:
        self.status = SimpleNamespace(device=None)
        self.is_connected = False
        self.last_disconnect: DisconnectInfo | None = None
        self.user_connects: list[str] = []

    def reset_bus(self) -> None:
        return None

    async def connect(self, mac: str) -> bool:
        self.user_connects.append(mac)
        return True

    async def start_notify(self) -> None:
        return None

    async def send_hello(self) -> bool:
        return True


class Harness:
    """Scripted connect outcomes, recorded sleeps and status events for one case."""

    def __init__(
        self,
        outcomes: list[Any],
        *,
        infos: list[DisconnectInfo | None] | None = None,
        on_sleep: Callable[[int, float], None] | None = None,
    ) -> None:
        self.outcomes = outcomes  # True / False / an exception instance, per attempt
        self.infos = infos or []  # what the backend recorded for each failed attempt
        self.on_sleep = on_sleep
        self.sleeps: list[float] = []
        self.events: list[tuple[str, dict[str, Any]]] = []
        self.calls = 0
        self.adapter = _Adapter()

    async def _sleep(self, delay: float) -> None:
        self.sleeps.append(delay)
        if self.on_sleep is not None:
            self.on_sleep(len(self.sleeps), delay)
        await _REAL_SLEEP(0)

    async def _connect(self, mac: str) -> bool:
        index = self.calls
        self.calls += 1
        if index < len(self.infos) and self.infos[index] is not None:
            self.adapter.last_disconnect = self.infos[index]
        outcome = self.outcomes[min(index, len(self.outcomes) - 1)]
        if isinstance(outcome, BaseException):
            raise outcome
        self.adapter.is_connected = bool(outcome)  # a real success brings the link up
        return bool(outcome)

    def _push(self, conn_state: str, **kwargs: Any) -> None:
        self.events.append((conn_state, kwargs))

    def reconnecting_events(self) -> list[dict[str, Any]]:
        return [kw for s, kw in self.events if s == "reconnecting"]


@contextmanager
def harness(h: Harness) -> Iterator[Harness]:
    """Install `h` over main's seams; restore everything afterwards."""
    snapshot = _snapshot_state(*_STATE_FIELDS)
    restore_side_effects = _snapshot_side_effects()
    saved = (
        ble_main._connect_and_initialize,
        ble_main._adapter,
        ble_main._push_status_event,
        ble_state.BLE_STATE_FILE,
        asyncio.sleep,
    )
    tmp = tempfile.TemporaryDirectory()
    ble_main._connect_and_initialize = h._connect  # type: ignore[assignment]
    ble_main._adapter = lambda: h.adapter  # type: ignore[assignment, return-value]
    ble_main._push_status_event = h._push  # type: ignore[assignment]
    ble_state.BLE_STATE_FILE = pathlib.Path(tmp.name) / "ble_state.json"
    asyncio.sleep = h._sleep  # type: ignore[assignment]
    st = ble_main.state
    st.user_disconnected = False
    st.reconnecting = False
    st.reconnect_attempt = 0
    st.retry_floor_s = 0.0
    st.stop_reason = st.stop_detail = None
    try:
        yield h
    finally:
        (
            ble_main._connect_and_initialize,
            ble_main._adapter,
            ble_main._push_status_event,
            ble_state.BLE_STATE_FILE,
            asyncio.sleep,
        ) = saved
        tmp.cleanup()
        _restore_state(snapshot)
        restore_side_effects()


async def _test_ladder_does_not_end(rec: Record) -> None:
    """Test 1 (INC-148 regression): 4 failures no longer end the loop."""
    h = Harness([False] * 7 + [True])
    with harness(h):
        ble_main.state.last_connected_mac = MAC
        ble_main.state.last_connected_name = "n"
        await ble_main._auto_reconnect()  # the production entry point, default schedule
        ok = h.calls == 8 and not ble_main.state.reconnecting
    rec("ladder: keeps going past the fast phase and succeeds on attempt 8", ok is True)
    rec("ladder: eight attempts made", h.calls == 8)
    rec(
        f"ladder: waits are 5/10/20/60 then 60/120/240/300 ({h.sleeps})",
        h.sleeps == [5, 10, 20, 60, 60, 120, 240, 300],
    )
    rec(
        "ladder: no reconnect_exhausted event",
        all(s != "reconnect_exhausted" for s, _ in h.events),
    )


def _net_error(code: int = errno.ENETUNREACH) -> OSError:
    return OSError(code, "Network is unreachable")


def _net_info() -> DisconnectInfo:
    return DisconnectInfo(NET_UNREACHABLE_CODE, stop=False)


async def _run(h: Harness, profile: Any = None, **kwargs: Any) -> bool:
    profile = profile or ble_main._AUTO_RECONNECT_PROFILE
    kwargs.setdefault("slow_delays", SLOW_DELAYS_S)
    return await ble_main._retry_connect(MAC, "n", profile, **kwargs)  # type: ignore[no-any-return]


def _attempts(h: Harness) -> list[int]:
    return [e["attempt"] for e in h.reconnecting_events()]


def _phases(h: Harness) -> list[str]:
    return [e["phase"] for e in h.reconnecting_events()]


async def _test_network_wait(rec: Record) -> None:
    """Test 2: ENETUNREACH holds the phase, spends no attempt, resumes, ends on success."""
    h = Harness(
        [False, False, False, False, False, True],
        infos=[None, _net_info(), _net_info(), _net_info(), None, None],
    )
    with harness(h):
        ok = await _run(h)
    rec("network_wait: succeeds once the network is back", ok is True and h.calls == 6)
    rec(
        f"network_wait: attempt 1 counted, three probes hold attempt 2 ({_attempts(h)})",
        _attempts(h) == [1, 2, 2, 2, 2, 3],
    )
    rec(
        f"network_wait: phases fast, fast, then three network_wait probes ({_phases(h)})",
        _phases(h)[:5] == ["fast", "fast", "network_wait", "network_wait", "network_wait"],
    )
    rec(
        f"network_wait: probes every 10 s, schedule not advanced ({h.sleeps})",
        h.sleeps == [5, 10, 10, 10, 10, 20],
    )
    probes = [e for e in h.reconnecting_events() if e["phase"] == "network_wait"]
    rec(
        "network_wait: events carry max_attempts 0 and next_retry_in 10",
        bool(probes) and all(e["max_attempts"] == 0 and e["next_retry_in"] == 10 for e in probes),
    )


async def _test_network_wait_exception_and_resume(rec: Record) -> None:
    """Test 2b: an OSError raised out of the connect classifies too; a normal failure resumes."""
    h = Harness([_net_error(), _net_error(errno.ENETDOWN), False, True])
    with harness(h):
        ok = await _run(h)
    rec("network_wait (exception path): ENETUNREACH and ENETDOWN both hold the phase", ok is True)
    rec(
        f"network_wait: first non-network failure resumes the schedule ({h.sleeps})",
        h.sleeps == [5, 10, 10, 10],
    )
    rec(
        f"network_wait: attempt numbers 1, 1, 1, 2 ({_attempts(h)})",
        _attempts(h) == [1, 1, 1, 2],
    )
    rec("network_wait: tracking cleared after success", ble_main.state.reconnecting is False)


async def _test_host_unreachable_counts(rec: Record) -> None:
    """Test 3: EHOSTUNREACH and refused run the normal schedule."""
    h = Harness(
        [_net_error(errno.EHOSTUNREACH), False, False, False, False, True],
        infos=[None, DisconnectInfo("refused", stop=False)],
    )
    with harness(h):
        ok = await _run(h)
    rec("EHOSTUNREACH/refused: succeed on attempt 6", ok is True and h.calls == 6)
    rec(f"EHOSTUNREACH/refused: no network_wait ({_phases(h)})", "network_wait" not in _phases(h))
    rec(
        f"EHOSTUNREACH/refused: attempts count 1..6 ({_attempts(h)})",
        _attempts(h) == [1, 2, 3, 4, 5, 6],
    )
    rec(
        f"EHOSTUNREACH/refused: schedule advances ({h.sleeps})",
        h.sleeps == [5, 10, 20, 60, 60, 120],
    )


async def _test_user_stops(rec: Record) -> None:
    """Test 4: a user disconnect during a slow-phase sleep ends the loop at once."""
    h = Harness([False])

    def stop_in_slow(n: int, delay: float) -> None:
        if n == 6:  # second slow sleep
            ble_main.state.user_disconnected = True

    h.on_sleep = stop_in_slow
    with harness(h):
        ok = await _run(h)
        cleared = not ble_main.state.reconnecting and ble_main.state.reconnect_attempt == 0
    rec("user disconnect in slow phase: loop returns False", ok is False)
    rec(
        f"user disconnect in slow phase: no attempt after the sleep ({h.calls} calls)",
        h.calls == 5 and len(h.sleeps) == 6,
    )
    rec("user disconnect in slow phase: tracking cleared", cleared)
    # cancel_reconnect cancels the task: the slow sleep must not swallow it
    h2 = Harness([False])
    gate = asyncio.Event()
    entered = asyncio.Event()

    async def blocking_sleep(delay: float) -> None:
        h2.sleeps.append(delay)
        if len(h2.sleeps) >= 6:
            entered.set()
            await gate.wait()
        else:
            await _REAL_SLEEP(0)

    with harness(h2):
        asyncio.sleep = blocking_sleep  # type: ignore[assignment]
        task = asyncio.create_task(_run(h2))
        await asyncio.wait_for(entered.wait(), 5)
        task.cancel()
        results = await asyncio.gather(task, return_exceptions=True)
    rec(
        "cancel_reconnect in slow phase: task ends cancelled, no further attempt",
        isinstance(results[0], asyncio.CancelledError) and h2.calls == 5,
    )


async def _test_node_stop(rec: Record) -> None:
    """Test 5: a node-said-stop ends the slow phase; retry_after_s floors the wait."""
    h = Harness([False] * 6, infos=[None] * 5 + [DisconnectInfo("auth_failed", stop=True)])
    with harness(h):
        ok = await _run(h)
        stop = ble_main.state.stop_reason
    rec("4401 in slow phase: loop ends", ok is False and h.calls == 6)
    rec("4401 in slow phase: stop recorded as auth_failed", stop == "auth_failed")
    h = Harness([False, True], infos=[DisconnectInfo("locked_out", stop=False, retry_after_s=60.0)])
    with harness(h):
        ok = await _run(h)
    rec(f"4429: 60 s floor beats the 10 s step ({h.sleeps})", ok is True and h.sleeps == [5, 60])
    h = Harness([False] * 6 + [True], infos=[None] * 6)
    h.infos[5] = DisconnectInfo("locked_out", stop=False, retry_after_s=60.0)
    with harness(h):
        await _run(h)
    rec(f"floor never shortens a longer slow step ({h.sleeps})", h.sleeps[6] == 240)


async def _test_startup_profile(rec: Record) -> None:
    """Test 6: the startup profile makes the same transitions, 30 s timeout unchanged."""
    h = Harness([False] * 6 + [True])
    timeouts: list[float | None] = []
    real_wait_for = asyncio.wait_for

    async def spy(coro: Any, timeout: float | None = None) -> Any:  # noqa: ASYNC109 - mirrors wait_for
        timeouts.append(timeout)
        return await real_wait_for(coro, timeout)

    with harness(h):
        asyncio.wait_for = spy  # type: ignore[assignment]
        try:
            ok = await _run(h, ble_main._STARTUP_CONNECT_PROFILE)
        finally:
            asyncio.wait_for = real_wait_for  # type: ignore[assignment]
    rec("startup: keeps going into the slow phase and connects", ok is True and h.calls == 7)
    rec(
        f"startup: phases fast x4 then slow ({_phases(h)})",
        _phases(h) == ["fast"] * 4 + ["slow"] * 3,
    )
    rec(
        f"startup: backs off between attempts, none before the first ({h.sleeps})",
        h.sleeps == [5, 10, 20, 60, 60, 120],
    )
    rec(
        "startup: every attempt keeps the 30 s timeout",
        timeouts == [30.0] * 7 and ble_main._STARTUP_CONNECT_PROFILE.connect_timeout == 30.0,
    )
    h = Harness([False, _net_error(), True], infos=[None, None, None])
    with harness(h):
        ok = await _run(h, ble_main._STARTUP_CONNECT_PROFILE)
    rec(
        f"startup: network_wait holds attempt and probes every 10 s ({_phases(h)}, {h.sleeps})",
        ok is True and _phases(h) == ["fast", "fast", "network_wait"] and h.sleeps == [5, 10],
    )


async def _noop_sync(adapter: Any) -> None:
    return None


async def _park_in_slow_phase(h: Harness) -> None:
    """Start `_auto_reconnect` as the reconnect task and park it in its 6th sleep (slow)."""
    entered = asyncio.Event()
    gate = asyncio.Event()

    async def parked_sleep(delay: float) -> None:
        h.sleeps.append(delay)
        if len(h.sleeps) >= 6:
            entered.set()
            await gate.wait()
        else:
            await _REAL_SLEEP(0)

    asyncio.sleep = parked_sleep  # type: ignore[assignment]
    ble_main.state.last_connected_mac = MAC
    ble_main.state.reconnect_task = asyncio.create_task(ble_main._auto_reconnect())
    await asyncio.wait_for(entered.wait(), 5)
    asyncio.sleep = h._sleep  # type: ignore[assignment]  # the caller's own sleeps must not park


async def _test_connect_preempts(rec: Record) -> None:
    """Test 7a: /api/ble/connect during the slow phase cancels the loop and proceeds."""
    h = Harness([False])
    with harness(h):
        await _park_in_slow_phase(h)
        task = ble_main.state.reconnect_task
        ble_main._connect_and_initialize = _REAL_CONNECT_AND_INITIALIZE  # type: ignore[assignment]
        saved_sync = ble_main.query_and_sync_clock
        ble_main.query_and_sync_clock = _noop_sync  # type: ignore[assignment]
        try:
            resp = await ble_main.connect(ble_main.ConnectRequest(device_address=MAC), True)
        finally:
            ble_main.query_and_sync_clock = saved_sync  # type: ignore[assignment]
        rec(
            "connect during slow phase: succeeds, no 409",
            resp.success is True and h.adapter.user_connects == [MAC],
        )
        rec(
            "connect during slow phase: the retry task is cancelled and cleared",
            task is not None
            and task.done()
            and ble_main.state.reconnect_task is None
            and not ble_main.state.reconnecting,
        )


async def _test_scan_switch_preempts(rec: Record) -> None:
    """Test 7b: an App Link -> BLE scan during the slow phase cancels the loop, no 409."""
    h = Harness([False])
    cancelled: list[bool] = []
    switched: list[str] = []

    async def cancel() -> None:
        cancelled.append(True)
        await ble_main._cancel_background_connect_tasks()

    class _Manager:
        async def switch(self, kind: str) -> Any:
            switched.append(kind)
            return "ble-backend"

    applink = SimpleNamespace(name="applink", is_connected=False, is_busy=False)
    push: Callable[..., None] = lambda *_a, **_k: None  # noqa: E731
    saved = (transport_manager._clear_ble_state, transport_manager._update_ble_state)
    with harness(h):
        await _park_in_slow_phase(h)
        task = ble_main.state.reconnect_task
        ble_main.state.manager = _Manager()  # type: ignore[assignment]
        transport_manager._clear_ble_state = lambda: None  # type: ignore[assignment]
        transport_manager._update_ble_state = lambda **_k: None  # type: ignore[assignment]
        try:
            new = await transport_manager.scan_adapter_or_409(
                ble_main.state,
                applink,  # type: ignore[arg-type]
                push,
                cancel,
            )
            rec(
                "App Link scan during slow phase: loop cancelled, switched to BLE, no 409",
                new == "ble-backend"
                and switched == ["ble"]
                and cancelled == [True]
                and task is not None
                and task.done(),
            )
            ble_main.state.reconnecting = True  # without a canceller the old refusal stays
            try:
                await transport_manager.scan_adapter_or_409(
                    ble_main.state,
                    applink,  # type: ignore[arg-type]
                    push,
                )
                refused = False
            except Exception as e:
                refused = getattr(e, "status_code", None) == 409
            rec("scan without a canceller still answers 409 applink_active", refused)
        finally:
            transport_manager._clear_ble_state, transport_manager._update_ble_state = saved


async def _test_fast_events_identical(rec: Record) -> None:
    """Test 8: fast-phase events equal today's apart from the additive `phase`."""
    h = Harness([False, False, True])
    with harness(h):
        await _run(h)
        h2 = Harness([False, False, True])
    expected = [
        {"attempt": 1, "max_attempts": 4, "next_retry_in": 5},
        {"attempt": 2, "max_attempts": 4, "next_retry_in": 10},
        {"attempt": 3, "max_attempts": 4, "next_retry_in": 20},
    ]
    got = [
        {k: v for k, v in e.items() if k not in ("phase", "device_name", "device_address")}
        for e in h.reconnecting_events()
    ]
    rec(f"fast events: legacy keys and values unchanged ({got})", got == expected)
    rec(
        "fast events: exactly the legacy keys plus phase",
        all(
            set(e)
            == {
                "attempt",
                "max_attempts",
                "next_retry_in",
                "device_name",
                "device_address",
                "phase",
            }
            and e["phase"] == "fast"
            for e in h.reconnecting_events()
        ),
    )
    del h2
    h = Harness([False] * 5 + [True])
    with harness(h):
        await _run(h)
    slow = [e for e in h.reconnecting_events() if e["phase"] == "slow"]
    rec(
        f"slow event: max_attempts 0, attempt continues, next_retry_in is the wait ({slow})",
        slow
        == [
            {
                "attempt": 5,
                "max_attempts": 0,
                "phase": "slow",
                "next_retry_in": 60,
                "device_name": "n",
                "device_address": MAC,
            },
            {
                "attempt": 6,
                "max_attempts": 0,
                "phase": "slow",
                "next_retry_in": 120,
                "device_name": "n",
                "device_address": MAC,
            },
        ],
    )


async def _test_legacy_exhaust_and_policy(rec: Record) -> None:
    """Without `slow_delays` the old terminal behaviour stays (explicit short ladders)."""
    h = Harness([False])
    with harness(h):
        ok = await ble_main._retry_connect(
            MAC, "n", ble_main._AUTO_RECONNECT_PROFILE, delays=(0, 0)
        )
    rec(
        "no slow_delays: exhausts after the fast ladder",
        ok is False and h.calls == 2 and h.events[-1][0] == "reconnect_exhausted",
    )
    rec("RECONNECT_DELAYS_S is the fast ladder", ble_main.RECONNECT_DELAYS_S == FAST_DELAYS_S)
    rec(
        "is_local_network_error: ENETUNREACH/ENETDOWN yes, EHOSTUNREACH/refused no",
        is_local_network_error(_net_error())
        and is_local_network_error(_net_error(errno.ENETDOWN))
        and not is_local_network_error(_net_error(errno.EHOSTUNREACH))
        and not is_local_network_error(ConnectionRefusedError(errno.ECONNREFUSED, "x"))
        and not is_local_network_error(TimeoutError()),
    )
    try:
        try:
            raise _net_error()
        except OSError as inner:
            raise RuntimeError("wrapped") from inner
    except RuntimeError as outer:
        rec("is_local_network_error: walks the cause chain", is_local_network_error(outer))
    sched = ReconnectSchedule(FAST_DELAYS_S, SLOW_DELAYS_S)
    steps = [sched.next() for _ in range(10)]
    rec(
        f"schedule: fast x4, slow 60/120/240/300, 300 repeating ({steps})",
        [d for _, d in steps if d is not None] == [5, 10, 20, 60, 60, 120, 240, 300, 300, 300]
        and steps[3] == ("fast", 60)
        and steps[4] == ("slow", 60),
    )


async def _test_loop_does_not_cancel_itself(rec: Record) -> None:
    """Item 1 (INC-148 review): a retry loop running the REAL `_connect_and_initialize`
    while the other loop is alive must neither cancel itself nor hang on awaiting itself."""
    h = Harness([True])
    with harness(h):
        ble_main._connect_and_initialize = _REAL_CONNECT_AND_INITIALIZE  # type: ignore[assignment]
        saved_sync = ble_main.query_and_sync_clock
        ble_main.query_and_sync_clock = _noop_sync  # type: ignore[assignment]
        park = asyncio.Event()

        async def startup_loop() -> None:
            await park.wait()

        h.adapter = _LinkAdapter()
        startup = asyncio.create_task(startup_loop())
        reconnect = asyncio.create_task(_run(h))  # the real loop, real connect inside
        ble_main.state.auto_connect_task = startup
        ble_main.state.reconnect_task = reconnect
        outcome: object = "pending"
        try:
            outcome = await asyncio.wait_for(asyncio.shield(reconnect), 2)
        except TimeoutError:
            outcome = "hang"
        except asyncio.CancelledError:
            outcome = "cancelled"
        except RecursionError:
            outcome = "recursion"
        finally:
            ble_main.query_and_sync_clock = saved_sync  # type: ignore[assignment]
        alive = not startup.done()
        park.set()
        for task in (reconnect, startup):
            task.cancel()
        await asyncio.gather(reconnect, startup, return_exceptions=True)
    rec(f"loop preempt: the reconnect loop's own connect completes ({outcome})", outcome is True)
    rec("loop preempt: the other loop is left running", alive)


async def _test_no_second_loop_while_startup_runs(rec: Record) -> None:
    """Item 2: a disconnect spawns the reconnect loop only when no endless loop is alive."""
    h = Harness([False])
    with harness(h):
        spawned: list[int] = []
        saved = ble_main._auto_reconnect

        async def fake_reconnect() -> None:
            spawned.append(1)
            await asyncio.Event().wait()

        ble_main._auto_reconnect = fake_reconnect  # type: ignore[assignment]
        park = asyncio.Event()
        startup = asyncio.create_task(park.wait())
        try:
            ble_main.state.reconnect_task = None
            ble_main.state.auto_connect_task = startup
            ble_main._on_adapter_disconnect()
            await _REAL_SLEEP(0)
            rec(
                "disconnect while the startup loop runs: no reconnect loop spawned",
                ble_main.state.reconnect_task is None and not spawned,
            )
            park.set()
            await startup  # the startup loop is done: a disconnect now spawns one
            ble_main._on_adapter_disconnect()
            await _REAL_SLEEP(0)
            task = ble_main.state.reconnect_task
            rec(
                "disconnect with no loop running: reconnect loop spawned",
                task is not None and spawned == [1],
            )
        finally:
            ble_main._auto_reconnect = saved  # type: ignore[assignment]
            task = ble_main.state.reconnect_task
            if task is not None:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)


class _LinkAdapter(_Adapter):
    """`connect()` brings the link up, as a real backend does."""

    async def connect(self, mac: str) -> bool:
        self.is_connected = True
        return await super().connect(mac)


async def _test_startup_wait_for_child_task(rec: Record) -> None:
    """Advisor round 2, item 1: on Python 3.11 `asyncio.wait_for` runs the connect in a
    CHILD task, so a task-identity check saw an outside caller and the startup loop
    cancelled itself. Simulated here with a 3.11-style `wait_for` on any Python."""
    real_wait_for = asyncio.wait_for

    async def wait_for_311(aw: Any, timeout: float | None) -> Any:  # noqa: ASYNC109 - mirrors asyncio.wait_for
        return await asyncio.ensure_future(aw)  # 3.11: a new task, not the caller's

    h = Harness([True])
    with harness(h):
        h.adapter = _LinkAdapter()
        ble_main._connect_and_initialize = _REAL_CONNECT_AND_INITIALIZE  # type: ignore[assignment]
        saved_sync = ble_main.query_and_sync_clock
        ble_main.query_and_sync_clock = _noop_sync  # type: ignore[assignment]
        asyncio.wait_for = wait_for_311  # type: ignore[assignment]
        task = asyncio.create_task(_run(h, ble_main._STARTUP_CONNECT_PROFILE))
        ble_main.state.auto_connect_task = task  # type: ignore[assignment]
        outcome: object = "pending"
        try:
            outcome = await real_wait_for(asyncio.shield(task), 2)
        except TimeoutError:
            outcome = "hang"
        except asyncio.CancelledError:
            outcome = "cancelled"
        finally:
            asyncio.wait_for = real_wait_for
            ble_main.query_and_sync_clock = saved_sync  # type: ignore[assignment]
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    rec(
        f"startup loop under 3.11 wait_for: connects, not self-cancelled ({outcome})",
        outcome is True,
    )


async def _test_success_but_link_down(rec: Record) -> None:
    """Advisor round 2, item 2: a connect that reports success while the link already
    dropped again (lost during post-init) is a failed attempt, not the end of the loop."""
    h = Harness([True])
    with harness(h):

        async def connect(mac: str) -> bool:
            h.calls += 1
            h.adapter.is_connected = h.calls >= 2  # first: lost during post-init
            return True

        ble_main._connect_and_initialize = connect  # type: ignore[assignment]
        ok = await _run(h)
        still = ble_main.state.reconnecting
    rec(
        f"success with the link down: loop goes on, connects on attempt 2 ({h.calls})",
        ok and h.calls == 2,
    )
    rec("success with the link down: reconnecting cleared after the real success", not still)
    connected = [s for s, _ in h.events if s == "connected"]
    rec(
        f"success with the link down: exactly one CONNECTED event ({len(connected)})",
        len(connected) == 1,
    )


class _NoRoute:
    """Stands in for `websockets.asyncio.client.connect`: the dial fails with `error`."""

    def __init__(self, error: OSError) -> None:
        self.error = error

    async def __call__(self, *_a: Any, **_kw: Any) -> Any:
        raise self.error


async def _applink_dial_code(error: OSError) -> str | None:
    """The `DisconnectInfo.code` the REAL ApplinkAdapter records when its dial raises `error`."""
    ad = ApplinkAdapter(
        password_lookup=lambda: "secret",
        port=8002,
        host_allowed=lambda _h: True,
    )
    with patch("websockets.asyncio.client.connect", _NoRoute(error)):
        res = await ad.ensure_connected("127.0.0.1")
    info = pop_last_disconnect(ad)
    return None if res.success or info is None else info.code


async def _test_applink_errno_mapping(rec: Record) -> None:
    """Item 3: ENETUNREACH/ENETDOWN on the dial become `net_unreachable`; EHOSTUNREACH does not."""
    for code in (errno.ENETUNREACH, errno.ENETDOWN):
        got = await _applink_dial_code(OSError(code, "Network is unreachable"))
        rec(
            f"applink dial errno {errno.errorcode[code]} -> {NET_UNREACHABLE_CODE} ({got})",
            got == NET_UNREACHABLE_CODE,
        )
    got = await _applink_dial_code(OSError(errno.EHOSTUNREACH, "No route to host"))
    rec(
        f"applink dial EHOSTUNREACH is an ordinary loss, not net_unreachable ({got})",
        got == DISCONNECT_LOST.code,
    )


CASES: list[Callable[[Record], Awaitable[None]]] = [
    _test_ladder_does_not_end,
    _test_network_wait,
    _test_network_wait_exception_and_resume,
    _test_host_unreachable_counts,
    _test_user_stops,
    _test_node_stop,
    _test_startup_profile,
    _test_connect_preempts,
    _test_scan_switch_preempts,
    _test_fast_events_identical,
    _test_legacy_exhaust_and_policy,
    _test_loop_does_not_cancel_itself,
    _test_no_second_loop_while_startup_runs,
    _test_applink_errno_mapping,
    _test_startup_wait_for_child_task,
    _test_success_but_link_down,
]


async def run_ble_reconnect_recovery_tests() -> bool:
    """Run the reconnect-recovery suite. True iff every case passed."""
    if has_console:
        print("\n🧪 Testing ble_service reconnect recovery:")
        print("=" * 55)
    results: list[tuple[str, bool]] = []

    def _record(label: str, ok: bool) -> None:
        results.append((label, ok))
        if has_console:
            print(f"{'✅ PASS' if ok else '❌ FAIL'} | {label}")

    for case in CASES:
        try:
            await asyncio.wait_for(case(_record), timeout=20)
        except Exception as e:  # a crashing case is a failed case, not a dead suite
            _record(f"{case.__name__} raised {type(e).__name__}: {e}", False)
    passed = sum(1 for _, ok in results if ok)
    if has_console:
        print(f"\n🧪 reconnect recovery Summary: {passed}/{len(results)} tests passed")
        print("=" * 55)
    return passed == len(results)


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(run_ble_reconnect_recovery_tests()) else 1)

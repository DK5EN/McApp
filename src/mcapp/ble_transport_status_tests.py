"""App Link W5a: transport fields on the BLE status path, meshmap identity, DISABLED mode."""

from __future__ import annotations

import asyncio
import json
import logging
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import ble_client_status
from .ble_client import BLEMode, BLEStatus, ConnectionState
from .ble_client_remote import BLEClientRemote
from .ble_client_status import STATUS_RECONNECTING, scan_refusal_msg
from .ble_setup import setup_ble_client
from .commands.constants import has_console
from .internet_feed import IdentityInputs, build_identity, identity_key
from .internet_feed_identity import (
    NO_MAC,
    ble_expected,
    choose_identity_mac,
    remember_ble_identity,
    stored_ble_identity,
)
from .sse_ble_status import build_ble_connect_status

MAC = "AC:A7:04:06:B8:79"
OLD_KEYS = {"src_type", "TYP", "command", "result", "msg", "timestamp"}
NEW_KEYS = ["transport", "peer", "stop_reason", "stop_detail", "awaiting_credentials"]

Record = Callable[[str, bool], None]


class Router:
    def __init__(self) -> None:
        self.published: list[dict[str, Any]] = []
        self.registered: dict[str, Any] = {}

    async def publish(self, _src: str, _kind: str, payload: dict[str, Any]) -> None:
        self.published.append(payload)

    def register_protocol(self, name: str, obj: Any) -> None:
        self.registered[name] = obj

    async def requery_reused_ble_connection(self) -> None:
        return None


def _client(router: Router) -> BLEClientRemote:
    client = BLEClientRemote(remote_url="http://127.0.0.1:1", message_router=router)
    client._arm_ble_register_reconciler = lambda **_kw: None  # type: ignore[method-assign]  # test stub
    return client


def _ev(**kw: Any) -> str:
    return json.dumps(kw)


async def _test_status(record: Record) -> None:
    router = Router()
    c = _client(router)
    await c._handle_status(_ev(state="connected", device_address=MAC, device_name="n"))
    st = c.status
    record(
        "old payload -> defaults", (st.transport, st.peer, st.stop_reason) == ("ble", None, None)
    )
    record("old payload -> not awaiting", st.awaiting_credentials is False)
    await c._handle_status(
        _ev(
            state="disconnected",
            transport="applink",
            peer="192.168.1.20",
            stop_reason="auth_failed",
            stop_detail="lan 192.168.1.20",
            awaiting_credentials=False,
        )
    )
    record(
        "new keys parsed",
        (st.transport, st.peer, st.stop_reason, st.stop_detail)
        == ("applink", "192.168.1.20", "auth_failed", "lan 192.168.1.20"),
    )
    last = router.published[-1]
    record(
        "stop_reason disconnect is a result, not lost",
        last["command"] == "disconnect BLE"
        and last["result"] == "ok"
        and last["stop_reason"] == "auth_failed",
    )
    record("no lost frame published", all(p["result"] != "lost" for p in router.published))
    record("new keys appended at end", list(last)[-5:] == NEW_KEYS)
    n = len(router.published)
    await c._handle_status(
        _ev(state="disconnected", transport="applink", stop_reason="auth_failed")
    )
    record("repeat of same stop is silent", len(router.published) == n)
    await c._handle_status(_ev(state="disconnected", transport="applink", stop_reason="locked_out"))
    record("changed stop while disconnected publishes", len(router.published) == n + 1)

    # plain loss without stop_reason keeps the old flavour
    router2 = Router()
    c2 = _client(router2)
    await c2._handle_status(_ev(state="connected", device_address=MAC))
    await c2._handle_status(_ev(state="disconnected"))
    p = router2.published[-1]
    record(
        "no stop_reason -> lost, old keys identical",
        p["result"] == "lost"
        and p["msg"] == "BLE connection lost (device reboot)"
        and set(p) >= OLD_KEYS
        and list(p)[:6] == ["src_type", "TYP", "command", "result", "msg", "timestamp"],
    )
    await c2._handle_status(_ev(state=STATUS_RECONNECTING, attempt=1, max_attempts=4))
    record("reconnecting carries new keys", list(router2.published[-1])[-5:] == NEW_KEYS)
    await c2._publish_status("x", "ok", "m", error_code="E")
    record(
        "publish_status keeps error_code, appends new",
        list(router2.published[-1])[-6] == "error_code",
    )


async def _test_snapshot(record: Record) -> None:
    st = BLEStatus(state=ConnectionState.CONNECTED, device_address=MAC, mode=BLEMode.REMOTE)
    snap = build_ble_connect_status(st)
    record(
        "snapshot connected carries fields",
        list(snap)[-5:] == NEW_KEYS and snap["transport"] == "ble",
    )
    st2 = BLEStatus(transport="applink", stop_reason="refused", awaiting_credentials=True)
    snap2 = build_ble_connect_status(st2)
    record(
        "snapshot disconnected carries fields",
        snap2["stop_reason"] == "refused"
        and snap2["awaiting_credentials"] is True
        and snap2["transport"] == "applink",
    )
    st3 = BLEStatus(mode=BLEMode.DISABLED)
    record(
        "snapshot disconnected carries the BLE mode (webapp hides the BLE scan)",
        build_ble_connect_status(st3).get("mode") == "disabled",
    )


async def _test_hook(record: Record) -> None:
    router = Router()
    c = _client(router)
    calls: list[int] = []
    gate = asyncio.Event()

    async def hook() -> None:
        calls.append(1)
        await gate.wait()
        raise RuntimeError("boom")

    c.on_awaiting_credentials = hook
    await c._handle_status(_ev(state="disconnected", awaiting_credentials=True))
    record("hook not awaited inline", calls == [] and c._credentials_task is not None)
    await asyncio.sleep(0)
    await c._handle_status(_ev(state="disconnected", awaiting_credentials=True))
    await asyncio.sleep(0)
    record("hook once while in flight", calls == [1])
    task = c._credentials_task
    gate.set()
    assert task is not None
    await task
    record("hook exception swallowed and logged", task.done() and task.exception() is None)
    await c._handle_status(_ev(state="disconnected", awaiting_credentials=False))
    record("not scheduled when not awaiting", calls == [1])


def _test_identity(record: Record) -> None:
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "runtime.json"
        remember_ble_identity("applink", MAC, "DK5EN-98", path)
        record("applink does not persist", stored_ble_identity(path) is None)
        remember_ble_identity("ble", "9F1C2E3A-0000-4000-8000-000000000000", "DK5EN-98", path)
        record("macOS UUID not persisted", stored_ble_identity(path) is None)
        remember_ble_identity("ble", MAC.lower(), "DK5EN-98", path)
        stored = stored_ble_identity(path)
        record("ble + MAC persisted (call, upper MAC)", stored == {"call": "DK5EN-98", "mac": MAC})
        record("ble -> peer", choose_identity_mac("ble", MAC, "DK5EN-98", stored) == MAC)
        remember_ble_identity("ble", MAC, "dk5en-14", path)
        full = stored_ble_identity(path)
        record(
            "F12 stored call is the full upper-cased callsign",
            full == {"call": "DK5EN-14", "mac": MAC},
        )
        record(
            "F12 MAC learnt from DK5EN-14 is not used for DK5EN-98",
            choose_identity_mac("applink", "192.168.1.20", "DK5EN-98", full) == NO_MAC
            and choose_identity_mac("applink", "192.168.1.20", "dk5en-14", full) == MAC,
        )
        remember_ble_identity("ble", MAC, "DK5EN-98", path)
        stored = stored_ble_identity(path)
        record(
            "applink + same full call -> MAC",
            choose_identity_mac("applink", "192.168.1.20", "DK5EN-98", stored) == MAC,
        )
        record(
            "applink + other call -> none",
            choose_identity_mac("applink", "192.168.1.20", "DL1ABC-1", stored) == NO_MAC,
        )
        record(
            "applink + nothing stored -> none",
            choose_identity_mac("applink", "1.2.3.4", "DK5EN", None) == NO_MAC,
        )
        mac = choose_identity_mac("applink", "192.168.1.20", "DK5EN-98", stored)
        inp = IdentityInputs(
            registers={"I": {"CALL": "DK5EN-98"}},
            ble_connected=True,
            ble_mac=mac,
        )
        ident = build_identity(inp)
        record(
            "applink identity keeps idKind ble + MAC",
            ident["idKind"] == "ble" and identity_key(ident) == f"DK5EN-98|BLE|{MAC}",
        )
        inp.ble_mac = NO_MAC
        record("applink w/o MAC -> CALL|BLE|", identity_key(build_identity(inp)) == "DK5EN-98|BLE|")
        inp2 = IdentityInputs(
            registers={"I": {"CALL": "DK5EN-98"}},
            ble_connected=True,
            ble_mac="9F1C2E3A-0000-4000-8000-000000000000",
        )
        ident2 = build_identity(inp2)
        record("macOS UUID stays omitted", "mac" not in ident2 and ident2["idKind"] == "ble")


async def _test_disabled(record: Record) -> None:
    class Ble:
        mode = "disabled"
        api_key = None

    class Cfg:
        ble = Ble()

    async def noop_start(self: Any) -> None:
        return None

    orig = BLEClientRemote.start
    BLEClientRemote.start = noop_start  # type: ignore[method-assign]  # no network in tests
    try:
        r1 = Router()
        client, mode = await setup_ble_client(Cfg(), r1)
        record(
            "DISABLED + reachable -> remote client, mode DISABLED",
            isinstance(client, BLEClientRemote)
            and mode == BLEMode.DISABLED
            and client.status.mode == BLEMode.DISABLED
            and r1.registered["ble_client"] is client,
        )
        r2 = Router()
        client2, mode2 = await setup_ble_client(Cfg(), r2)
        record(
            "F6 DISABLED never probes: remote client even if ble_service is down at startup",
            isinstance(client2, BLEClientRemote)
            and mode2 == BLEMode.DISABLED
            and r2.registered["ble_client"] is client2,
        )
    finally:
        BLEClientRemote.start = orig  # type: ignore[method-assign]


async def _test_r1(record: Record) -> None:
    class _Stat:
        def __init__(self, transport: str) -> None:
            self.transport = transport

    class _C:
        def __init__(self, transport: str) -> None:
            self.status = _Stat(transport)

    record("F11 BLE mode on -> expected", ble_expected(True, _C("ble")) is True)
    record("F11 disabled + ble transport -> not expected", ble_expected(False, _C("ble")) is False)
    record("F11 disabled + applink -> expected", ble_expected(False, _C("applink")) is True)
    record("F11 disabled + no client status -> not expected", ble_expected(False, None) is False)

    # F13: failure frames of a new attempt must not carry the previous attempt's stop.
    router = Router()
    c = _client(router)
    c._status.stop_reason, c._status.stop_detail, c._status.transport = "auth_failed", "x", "ble"

    async def _boom(*_a: Any, **_k: Any) -> dict[str, Any]:
        raise RuntimeError("down")

    c._request = _boom  # type: ignore[method-assign]  # test seam
    await c.ensure_connected("192.168.1.20", transport="applink")
    frames = router.published
    record(
        "F13 every frame of the new attempt carries the requested transport, no old stop",
        len(frames) == 2
        and all(f["transport"] == "applink" and f["stop_reason"] is None for f in frames),
    )


async def _test_reconnect_phases(record: Record) -> None:
    """INC-148: slow / network_wait phases of the `reconnecting` relay."""
    router = Router()
    c = _client(router)
    base = {"state": STATUS_RECONNECTING, "device_name": "N1", "device_address": MAC}
    await c._handle_status(_ev(**base, attempt=2, max_attempts=4, next_retry_in=3))
    fast = router.published[-1]
    record(
        "fast event unchanged msg, phase fast",
        fast["msg"] == "Reconnecting to N1 (2/4)" and fast["phase"] == "fast",
    )
    await c._handle_status(_ev(**base, attempt=7, max_attempts=0, phase="slow", next_retry_in=240))
    slow = router.published[-1]
    record(
        "slow event msg, phase, next_retry_in",
        slow["msg"] == "Reconnecting to N1 (attempt 7, next try in 240s)"
        and slow["phase"] == "slow"
        and slow["next_retry_in"] == 240
        and slow["max_attempts"] == 0
        and list(slow)[-5:] == NEW_KEYS,
    )
    await c._handle_status(
        _ev(**base, attempt=7, max_attempts=0, phase="network_wait", next_retry_in=10)
    )
    nw = router.published[-1]
    record(
        "network_wait msg uses next_retry_in",
        nw["msg"] == "Waiting for network (retrying every 10 s)" and nw["phase"] == "network_wait",
    )
    await c._handle_status(_ev(**base, attempt=1, max_attempts=4))
    record(
        "event without phase behaves as fast",
        router.published[-1]["msg"] == "Reconnecting to N1 (1/4)"
        and router.published[-1]["phase"] == "fast"
        and c._status.state == ConnectionState.CONNECTING,
    )
    # WARNING latch: once per slow run, again after a reset
    router2 = Router()
    c2 = _client(router2)
    seen: list[str] = []

    class _Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            if record.levelno == logging.WARNING:
                seen.append(record.getMessage())

    handler = _Capture()
    log = logging.getLogger("mcapp.ble_client_remote")
    log.addHandler(handler)
    try:
        slow_ev = _ev(**base, attempt=5, max_attempts=0, phase="slow", next_retry_in=60)
        await c2._handle_status(slow_ev)
        await c2._handle_status(slow_ev)
        record(
            "slow WARNING fires once over two slow events",
            sum("fast attempts used up" in m for m in seen) == 1,
        )
        await c2._handle_status(_ev(state="connected", device_address=MAC))
        await c2._handle_status(slow_ev)
        record(
            "slow WARNING fires again after connect reset",
            sum("fast attempts used up" in m for m in seen) == 2,
        )
        await c2._handle_status(_ev(**base, attempt=1, max_attempts=4))
        await c2._handle_status(slow_ev)
        record(
            "slow WARNING fires again after new fast phase",
            sum("fast attempts used up" in m for m in seen) == 3,
        )
    finally:
        log.removeHandler(handler)


async def _test_reconnect_log_and_throttle(record: Record) -> None:
    """INC-148 log volume: no `/0`, network_wait at DEBUG, network_wait frames at most 1/60 s."""
    levels: list[tuple[int, str]] = []

    class _Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            levels.append((record.levelno, record.getMessage()))

    handler = _Capture()
    log = logging.getLogger("mcapp.ble_client_remote")
    old_level = log.level
    log.addHandler(handler)
    log.setLevel(logging.DEBUG)
    clock = [1000.0]
    saved_clock = ble_client_status._monotonic
    ble_client_status._monotonic = lambda: clock[0]
    try:
        router = Router()
        c = _client(router)
        base = {"state": STATUS_RECONNECTING, "device_name": "N1", "device_address": MAC}
        slow = _ev(**base, attempt=7, max_attempts=0, phase="slow", next_retry_in=60)
        await c._handle_status(slow)
        info = [m for lv, m in levels if lv == logging.INFO and "BLE reconnecting" in m]
        record("slow INFO line has no /0", info == ["BLE reconnecting: attempt 7 to N1"])
        levels.clear()
        await c._handle_status(_ev(**base, attempt=2, max_attempts=4))
        record(
            "fast INFO line keeps attempt/max",
            [m for lv, m in levels if lv == logging.INFO]
            == ["BLE reconnecting: attempt 2/4 to N1"],
        )
        levels.clear()
        nw = _ev(**base, attempt=7, max_attempts=0, phase="network_wait", next_retry_in=10)
        published = len(router.published)
        await c._handle_status(nw)  # entering the phase: relayed
        record("network_wait entry is relayed", len(router.published) == published + 1)
        for _ in range(5):  # 10 s probes
            clock[0] += 10
            await c._handle_status(nw)
        record(
            "network_wait probes within 60 s are not relayed",
            len(router.published) == published + 1,
        )
        clock[0] += 10  # 60 s since the last relay
        await c._handle_status(nw)
        record("network_wait relayed again after 60 s", len(router.published) == published + 2)
        record(
            "network_wait events log at DEBUG only",
            bool(levels) and all(lv == logging.DEBUG for lv, _ in levels),
        )
        record(
            "network_wait keeps the client CONNECTING",
            c._status.state == ConnectionState.CONNECTING,
        )
        await c._handle_status(slow)  # leaving the phase re-arms the entry frame
        before = len(router.published)
        await c._handle_status(nw)
        record("network_wait relayed on re-entry", len(router.published) == before + 1)
        await c._handle_status(
            _ev(state="connected", device_address=MAC)
        )  # a non-reconnecting state
        before = len(router.published)
        await c._handle_status(nw)
        record(
            "network_wait relayed after a connect in between",
            len(router.published) == before + 1,
        )
    finally:
        ble_client_status._monotonic = saved_clock
        log.setLevel(old_level)
        log.removeHandler(handler)


def _test_scan_refusal_msg(record: Record) -> None:
    """INC-148: a 409 scan refusal in the unbounded slow phase (`max_attempts` 0) must not
    read `attempt 7/0`; the fast phase keeps `attempt N/M`."""
    slow = {"reason": STATUS_RECONNECTING, "attempt": 7, "max_attempts": 0, "device_name": "N"}
    fast = {**slow, "attempt": 2, "max_attempts": 4}
    record(
        "scan refusal, slow phase: no N/0",
        scan_refusal_msg(slow) == "Cannot scan: reconnecting to N (attempt 7)",
    )
    record(
        "scan refusal, fast phase unchanged",
        scan_refusal_msg(fast) == "Cannot scan: reconnecting to N (attempt 2/4)",
    )


async def run_ble_transport_status_tests() -> bool:
    if has_console:
        print("\n🧪 Testing BLE transport status (App Link W5a):")
        print("=" * 55)
    results: list[tuple[str, bool]] = []

    def record(label: str, ok: bool) -> None:
        results.append((label, ok))
        if has_console:
            print(f"{'✅ PASS' if ok else '❌ FAIL'} | {label}")

    await _test_status(record)
    await _test_snapshot(record)
    await _test_hook(record)
    _test_identity(record)
    await _test_disabled(record)
    await _test_r1(record)
    await _test_reconnect_phases(record)
    await _test_reconnect_log_and_throttle(record)
    _test_scan_refusal_msg(record)
    failed = [label for label, ok in results if not ok]
    if has_console:
        print(f"\n{len(results) - len(failed)}/{len(results)} passed")
    return not failed

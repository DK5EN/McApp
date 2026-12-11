"""Review wave R1 regressions for the runtime transport switch (ble_service).

Fully offline (FakeApplinkNode on 127.0.0.1, stub BLE backend). Reuses the harness of
`transport_manager_tests`. Findings: F1 route half (host policy), F2 (serialised switch +
busy check before the switch), F3 (transport persisted at the switch), F4 (PIN reaches the
manager), F8 (early App Link drop is not `pin_required`), F9 (retry floor reset), plus the
status error-code pins.
"""

from __future__ import annotations

import asyncio
import sys
import time
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
import transport_manager_tests as tmt
from applink_fake_node import FakeApplinkNode

from ble_service.src import main as ble_main
from ble_service.src import transport_manager
from ble_service.src.ble_types import (
    DISCONNECT_LOST,
    EnsureConnectedResult,
    build_hello_bytes,
)
from mcapp.commands.constants import has_console

Record = tmt.Record


class SlowBle(tmt.FakeBle):
    """BLE backend whose disconnect yields for a while (a D-Bus round trip)."""

    async def disconnect(self) -> bool:
        await asyncio.sleep(0.3)
        return await super().disconnect()


class BusyBle(tmt.FakeBle):
    """A BLE connect in progress: holds an operation lock for 1.5 s."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._op_lock = asyncio.Lock()

    @property
    def is_busy(self) -> bool:
        return self._op_lock.locked()

    async def ensure_connected(
        self, mac: str, pin: int | None = None, *, user_initiated: bool = False
    ) -> EnsureConnectedResult:
        async with self._op_lock:
            await asyncio.sleep(1.5)
            return await super().ensure_connected(mac, pin, user_initiated=user_initiated)

    async def disconnect(self) -> bool:
        async with self._op_lock:
            return await super().disconnect()


class PinBle(tmt.FakeBle):
    """Applies the PIN in ensure_connected like the real BLEAdapter does."""

    async def ensure_connected(
        self, mac: str, pin: int | None = None, *, user_initiated: bool = False
    ) -> EnsureConnectedResult:
        if pin is not None:
            self.pairing_passkey = pin
            self.hello_bytes = build_hello_bytes(pin)
        return await super().ensure_connected(mac, pin, user_initiated=user_initiated)


def _use_ble(svc: tmt.Svc, ble_cls: type[tmt.FakeBle]) -> list[Any]:
    """Make the manager build `ble_cls` for BLE; returns the list of App Link backends built."""
    built: list[Any] = []

    def factory(kind: str | None = None, **kwargs: Any) -> Any:
        if kind == "applink":
            backend = tmt.create_backend("applink", port=svc.port, **kwargs)
            built.append(backend)
            return backend
        backend = ble_cls(**kwargs)
        svc.ble_backends.append(backend)
        return backend

    transport_manager.create_backend = factory  # type: ignore[assignment]  # Svc restores it
    manager = ble_main.state.manager
    assert manager is not None
    ble_main.state.ble_adapter = manager.build("ble")
    return built


def _allow_loopback() -> None:
    manager = ble_main.state.manager
    assert manager is not None
    manager.host_allowed = lambda _h: True


async def _post(
    svc: tmt.Svc, transport: str, address: str, pin: int | None = None
) -> httpx.Response:
    body: dict[str, Any] = {"device_address": address, "transport": transport}
    if pin is not None:
        body["pin"] = pin
    return await svc.client.post("/api/ble/ensure_connected", json=body)


async def _test_concurrent_switch(rec: Record) -> None:
    node = FakeApplinkNode()
    async with tmt.Svc(node, password="secret") as svc:
        _allow_loopback()
        built = _use_ble(svc, SlowBle)
        first, second = await asyncio.gather(
            _post(svc, "applink", tmt.HOST), _post(svc, "applink", tmt.HOST)
        )
        await asyncio.sleep(0.3)
        codes = sorted([first.status_code, second.status_code])
        # 409 if the second request finds the first still connecting; 200 if the first already
        # finished (already connected, no second login). The invariants are the checks below.
        rec(
            f"concurrent ensure: 200 + 409 or 200 + 200 (got {codes})",
            codes in ([200, 409], [200, 200]),
        )
        rec("concurrent ensure: one App Link backend built", len(built) == 1)
        rec("concurrent ensure: exactly one login", node.logins_ok == 1)
        rec("concurrent ensure: no taken_over stop", ble_main.state.stop_reason is None)


async def _test_busy_before_switch(rec: Record) -> None:
    node = FakeApplinkNode()
    async with tmt.Svc(node, password="secret") as svc:
        _allow_loopback()
        _use_ble(svc, BusyBle)
        ble_task = asyncio.create_task(_post(svc, "ble", tmt.BLE_MAC))
        await asyncio.sleep(0.2)
        t0 = time.monotonic()
        resp = await _post(svc, "applink", tmt.HOST)
        rec("busy BLE + App Link post: immediate 409", resp.status_code == 409)
        rec("busy answer is immediate", time.monotonic() - t0 < 1.0)
        manager = ble_main.state.manager
        assert manager is not None
        rec("transport stays ble", manager.transport == "ble")
        await ble_task


async def _test_failed_attempt_persists_transport(rec: Record) -> None:
    node = FakeApplinkNode(password="right")
    seed = {"transport": "ble", "device_mac": tmt.BLE_MAC, "device_name": "MC-FAKE"}
    async with tmt.Svc(node, seed=seed, password="wrong") as svc:
        _allow_loopback()
        body = (await _post(svc, "applink", tmt.HOST)).json()
        saved = svc.state_file()
        rec("wrong password: error_code auth_failed", body.get("error_code") == "auth_failed")
        rec(
            "failed attempt persists transport applink with the stop",
            saved.get("transport") == "applink" and saved.get("stopped_reason") == "auth_failed",
        )
    async with tmt.Svc(None, seed=saved):
        manager = ble_main.state.manager
        rec(
            "restart: backend kind is applink",
            manager is not None and manager.transport == "applink",
        )


async def _test_pin_reaches_manager(rec: Record) -> None:
    node = FakeApplinkNode()
    async with tmt.Svc(node, password="secret") as svc:
        _allow_loopback()
        built = _use_ble(svc, PinBle)
        manager = ble_main.state.manager
        assert manager is not None
        await _post(svc, "ble", tmt.BLE_MAC, pin=123456)
        rec("ble ensure with PIN updates manager passkey", manager.pairing_passkey == 123456)
        await _post(svc, "applink", tmt.HOST)
        applink_hello = built[0].hello_bytes if built else b""
        rec(
            "App Link backend gets the PIN hello (non-empty)",
            bool(applink_hello) and applink_hello == build_hello_bytes(123456),
        )
        await _post(svc, "ble", tmt.BLE_MAC)
        back = ble_main.state.ble_adapter
        rec(
            "BLE -> App Link -> BLE keeps passkey and hello",
            back is not None
            and back.pairing_passkey == 123456
            and back.hello_bytes == build_hello_bytes(123456),
        )


async def _test_error_code_pins(rec: Record) -> None:
    for name in ("locked_out", "taken_over", "protocol", "node_busy"):
        got = transport_manager.error_code_for(EnsureConnectedResult(False, "login", name))
        rec(f"error_code_for maps {name} verbatim", got == name)
    node = FakeApplinkNode()
    async with tmt.Svc(node, password="secret") as svc:
        _allow_loopback()
        for close, want in ((4429, "locked_out"), (4409, "taken_over")):
            node.refuse_logins_with = close
            body = (await _post(svc, "applink", tmt.HOST)).json()
            rec(f"close {close} -> status error_code {want}", body.get("error_code") == want)


async def _test_host_policy(rec: Record) -> None:
    seed = {"transport": "applink"}
    async with tmt.Svc(None, seed=seed, password="secret", allow_loopback=False) as svc:
        resp = await svc.client.post("/api/ble/connect", json={"device_address": tmt.HOST})
        rec("/api/ble/connect with loopback on App Link: 400", resp.status_code == 400)
        rec("nothing persisted for the refused host", "device_mac" not in svc.state_file())
        resp = await _post(svc, "applink", tmt.HOST)
        rec("ensure with loopback on App Link: 400", resp.status_code == 400)
        rec("ensure refusal persists no device", "device_mac" not in svc.state_file())


async def _test_early_drop_not_pin_required(rec: Record) -> None:
    node = FakeApplinkNode()
    async with tmt.Svc(node, password="secret") as svc:
        _allow_loopback()
        original = ble_main._ensure_connected_post_init

        async def drop(adapter: Any) -> None:
            await node.close_session(1001)
            await tmt._wait_until(lambda: not adapter.is_connected)

        ble_main._ensure_connected_post_init = drop  # type: ignore[assignment]  # restored below
        try:
            body = (await _post(svc, "applink", tmt.HOST)).json()
        finally:
            ble_main._ensure_connected_post_init = original  # type: ignore[assignment]
        rec("early App Link drop is not pin_required", body.get("error_code") != "pin_required")
        task = ble_main.state.reconnect_task
        rec("a plain lost in the window starts the reconnect ladder", task is not None)
        if task is not None:
            task.cancel()
        ble_main.state.pin_probe_deadline = time.monotonic() + 5
        ble_main.state.reconnect_task = None
        ble_main.state.user_disconnected = False
        ble_main._on_adapter_disconnect(DISCONNECT_LOST)
        rec(
            "callback in the probe window still schedules reconnect on App Link",
            ble_main.state.reconnect_task is not None,
        )
        if ble_main.state.reconnect_task is not None:
            ble_main.state.reconnect_task.cancel()


async def _test_retry_floor_reset(rec: Record) -> None:
    node = FakeApplinkNode()
    async with tmt.Svc(node, password="secret") as svc:
        _allow_loopback()
        _use_ble(svc, tmt.FakeBle)
        ble_main.state.retry_floor_s = 99.0
        await _post(svc, "applink", tmt.HOST)
        rec("user ensure / switch resets retry_floor_s", ble_main.state.retry_floor_s == 0.0)
        resets: list[int] = []
        manager = ble_main.state.manager
        assert manager is not None
        old = manager.backend
        old.reset_bus = lambda: resets.append(1)  # type: ignore[method-assign]
        await manager.switch("ble")
        rec("switch calls reset_bus on the old backend", resets == [1])


async def _restart_auto_connect(saved: dict[str, Any]) -> tuple[str, Any]:
    """Restart on `saved`, run the real startup auto-connect; (transport, BLE MAC dialled)."""
    original = ble_main.AUTO_CONNECT_DELAY
    ble_main.AUTO_CONNECT_DELAY = 0
    try:
        async with tmt.Svc(None, seed=saved) as svc:
            manager = ble_main.state.manager
            assert manager is not None
            await ble_main._startup_auto_connect()
            dialled = [b._connected_mac for b in svc.ble_backends if b._connected_mac]
            return manager.transport, (dialled[-1] if dialled else None)
    finally:
        ble_main.AUTO_CONNECT_DELAY = original


class FailBle(tmt.FakeBle):
    """A BLE connect that fails without any node stop (device not found)."""

    async def ensure_connected(
        self, mac: str, pin: int | None = None, *, user_initiated: bool = False
    ) -> EnsureConnectedResult:
        return EnsureConnectedResult(False, "connect", "not_found", "no such device")


async def _test_nonstop_failure_keeps_transport(rec: Record) -> None:
    seed = {"transport": "ble", "device_mac": tmt.BLE_MAC, "device_name": "MC-FAKE"}
    async with tmt.Svc(None, seed=seed, password="secret") as svc:  # no node: refused, no stop
        body = (await _post(svc, "applink", tmt.HOST)).json()
        saved = svc.state_file()
        rec("refused App Link attempt fails without a stop", body.get("success") is False)
        rec("no stop persisted", "stopped_reason" not in saved)
        rec(
            "BLE box keeps transport ble and its MAC after a non-stop App Link failure",
            saved.get("transport") == "ble" and saved.get("device_mac") == tmt.BLE_MAC,
        )
    transport, dialled = await _restart_auto_connect(saved)
    rec("restart: backend is still ble", transport == "ble")
    rec("restart: BLE auto-connect dials the BLE MAC", dialled == tmt.BLE_MAC)


async def _test_nonstop_failure_keeps_applink(rec: Record) -> None:
    seed = {"transport": "applink", "device_mac": tmt.HOST}
    async with tmt.Svc(None, seed=seed, password="secret") as svc:
        factory_calls: list[str | None] = []

        def factory(kind: str | None = None, **kwargs: Any) -> Any:
            factory_calls.append(kind)
            return FailBle(**kwargs)

        transport_manager.create_backend = factory  # type: ignore[assignment]  # Svc restores it
        body = (await _post(svc, "ble", tmt.BLE_MAC)).json()
        saved = svc.state_file()
        rec("the switch to BLE really happened", factory_calls == [None])
        rec("failed BLE attempt reports failure", body.get("success") is False)
        rec(
            "App Link box keeps transport applink and its host after a failed BLE attempt",
            saved.get("transport") == "applink" and saved.get("device_mac") == tmt.HOST,
        )


async def _test_early_stop_recorded_once(rec: Record) -> None:
    node = FakeApplinkNode()
    async with tmt.Svc(node, password="secret") as svc:
        _allow_loopback()
        ble_main.state.activity_log.clear()
        original = ble_main._ensure_connected_post_init

        async def drop(adapter: Any) -> None:
            await node.close_session(4409, {"reason": "takeover", "by": "lan", "ip": "10.0.0.9"})
            await tmt._wait_until(lambda: not adapter.is_connected)

        ble_main._ensure_connected_post_init = drop  # type: ignore[assignment]  # restored below
        try:
            body = (await _post(svc, "applink", tmt.HOST)).json()
        finally:
            ble_main._ensure_connected_post_init = original  # type: ignore[assignment]
        events = [e for e in ble_main.state.notification_queue if e.get("reason") == "taken_over"]
        rec("early stop: error_code taken_over", body.get("error_code") == "taken_over")
        rec("one stop inside the window: exactly one status event", len(events) == 1)
        stops = [r for r in ble_main.state.activity_log if r.get("action") == "reconnect_stopped"]
        rec("one stop inside the window: exactly one activity row", len(stops) == 1)
        saved = svc.state_file()
        rec(
            "early stop persists transport + address together with the stop",
            saved.get("stopped_reason") == "taken_over"
            and saved.get("transport") == "applink"
            and saved.get("device_mac") == tmt.HOST,
        )


async def _test_ladder_dials_new_host(rec: Record) -> None:
    """A plain drop during post-init after a BLE -> App Link connect: the ladder dials the host."""
    seed = {"transport": "ble", "device_mac": tmt.BLE_MAC, "device_name": "MC-FAKE"}
    node = FakeApplinkNode()
    async with tmt.Svc(node, seed=seed, password="secret") as svc:
        _allow_loopback()
        ble_main.state.last_connected_mac = tmt.BLE_MAC  # left by BLE startup auto-connect
        dialled: list[tuple[str, str]] = []
        original_retry, original_init = (
            ble_main._retry_connect,
            ble_main._ensure_connected_post_init,
        )

        async def fake_retry(mac: str, name: Any, profile: Any) -> None:
            assert ble_main.state.manager is not None
            dialled.append((ble_main.state.manager.transport, mac))

        async def drop(adapter: Any) -> None:
            await node.close_session(1001)
            await tmt._wait_until(lambda: not adapter.is_connected)

        ble_main._retry_connect = fake_retry  # type: ignore[assignment]  # restored below
        ble_main._ensure_connected_post_init = drop  # type: ignore[assignment]  # restored below
        try:
            await _post(svc, "applink", tmt.HOST)
            await asyncio.sleep(0.2)
        finally:
            ble_main._retry_connect = original_retry  # type: ignore[assignment]
            ble_main._ensure_connected_post_init = original_init  # type: ignore[assignment]
        rec(
            "post-init drop after BLE -> App Link: the ladder dials the App Link host",
            bool(dialled) and all(mac == tmt.HOST for _, mac in dialled),
        )
        task = ble_main.state.reconnect_task
        if task is not None:
            task.cancel()


async def run_transport_manager_r1_tests() -> bool:
    """Run the R1 regression suite. True iff every case passed."""
    if has_console:
        print("\n🧪 Testing transport_manager (review wave R1):")
        print("=" * 55)
    results: list[tuple[str, bool]] = []

    def _record(label: str, ok: bool) -> None:
        results.append((label, ok))
        if has_console:
            print(f"{'✅ PASS' if ok else '❌ FAIL'} | {label}")

    cases: list[Callable[[Record], Awaitable[None]]] = [
        _test_concurrent_switch,
        _test_busy_before_switch,
        _test_failed_attempt_persists_transport,
        _test_pin_reaches_manager,
        _test_error_code_pins,
        _test_host_policy,
        _test_early_drop_not_pin_required,
        _test_retry_floor_reset,
        _test_nonstop_failure_keeps_transport,
        _test_nonstop_failure_keeps_applink,
        _test_early_stop_recorded_once,
        _test_ladder_dials_new_host,
    ]
    for case in cases:
        try:
            await asyncio.wait_for(case(_record), timeout=30)
        except Exception as e:  # a crashing case is a failed case, not a dead suite
            _record(f"{case.__name__} raised {type(e).__name__}: {e}", False)

    passed = sum(1 for _, ok in results if ok)
    if has_console:
        print(f"\n🧪 transport_manager R1 Summary: {passed}/{len(results)} tests passed")
        print("=" * 55)
    return passed == len(results)


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(run_transport_manager_r1_tests()) else 1)

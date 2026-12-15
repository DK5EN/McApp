"""Shared BLE adapter fakes for the ble_service suites (split out of ble_service_tests.py).

Not a suite (no `run_*` function), so not named `*_tests.py`; the file-level ruff
exemption below is the set the `*_tests.py` pattern in pyproject.toml grants test code.
Imported after the importing suite's own sys.path bootstrap (repo root on sys.path).
"""

# ruff: noqa: SLF001, ARG002 - test fakes: patch main's private seams, duck-typed stub args

from __future__ import annotations

from collections.abc import Callable
from typing import Any, cast

from ble_service.src import main as ble_main
from ble_service.src.ble_adapter import BLEAdapter, ConnectionState
from ble_service.src.ble_types import BackendUnsupportedError

_UUID_ADDR = "6E400001-B5A3-F393-E0A9-E50E24DCCA9E"


class _FakeDevice:
    def __init__(self, name: str | None, address: str = "AA:BB:CC:DD:EE:FF") -> None:
        self.name = name
        self.address = address


class _FakeStatus:
    def __init__(
        self,
        device: _FakeDevice | None,
        conn_state: ConnectionState = ConnectionState.DISCONNECTED,
        error: str | None = None,
        last_activity: float = 0.0,
    ) -> None:
        self.device = device
        self.state = conn_state
        self.error = error
        self.last_activity = last_activity


class _FakeAdapter:
    def __init__(
        self,
        name: str | None,
        *,
        connected: bool = False,
        address: str = "AA:BB:CC:DD:EE:FF",
        conn_state: ConnectionState | None = None,
        identity: tuple[str, str, bool] = ("bluez", "mac", False),
    ) -> None:
        # identity = (backend name, address kind, pair/unpair unsupported)
        backend, address_kind, unsupported = identity
        self._unsupported = unsupported
        resolved_state = conn_state
        if resolved_state is None:
            resolved_state = (
                ConnectionState.CONNECTED if connected else ConnectionState.DISCONNECTED
            )
        self.status = _FakeStatus(
            _FakeDevice(name, address) if name is not None else None,
            conn_state=resolved_state,
        )
        self.is_connected = connected
        self.is_busy = False  # no test needs a busy adapter; scan/pair routes aren't exercised here
        # BleBackend identity members the routes read since the macOS backend W4.
        self.name = backend
        self.address_kind = address_kind
        self.capabilities = {"pair": not unsupported, "unpair": not unsupported}

    async def pair(self, address: str) -> bool:
        if self._unsupported:
            raise BackendUnsupportedError("pair")
        return True

    async def unpair(self, address: str) -> bool:
        if self._unsupported:
            raise BackendUnsupportedError("unpair")
        return True

    async def scan(self, timeout: float = 5.0, prefix: str = "") -> list[Any]:  # noqa: ASYNC109 - mirrors BLEAdapter.scan
        return [_FakeScanned("MC-b878-DK5EN-98", _UUID_ADDR, -70)]


class _FakeScanned:
    def __init__(self, name: str, address: str, rssi: int) -> None:
        self.name = name
        self.address = address
        self.rssi = rssi
        self.paired = False
        self.known = False


def _with_adapter(name: str | None) -> Callable[[], BLEAdapter]:
    """Swap in a stub adapter and return the original for restoration."""
    original = ble_main._adapter
    ble_main._adapter = cast("Callable[[], BLEAdapter]", lambda: _FakeAdapter(name))
    return original


def _install_fake_adapter(**kwargs: Any) -> Callable[[], BLEAdapter]:
    """Swap `ble_main._adapter` for a stub built from `_FakeAdapter(**kwargs)`.

    Returns the original callable for restoration in `finally`. Mirrors
    `_with_adapter` (which only covers the simple by-name case
    `_resolved_device_name` needs) for tests that also care about
    `is_connected`/`is_busy`/the connection-state enum/the device address.

    `_FakeAdapter` duck-types `BLEAdapter` (same `.status`/`.is_connected`/
    `.is_busy` surface the routes and `_retry_connect` actually read) without
    being a real subclass, so the swap is `cast()`, not asserted — this is a
    deliberate stub, not a type mypy could verify structurally.
    """
    original = ble_main._adapter
    fake = _FakeAdapter(**kwargs)  # ONE instance, so a connect stub can mark it connected
    ble_main._adapter = cast("Callable[[], BLEAdapter]", lambda: fake)
    return original


def _install_connect_stub(results: list[bool]) -> tuple[Any, list[str]]:
    """Swap `ble_main._connect_and_initialize` for a stub.

    Returns each of `results` in order for successive calls (repeating the
    last entry if called more times than `results` has), and records every
    MAC it was called with. Real BlueZ, GATT I/O, and the real
    `POST_CONNECT_SETTLE_S` sleep never run. Returns `(original, calls)` so a
    caller can restore the original in `finally` and assert on attempt count.
    """
    calls: list[str] = []

    async def _stub(mac: str) -> bool:
        calls.append(mac)
        ok = results[min(len(calls) - 1, len(results) - 1)]
        if ok:  # a real success brings the link up; `_retry_connect` re-checks it (INC-148)
            ble_main._adapter().is_connected = True
        return ok

    original = ble_main._connect_and_initialize
    ble_main._connect_and_initialize = _stub
    return original, calls

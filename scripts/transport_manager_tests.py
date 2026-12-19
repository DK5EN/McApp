"""Startup suite for the runtime transport switch (BLE <-> App Link) in ble_service.

Fully offline: the App Link side talks to `FakeApplinkNode` on 127.0.0.1 (ephemeral
port); the BLE side is a stub backend (no Bluetooth). Every case runs the real
`ble_main.lifespan` and drives the real routes through httpx's ASGI transport.

Mutation notes: `_test_stop_zero_retries` fails if `_retry_connect` ignores a stop
reason; `_test_takeover_persisted` fails if `_record_stop` does not persist or
`_startup_auto_connect` ignores the persisted reason; `_test_retry_after_floor` fails
if the retry floor is not applied.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import pathlib
import socket
import stat
import sys
import tempfile
import time
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

_HERE = pathlib.Path(__file__).resolve().parent
_REPO_ROOT = _HERE.parent
for _p in (str(_REPO_ROOT), str(_HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from applink_fake_node import FakeApplinkNode  # noqa: E402 - needs the sys.path bootstrap above

from ble_service.src import (  # noqa: E402 - same
    ble_session,
    ble_state,
    transport_manager,
)
from ble_service.src import main as ble_main  # noqa: E402 - same
from ble_service.src.ble_backend import create_backend  # noqa: E402 - same
from ble_service.src.ble_session import BleSessionBase  # noqa: E402 - same
from ble_service.src.ble_types import (  # noqa: E402 - same
    BackendUnsupportedError,
    BleBackend,
    BLEDevice,
    ConnectionState,
    DisconnectInfo,
    EnsureConnectedResult,
)
from mcapp.commands.constants import has_console  # noqa: E402 - same

Record = Callable[[str, bool], None]
HOST = "127.0.0.1"
WAIT_S = 5.0
BLE_MAC = "AA:BB:CC:DD:EE:01"
FIVE_FIELDS = ("transport", "peer", "stop_reason", "stop_detail", "awaiting_credentials")


class FakeBle(BleSessionBase):
    """A BLE backend that never touches Bluetooth."""

    name = "bluez"
    address_kind = "mac"
    capabilities = {"pair": True, "unpair": True}  # noqa: RUF012 - read-only fixture

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(
            kwargs.get("hello_bytes", b""),
            kwargs.get("notification_callback"),
            kwargs.get("register_lookup"),
        )
        self.disconnect_calls = 0

    def _gatt_ready(self) -> bool:
        return True

    async def _gatt_write(self, data: bytes) -> None:
        return None

    def _drop_transport_handles(self) -> None:
        return None

    @property
    def is_busy(self) -> bool:
        return False

    def normalize_address(self, address: str) -> str:
        return address

    def reset_bus(self) -> None:
        return None

    async def scan(self, timeout: float = 5.0, prefix: str = "MC") -> list[BLEDevice]:  # noqa: ASYNC109
        return []

    async def connect(self, mac: str, max_retries: int = 3) -> bool:
        return (await self.ensure_connected(mac)).success

    async def ensure_connected(
        self, mac: str, pin: int | None = None, *, user_initiated: bool = False
    ) -> EnsureConnectedResult:
        self._status.state = ConnectionState.CONNECTED
        self._status.device = BLEDevice(name="MC-FAKE", address=mac, connected=True)
        self._connected_mac = mac
        return EnsureConnectedResult(success=True, stage="connected")

    async def disconnect(self) -> bool:
        self.disconnect_calls += 1
        self._status.state = ConnectionState.DISCONNECTED
        self._status.device = None
        return True

    async def start_notify(self) -> None:
        return None

    async def pair(self, mac: str) -> bool:
        raise BackendUnsupportedError("pair")

    async def unpair(self, mac: str) -> bool:
        raise BackendUnsupportedError("unpair")

    async def send_hello(self) -> bool:
        return True

    async def query_extended_registers(self) -> None:
        return None


def _closed_port() -> int:
    """A port nobody listens on. Not 0: in a URL that means port 80, where a local web
    server (OrbStack, Docker) answers and turns "refused" into a protocol stop."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class Svc:
    """The real ble_service app (real lifespan) with a fake node and a stub BLE backend."""

    def __init__(
        self,
        node: FakeApplinkNode | None,
        *,
        seed: dict[str, Any] | None = None,
        password: str | None = None,
        allow_loopback: bool = True,
    ) -> None:
        self.allow_loopback = allow_loopback  # False: keep the real App Link host policy
        self.node = node
        self.seed = seed
        self.password = password
        self.port = _closed_port()  # no node: the dial must be refused
        self.ble_backends: list[FakeBle] = []
        self.http: httpx.AsyncClient | None = None

    def _create_backend(self, kind: str | None = None, **kwargs: Any) -> BleBackend:
        if kind == "applink":
            if self.allow_loopback:
                kwargs["host_allowed"] = lambda _h: True  # the fake node is on 127.0.0.1
            return create_backend("applink", port=self.port, **kwargs)
        backend = FakeBle(**kwargs)
        self.ble_backends.append(backend)
        return backend

    async def __aenter__(self) -> Svc:
        self._tmp = tempfile.TemporaryDirectory()
        self._saved: dict[str, Any] = {
            "file": ble_state.BLE_STATE_FILE,
            "create": transport_manager.create_backend,
            "auto": ble_main.BLE_AUTO_CONNECT,
            "post": ble_main.POST_CONNECT_SETTLE_S,
            "hello": ble_main.HELLO_SETTLE_DELAY_S,
            "reg": ble_session.REGISTER_QUERY_DELAY_S,
        }
        ble_state.BLE_STATE_FILE = pathlib.Path(self._tmp.name) / "ble_state.json"
        if self.seed is not None:
            ble_state.BLE_STATE_FILE.write_text(json.dumps(self.seed))
        transport_manager.create_backend = self._create_backend  # type: ignore[assignment]
        ble_main.BLE_AUTO_CONNECT = False
        ble_main.POST_CONNECT_SETTLE_S = 0
        ble_main.HELLO_SETTLE_DELAY_S = 0
        ble_session.REGISTER_QUERY_DELAY_S = 0
        st = ble_main.state
        st.user_disconnected = False
        st.reconnecting = False
        st.reconnect_attempt = 0
        st.reconnect_task = None
        st.auto_connect_task = None
        st.last_connected_mac = st.last_connected_name = None
        st.retry_floor_s = 0.0
        st.connect_held_for_password = False
        st.register_cache.clear()
        st.register_cache_mac = None
        st.notification_queue.clear()
        if self.node is not None:
            self.port = await self.node.start()
        self._lifespan = ble_main.lifespan(ble_main.app)
        await self._lifespan.__aenter__()
        if self.allow_loopback and ble_main.state.manager is not None:
            ble_main.state.manager.host_allowed = lambda _h: True
        if self.password is not None:
            ble_main.credentials.set(self.password)
        self.http = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=ble_main.app), base_url="http://svc"
        )
        return self

    async def __aexit__(self, *_exc: object) -> None:
        st = ble_main.state
        for task in (st.reconnect_task, st.auto_connect_task):
            if task is not None and not task.done():
                task.cancel()
        if self.http is not None:
            await self.http.aclose()
        adapter = st.ble_adapter
        if adapter is not None:
            with contextlib.suppress(Exception):
                await adapter.disconnect()
        await self._lifespan.__aexit__(None, None, None)
        if self.node is not None:
            await self.node.stop()
        ble_state.BLE_STATE_FILE = self._saved["file"]
        transport_manager.create_backend = self._saved["create"]
        ble_main.BLE_AUTO_CONNECT = self._saved["auto"]
        ble_main.POST_CONNECT_SETTLE_S = self._saved["post"]
        ble_main.HELLO_SETTLE_DELAY_S = self._saved["hello"]
        ble_session.REGISTER_QUERY_DELAY_S = self._saved["reg"]
        self._tmp.cleanup()

    @property
    def client(self) -> httpx.AsyncClient:
        assert self.http is not None
        return self.http

    def state_file(self) -> dict[str, Any]:
        try:
            loaded = json.loads(ble_state.BLE_STATE_FILE.read_text())
        except FileNotFoundError:
            return {}
        assert isinstance(loaded, dict)
        return loaded

    async def connect_applink(self, host: str = HOST) -> dict[str, Any]:
        response = await self.client.post(
            "/api/ble/ensure_connected", json={"device_address": host, "transport": "applink"}
        )
        body: dict[str, Any] = response.json()
        return body


async def _wait_until(pred: Callable[[], bool], timeout: float = WAIT_S) -> bool:  # noqa: ASYNC109
    """Event-driven wait: every status/notification push sets `notification_event`."""
    deadline = time.monotonic() + timeout
    ev = ble_main.state.notification_event
    while not pred():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        ev.clear()
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(ev.wait(), remaining)
    return True


# --- cases --------------------------------------------------------------------------


async def _test_switch_detaches(rec: Record) -> None:
    node = FakeApplinkNode()
    async with Svc(node, password="secret") as svc:
        manager = ble_main.state.manager
        assert manager is not None
        rec("starts on ble (state file default)", manager.transport == "ble")
        first_ble = ble_main.state.ble_adapter
        body = await svc.connect_applink()
        applink = ble_main.state.ble_adapter
        rec("ble -> applink: ensure_connected succeeds", body.get("success") is True)
        rec(
            "ble -> applink: state.ble_adapter is the applink backend",
            applink is not None and applink.name == "applink" and manager.transport == "applink",
        )
        rec(
            "ble -> applink: the old BLE backend's callback is detached and it was disconnected",
            isinstance(first_ble, FakeBle)
            and first_ble._disconnect_callback is None
            and first_ble.disconnect_calls == 1,
        )
        assert isinstance(first_ble, FakeBle)
        before = len(ble_main.state.notification_queue)
        first_ble._on_disconnect_detected(DisconnectInfo("taken_over", stop=True))
        first_ble._on_disconnect_detected()
        rec(
            "old BLE backend's late disconnect fires nothing (no event, no stop, no reconnect)",
            len(ble_main.state.notification_queue) == before
            and ble_main.state.stop_reason is None
            and ble_main.state.reconnect_task is None,
        )
        ble_resp = await svc.client.post(
            "/api/ble/ensure_connected", json={"device_address": BLE_MAC, "transport": "ble"}
        )
        rec(
            "applink -> ble: succeeds, ble backend rebuilt and active",
            ble_resp.json().get("success") is True
            and manager.transport == "ble"
            and ble_main.state.ble_adapter is not applink
            and ble_main.state.ble_adapter is not None
            and ble_main.state.ble_adapter.name == "bluez",
        )
        assert applink is not None
        late = applink  # a late disconnect from the swapped-out App Link backend
        late._on_disconnect_detected(DisconnectInfo("taken_over", stop=True))  # type: ignore[attr-defined]
        rec(
            "old App Link backend's late disconnect fires nothing",
            ble_main.state.stop_reason is None and ble_main.state.reconnect_task is None,
        )
        rec("transport persisted as ble", svc.state_file().get("transport") == "ble")


async def _test_stop_zero_retries(rec: Record) -> None:
    node = FakeApplinkNode(password="right")
    seed = {"transport": "applink", "device_mac": HOST}
    async with Svc(node, seed=seed, password="wrong") as svc:
        ok = await ble_main._retry_connect(
            HOST, "n", ble_main._STARTUP_CONNECT_PROFILE, delays=(0, 0, 0)
        )
        rec("4401 during _retry_connect (startup profile): gives up", ok is False)
        rec("4401 startup profile: exactly 1 login attempt", node.logins_failed == 1)
        rec(
            "4401 recorded and persisted as auth_failed",
            ble_main.state.stop_reason == "auth_failed"
            and svc.state_file().get("stopped_reason") == "auth_failed",
        )
        ble_main.state.stop_reason = None
        ok2 = await ble_main._retry_connect(
            HOST, "n", ble_main._AUTO_RECONNECT_PROFILE, delays=(0, 0, 0)
        )
        rec(
            "4401 during _retry_connect (reconnect profile): exactly 1 more attempt",
            ok2 is False and node.logins_failed == 2,
        )


async def _test_takeover_persisted(rec: Record) -> None:
    node = FakeApplinkNode()
    async with Svc(node, password="secret") as svc:
        body = await svc.connect_applink()
        rec("applink connect for takeover case", body.get("success") is True)
        ble_main.state.notification_event.clear()
        await node.close_session(4409, {"reason": "takeover", "by": "lan", "ip": "10.0.0.9"})
        stopped = await _wait_until(lambda: ble_main.state.stop_reason == "taken_over")
        await asyncio.sleep(0.3)  # grace: nothing may reconnect
        task = ble_main.state.reconnect_task
        rec("4409 after login: stop recorded", stopped)
        rec("4409: no reconnect scheduled, no second login", task is None and node.logins_ok == 1)
        persisted = svc.state_file()
        rec(
            "4409: stopped_reason persisted (with detail)",
            persisted.get("stopped_reason") == "taken_over"
            and persisted.get("stopped_detail") == "lan 10.0.0.9",
        )
        event = [e for e in ble_main.state.notification_queue if e.get("reason") == "taken_over"]
        rec(
            "4409: status event carries reason and stop fields",
            bool(event) and event[-1].get("stop_reason") == "taken_over",
        )
        st = ble_main.state
        st.stop_reason = st.stop_detail = None  # a restart forgets RAM, not the file
        await ble_main._startup_auto_connect()
        rec(
            "simulated restart: _startup_auto_connect makes no attempt, status shows the reason",
            node.logins_ok == 1 and st.stop_reason == "taken_over",
        )
        again = await svc.connect_applink()
        persisted = svc.state_file()
        rec(
            "user ensure_connected clears the stop (memory and file) and connects",
            again.get("success") is True
            and st.stop_reason is None
            and "stopped_reason" not in persisted
            and node.logins_ok == 2,
        )


async def _test_retry_after_floor(rec: Record) -> None:
    node = FakeApplinkNode()
    async with Svc(node, password="secret") as svc:
        await svc.connect_applink()
        adapter = ble_main.state.ble_adapter
        assert isinstance(adapter, BleSessionBase)
        seen: list[DisconnectInfo] = []
        gone = asyncio.Event()

        def spy(info: DisconnectInfo) -> None:
            seen.append(info)
            ble_main.state.user_disconnected = True  # keep the ladder from starting itself
            ble_main._on_adapter_disconnect(info)
            ble_main.state.user_disconnected = False
            gone.set()

        adapter._disconnect_callback = spy
        await node.close_session(1001, {"reason": "restart", "back": 1})
        await asyncio.wait_for(gone.wait(), WAIT_S)
        rec(
            "1001 bye back=1: the backend reports lost + retry_after_s 1",
            len(seen) == 1 and seen[0].code == "lost" and seen[0].retry_after_s == 1.0,
        )
        rec("the retry floor is set from it", ble_main.state.retry_floor_s == 1.0)
        started = time.monotonic()
        ok = await ble_main._retry_connect(HOST, "n", ble_main._AUTO_RECONNECT_PROFILE, delays=(0,))
        elapsed = time.monotonic() - started
        rec(f"reconnect waited >= 1 s ({elapsed:.2f} s) and succeeded", ok and elapsed >= 0.95)
        rec("the floor is consumed by that wait", ble_main.state.retry_floor_s == 0.0)


async def _test_awaiting_credentials(rec: Record) -> None:
    node = FakeApplinkNode()
    seed = {"transport": "applink", "device_mac": HOST, "device_name": "DK5EN-1"}
    async with Svc(node, seed=seed) as svc:
        await ble_main._startup_auto_connect()
        status = (await svc.client.get("/api/ble/status")).json()
        rec(
            "no credentials at startup: no attempt, awaiting_credentials true",
            node.logins_ok == 0
            and node.logins_failed == 0
            and status["awaiting_credentials"] is True
            and status["transport"] == "applink"
            and status["connected"] is False,
        )
        posted = await svc.client.post("/api/applink/credentials", json={"password": "secret"})
        rec("POST /api/applink/credentials answers ok", posted.json() == {"ok": True})
        task = ble_main.state.auto_connect_task
        rec("credentials arrival schedules the connect (task exists)", task is not None)
        if task is not None:
            await asyncio.wait_for(task, WAIT_S)
        status = (await svc.client.get("/api/ble/status")).json()
        rec(
            "after the password: connected over App Link, awaiting_credentials false",
            status["connected"] is True
            and status["awaiting_credentials"] is False
            and status["peer"] == HOST
            and node.logins_ok == 1,
        )


async def _test_credentials_with_stop_do_not_connect(rec: Record) -> None:
    node = FakeApplinkNode()
    seed = {"transport": "applink", "device_mac": HOST, "stopped_reason": "taken_over"}
    async with Svc(node, seed=seed) as svc:
        await svc.client.post("/api/applink/credentials", json={"password": "secret"})
        rec(
            "credentials with a persisted stop: no connect scheduled",
            ble_main.state.auto_connect_task is None and node.logins_ok == 0,
        )
        status = (await svc.client.get("/api/ble/status")).json()
        rec("persisted stop is visible in status after boot", status["stop_reason"] == "taken_over")


async def _test_push_with_password_set_starts_nothing(rec: Record) -> None:
    """A push ahead of a user connect (password already set) must not log in on its own."""
    node = FakeApplinkNode(password="secret")
    seed = {"transport": "applink", "device_mac": HOST}
    async with Svc(node, seed=seed, password="secret") as svc:
        await svc.client.post("/api/applink/credentials", json={"password": "secret"})
        task = ble_main.state.auto_connect_task
        if task is not None:
            await asyncio.wait_for(task, WAIT_S)
        rec(
            "credentials push while nothing was held back: no background login",
            task is None and node.logins_ok == 0 and node.logins_failed == 0,
        )


async def _test_retry_honours_foreign_stop(rec: Record) -> None:
    """A stop recorded by another path ends a running retry loop before its next login."""
    node = FakeApplinkNode(password="secret")
    seed = {"transport": "applink", "device_mac": HOST}
    async with Svc(node, seed=seed, password="secret"):
        ble_main.state.stop_reason = "taken_over"
        ok = await ble_main._retry_connect(
            HOST, "n", ble_main._AUTO_RECONNECT_PROFILE, delays=(0, 0)
        )
        rec(
            "retry loop with a foreign stop recorded: no login attempt",
            ok is False and node.logins_ok == 0 and node.logins_failed == 0,
        )


async def _test_status_fields(rec: Record) -> None:
    node = FakeApplinkNode()
    async with Svc(node, password="secret") as svc:
        ble_status = (await svc.client.get("/api/ble/status")).json()
        rec(
            "status (ble): 5 new fields present, old keys unchanged",
            all(k in ble_status for k in FIVE_FIELDS)
            and ble_status["transport"] == "ble"
            and ble_status["awaiting_credentials"] is False
            and ble_status["address_kind"] == "mac"
            and "reconnecting" in ble_status,
        )
        await svc.connect_applink()
        status = (await svc.client.get("/api/ble/status")).json()
        health = (await svc.client.get("/health")).json()
        rec(
            "status (applink): transport, peer, address_kind ip",
            status["transport"] == "applink"
            and status["peer"] == HOST
            and status["address_kind"] == "ip",
        )
        rec(
            "/health carries the 5 fields and keeps its old keys",
            all(k in health for k in FIVE_FIELDS)
            and health["transport"] == "applink"
            and health["backend"] == "applink"
            and "ble_connected" in health,
        )
        ble_main._push_status_event(ble_main.STATUS_CONNECTED, device_address=HOST)
        pushed = ble_main.state.notification_queue[-1]
        rec(
            "pushed SSE status events carry the 5 fields and keep their own keys",
            all(k in pushed for k in FIVE_FIELDS) and pushed["device_address"] == HOST,
        )
        response = await ble_main.stream_notifications(x_api_key=None)
        first = await asyncio.wait_for(anext(response.body_iterator), WAIT_S)
        data = first["data"] if isinstance(first, dict) else getattr(first, "data", "")
        payload = json.loads(data)
        rec(
            "first SSE status event carries the 5 fields",
            all(k in payload for k in FIVE_FIELDS) and payload["transport"] == "applink",
        )
        await response.body_iterator.aclose()  # type: ignore[attr-defined]


async def _test_applink_http_guards(rec: Record) -> None:
    node = FakeApplinkNode()
    async with Svc(node, password="secret") as svc:
        bad = await svc.client.post(
            "/api/ble/ensure_connected",
            json={"device_address": "node.local", "transport": "applink"},
        )
        rec(
            "applink needs a literal IPv4 (400), transport unchanged",
            bad.status_code == 400
            and ble_main.state.ble_adapter is not None
            and ble_main.state.ble_adapter.name == "bluez",
        )
        devices_ble = await svc.client.get("/api/ble/devices")
        rec("devices works while BLE is active", devices_ble.status_code == 200)
        await svc.connect_applink()
        devices = await svc.client.get("/api/ble/devices")
        rec(
            "devices -> 409 applink_active while App Link is active",
            devices.status_code == 409 and devices.json().get("detail") == "applink_active",
        )
        pair = await svc.client.post("/api/ble/pair", json={"device_address": BLE_MAC})
        unpair = await svc.client.post("/api/ble/unpair", json={"device_address": BLE_MAC})
        rec(
            "pair/unpair while App Link: the unsupported result",
            pair.json().get("error_code") == "unsupported_on_backend"
            and unpair.json().get("error_code") == "unsupported_on_backend",
        )


async def _test_scan_after_applink_disconnect(rec: Record) -> None:
    node = FakeApplinkNode()
    async with Svc(node, password="secret") as svc:
        await svc.connect_applink()
        await svc.client.post("/api/ble/disconnect")
        ble_main.state.connect_held_for_password = True  # a held App Link auto-connect
        devices = await svc.client.get("/api/ble/devices")
        status = (await svc.client.get("/api/ble/status")).json()
        rec(
            "scan switch forgets the App Link address in RAM and the held connect",
            status.get("device_address") is None
            and status.get("device_name") is None
            and ble_main.state.connect_held_for_password is False,
        )
        rec(
            "devices works after an App Link disconnect, transport back to BLE",
            devices.status_code == 200
            and ble_main.state.ble_adapter is not None
            and ble_main.state.ble_adapter.name == "bluez",
        )
        persisted = svc.state_file()
        rec(
            "scan switch persists transport ble, no device, no stop",
            persisted.get("transport") == "ble"
            and "device_mac" not in persisted
            and "stopped_reason" not in persisted,
        )
        rec(
            "scan switch pushes a disconnected status event carrying transport ble",
            any(
                e.get("event_type") == "status"
                and e.get("state") == "disconnected"
                and e.get("transport") == "ble"
                for e in ble_main.state.notification_queue
            ),
        )


async def _test_scan_clears_stale_stop(rec: Record) -> None:
    """An idle App Link with a persisted stop: the scan switch drops the stop everywhere."""
    node = FakeApplinkNode()
    seed = {
        "transport": "applink",
        "device_mac": HOST,
        "stopped_reason": "taken_over",
        "stopped_detail": "ble",
    }
    async with Svc(node, seed=seed) as svc:
        ble_main.state.stop_reason = "auth_failed"  # in-RAM stop that would abort the ladder
        ble_main.state.stop_detail = "x"
        devices = await svc.client.get("/api/ble/devices")
        persisted = svc.state_file()
        rec("scan with an idle App Link and a stop -> 200", devices.status_code == 200)
        rec(
            "scan switch clears the in-RAM stop",
            ble_main.state.stop_reason is None and ble_main.state.stop_detail is None,
        )
        rec(
            "scan switch rewrites the persisted state to BLE without address or stop",
            persisted.get("transport") == "ble"
            and "device_mac" not in persisted
            and "stopped_reason" not in persisted
            and "stopped_detail" not in persisted,
        )


async def _test_scan_races_applink_connect(rec: Record) -> None:
    """ensure_connected(applink) during a scan's switch must end on a live App Link backend."""
    node = FakeApplinkNode(password="secret")
    async with Svc(node, seed={"transport": "applink"}, password="secret") as svc:
        old = ble_main.state.ble_adapter
        assert old is not None
        assert old.name == "applink"
        real_disconnect = old.disconnect

        async def slow_disconnect() -> bool:
            await asyncio.sleep(0.05)  # the switch holds its lock while the connect arrives
            return await real_disconnect()

        old.disconnect = slow_disconnect  # type: ignore[method-assign]  # test seam
        scan = asyncio.create_task(svc.client.get("/api/ble/devices"))
        await asyncio.sleep(0.01)
        body = await svc.connect_applink()
        await scan
        final = ble_main.state.ble_adapter
        rec(
            "App Link connect during a scan switch ends connected on an App Link backend",
            body.get("success") is True
            and final is not None
            and final.name == "applink"
            and final.is_connected,
        )


async def _test_error_codes(rec: Record) -> None:
    node = FakeApplinkNode(password="right")
    async with Svc(node, password="wrong") as svc:
        body = await svc.connect_applink()
        rec("wrong password -> error_code auth_failed", body.get("error_code") == "auth_failed")
        rec(
            "the failed user connect persists the stop (nothing retries the lockout)",
            svc.state_file().get("stopped_reason") == "auth_failed",
        )
        ble_main.credentials.clear()
        body = await svc.connect_applink()
        rec("no password -> error_code no_password", body.get("error_code") == "no_password")
        rec(
            "no_password is not persisted",
            svc.state_file().get("stopped_reason") is None,
        )
        node.refuse_logins_with = 4403
        ble_main.credentials.set("right")
        body = await svc.connect_applink()
        rec("4403 -> error_code applink_off", body.get("error_code") == "applink_off")
        node.refuse_logins_with = None
        await node.stop()
        body = await svc.connect_applink()
        rec("connection refused -> error_code refused", body.get("error_code") == "refused")
        node._server = None  # already stopped; Svc.__aexit__ must not stop it twice


async def _test_register_frame_over_applink(rec: Record) -> None:
    node = FakeApplinkNode()
    async with Svc(node, password="secret") as svc:
        await svc.connect_applink()
        # App Link caps a node message at MAX_OUT (257) bytes, so a register
        # frame arrives whole up to 257 bytes: here 254 chars of JSON, past the 244 clamp.
        pad = "x" * 212
        frame = ("D" + json.dumps({"TYP": "I", "CALL": "DK5EN-1", "pad": pad})).encode()
        rec(f"register JSON is > 244 chars ({len(frame) - 1})", len(frame) - 1 > 244)
        await node.send_frame(frame)
        got = await _wait_until(lambda: "I" in ble_main.state.register_cache)
        cached = ble_main.state.register_cache.get("I", {})
        rec(
            "the long register frame lands complete in register_cache",
            got and cached.get("pad") == pad and cached.get("CALL") == "DK5EN-1",
        )


def _test_state_file(rec: Record) -> None:
    saved = ble_state.BLE_STATE_FILE
    with tempfile.TemporaryDirectory() as tmp:
        path = pathlib.Path(tmp) / "ble_state.json"
        ble_state.BLE_STATE_FILE = path
        try:
            path.write_text(json.dumps({"ble_pin": 123456, "transport": "applink", "extra": [1]}))
            path.chmod(0o644)
            ble_state._save_ble_state("192.168.1.20", "DK5EN-1")
            data = json.loads(path.read_text())
            rec(
                "state file: merge-on-save keeps ble_pin, transport and unknown keys",
                data.get("ble_pin") == 123456
                and data.get("transport") == "applink"
                and data.get("extra") == [1]
                and data.get("device_mac") == "192.168.1.20",
            )
            rec(
                "state file: re-written as 0600 (a wider file is tightened)",
                stat.S_IMODE(path.stat().st_mode) == 0o600,
            )
            fresh = pathlib.Path(tmp) / "new" / "ble_state.json"
            ble_state.BLE_STATE_FILE = fresh
            ble_state._save_ble_pin(654321)
            rec(
                "state file: a new file is created 0600",
                stat.S_IMODE(fresh.stat().st_mode) == 0o600,
            )
            ble_state.BLE_STATE_FILE = path
            rec(
                "address kinds: ip / mac / uuid",
                ble_state._address_kind_of("192.168.1.20") == "ip"
                and ble_state._address_kind_of("AA:BB:CC:DD:EE:FF") == "mac"
                and ble_state._address_kind_of("F4FAC724-A414-5DD6-1B9A-EE2C75A723EB") == "uuid"
                and ble_state._address_kind_of("999.1.1.1") == "mac",
            )
            ble_state._update_ble_state(stopped_reason="taken_over", stopped_detail="ble")
            ble_state._clear_ble_state()  # user disconnect
            data = json.loads(path.read_text())
            rec(
                "user disconnect: drops device and stop, keeps ble_pin and transport",
                "device_mac" not in data
                and "stopped_reason" not in data
                and data.get("ble_pin") == 123456
                and data.get("transport") == "applink",
            )
            path.write_text(json.dumps({"device_mac": "AA:BB:CC:DD:EE:FF"}))
            ble_state._clear_ble_state()
            rec("user disconnect: nothing left -> file removed", not path.exists())
        finally:
            ble_state.BLE_STATE_FILE = saved


async def run_transport_manager_tests() -> bool:
    """Run the transport-switch suite. True iff every case passed."""
    if has_console:
        print("\n🧪 Testing transport_manager:")
        print("=" * 55)
    results: list[tuple[str, bool]] = []

    def _record(label: str, ok: bool) -> None:
        results.append((label, ok))
        if has_console:
            print(f"{'✅ PASS' if ok else '❌ FAIL'} | {label}")

    cases: list[Callable[[Record], Awaitable[None]]] = [
        _test_switch_detaches,
        _test_stop_zero_retries,
        _test_takeover_persisted,
        _test_retry_after_floor,
        _test_awaiting_credentials,
        _test_credentials_with_stop_do_not_connect,
        _test_push_with_password_set_starts_nothing,
        _test_retry_honours_foreign_stop,
        _test_status_fields,
        _test_applink_http_guards,
        _test_scan_after_applink_disconnect,
        _test_scan_clears_stale_stop,
        _test_scan_races_applink_connect,
        _test_error_codes,
        _test_register_frame_over_applink,
    ]
    for case in cases:
        try:
            await asyncio.wait_for(case(_record), timeout=20)
        except Exception as e:  # a crashing case is a failed case, not a dead suite
            _record(f"{case.__name__} raised {type(e).__name__}: {e}", False)
    try:
        _test_state_file(_record)
    except Exception as e:
        _record(f"state file case raised {type(e).__name__}: {e}", False)

    passed = sum(1 for _, ok in results if ok)
    if has_console:
        print(f"\n🧪 transport_manager Summary: {passed}/{len(results)} tests passed")
        print("=" * 55)
    return passed == len(results)


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(run_transport_manager_tests()) else 1)

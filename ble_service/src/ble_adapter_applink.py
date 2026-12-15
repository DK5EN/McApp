"""App Link (WebSocket) transport for the BLE service.

The node sends exactly the BLE notify bytes as binary messages and accepts
exactly the BLE write bytes, so everything above the transport is shared with
the BLE backends through `BleSessionBase`. `websockets` is imported lazily
inside the methods that open a socket: a BLE-only process never loads it.

Contract: MeshCom-Firmware docs/applink-api-contract.md; plan:
doc/plans/2026-12-11_1500-applink-transport-plan.md. The close CODE is
authoritative for the disconnect reason, never the `err` body.
"""

import asyncio
import contextlib
import ipaddress
import logging
import time
from collections.abc import Callable, Mapping
from typing import Any, Literal

from .applink_proto import (
    APPLINK_PATH,
    APPLINK_PORT,
    LOGIN_TIMEOUT_S,
    MAX_IN,
    MAX_OUT,
    SILENCE_S,
    SUBPROTOCOL,
    Challenge,
    LoginOk,
    build_auth,
    build_hb,
    close_decision,
    compute_mac,
    is_allowed_host,
    parse_challenge,
    parse_control,
    parse_ok,
)
from .ble_session import BleSessionBase
from .ble_types import (
    DISCONNECT_LOST,
    OPEN_HELLO,
    BackendUnsupportedError,
    BLEDevice,
    ConnectionState,
    DisconnectInfo,
    EnsureConnectedResult,
)
from .reconnect_policy import NET_UNREACHABLE_CODE, is_local_network_error

logger = logging.getLogger(__name__)

CONNECT_TIMEOUT_S = 5.0
_HTTP_BUSY = 503
_LOGIN_TYPES = frozenset({"chal", "ok", "auth", "hb", "bye"})  # known `t`; `err` is skipped
_LOGIN_CODES = frozenset({"auth_failed", "applink_off", "locked_out"})


class _LoginError(Exception):
    """Login did not complete; carries the disconnect decision."""

    def __init__(self, info: DisconnectInfo, text: str) -> None:
        super().__init__(text)
        self.info = info


class ApplinkAdapter(BleSessionBase):
    """App Link backend on top of a WebSocket."""

    name: Literal["bluez", "bleak", "applink"] = "applink"
    address_kind: Literal["mac", "uuid", "ip"] = "ip"
    capabilities: Mapping[str, bool] = {"pair": False, "unpair": False}

    def __init__(  # noqa: PLR0913  # backend kwargs plus the test-injectable allowlist
        self,
        notification_callback: Callable[[bytes], None] | None = None,
        hello_bytes: bytes = OPEN_HELLO,
        register_lookup: Callable[[], Mapping[str, Mapping[str, Any]]] | None = None,
        password_lookup: Callable[[], str | None] = lambda: None,
        port: int = APPLINK_PORT,
        *,
        host_allowed: Callable[[str], bool] = is_allowed_host,
    ) -> None:
        super().__init__(hello_bytes, notification_callback, register_lookup)
        self._password_lookup = password_lookup
        self.port = port
        self._host_allowed = host_allowed
        self.silence_s = SILENCE_S  # tests shorten it
        self.last_disconnect: DisconnectInfo | None = None
        self.challenge: Challenge | None = None
        self.login: LoginOk | None = None
        self._ws: Any = None
        self._reader_task: asyncio.Task[None] | None = None
        self._connect_lock = asyncio.Lock()
        self._connect_gen = 0  # bumped by disconnect(): a connect that began earlier is void
        self._pending_ws: Any = None  # socket of a login in progress, closed by disconnect()

    # -- transport hooks ----------------------------------------------------

    def _gatt_ready(self) -> bool:
        return self._ws is not None and self.login is not None

    async def _gatt_write(self, data: bytes) -> None:
        if len(data) > MAX_IN:
            raise ValueError(f"frame of {len(data)} bytes exceeds App Link limit {MAX_IN}")
        if self._ws is None:
            raise RuntimeError("Not connected")
        await self._ws.send(bytes(data))

    def _on_disconnect_detected(self, info: DisconnectInfo = DISCONNECT_LOST) -> None:
        if self._status.state == ConnectionState.DISCONNECTING:
            return  # our own disconnect() is running: no reconnect ladder for it
        super()._on_disconnect_detected(info)

    def _drop_transport_handles(self) -> None:
        self._ws = None
        self.login = None
        task, self._reader_task = self._reader_task, None
        if task is not None and not task.done() and task is not asyncio.current_task():
            task.cancel()

    # -- backend surface ----------------------------------------------------

    @property
    def is_busy(self) -> bool:
        return self._connect_lock.locked()

    def normalize_address(self, address: str) -> str:
        text = address.strip()
        try:
            ipaddress.IPv4Address(text)
        except ValueError as e:
            raise ValueError(f"not an IPv4 address: {text!r}") from e
        if not self._host_allowed(text):
            raise ValueError(f"host not allowed (not a private LAN address): {text!r}")
        return text

    def reset_bus(self) -> None:
        """No bus to reset."""

    async def start_notify(self) -> None:
        """The reader task runs from connect()."""

    async def pair(self, mac: str) -> bool:  # noqa: ARG002 - backend protocol signature
        raise BackendUnsupportedError("App Link has no pairing")

    async def unpair(self, mac: str) -> bool:  # noqa: ARG002 - backend protocol signature
        raise BackendUnsupportedError("App Link has no pairing")

    async def scan(
        self,
        timeout: float = 5.0,  # noqa: ASYNC109, ARG002 - protocol signature
        prefix: str = "",  # noqa: ARG002 - protocol signature
    ) -> list[BLEDevice]:
        return []

    async def connect(self, mac: str, max_retries: int = 1) -> bool:  # noqa: ARG002 - never retries
        return (await self.ensure_connected(mac)).success

    async def ensure_connected(
        self,
        mac: str,
        pin: int | None = None,  # noqa: ARG002 - the node ignores the BLE PIN on App Link
        *,
        user_initiated: bool = False,  # noqa: ARG002 - accepted and ignored
    ) -> EnsureConnectedResult:
        host = self.normalize_address(mac)
        gen = self._connect_gen
        async with self._connect_lock:
            if self.is_connected and self._connected_mac == host and self._gatt_ready():
                return EnsureConnectedResult(success=True, stage="already_connected")
            if self.is_connected:
                await self._disconnect_internal()
            password = self._password_lookup()
            if not password:
                self._status.state = ConnectionState.ERROR
                self._status.error = "No App Link password"
                self.last_disconnect = DisconnectInfo("no_password", stop=True)
                return EnsureConnectedResult(
                    success=False,
                    stage="credentials",
                    error_name="no_password",
                    error_text="no App Link password available",
                )
            self._status.state = ConnectionState.CONNECTING
            self._status.error = None
            try:
                ws = await self._open_and_login(host, password, gen)
            except _LoginError as e:
                if gen != self._connect_gen:
                    return self._cancelled()
                return self._fail(e.info, str(e))
            except BaseException:  # task cancelled mid-login: leave no half-open state
                self._reset_connect_state()
                raise
            if gen != self._connect_gen:  # disconnect() ran while we logged in
                await self._close_quietly(ws, 1000)
                return self._cancelled()
            self._mark_connected(host, ws)
            return EnsureConnectedResult(success=True, stage="connected")

    def _reset_connect_state(self) -> None:
        self.challenge = None
        self.login = None
        self._status.state = ConnectionState.DISCONNECTED

    def _cancelled(self) -> EnsureConnectedResult:
        self._reset_connect_state()
        self.last_disconnect = DisconnectInfo("user", stop=True)
        return EnsureConnectedResult(
            success=False,
            stage="connect",
            error_name="cancelled",
            error_text="disconnect requested during connect",
        )

    def _fail(self, info: DisconnectInfo, text: str) -> EnsureConnectedResult:
        quiet = info.code == NET_UNREACHABLE_CODE  # retried every 10 s while our network is down
        (logger.debug if quiet else logger.warning)(
            "App Link connect failed: %s (%s)", info.code, text
        )
        self.last_disconnect = info
        self.challenge = None
        self.login = None
        self._status.state = ConnectionState.ERROR
        self._status.error = text
        stage = "login" if info.code in _LOGIN_CODES else "connect"
        return EnsureConnectedResult(
            success=False, stage=stage, error_name=info.code, error_text=text
        )

    async def _open_and_login(self, host: str, password: str, gen: int) -> Any:
        from websockets.asyncio.client import connect  # noqa: PLC0415 - lazy by design
        from websockets.exceptions import (  # noqa: PLC0415 - lazy by design
            ConnectionClosed,
            InvalidHandshake,
            InvalidStatus,
            NegotiationError,
        )
        from websockets.typing import Subprotocol  # noqa: PLC0415

        url = f"ws://{host}:{self.port}{APPLINK_PATH}"
        try:
            ws = await connect(
                url,
                subprotocols=[Subprotocol(SUBPROTOCOL)],
                compression=None,
                max_size=MAX_OUT,
                ping_interval=None,
                open_timeout=CONNECT_TIMEOUT_S,
                proxy=None,  # a LAN node is reached directly, never via HTTP(S)_PROXY
            )
        except ConnectionRefusedError as e:
            raise _LoginError(DisconnectInfo("refused", stop=False), "connection refused") from e
        except InvalidStatus as e:
            if e.response.status_code == _HTTP_BUSY:  # ESP32: both client slots taken
                raise _LoginError(
                    DisconnectInfo("node_busy", stop=False, retry_after_s=10.0), "node busy (503)"
                ) from e
            raise _LoginError(DisconnectInfo("protocol", stop=True), "handshake rejected") from e
        except NegotiationError as e:
            raise _LoginError(DisconnectInfo("protocol", stop=True), "handshake rejected") from e
        except (InvalidHandshake, OSError, TimeoutError) as e:  # e.g. accepted, then closed
            # This host has no route out (ENETUNREACH/ENETDOWN): not the node's fault, so the
            # reconnect loop waits for the network instead of spending attempts.
            info = (
                DisconnectInfo(NET_UNREACHABLE_CODE, stop=False, detail="no route out")
                if is_local_network_error(e)
                else DISCONNECT_LOST
            )
            raise _LoginError(info, f"{type(e).__name__}: {e}") from e
        if ws.subprotocol != SUBPROTOCOL:  # websockets accepts a server that selects none
            await self._close_quietly(ws, 1002)
            raise _LoginError(DisconnectInfo("protocol", stop=True), "no App Link subprotocol")
        if gen != self._connect_gen:  # disconnect() ran while the socket opened
            await self._close_quietly(ws, 1000)
            raise _LoginError(DisconnectInfo("user", stop=True), "disconnect requested")
        self._pending_ws = ws
        try:
            await self._login(ws, host, password)
        except ConnectionClosed as e:
            code = e.rcvd.code if e.rcvd is not None else None
            raise _LoginError(close_decision(code, None), f"closed {code}") from e
        except BaseException:
            await self._close_quietly(ws, 1000)
            raise
        finally:
            self._pending_ws = None
        return ws

    async def _recv_control(self, ws: Any, deadline: float) -> dict[str, Any]:
        """Next text control message before `deadline`; unknown/err frames are skipped."""
        while True:
            try:
                msg = await asyncio.wait_for(ws.recv(), max(0.0, deadline - time.monotonic()))
            except TimeoutError as e:
                raise _LoginError(DISCONNECT_LOST, "login timeout") from e
            if isinstance(msg, bytes):
                raise _LoginError(DisconnectInfo("protocol", stop=True), "binary during login")
            ctl = parse_control(msg)
            if ctl is not None and ctl["t"] in _LOGIN_TYPES:
                return ctl  # an unknown `t` is skipped (contract section 3)

    async def _login(self, ws: Any, host: str, password: str) -> None:
        protocol = DisconnectInfo("protocol", stop=True)
        deadline = time.monotonic() + LOGIN_TIMEOUT_S
        try:
            chal = parse_challenge(await self._recv_control(ws, deadline))
            mac_hex = compute_mac(password, chal.nonce)
        except ValueError as e:
            raise _LoginError(protocol, "malformed challenge") from e
        self.challenge = chal
        await ws.send(build_auth(mac_hex))
        try:
            self.login = parse_ok(await self._recv_control(ws, deadline))
        except ValueError as e:
            raise _LoginError(protocol, "malformed ok") from e
        logger.info(
            "App Link login ok host=%s call=%s fw=%s caps=%s",
            host,
            chal.call,
            chal.fw,
            sorted(self.login.caps),
        )

    def _mark_connected(self, host: str, ws: Any) -> None:
        self._ws = ws
        self._connected_mac = host
        self._status.state = ConnectionState.CONNECTED
        self._status.error = None
        self._last_a0_write_monotonic = None
        call = self.challenge.call if self.challenge else None
        self._status.device = BLEDevice(name=call or host, address=host, connected=True)
        self._status.last_activity = time.time()
        self.last_disconnect = None
        self._start_keepalive()
        self._start_dst_check()
        self._reader_task = asyncio.create_task(self._reader(ws))

    # -- reader -------------------------------------------------------------

    async def _reader(self, ws: Any) -> None:
        from websockets.exceptions import ConnectionClosed  # noqa: PLC0415 - lazy by design

        bye: dict[str, Any] | None = None
        info: DisconnectInfo
        try:
            while True:
                msg = await asyncio.wait_for(ws.recv(), self.silence_s)
                self._status.last_activity = time.time()
                if isinstance(msg, bytes):
                    self._deliver(msg)
                    continue
                ctl = parse_control(msg)
                if ctl is None:
                    continue
                if ctl["t"] == "hb":
                    await ws.send(build_hb())
                elif ctl["t"] == "bye":
                    bye = ctl
        except TimeoutError:
            logger.warning("App Link silence for %.1f s, closing", self.silence_s)
            info = DisconnectInfo("lost", stop=False, detail="heartbeat timeout")
            await self._close_quietly(ws, 1001)
        except ConnectionClosed as e:
            code = e.rcvd.code if e.rcvd is not None else None
            logger.info("App Link closed code=%s", code)
            info = close_decision(code, bye)
        except Exception:
            logger.exception("App Link reader failed")
            info = DISCONNECT_LOST
            await self._close_quietly(ws, 1011)
        if ws is self._ws:  # an own disconnect() forgets the socket first: no callback
            self.last_disconnect = info
            self._on_disconnect_detected(info)

    def _deliver(self, payload: bytes) -> None:
        if self.notification_callback is None:
            return
        try:
            self.notification_callback(payload)
        except Exception:
            logger.exception("Notification callback error")

    # -- disconnect ---------------------------------------------------------

    @staticmethod
    async def _close_quietly(ws: Any, code: int) -> None:
        with contextlib.suppress(Exception):
            await asyncio.wait_for(ws.close(code), timeout=2.0)

    async def disconnect(self) -> bool:
        self._connect_gen += 1  # voids a connect in progress; it closes its own socket
        pending = self._pending_ws
        if pending is not None:
            await self._close_quietly(pending, 1000)  # ends the login at once
        async with self._connect_lock:
            return await self._disconnect_internal()

    async def _disconnect_internal(self) -> bool:
        if self._status.state == ConnectionState.DISCONNECTED:
            return True
        self._status.state = ConnectionState.DISCONNECTING
        ws, reader = self._ws, self._reader_task
        self._ws = None  # before any await: the reader must see a close as ours
        self._reader_task = None
        self.login = None
        try:
            for attr in ("_keepalive_task", "_dst_check_task"):
                task = getattr(self, attr)
                if task and not task.done():
                    task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await task
                setattr(self, attr, None)
            if ws is not None:
                await self._close_quietly(ws, 1000)
            if reader is not None and not reader.done():
                reader.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await reader
        finally:  # a cancelled disconnect must not leave the state at DISCONNECTING
            if reader is not None and not reader.done():
                reader.cancel()
            self._connected_mac = None
            self._status.device = None
            self._last_a0_write_monotonic = None
            self._status.state = ConnectionState.DISCONNECTED
            self.last_disconnect = DisconnectInfo("user", stop=True)
        return True

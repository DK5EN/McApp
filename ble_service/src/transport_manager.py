"""Runtime transport switch for the BLE service: BLE backend <-> App Link backend.

`TransportManager` owns the active backend; `main.py` keeps `state.ble_adapter` pointing
at it, so every route keeps working through `_adapter()`. This module never imports
`main`. A swap detaches the OLD backend's disconnect callback first, so a late
disconnect from a backend nobody uses any more cannot start a reconnect ladder.

The small helpers below are the policy for "why did the link end": `error_code_for`
maps the App Link stages to the wire codes, `pop_last_disconnect` reads (and clears)
what an App Link backend recorded about its last failed attempt.
"""

import asyncio
import functools
import ipaddress
import logging
from collections.abc import Awaitable, Callable, Mapping
from typing import Any, Literal

from .applink_proto import is_allowed_host
from .applink_routes import CredentialStore
from .ble_backend import create_backend
from .ble_session import BleSessionBase
from .ble_state import _clear_ble_state, _update_ble_state
from .ble_types import (
    DEVICE_NOT_FOUND_MSG,
    BleBackend,
    DisconnectInfo,
    EnsureConnectedResult,
)
from .post_connect import cancel_clock_sync
from .weblite import HTTPException

logger = logging.getLogger("ble_service.src.main")

TransportKind = Literal["ble", "applink"]
StopTarget = tuple[TransportKind, str]  # (transport, address) persisted together with a stop

# `error_name` values of the App Link stages ("credentials" / "login" / "connect") that
# are forwarded verbatim as `error_code` (same words as `DisconnectInfo.code`).
APPLINK_ERROR_CODES = frozenset(
    {
        "auth_failed",
        "applink_off",
        "locked_out",
        "taken_over",
        "refused",
        "protocol",
        "no_password",
        "node_busy",
    }
)


def error_code_for(result: EnsureConnectedResult) -> str | None:
    """The App Link `error_code` for a failed result, or None for the BLE mapping."""
    if result.stage in ("credentials", "login", "connect") and result.error_name in (
        APPLINK_ERROR_CODES
    ):
        return result.error_name
    return None


_ERROR_CODE_DEVICE_NOT_FOUND = "device_not_found"
ERROR_CODE_CONNECT_FAILED = "connect_failed"
_ERROR_CODE_PAIR_FAILED = "pair_failed"
_ERROR_CODE_GATT_FAILED = "gatt_failed"


def error_code_for_result(result: EnsureConnectedResult) -> str:
    """Map a failed `EnsureConnectedResult` to a machine-readable
    `error_code` for `EnsureConnectedResponse` (Wave B).

    | stage                        | error_code          |
    |-------------------------------|---------------------|
    | connect (device not found)    | device_not_found    |
    | connect (any other failure)   | connect_failed      |
    | pair                          | pair_failed         |
    | gatt / gatt_post_pair         | gatt_failed         |
    | (unrecognised future stage)   | connect_failed      |

    `pin_required`, `timeout` and `busy` are NOT produced here -- they are
    detected/handled by the route itself: `pin_required` is a disconnect
    shortly after send_hello(), which only makes sense AFTER
    `ensure_connected()` has already reported success; `timeout` is this
    route's own `asyncio.wait_for` deadline; `busy` is the synchronous
    is_busy guard at the top of the route, surfaced as a 409 rather than this
    response body. Mirrored (not imported -- ble_service and mcapp are
    separate processes) into `src/mcapp/ble_client_remote.py`'s
    `ensure_connected()`, which forwards this string unchanged to the
    browser -- see the error_code wire-vocabulary note above STATUS_CONNECTED.
    """
    if (applink_code := error_code_for(result)) is not None:
        return applink_code
    if result.stage == "connect":
        # `DEVICE_NOT_FOUND_MSG` lives in ble_types.py, imported
        # (rather than a duplicated literal here) for the same reason
        # `_is_device_not_found_error` shares it with `_attempt_connection`:
        # a second copy of this string could silently drift from the one
        # that actually gets raised.
        if result.error_text and DEVICE_NOT_FOUND_MSG in result.error_text:
            return _ERROR_CODE_DEVICE_NOT_FOUND
        return ERROR_CODE_CONNECT_FAILED
    if result.stage == "pair":
        return _ERROR_CODE_PAIR_FAILED
    if result.stage in ("gatt", "gatt_post_pair"):
        return _ERROR_CODE_GATT_FAILED
    return ERROR_CODE_CONNECT_FAILED


def literal_ipv4(address: str) -> str | None:
    """`address` stripped if it is a literal IPv4, else None (mcapp checks private ranges)."""
    text = address.strip()
    try:
        ipaddress.IPv4Address(text)
    except ValueError:
        return None
    return text


def pop_last_disconnect(backend: BleBackend) -> DisconnectInfo | None:
    """What an App Link backend recorded about its last failure; read once, then cleared."""
    info = getattr(backend, "last_disconnect", None)
    if not isinstance(info, DisconnectInfo):
        return None
    backend.last_disconnect = None  # type: ignore[attr-defined]  # only App Link has the slot
    return info


def raise_if_busy(adapter: BleBackend, code: str, device_name: str | None) -> None:
    """HTTP 409 when another operation holds the backend (`code` is reason and error_code)."""
    if adapter.is_busy:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Cannot connect: another BLE operation is in progress",
                "reason": code,
                "error_code": code,
                "device_name": device_name,
            },
        )


class TransportManager:
    """Builds, swaps and owns the active node backend."""

    def __init__(  # noqa: PLR0913 - the brief's keyword-only constructor
        self,
        *,
        ble_kind: str | None,
        notification_callback: Callable[[bytes], None],
        register_lookup: Callable[[], Mapping[str, Mapping[str, Any]]],
        hello_bytes: bytes,
        credentials: CredentialStore,
        on_disconnect: Callable[[DisconnectInfo], None],
    ) -> None:
        self._ble_kind = ble_kind
        self._notification_callback = notification_callback
        self._register_lookup = register_lookup
        self.hello_bytes = hello_bytes  # kept current by the PIN route
        self.pairing_passkey = 0
        self._credentials = credentials
        self._on_disconnect = on_disconnect
        self._backend: BleBackend | None = None
        self._kind: TransportKind = "ble"
        self._switch_lock = asyncio.Lock()
        self.host_allowed: Callable[[str], bool] = is_allowed_host  # tests dial loopback

    def applink_host(self, address: str) -> str | None:
        """`address` if App Link may dial it (literal private IPv4), else None."""
        host = literal_ipv4(address)
        return host if host is not None and self.host_allowed(host) else None

    def require_applink_host(self, address: str) -> str:
        """`applink_host` or HTTP 400: nothing may be persisted for a host App Link refuses."""
        host = self.applink_host(address)
        if host is None:
            raise HTTPException(status_code=400, detail="App Link needs a private IPv4 address")
        return host

    @property
    def transport(self) -> TransportKind:
        return self._kind

    @property
    def backend(self) -> BleBackend:
        if self._backend is None:
            raise RuntimeError("no backend built yet")
        return self._backend

    def build(self, kind: TransportKind) -> BleBackend:
        """Create the backend for `kind`, wire the disconnect callback, make it active."""
        if kind == "applink":
            backend = create_backend(
                "applink",
                notification_callback=self._notification_callback,
                hello_bytes=self.hello_bytes,
                register_lookup=self._register_lookup,
                password_lookup=self._credentials.get,
                host_allowed=self.host_allowed,
            )
        else:
            backend = create_backend(
                self._ble_kind,
                notification_callback=self._notification_callback,
                hello_bytes=self.hello_bytes,
                register_lookup=self._register_lookup,
            )
        backend.pairing_passkey = self.pairing_passkey
        if isinstance(backend, BleSessionBase):  # every backend derives from it
            backend._disconnect_callback = functools.partial(  # noqa: SLF001 - framework wiring
                self._backend_disconnected, backend
            )
        self._backend = backend
        self._kind = kind
        return backend

    def _backend_disconnected(self, backend: BleBackend, info: DisconnectInfo) -> None:
        """A backend's disconnect callback: drop its clock-sync task, then tell `main`."""
        cancel_clock_sync(backend)
        self._on_disconnect(info)

    async def switch(self, kind: TransportKind) -> BleBackend:
        """Make `kind` active. Same kind: no-op. Otherwise detach, disconnect, rebuild."""
        async with self._switch_lock:  # a second switch re-checks the kind once it gets in
            if kind == self._kind and self._backend is not None:
                return self._backend
            old = self._backend
            if old is not None:
                cancel_clock_sync(old)
                if isinstance(old, BleSessionBase):
                    old._disconnect_callback = None  # noqa: SLF001 - detach BEFORE disconnecting
                try:
                    await old.disconnect()
                except Exception:
                    logger.exception("Old backend failed to disconnect during a transport switch")
                reset_bus = getattr(old, "reset_bus", None)
                if callable(reset_bus):
                    reset_bus()
            logger.info("Transport switch: %s -> %s", self._kind, kind)
            return self.build(kind)


async def scan_adapter_or_409(
    app_state: Any,
    adapter: BleBackend,
    push_status: Callable[..., None],
    cancel_background: Callable[[], Awaitable[None]] | None = None,
) -> BleBackend:
    """The adapter a BLE scan runs on (`app_state` is main's `state`).

    An App Link backend that is connected or busy refuses (409 `applink_active`). An idle
    one (e.g. after the operator disconnected) is swapped for BLE via the serialised
    switch. Transport and address change together: the persisted address and stop are
    forgotten with `transport` set to "ble", the in-RAM stop is lifted (it would abort the
    reconnect ladder) and a `disconnected` status event tells the webapp.

    A running reconnect/startup retry loop does not refuse the switch when
    `cancel_background` is given: the operator choosing BLE preempts an App Link node
    that is being chased for as long as it takes (INC-148). The task is cancelled and
    awaited, then the checks run again.
    """
    if adapter.name != "applink":
        return adapter
    tasks = (app_state.auto_connect_task, app_state.reconnect_task)
    background = app_state.reconnecting or any(t is not None and not t.done() for t in tasks)
    if background and cancel_background is not None and not adapter.is_connected:
        await cancel_background()
        background = False
    if adapter.is_connected or adapter.is_busy or background or app_state.manager is None:
        raise HTTPException(status_code=409, detail="applink_active")
    manager: TransportManager = app_state.manager
    new = await manager.switch("ble")  # no await below: nothing slips in before the persist
    _clear_ble_state()
    _update_ble_state(transport="ble", stopped_reason=None, stopped_detail=None)
    app_state.stop_reason = app_state.stop_detail = None
    # RAM matches disk: no App Link address on /api/ble/status, no held App Link connect.
    app_state.last_connected_mac = app_state.last_connected_name = None
    app_state.connect_held_for_password = False
    push_status("disconnected")
    return new

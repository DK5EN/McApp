"""Runtime transport switch for the BLE service: BLE backend <-> App Link backend.

`TransportManager` owns the active backend; `main.py` keeps `state.ble_adapter` pointing
at it, so every route keeps working through `_adapter()`. This module never imports
`main`. A swap detaches the OLD backend's disconnect callback first, so a late
disconnect from a backend nobody uses any more cannot start a reconnect ladder.

The small helpers below are the policy for "why did the link end": `error_code_for`
maps the App Link stages to the wire codes, `pop_last_disconnect` reads (and clears)
what an App Link backend recorded about its last failed attempt.
"""

import ipaddress
import logging
from collections.abc import Callable, Mapping
from typing import Any, Literal

from .applink_routes import CredentialStore
from .ble_backend import create_backend
from .ble_session import BleSessionBase
from .ble_types import BleBackend, DisconnectInfo, EnsureConnectedResult

logger = logging.getLogger("ble_service.src.main")

TransportKind = Literal["ble", "applink"]

# `error_name` values of the App Link stages ("credentials" / "login" / "connect") that
# are forwarded verbatim as `error_code` (same words as `DisconnectInfo.code`).
APPLINK_ERROR_CODES = frozenset(
    {"auth_failed", "applink_off", "locked_out", "taken_over", "refused", "protocol", "no_password"}
)


def error_code_for(result: EnsureConnectedResult) -> str | None:
    """The App Link `error_code` for a failed result, or None for the BLE mapping."""
    if result.stage in ("credentials", "login", "connect") and result.error_name in (
        APPLINK_ERROR_CODES
    ):
        return result.error_name
    return None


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
            backend._disconnect_callback = self._on_disconnect  # noqa: SLF001 - framework wiring
        self._backend = backend
        self._kind = kind
        return backend

    async def switch(self, kind: TransportKind) -> BleBackend:
        """Make `kind` active. Same kind: no-op. Otherwise detach, disconnect, rebuild."""
        if kind == self._kind and self._backend is not None:
            return self._backend
        old = self._backend
        if old is not None:
            if isinstance(old, BleSessionBase):
                old._disconnect_callback = None  # noqa: SLF001 - detach BEFORE disconnecting
            try:
                await old.disconnect()
            except Exception:
                logger.exception("Old backend failed to disconnect during a transport switch")
        logger.info("Transport switch: %s -> %s", self._kind, kind)
        return self.build(kind)

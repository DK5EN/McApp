"""App Link additions to `BLEClientRemote`: password push, discovery, composite connect.

A mixin so ble_client_remote.py (a pinned file) does not grow. The password is
handed to ble_service over the X-API-Key localhost channel; it is never logged,
and no exception text built here contains it.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from http import HTTPStatus
from typing import TYPE_CHECKING, Any, cast

from .ble_client import BLEMode, BLEStatus, ConnectionState

logger = logging.getLogger("mcapp.ble_client_remote")

_DISCOVER_HTTP_SLACK_S = 5.0
ERROR_CODE_APPLINK_ACTIVE = "applink_active"  # ble_service's 409 detail for a scan, mirrored
_APPLINK_ACTIVE_TEXT = (
    "App Link is the active connection; disconnect it to scan for Bluetooth devices"
)
_RECONNECTING_TEXT = (
    "Cannot scan: the backend is reconnecting to the device. "
    "Wait for reconnect to finish or cancel it first."
)


class ApplinkClientMixin:
    """App Link credential, discovery and connect calls of the remote BLE client."""

    if TYPE_CHECKING:
        _status: BLEStatus
        _last_connect_attempt: float
        _credentials_task: asyncio.Task[None] | None

        async def _request(  # noqa: PLR0913 - mirrors BLEClientRemote._request
            self,
            method: str,
            endpoint: str,
            data: dict[str, Any] | None = None,
            *,
            retries: int = ...,
            retry_delay: float = ...,
            request_timeout: float | None = None,
            quiet: bool = False,
        ) -> dict[str, Any]: ...

        async def _publish_status(
            self, command: str, result: str, msg: str, *, error_code: str | None = None
        ) -> None: ...

        def _arm_ble_register_reconciler(self, *, reason: str) -> None: ...

    def _log_unreachable(self, message: str, *args: object, level: int = logging.WARNING) -> None:
        """Log at `level`, at DEBUG on a BLE-disabled box (no ble_service is normal there)."""
        disabled = self._status.mode == BLEMode.DISABLED
        logger.log(logging.DEBUG if disabled else level, message, *args)

    def _scan_refusal(self, exc: Exception) -> tuple[str, str | None]:
        """User text and `error_code` for a scan ble_service refused with HTTP 409."""
        if getattr(exc, "reason", "") == ERROR_CODE_APPLINK_ACTIVE:
            return _APPLINK_ACTIVE_TEXT, ERROR_CODE_APPLINK_ACTIVE
        return _RECONNECTING_TEXT, None

    async def _cancel_credentials_task(self) -> None:
        """Cancel a pending credentials push/retry (stop path)."""
        task = self._credentials_task
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        self._credentials_task = None

    async def push_applink_credentials(self, password: str) -> bool | None:
        """POST the password to ble_service. True ok, False rejected (400), None unreachable."""
        from .ble_client_remote import BLEServiceError  # noqa: PLC0415 - circular import

        try:
            response = await self._request(
                "POST", "/api/applink/credentials", {"password": password}, retries=1, quiet=True
            )
        except BLEServiceError as exc:
            if exc.status_code == HTTPStatus.BAD_REQUEST:
                return False
            logger.warning("App Link credential push failed (HTTP %s)", exc.status_code)
            return None
        except Exception as exc:
            logger.warning("App Link credential push failed (%s)", type(exc).__name__)
            return None
        return bool(response.get("ok", False))

    async def clear_applink_credentials(self) -> bool:
        """DELETE the password at ble_service; False when it could not be reached."""
        try:
            response = await self._request(
                "DELETE", "/api/applink/credentials", retries=1, quiet=True
            )
        except Exception as exc:
            logger.warning("App Link credential clear failed (%s)", type(exc).__name__)
            return False
        return bool(response.get("ok", True))

    async def discover_applink(
        self,
        timeout: float = 3.0,  # noqa: ASYNC109 - public API takes timeout
    ) -> dict[str, Any]:
        """Ask ble_service to browse for App Link nodes (`{"nodes": [...], "error": ...}`)."""
        return await self._request(
            "GET",
            f"/api/applink/discover?timeout={timeout}",
            retries=0,
            request_timeout=timeout + _DISCOVER_HTTP_SLACK_S,
        )

    async def ensure_connected(
        self, device_address: str, pin: int | None = None, transport: str = "ble"
    ) -> dict[str, Any]:
        """Connect via ble_service's implicit-pairing composite (Wave B).

        Not part of `BLEClientBase` -- `ble_client.py`/`ble_client_disabled.py`
        are out of scope this wave, so this is a `BLEClientRemote`-only
        addition. `sse_routes/deploy.py`'s forwarding route already guards
        with `hasattr(ble, "ensure_connected")` (same pattern as
        `set_ble_pin`), so BLE-disabled mode degrades to a clean 503 instead
        of an AttributeError.

        Unlike `connect()`, this folds an optional PIN into the SAME request
        instead of needing a separate `set_ble_pin()` call first, and
        forwards ble_service's machine-readable `error_code`
        (device_not_found/connect_failed/pair_failed/gatt_failed/
        pin_required/timeout, or the locally-synthesized `ERROR_CODE_BUSY`
        for a 409) unchanged to the caller -- ultimately the
        `/api/ble/ensure_connected` route in `sse_routes/deploy.py`, and from
        there Wave C's frontend.

        Deliberately has no CONNECTING-state/cooldown guard like `connect()`:
        ble_service's own `is_busy` check already answers synchronously
        (surfaced here as a 409 -> "busy"), and a cooldown would block the
        exact case `pin_required` exists to serve -- the user immediately
        retrying with the correct PIN.

        Returns a dict (not a bare bool like `connect()`) so the caller can
        see `error_code`, not just success/failure.
        """
        from .ble_client_remote import (  # noqa: PLC0415 - circular import
            CONNECT_REQUEST_TIMEOUT_S,
            ERROR_CODE_BUSY,
            BLEServiceError,
        )

        payload: dict[str, Any] = {"device_address": device_address}
        if transport == "applink":
            # Sent only for App Link: an old ble_service sees a byte-identical BLE body.
            payload["transport"] = transport
        if pin is not None:
            payload["pin"] = pin

        # The new attempt's frames (incl. failures) must not carry the previous stop.
        self._status.transport = transport
        self._status.stop_reason = self._status.stop_detail = None
        self._status.state = ConnectionState.CONNECTING
        await self._publish_status("connect BLE", "info", f"Connecting to {device_address}...")

        try:
            response = await self._request(
                "POST",
                "/api/ble/ensure_connected",
                payload,
                retries=0,  # ble_service answers "busy" synchronously; don't retry 409 here
                request_timeout=CONNECT_REQUEST_TIMEOUT_S,
            )
        except BLEServiceError as e:
            busy = e.status_code == HTTPStatus.CONFLICT
            message = (
                "Cannot connect: another BLE operation is already in progress" if busy else str(e)
            )
            error_code = ERROR_CODE_BUSY if busy else None
            logger.warning("ensure_connected error: %s", message)
            self._status.state = ConnectionState.ERROR
            self._status.error = message
            await self._publish_status(
                "connect BLE result", "error", message, error_code=error_code
            )
            return {"success": False, "message": message, "error_code": error_code}
        except Exception as e:
            logger.exception("ensure_connected error")
            self._status.state = ConnectionState.ERROR
            self._status.error = str(e)
            await self._publish_status("connect BLE result", "error", str(e))
            return {"success": False, "message": str(e), "error_code": None}

        success = cast(bool, response.get("success", False))
        message = cast(str, response.get("message", ""))
        error_code = cast("str | None", response.get("error_code"))

        if success:
            st = self._status
            st.state = ConnectionState.CONNECTED
            st.device_address = device_address
            # The cached stop belongs to the link that just got replaced; publishing it
            # with this "ok" would read as stopped in the webapp.
            st.transport, st.peer = transport, device_address
            st.stop_reason = st.stop_detail = None
            st.awaiting_credentials = False
            self._last_connect_attempt = 0
            await self._publish_status("connect BLE result", "ok", f"Connected to {device_address}")
            self._arm_ble_register_reconciler(reason="BLEClientRemote.ensure_connected succeeded")
        else:
            self._status.state = ConnectionState.ERROR
            self._status.error = message or "Connection failed"
            await self._publish_status(
                "connect BLE result", "error", self._status.error, error_code=error_code
            )

        return {"success": success, "message": message, "error_code": error_code}

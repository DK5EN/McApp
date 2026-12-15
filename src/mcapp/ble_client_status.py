"""BLE status handling for `BLEClientRemote`.

Split out of `ble_client_remote` (pure move): publishing `ble_status` frames
and folding ble_service's SSE `status` events into the client's connection
state. `BLEStatusMixin` is inherited by `BLEClientRemote`.
"""

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any

from .ble_client import BLEStatus, ConnectionState
from .util import now_ms

logger = logging.getLogger("mcapp.ble_client_remote")

# SSE `status` event `state` values and 409-response `reason` values (BLE-10).
# Mirrored (not imported — ble_service is a separate process) from
# ble_service/src/main.py's STATUS_*/REASON_* constants. Documented in
# ble_service/README.md's "Status/reason wire vocabulary" section. ⚠ these
# must stay byte-identical to ble_service's copies — changing one side without
# the other is a wire-format break.
STATUS_RECONNECTING = "reconnecting"
STATUS_RECONNECT_EXHAUSTED = "reconnect_exhausted"

# network_wait probes arrive every 10 s; the webapp's reconnect safety timer needs a frame
# at least every 120 s, so one `ble_status` per this many seconds is relayed (INC-148).
NETWORK_WAIT_PUBLISH_S = 60.0
_monotonic = time.monotonic  # a name of our own so a test can drive the clock


def scan_refusal_msg(detail: dict[str, Any]) -> str:
    """Text for ble_service's 409 `reconnecting` scan refusal."""
    attempt_no = detail.get("attempt", "?")
    max_a = detail.get("max_attempts", "?")
    dev = detail.get("device_name", "")
    if max_a == 0:  # unbounded slow / network_wait phase (INC-148)
        return f"Cannot scan: reconnecting to {dev} (attempt {attempt_no})"
    return f"Cannot scan: reconnecting to {dev} (attempt {attempt_no}/{max_a})"


class BLEStatusMixin:
    """`ble_status` publishing and SSE status-event handling."""

    # Hook for the App Link credential push; set by main.py wiring.
    on_awaiting_credentials: Callable[[], Awaitable[object]] | None = None
    _credentials_task: "asyncio.Task[None] | None" = None
    # True once the fast->slow WARNING was logged for the current reconnect run.
    _slow_phase_logged: bool = False
    # Monotonic time of the last relayed network_wait frame; None outside that phase.
    _net_wait_published_at: float | None = None

    if TYPE_CHECKING:
        message_router: Any
        _status: BLEStatus

        def _arm_ble_register_reconciler(self, *, reason: str) -> None: ...

    def transport_fields(self) -> dict[str, Any]:
        """The five additive transport keys carried by every `ble_status` frame."""
        return self._status.transport_fields()

    def _apply_transport_fields(self, status: dict[str, Any]) -> None:
        """Fold the transport keys of a ble_service status payload into `_status`.

        Missing keys fall back to their defaults (an old ble_service). Called for
        every SSE `status` event; `refresh_status` callers use it too. Schedules
        the credential hook when the service reports `awaiting_credentials`.
        """
        st = self._status
        st.transport = str(status.get("transport") or "ble")
        st.peer = status.get("peer")
        st.stop_reason = status.get("stop_reason")
        st.stop_detail = status.get("stop_detail")
        st.awaiting_credentials = bool(status.get("awaiting_credentials", False))
        if st.awaiting_credentials:
            self._schedule_credentials_hook()

    def _schedule_credentials_hook(self) -> None:
        """Run `on_awaiting_credentials` as a task: never awaited inline, one in flight."""
        hook = self.on_awaiting_credentials
        if hook is None:
            return
        task = self._credentials_task
        if task is not None and not task.done():
            return
        self._credentials_task = asyncio.create_task(self._run_credentials_hook(hook))

    @staticmethod
    async def _run_credentials_hook(hook: Callable[[], Awaitable[object]]) -> None:
        try:
            await hook()
        except Exception:
            logger.exception("on_awaiting_credentials hook failed")

    async def _publish_status(
        self, command: str, result: str, msg: str, *, error_code: str | None = None
    ) -> None:
        """Publish BLE status through message router.

        `error_code` (Wave B) is an ADDED field on the existing `result:
        "error"` frame, not a new `result` value: an old frontend keeps its
        hard-error handling unchanged and just ignores the extra field. Only
        set for the `/api/ble/ensure_connected` failure path today, so it is
        omitted (not sent as null) rather than always present, keeping every
        other caller's frame byte-identical to before.
        """
        if self.message_router:
            payload: dict[str, Any] = {
                "src_type": "BLE",
                "TYP": "blueZ",
                "command": command,
                "result": result,
                "msg": msg,
                "timestamp": now_ms(),
            }
            if error_code is not None:
                payload["error_code"] = error_code
            payload.update(self.transport_fields())
            await self.message_router.publish("ble", "ble_status", payload)

    async def _handle_connected_transition(
        self, old_state: ConnectionState, status: dict[str, Any]
    ) -> None:
        """Shared handling for every `_handle_status` transition that lands
        on CONNECTED, regardless of what state preceded it -- split out of
        `_handle_status` purely to keep that method's branch count under
        ruff's ceiling; there is no other caller.

        Device identity fields are refreshed unconditionally: the old code
        only did this on the DISCONNECTED->CONNECTED path, which meant the
        far more common CONNECTING->CONNECTED transition (see the caller's
        comment) left `device_address`/`device_name` stale until some LATER
        event happened to refresh them.

        The publish stays special-cased to DISCONNECTED->CONNECTED
        ("BLE auto-reconnected") -- every other predecessor state
        (CONNECTING, ERROR, DISCONNECTING) already got its own status frame
        on the way there (STATUS_RECONNECTING's "reconnecting BLE", or the
        error/disconnect frames above), so publishing a second "connected"
        frame here would be a duplicate, not new information. The ARM,
        however, is unconditional: whichever state preceded CONNECTED, the
        node just went through (or resumed) a hello handshake and may have a
        register set to (re-)deliver.
        """
        self._status.device_address = status.get("device_address")
        self._status.device_name = status.get("device_name")
        if old_state == ConnectionState.DISCONNECTED:
            logger.info("BLE auto-reconnected (remote service restored connection)")
            await self._publish_status("connect BLE result", "ok", "BLE auto-reconnected")
        else:
            logger.info(
                "BLE remote state changed: %s -> %s",
                old_state.value,
                ConnectionState.CONNECTED.value,
            )
        # THE 2026-08-21 regression scenario and its fleet-real cousin: this
        # transition is OBSERVED, not mcapp-initiated -- ble_service
        # reconnected on its own (auto-reconnect logic, or a restart racing
        # ours) and told us only via this SSE status event. Nothing else in
        # this client schedules a sweep for that case:
        # `connect()`/`ensure_connected()` are not on the call stack, and
        # `_rehydrate_after_sse_recovery` only fires when THIS client
        # published the loss first (`_sse_lost_published`), which a link
        # that came back on ble_service's own initiative never set.
        # ble_service always hellos on its own connect, so the burst window
        # applies the same as any other fresh connect.
        self._arm_ble_register_reconciler(reason="observed BLE reconnect (SSE status)")

    async def _publish_stop(self) -> None:
        """A disconnect with a `stop_reason` is final: not the "lost" flavour (which
        makes the webapp wait for a reconnect that will never come)."""
        st = self._status
        logger.info("BLE link stopped: %s (%s)", st.stop_reason, st.stop_detail)
        await self._publish_status("disconnect BLE", "ok", f"Link stopped: {st.stop_reason}")

    def _stop_changed(self, old_stop: str | None) -> bool:
        return bool(self._status.stop_reason) and self._status.stop_reason != old_stop

    async def _handle_disconnect(self, old_state: ConnectionState, reason: str) -> None:
        logger.info("BLE remote disconnected (was %s, reason: %s)", old_state.value, reason)
        if self._status.stop_reason:
            await self._publish_stop()
        # Don't publish "lost" if this is a user-initiated cancel
        elif reason == "reconnect_cancelled":
            await self._publish_status("disconnect BLE", "ok", "Reconnect cancelled")
        else:
            await self._publish_status(
                "disconnect BLE", "lost", "BLE connection lost (device reboot)"
            )

    def _reconnect_phase_msg(
        self, phase: str, device: str, attempt: int, max_attempts: int, next_retry: int
    ) -> str:
        """Text for a `reconnecting` event; also keeps the fast->slow WARNING latch."""
        if phase == "slow" and not self._slow_phase_logged:
            logger.warning(
                "BLE reconnect: fast attempts used up to %s, retrying every 60-300 s", device
            )
        # network_wait sits inside a slow run: it keeps the latch as it was.
        if phase != "network_wait":
            self._slow_phase_logged = phase == "slow"
        if phase == "network_wait":
            return f"Waiting for network (retrying every {next_retry} s)"
        if phase == "slow":
            return f"Reconnecting to {device} (attempt {attempt}, next try in {next_retry}s)"
        return f"Reconnecting to {device} ({attempt}/{max_attempts})"

    async def _handle_reconnecting(self, status: dict[str, Any]) -> None:
        """A `reconnecting` event: ble_service is retrying the connection."""
        self._status.state = ConnectionState.CONNECTING
        attempt = status.get("attempt", 0)
        max_attempts = status.get("max_attempts", 4)
        device_name = status.get("device_name", "")
        phase = str(status.get("phase") or "fast")
        next_retry = status.get("next_retry_in", 0)
        of = f"{attempt}/{max_attempts}" if max_attempts else str(attempt)
        if phase == "network_wait":
            logger.debug("BLE reconnecting: network_wait probe to %s", device_name)
            now = _monotonic()
            last = self._net_wait_published_at
            if last is not None and now - last < NETWORK_WAIT_PUBLISH_S:
                return  # state is folded above; the frame itself is rate limited
            self._net_wait_published_at = now
        else:
            self._net_wait_published_at = None
            logger.info("BLE reconnecting: attempt %s to %s", of, device_name)
        msg = self._reconnect_phase_msg(phase, device_name, attempt, max_attempts, next_retry)
        if self.message_router:
            await self.message_router.publish(
                "ble",
                "ble_status",
                {
                    "src_type": "BLE",
                    "TYP": "blueZ",
                    "command": "reconnecting BLE",
                    "result": "info",
                    "msg": msg,
                    "attempt": attempt,
                    "max_attempts": max_attempts,
                    "device_name": device_name,
                    "device_address": status.get("device_address", ""),
                    "next_retry_in": next_retry,
                    "phase": phase,
                    "timestamp": now_ms(),
                    **self.transport_fields(),
                },
            )

    async def _handle_status(self, data: str) -> None:
        """Handle SSE status update"""
        try:
            status: dict[str, Any] = json.loads(data)
            old_state = self._status.state
            old_stop = self._status.stop_reason
            self._apply_transport_fields(status)
            state_str = status.get("state", "disconnected")
            if state_str != STATUS_RECONNECTING:
                self._net_wait_published_at = None  # the next network_wait enters afresh

            # --- Reconnecting: BLE service is retrying connection ---
            if state_str == STATUS_RECONNECTING:
                await self._handle_reconnecting(status)
                return

            # --- Reconnect exhausted: all retry attempts failed ---
            if state_str == STATUS_RECONNECT_EXHAUSTED:
                self._status.state = ConnectionState.ERROR
                device_name = status.get("device_name", "")
                attempts = status.get("attempts", 4)
                self._status.error = f"Reconnect failed after {attempts} attempts"
                logger.warning("BLE reconnect exhausted: %d attempts to %s", attempts, device_name)
                if self.message_router:
                    await self.message_router.publish(
                        "ble",
                        "ble_status",
                        {
                            "src_type": "BLE",
                            "TYP": "blueZ",
                            "command": "reconnect_exhausted BLE",
                            "result": "error",
                            "msg": f"Reconnect to {device_name} failed after {attempts} attempts",
                            "attempts": attempts,
                            "device_name": device_name,
                            "device_address": status.get("device_address", ""),
                            "timestamp": now_ms(),
                            **self.transport_fields(),
                        },
                    )
                return

            # --- Standard state transitions ---
            self._slow_phase_logged = False
            new_state = ConnectionState.from_wire(state_str)
            self._status.state = new_state

            if old_state != new_state:
                if new_state == ConnectionState.DISCONNECTED:
                    await self._handle_disconnect(old_state, status.get("reason", "unknown"))
                elif new_state == ConnectionState.CONNECTED:
                    # ANY transition to CONNECTED arms the reconciler, not
                    # just the DISCONNECTED->CONNECTED one (advisor rework
                    # R1a): ble_service pushes `reconnecting` (-> CONNECTING
                    # here, see the STATUS_RECONNECTING arm above) BEFORE
                    # `connected` on EVERY connect ladder -- verified against
                    # ble_service's own connect code and the live 2026-08-21
                    # journal, which logged
                    # disconnected->connecting->connected. So
                    # CONNECTING->CONNECTED, not DISCONNECTED->CONNECTED, is
                    # the transition that actually fires on the fleet; a
                    # version that only armed on the latter (as this used to)
                    # armed nothing on the path that matters. See
                    # `_handle_connected_transition` for what "arm" means
                    # here and why the two prior states get different
                    # logging but the same arm.
                    await self._handle_connected_transition(old_state, status)
                else:
                    logger.info(
                        "BLE remote state changed: %s -> %s", old_state.value, new_state.value
                    )
            else:
                if new_state == ConnectionState.DISCONNECTED and self._stop_changed(old_stop):
                    await self._publish_stop()
                logger.debug("Remote status update: %s (unchanged)", state_str)

        except Exception as e:
            logger.warning("Status update error: %s", e)

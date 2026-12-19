"""Node-identity resynchronisation: the paired node's own BLE `I` register sets the callsign.

Split out of `main.py` (`_wire_ble_caches` / `_wire_node_identity_detection`). The work itself
(apply, persist, announce) is `StationService.learn_node_callsign`, shared with the browser PUT
under the same lock.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .logging_setup import get_logger
from .station_service import is_station_callsign
from .util import PLACEHOLDER_CALLSIGN_BASES

if TYPE_CHECKING:
    from .main import MessageRouter
    from .station_service import StationService

logger = get_logger("mcapp.main")  # same logger name as before the move (log filters, tests)


def wire_node_identity_detection(message_router: MessageRouter, station: StationService) -> None:
    """Subscribe the node-identity resynchronisation handler."""

    async def _detect_node_identity(routed_message: dict[str, Any]) -> None:
        """Resynchronise the proxy's identity from the paired node's own BLE
        "I" register (auto-sent on every connect, see _query_ble_registers's
        docstring). This is what fixes the pairing-drift bug: config.json is
        written once by the installer and never again from Python, so pairing
        a DIFFERENT node to the Pi used to leave the proxy silently believing
        it was still the old callsign. On a box set up in the browser it is also
        what configures the station without any typing.

        Note: "I".CALL is the callsign baked into the node itself. A node can
        additionally report a DIFFERENT callsign on its UDP uplink via the
        device's `--setudpcall` setting — we deliberately only ever adopt
        CALL here, not that.

        Fires on every BLE connect, so an unchanged callsign is a complete
        no-op: no log, no state write, no SSE broadcast.
        """
        data = routed_message["data"]
        if data.get("TYP") != "I":
            return
        detected = str(data.get("CALL") or "").strip().upper()
        if not detected or not is_station_callsign(detected):
            if detected:
                logger.debug("Ignoring implausible CALL register value: %r", detected)
            return
        # A factory-fresh or reset node reports the firmware's placeholder call
        # (esp32_flash.h ships node_call = "XX0XXX-00", and the firmware itself
        # treats XX0XXX as "not configured yet"). It is a perfectly valid callsign
        # SHAPE, so is_station_callsign cannot reject it — but adopting it would
        # rename the proxy to a placeholder, persist that to runtime.json and
        # announce it to every SSE client, purely because an unconfigured node was
        # paired. Keep whatever identity we already have and say why.
        if detected.split("-", maxsplit=1)[0] in PLACEHOLDER_CALLSIGN_BASES:
            logger.warning(
                "Node reports the unconfigured placeholder callsign %s — keeping %s. "
                "Set the node's own callsign with --setcall.",
                detected,
                message_router.my_callsign,
            )
            return
        if detected == message_router.my_callsign:
            return

        # Double-checked locking: the cheap guard above keeps the common
        # every-connect no-op lock-free; the re-check inside the lock is what
        # actually makes "apply, persist, then announce" atomic against a second
        # frame (or a browser PUT) that slipped in while this one was awaiting.
        # Persisting is off-thread inside learn_node_callsign: this runs inline
        # with mesh ingest on the single asyncio thread, and synchronous SD-card
        # I/O there stalled SSE heartbeats and UDP ingest in the weather-cache incident.
        async with station.lock:
            if detected == message_router.my_callsign:
                return
            await station.learn_node_callsign(detected)

    message_router.subscribe("ble_notification", _detect_node_identity)

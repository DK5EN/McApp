"""Notification transform of `BLEClientRemote`: ble_service notifications to dispatcher output.

Split out of `ble_client_remote` (pure move). `NotificationTransformMixin` is inherited by
`BLEClientRemote`.
"""

import base64
import logging
from typing import TYPE_CHECKING, Any, cast

from .ble_protocol import ROUTINE_JSON_TYPS, decode_binary_message, dispatcher, is_empty_text_body
from .ble_undecodable import _drop_notification
from .secret_redact import redact_command_text, redact_register
from .util import now_ms

logger = logging.getLogger("mcapp.ble_client_remote")
# RX-01: how far behind ble_service's arrival time a frame's node_rx_ts_ms may
# be before it's worth a DEBUG log — evidence of the firmware's 20-entry text
# ring delivering a post-outage backlog in a burst, all stamped at the
# reconnect second by arrival time but each carrying its own true node clock.
_BACKLOG_LOG_THRESHOLD_MS = 5000


class NotificationTransformMixin:
    if TYPE_CHECKING:

        def _get_own_callsign(self) -> str: ...

    @staticmethod
    def _finalize_transformed_output(
        output: dict[str, Any], notification: dict[str, Any]
    ) -> dict[str, Any]:
        """Stamp timestamp + src_type onto a dispatcher() result, shared by the
        JSON and binary-decoded branches of _transform_notification.
        generic_ble/mh transformers already set their own src_type — don't override it.

        RX-01: when the transformer found a valid node-clock trailer
        (`node_rx_ts_ms`), `output["timestamp"]` is already that value and is
        kept as-is — overwriting it with ble_service's arrival time is exactly
        what stamped a post-outage backlog burst with the reconnect second
        instead of each message's real time. Only the fallback case (no
        trailer: ACK/generic_ble frames, or a data frame whose trailer
        failed the range check) still uses arrival time. MH is the exception:
        `transform_mh` already stamped its own AGE-based observation time off
        the notification's arrival (the node replays a 12 h list on connect).
        """
        arrival_ms = notification.get("timestamp", now_ms())
        node_rx_ts_ms = output.get("node_rx_ts_ms")
        if isinstance(node_rx_ts_ms, int) and node_rx_ts_ms:
            lag_ms = arrival_ms - node_rx_ts_ms
            if lag_ms > _BACKLOG_LOG_THRESHOLD_MS:
                logger.debug(
                    "BLE backlog: node_rx_ts_ms=%d is %.1fs behind arrival=%d (msg_id=%s)",
                    node_rx_ts_ms,
                    lag_ms / 1000,
                    arrival_ms,
                    output.get("msg_id"),
                )
        elif output.get("transformer") != "mh":
            output["timestamp"] = arrival_ms
        if output.get("transformer") not in ("generic_ble", "mh"):
            output["src_type"] = "ble_remote"
        return output

    def _transform_notification(self, notification: dict[str, Any]) -> dict[str, Any] | None:
        """Transform SSE notification to match local BLE handler format.

        Returns None to mean "drop, do not publish on ble_notification" (M1):
        every branch that cannot produce a real, dispatcher-shaped output —
        an unknown JSON TYP, a binary frame that fails to decode, or any
        format this client doesn't recognize (including ble_service's "raw"
        for a truncated/malformed register frame) — falls through
        `_drop_notification` instead of a raw-passthrough dict. There used to
        be a raw-passthrough fallback here; nothing downstream
        (`MessageRouter._storage_handler`, `CommandHandler._message_handler`,
        push's `_on_mesh_message`) expects that shape, so it only ever
        produced a sender-less junk DB row / SSE event, never a legitimate
        consumer.
        """
        own_call = self._get_own_callsign()
        fmt = notification.get("format")

        if fmt == "json":
            return self._transform_json_notification(notification, own_call)
        if fmt == "binary":
            return self._transform_binary_notification(notification, own_call)

        # Unrecognized/unknown format — including ble_service's "raw" for a
        # truncated or otherwise malformed register frame — is never a
        # dispatcher-shaped output either; drop it the same way.
        _drop_notification(f"unrecognized format {fmt!r}", notification)
        return None

    def _transform_json_notification(
        self, notification: dict[str, Any], own_call: str
    ) -> dict[str, Any] | None:
        """The `format == "json"` arm of `_transform_notification`, split out
        to keep each arm's return count under ruff's ceiling."""
        if "parsed" not in notification:
            _drop_notification("json notification missing 'parsed'", notification)
            return None
        # JSON notification - run through dispatcher like local mode
        parsed = cast(dict[str, Any], notification["parsed"])
        typ = parsed.get("TYP", "?")
        # Superset of ble_protocol's dispatch-routing list: also treat MH (has its
        # own transform_mh() path) and CONFFIN (handled before this method is
        # even called) as routine for logging purposes.
        _routine_typs = {*ROUTINE_JSON_TYPS, "MH", "CONFFIN"}
        log = logger.debug if typ in _routine_typs else logger.info
        log("BLE JSON TYP=%s: %s", typ, redact_register(str(typ), parsed))
        output = dispatcher(parsed, own_call, arrival_ms=notification.get("timestamp"))
        if output:
            return self._finalize_transformed_output(output, notification)
        if typ == "MH":  # no CALL: transform_mh already logged it at DEBUG
            return None
        _drop_notification(f"dispatcher returned None for unknown TYP {typ!r}", notification)
        return None

    @staticmethod
    def _decode_binary_frame(raw_b64: str | None) -> tuple[dict[str, Any] | None, str | None]:
        """Decode a base64 `@`-prefixed binary BLE frame.

        Returns `(decoded, None)` on success or `(None, reason)` naming
        exactly why it failed — factored out of `_transform_binary_notification`
        purely to keep that method's return count under ruff's ceiling.
        """
        if not raw_b64:
            return None, "binary notification missing raw_base64"
        try:
            raw_bytes = base64.b64decode(raw_b64)
        except Exception as e:
            return None, f"binary payload not valid base64 ({type(e).__name__})"
        if not raw_bytes.startswith(b"@"):
            return None, "binary payload missing '@' prefix"
        try:
            decoded = decode_binary_message(raw_bytes)
        except Exception as e:
            return None, f"decode_binary_message raised {type(e).__name__}"
        if decoded is None and not raw_bytes.startswith(b"@@"):
            return None, "decode_binary_message returned None"
        return decoded, None

    def _transform_binary_notification(
        self, notification: dict[str, Any], own_call: str
    ) -> dict[str, Any] | None:
        """The `format == "binary"` arm of `_transform_notification`."""
        decoded, drop_reason = self._decode_binary_frame(notification.get("raw_base64"))
        if decoded is None:
            if drop_reason is not None:
                _drop_notification(drop_reason, notification)
            return None

        pt = decoded.get("payload_type", 0)
        msg = decoded.get("message", "")
        # All BLE binary messages at DEBUG (stored in DB, visible in frontend)
        logger.debug(
            "BLE binary: :%s %s %03d %d/%d LH:%02X %s%s %s",
            format(decoded.get("msg_id", 0), "08X"),
            decoded.get("mesh_info", ""),
            pt,
            decoded.get("max_hop", 0),
            decoded.get("max_hop", 0),
            decoded.get("last_hw_id", 0),
            decoded.get("path", ""),
            decoded.get("dest", ""),
            redact_command_text(msg) if isinstance(msg, str) else msg,
        )
        output = dispatcher(decoded, own_call)
        if output:
            return self._finalize_transformed_output(output, notification)
        if is_empty_text_body(decoded):
            # CHARS-01: deliberately dropped by the dispatcher (DEBUG there), not undecodable
            return None
        _drop_notification("binary dispatcher returned None", notification)
        return None

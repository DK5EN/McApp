"""BLE status payloads for the SSE layer (pure functions, split from `sse_handler`)."""

from typing import Any

from .ble_client import BLEStatus, ConnectionState
from .util import now_ms


def build_ble_connect_status(status: BLEStatus) -> dict[str, Any]:
    """The `ble:status` snapshot sent in the SSE connect burst."""
    if status.state == ConnectionState.CONNECTED:
        return {
            "src_type": "BLE",
            "TYP": "blueZ",
            "command": "connect BLE result",
            "result": "ok",
            "msg": "BLE connection already running",
            "device_address": status.device_address,
            "device_name": status.device_name,
            "mode": status.mode.value,
            "timestamp": now_ms(),
            **status.transport_fields(),
        }
    return {
        "src_type": "BLE",
        "TYP": "blueZ",
        "command": "disconnect",
        "result": "ok",
        "msg": "BLE not connected",
        "mode": status.mode.value,
        "timestamp": now_ms(),
        **status.transport_fields(),
    }


def is_ble_status_frame(data: dict[str, Any]) -> bool:
    """True when a frame maps to the `ble:status` SSE event."""
    return bool(data.get("src_type", "") in ("BLE", "ble_remote") and data.get("TYP"))

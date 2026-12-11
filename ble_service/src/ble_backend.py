"""Backend factory: pick the BLE transport without importing the other one."""

import os
import sys
from typing import Any

from .ble_types import BleBackend


def create_backend(kind: str | None = None, **kwargs: Any) -> BleBackend:
    """Return a backend for `kind` (`bluez` | `bleak` | `applink`).

    Default: `BLE_BACKEND` env, else `bleak` on macOS and `bluez` elsewhere. The chosen
    module is imported lazily, so a Pi never imports bleak and a Mac never dbus_next.
    """
    chosen = (kind or os.environ.get("BLE_BACKEND") or "").strip().lower()
    if not chosen:
        chosen = "bleak" if sys.platform == "darwin" else "bluez"
    if chosen == "bleak":
        from .ble_adapter_bleak import BleakAdapter  # noqa: PLC0415 - lazy by design

        return BleakAdapter(**kwargs)
    if chosen == "bluez":
        from .ble_adapter import BLEAdapter  # noqa: PLC0415 - lazy by design

        return BLEAdapter(**kwargs)
    if chosen == "applink":
        from .ble_adapter_applink import ApplinkAdapter  # noqa: PLC0415 - lazy by design

        return ApplinkAdapter(**kwargs)
    raise ValueError(f"unknown BLE backend {kind!r}: expected 'bluez', 'bleak' or 'applink'")

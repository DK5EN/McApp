"""Pydantic request/response models for the BLE service HTTP API (moved out of main.py)."""

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

_BLE_PIN_MIN = 100_000
_BLE_PIN_MAX = 999_999


class ConnectRequest(BaseModel):
    """Connection request"""

    device_address: str | None = None
    device_name: str | None = None


class EnsureConnectRequest(BaseModel):
    """POST /api/ble/ensure_connected request (Wave B, implicit pairing).

    `pin` is folded into this single call instead of requiring a prior
    PATCH /api/ble/pin into global mutable state -- see the route's
    docstring.
    """

    device_address: str = Field(min_length=1)
    pin: int | None = None
    transport: Literal["ble", "applink"] = "ble"

    @field_validator("pin")
    @classmethod
    def _check_pin_range(cls, v: int | None) -> int | None:
        if v is not None and v != 0 and not (_BLE_PIN_MIN <= v <= _BLE_PIN_MAX):
            raise ValueError("pin must be 0 or 100000–999999")
        return v


class EnsureConnectedResponse(BaseModel):
    """POST /api/ble/ensure_connected response.

    Deliberately its own model, NOT `ResultResponse` (used by /api/ble/connect
    and most other routes here): /api/ble/connect must stay byte-identical,
    so it keeps returning `ResultResponse` with no `error_code` field.
    `error_code` is populated whenever `success` is False (see
    `_error_code_for_result` and the route's pin_required/timeout/busy cases)
    and is always None on success.
    """

    success: bool
    message: str
    error_code: str | None = None


class SendRequest(BaseModel):
    """Send data request"""

    data_base64: str | None = None
    data_hex: str | None = None
    message: str | None = None
    group: str | None = None
    command: str | None = None


class StatusResponse(BaseModel):
    """Status response"""

    connected: bool
    state: str
    device_address: str | None = None
    device_name: str | None = None
    address_kind: str = "mac"
    last_activity: float | None = None
    error: str | None = None
    reconnecting: bool = False
    reconnect_attempt: int | None = None
    reconnect_max_attempts: int | None = None
    reconnect_phase: str | None = None
    transport: str = "ble"
    peer: str | None = None
    stop_reason: str | None = None
    stop_detail: str | None = None
    awaiting_credentials: bool = False


class DeviceResponse(BaseModel):
    """Device information"""

    name: str
    address: str
    rssi: int
    paired: bool
    known: bool = False
    address_kind: str = "mac"


class ScanResponse(BaseModel):
    """Scan results"""

    devices: list[DeviceResponse]
    count: int


class ResultResponse(BaseModel):
    """Generic result response"""

    success: bool
    message: str
    error_code: str | None = None


class SetPinRequest(BaseModel):
    pin: int


class RegisterCacheResponse(BaseModel):
    """GET /api/ble/registers response.

    `registers` is keyed by `TYP`; each value is the exact parsed `D{...}`
    JSON object last received for that TYP, `TYP` field included. Always 200,
    `registers: {}` / `count: 0` when nothing has been cached yet -- see
    `state.register_cache` for the cache's staleness/clearing semantics.
    """

    registers: dict[str, dict[str, Any]]
    count: int

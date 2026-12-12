"""Node routes (settime, callsign, wifi, position, APRS symbol, save, pair, unpair).

Moved verbatim out of main.py, which is size-pinned. A factory so this module never
imports `main`: the caller passes the active-adapter accessor and the API-key dependency.
"""

import asyncio
import logging
from collections.abc import Callable
from typing import Any

from .ble_models import ConnectRequest, ResultResponse
from .ble_types import BackendUnsupportedError, BleBackend
from .post_connect import set_time_locked
from .weblite import APIRouter, Depends, HTTPException

logger = logging.getLogger("ble_service.src.main")

INTER_MESSAGE_DELAY_S = 0.2


def build_config_router(  # noqa: PLR0915 - route factory: one nested handler per route
    *, adapter_fn: Callable[[], BleBackend], api_key_dep: Callable[..., Any]
) -> APIRouter:
    router = APIRouter()

    @router.post("/api/ble/config/callsign", response_model=ResultResponse)
    async def set_callsign(callsign: str, _: bool = Depends(api_key_dep)) -> ResultResponse:
        """Set device callsign (0x50 message)"""
        adapter = adapter_fn()
        if not adapter.is_connected:
            raise HTTPException(status_code=409, detail="Not connected")

        try:
            success = await adapter.set_callsign(callsign)
            return ResultResponse(
                success=success,
                message=f"Callsign set to {callsign}" if success else "Failed to set callsign",
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        except Exception as e:
            logger.exception("Set callsign error")
            raise HTTPException(status_code=500, detail=str(e)) from e

    @router.post("/api/ble/config/wifi", response_model=ResultResponse)
    async def set_wifi(ssid: str, password: str, _: bool = Depends(api_key_dep)) -> ResultResponse:
        """Configure WiFi credentials (0x55 message)"""
        adapter = adapter_fn()
        if not adapter.is_connected:
            raise HTTPException(status_code=409, detail="Not connected")

        try:
            success = await adapter.set_wifi(ssid, password)
            return ResultResponse(
                success=success,
                message=f"WiFi configured: {ssid}" if success else "Failed to configure WiFi",
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        except Exception as e:
            logger.exception("Set WiFi error")
            raise HTTPException(status_code=500, detail=str(e)) from e

    @router.post("/api/ble/config/position", response_model=ResultResponse)
    async def set_position(
        lat: float, lon: float, alt: int, save: bool = False, _: bool = Depends(api_key_dep)
    ) -> ResultResponse:
        """Set GPS position (0x70/0x80/0x90 messages)"""
        adapter = adapter_fn()
        if not adapter.is_connected:
            raise HTTPException(status_code=409, detail="Not connected")

        try:
            # Send all three position messages
            success_lat = await adapter.set_latitude(lat, save)
            await asyncio.sleep(INTER_MESSAGE_DELAY_S)
            success_lon = await adapter.set_longitude(lon, save)
            await asyncio.sleep(INTER_MESSAGE_DELAY_S)
            success_alt = await adapter.set_altitude(alt, save)

            success = success_lat and success_lon and success_alt
            return ResultResponse(
                success=success,
                message=f"Position set: ({lat}, {lon}, {alt}m)" if success else "Failed",
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        except Exception as e:
            logger.exception("Set position error")
            raise HTTPException(status_code=500, detail=str(e)) from e

    @router.post("/api/ble/config/aprs", response_model=ResultResponse)
    async def set_aprs_symbols(
        primary: str, secondary: str, _: bool = Depends(api_key_dep)
    ) -> ResultResponse:
        """Set APRS symbol (0x95 message)"""
        adapter = adapter_fn()
        if not adapter.is_connected:
            raise HTTPException(status_code=409, detail="Not connected")

        try:
            success = await adapter.set_aprs_symbols(primary, secondary)
            return ResultResponse(
                success=success,
                message=f"APRS symbol set: {primary}{secondary}" if success else "Failed",
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        except Exception as e:
            logger.exception("Set APRS symbols error")
            raise HTTPException(status_code=500, detail=str(e)) from e

    return router


def build_node_router(  # noqa: PLR0915 - route factory: one nested handler per route
    *, adapter_fn: Callable[[], BleBackend], api_key_dep: Callable[..., Any]
) -> APIRouter:
    router = APIRouter()

    def _unsupported_result(message: str) -> ResultResponse:
        """HTTP 200 failure for an operation the active backend cannot do."""
        if adapter_fn().name == "applink":
            message = "pairing does not apply to App Link"
        return ResultResponse(success=False, message=message, error_code="unsupported_on_backend")

    @router.post("/api/ble/pair", response_model=ResultResponse)
    async def pair_device(
        request: ConnectRequest, _: bool = Depends(api_key_dep)
    ) -> ResultResponse:
        """Pair with a BLE device"""
        if adapter_fn().name == "applink":
            return _unsupported_result("")
        if not request.device_address:
            raise HTTPException(status_code=400, detail="device_address required")

        adapter = adapter_fn()
        if adapter.is_busy:
            raise HTTPException(status_code=409, detail="Another BLE operation is in progress")

        if adapter.is_connected:
            raise HTTPException(status_code=409, detail="Disconnect before pairing")

        try:
            success = await adapter.pair(request.device_address)
            return ResultResponse(
                success=success,
                message=f"Paired with {request.device_address}" if success else "Pairing failed",
            )
        except BackendUnsupportedError:
            return _unsupported_result(
                "macOS pairs through a system dialog on first encrypted access"
            )
        except Exception as e:
            logger.exception("Pair error")
            raise HTTPException(status_code=500, detail=str(e)) from e

    @router.post("/api/ble/unpair", response_model=ResultResponse)
    async def unpair_device(
        request: ConnectRequest, _: bool = Depends(api_key_dep)
    ) -> ResultResponse:
        """Unpair a BLE device"""
        if adapter_fn().name == "applink":
            return _unsupported_result("")
        if not request.device_address:
            raise HTTPException(status_code=400, detail="device_address required")

        if adapter_fn().is_busy:
            raise HTTPException(status_code=409, detail="Another BLE operation is in progress")

        try:
            success = await adapter_fn().unpair(request.device_address)
            return ResultResponse(
                success=success,
                message=f"Unpaired {request.device_address}" if success else "Unpair failed",
            )
        except BackendUnsupportedError:
            return _unsupported_result("remove the node in System Settings > Bluetooth")
        except Exception as e:
            logger.exception("Unpair error")
            raise HTTPException(status_code=500, detail=str(e)) from e

    @router.post("/api/ble/settime", response_model=ResultResponse)
    async def set_device_time(_: bool = Depends(api_key_dep)) -> ResultResponse:
        """Set current time on connected device"""
        adapter = adapter_fn()
        if not adapter.is_connected:
            raise HTTPException(status_code=409, detail="Not connected")

        try:
            success = await set_time_locked(adapter)
            # The branch (utcoff / settz / rule / unknown) says what was done about
            # the node's UTC offset; see BLEAdapter.set_time.
            branch = adapter.last_time_sync_branch
            return ResultResponse(
                success=success,
                message=f"Time set ({branch})" if success else f"Failed to set time ({branch})",
            )
        except Exception as e:
            logger.exception("Set time error")
            raise HTTPException(status_code=500, detail=str(e)) from e

    @router.post("/api/ble/config/save", response_model=ResultResponse)
    async def save_config(_: bool = Depends(api_key_dep)) -> ResultResponse:
        """
        Save configuration and reboot device (0xF0 message).

        WARNING: This will immediately reboot the device and disconnect BLE.
        """
        adapter = adapter_fn()
        if not adapter.is_connected:
            raise HTTPException(status_code=409, detail="Not connected")

        try:
            success = await adapter.save_and_reboot()
            return ResultResponse(
                success=success,
                message="Device rebooting (settings saved)" if success else "Failed to save",
            )
        except Exception as e:
            logger.exception("Save & reboot error")
            raise HTTPException(status_code=500, detail=str(e)) from e

    return router

"""MeshCom 5 link frames of `BLEClientRemote`: bytes to the node, notifications to the service."""

import base64
import logging
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any, cast

logger = logging.getLogger("mcapp.ble_client_remote")


class Mc5ClientMixin:
    # MeshCom 5 link frames (format "mc5") go here as bytes and nowhere else; set by main.py.
    mc5_handler: Callable[[bytes], Awaitable[None]] | None = None

    if TYPE_CHECKING:

        @property
        def is_connected(self) -> bool: ...

        async def _request(
            self, method: str, endpoint: str, data: dict[str, Any] | None = None
        ) -> dict[str, Any]: ...

    async def send_mc5_frame(self, frame: bytes) -> bool:
        """Send raw bytes (a 0x4D frame) via /api/ble/send, never repeated like send_message."""
        if not self.is_connected:
            return False

        try:
            response = await self._request(
                "POST",
                "/api/ble/send",
                {"data_base64": base64.b64encode(frame).decode("ascii")},
            )
            return cast(bool, response.get("success", False))

        except Exception as exc:  # no frame content in the log, not even in a traceback
            logger.warning("Send MeshCom 5 frame error: %s", type(exc).__name__)
            return False

    async def _handle_mc5_notification(self, notification: dict[str, Any]) -> None:
        """A 0x4D frame goes to the MeshCom 5 service as bytes: never into the message router."""
        handler = self.mc5_handler
        if handler is None:
            return
        try:
            frame = base64.b64decode(str(notification.get("raw_base64", "")), validate=True)
        except ValueError:
            logger.warning("MeshCom 5 notification without valid raw_base64")
            return
        await handler(frame)

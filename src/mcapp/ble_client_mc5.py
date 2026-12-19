"""MeshCom 5 link frames of `BLEClientRemote`: bytes to the node, notifications to the service."""

import base64
import logging
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any

import httpx

from .mc5.raw_text import raw_text_message

logger = logging.getLogger("mcapp.ble_client_remote")


# Refused before anything was written to the node. 409 is not one of them: ble_service also sends
# it when the link broke during the write.
NOT_WRITTEN = frozenset({400, 401, 403, 404, 405, 422})


def _frame_outcome(exc: BaseException) -> bool | None:
    """False when the frame surely did not go out, None when it may have."""
    status = getattr(exc, "status_code", None)
    if isinstance(status, int):
        return False if status in NOT_WRITTEN else None
    cause = exc.__cause__
    if isinstance(cause, httpx.ConnectError | httpx.ConnectTimeout):
        return False  # never connected: nothing was sent
    if type(exc) is httpx.HTTPError:
        return False  # the client was stopped before it sent anything
    return None


class Mc5ClientMixin:
    # MeshCom 5 link frames (format "mc5") go here as bytes and nowhere else; set by main.py.
    mc5_handler: Callable[[bytes], Awaitable[None]] | None = None
    # The raw text of every live `@:` frame, own way: never the shared message dict. Set by wiring.
    mc5_text_handler: Callable[[dict[str, Any]], Awaitable[None]] | None = None

    if TYPE_CHECKING:

        @property
        def is_connected(self) -> bool: ...

        async def _request(
            self,
            method: str,
            endpoint: str,
            data: dict[str, Any] | None = None,
            *,
            retries: int = ...,
        ) -> dict[str, Any]: ...

    async def send_mc5_frame(self, frame: bytes) -> bool | None:
        """Send raw bytes (a 0x4D frame) via /api/ble/send, never repeated like send_message.

        True: sent. False: surely not sent (not connected, request refused, connection refused).
        None: unknown, the frame may have gone out (`success: false` is a failed or timed out
        write, 409 a link that broke during the write, 5xx, time-out).
        """
        if not self.is_connected:
            return False

        try:
            response = await self._request(
                "POST",
                "/api/ble/send",
                {"data_base64": base64.b64encode(frame).decode("ascii")},
                retries=0,
            )
            return True if response.get("success") else None

        except Exception as exc:  # no frame content in the log, not even in a traceback
            logger.warning("Send MeshCom 5 frame error: %s", type(exc).__name__)
            return _frame_outcome(exc)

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

    async def _handle_mc5_text(self, notification: dict[str, Any]) -> None:
        """Raw text of a binary text frame to the service; a failure never stops the normal path."""
        handler = self.mc5_text_handler
        if handler is None or notification.get("format") != "binary":
            return
        try:
            frame = base64.b64decode(str(notification.get("raw_base64", "")))
            message = raw_text_message(frame)
            if message is not None:
                await handler(message)
        except Exception as exc:  # no text in the log, not even in a traceback
            logger.warning("MeshCom 5 text handler error: %s", type(exc).__name__)

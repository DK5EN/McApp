"""Wires the MeshCom 5 service into McApp: BLE client, message router, SSE manager."""

from __future__ import annotations

import logging
from collections.abc import Callable, Collection
from pathlib import Path
from typing import Any, cast

from ..secret_box import SecretBox
from ..util import is_callsign_blocked
from .service import Mc5Service
from .store import DiskStore

logger = logging.getLogger(__name__)

# Release switch: on when `preview.json` sits next to this module (development tarballs ship every
# .json, production ones only three named files) or when the radio test is done and this is True.
MC5_RADIO_TESTED = False
PREVIEW_FILE = Path(__file__).with_name("preview.json")


def mc5_enabled() -> bool:
    return MC5_RADIO_TESTED or PREVIEW_FILE.is_file()


def _blocked_check(message_router: Any) -> Callable[[str], bool]:
    """The live blocklist of the command handler, looked up at every call (it changes, and the
    handler may be registered later)."""

    def is_blocked(callsign: str) -> bool:
        get = getattr(message_router, "get_protocol", None)
        handler = get("commands") if callable(get) else None
        blocked = getattr(handler, "blocked_callsigns", None)
        return bool(blocked) and is_callsign_blocked(callsign, cast("Collection[str]", blocked))

    return is_blocked


def _is_connected(ble_client: Any) -> bool:
    """`is_connected` is a property on the current clients; tolerate a method too."""
    value = ble_client.is_connected
    return bool(value() if callable(value) else value)


async def wire_mc5(  # noqa: PLR0913 - the wiring of one service
    *,
    cfg: Any,
    storage_handler: Any,
    secret_box: SecretBox,
    message_router: Any,
    sse_manager: Any,
    ble_client: Any,
) -> Mc5Service | None:
    """Frames from and to the BLE client, chat echoes from the router, events to the browser."""
    if not mc5_enabled():
        logger.info("MeshCom 5 is off in this build (no mc5/preview.json)")
        return None
    if sse_manager is None or not hasattr(ble_client, "send_mc5_frame"):
        return None
    service = Mc5Service(
        storage=storage_handler,
        secret_box=secret_box,
        store=DiskStore(Path(cfg.storage.db_path).parent / "mc5"),
        send_frame=ble_client.send_mc5_frame,
        send_command=ble_client.send_command,
        connected=lambda: _is_connected(ble_client),
        link_id=lambda: int(getattr(getattr(ble_client, "_status", None), "links", 0)),
        emit=sse_manager.emit_mc5,
        is_blocked=_blocked_check(message_router),
    )
    inbox = service.inbox

    async def on_frame(data: bytes) -> None:
        inbox.put_frame(data)  # only queued: the notification path never waits for MeshCom 5

    async def on_text(message: dict[str, Any]) -> None:
        inbox.put_text(message)

    ble_client.mc5_handler = on_frame
    ble_client.mc5_text_handler = on_text
    sse_manager.mc5_service = service
    await service.start()
    return service

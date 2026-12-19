"""Wires the MeshCom 5 service into McApp: BLE client, message router, SSE manager."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..secret_box import SecretBox
from .service import Mc5Service
from .store import DiskStore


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
    if sse_manager is None or not hasattr(ble_client, "send_mc5_frame"):
        return None
    service = Mc5Service(
        storage=storage_handler,
        secret_box=secret_box,
        store=DiskStore(Path(cfg.storage.db_path).parent / "mc5"),
        send_frame=ble_client.send_mc5_frame,
        send_command=ble_client.send_command,
        connected=lambda: _is_connected(ble_client),
        emit=sse_manager.emit_mc5,
    )
    ble_client.mc5_handler = service.on_node_bytes
    message_router.subscribe("ble_notification", service.on_mesh_message)
    sse_manager.mc5_service = service
    await service.start()
    return service

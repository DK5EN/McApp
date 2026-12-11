"""BLE client selection at startup (split out of `main.build_app`).

`disabled` mode still builds the remote client, with `BLEStatus.mode == DISABLED`,
so the webapp can hide BLE scanning but offer App Link. It never probes: the remote
client's own reachability handling (SSE loop retries) copes with a ble_service that
comes up after mcapp, so no restart is needed. The no-op disabled client is only
the fallback when the remote client fails to initialise.
"""

import logging
import os
from collections.abc import Awaitable, Callable
from typing import Any

from .ble_client import BLEClientBase, BLEMode, create_ble_client
from .config_loader import BLE_SERVICE_URL

logger = logging.getLogger("mcapp.ble_setup")


async def setup_ble_client(
    cfg: Any,
    message_router: Any,
    *,
    on_awaiting_credentials: Callable[[], Awaitable[object]] | None = None,
) -> tuple[BLEClientBase, BLEMode]:
    """Create, register and start the BLE client; returns `(client, effective mode)`.

    `on_awaiting_credentials` is installed BEFORE `start()`, so the first status
    (which may already say `awaiting_credentials`) reaches it.
    """
    try:
        ble_mode = BLEMode(cfg.ble.mode)
    except ValueError:
        logger.warning("Invalid BLE mode '%s', defaulting to 'disabled'", cfg.ble.mode)
        ble_mode = BLEMode.DISABLED

    logger.info("BLE mode: %s", ble_mode.value)
    ble_url = os.getenv("MCAPP_BLE_URL", BLE_SERVICE_URL)
    api_key = cfg.ble.api_key

    # DISABLED builds the remote client too (App Link needs it); only the webapp's BLE
    # scanning stays hidden through `status.mode`.
    if ble_mode in (BLEMode.REMOTE, BLEMode.DISABLED):
        try:
            ble_client = await create_ble_client(
                mode=BLEMode.REMOTE,
                remote_url=ble_url,
                api_key=api_key,
                message_router=message_router,
            )
            ble_client.status.mode = ble_mode
            if hasattr(ble_client, "on_awaiting_credentials"):
                ble_client.on_awaiting_credentials = on_awaiting_credentials
            message_router.register_protocol("ble_client", ble_client)
            await ble_client.start()
            # Closes the cold-start GPS gap: if ble_service already held a
            # connection from before this restart, no-op otherwise. See
            # requery_reused_ble_connection's docstring.
            await message_router.requery_reused_ble_connection()
        except Exception:
            logger.exception("Failed to initialize BLE client")
            logger.info("Falling back to disabled BLE mode")
            ble_mode = BLEMode.DISABLED
        else:
            return ble_client, ble_mode

    ble_client = await create_ble_client(mode=BLEMode.DISABLED, message_router=message_router)
    # Registered like the remote client: MessageRouter._get_ble_client() resolves through
    # the protocol registry. Re-registering also replaces a failed remote client, so every
    # BLE command and ctx.ble_client agree on one client.
    message_router.register_protocol("ble_client", ble_client)
    await ble_client.start()
    return ble_client, ble_mode

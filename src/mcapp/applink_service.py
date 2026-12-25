"""App Link password: validation, encrypted storage, push to ble_service.

McApp keeps the node's App Link password SecretBox-encrypted (associated data
`applink.password`) and pushes it to ble_service, which holds it in RAM only
(plan doc/plans/2026-12-11_1500-applink-transport-plan.md, decision Q1). The
value is never logged and no exception raised here contains it.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from . import applink_nodes
from .ble_client import ConnectionState
from .secret_box import SecretBox, SecretBoxError
from .storage.constants import db_read

logger = logging.getLogger(__name__)

AAD = "applink.password"
PASSWORD_MAX_LEN = 14
PUSH_RETRY_DELAYS_S = (2.0, 5.0, 10.0, 20.0, 30.0)  # bounded backoff between push attempts
_PRINTABLE_MIN = 0x20
_PRINTABLE_MAX = 0x7E


def normalize_password(password: str) -> str:
    """Strip trailing spaces and validate; ValueError text never contains the value."""
    value = password.rstrip(" ")
    if not 1 <= len(value) <= PASSWORD_MAX_LEN:
        msg = f"password must be 1 to {PASSWORD_MAX_LEN} characters"
        raise ValueError(msg)
    if any(not _PRINTABLE_MIN <= ord(ch) <= _PRINTABLE_MAX for ch in value):
        msg = "password must be printable ASCII"
        raise ValueError(msg)
    return value


class ApplinkService:
    """Owner of the stored App Link password."""

    def __init__(
        self,
        *,
        storage: Any,
        secret_box: SecretBox,
        ble_client_getter: Callable[[], Any | None],
    ) -> None:
        self._storage = storage
        self._box = secret_box
        self._client = ble_client_getter
        self._unreadable_logged = False
        # Held for a whole connect: ble_service has room for ONE password, and a push of the
        # active node's password in the middle would log in at the new node with the wrong one.
        self._connect_lock = asyncio.Lock()
        self.retry_delays: tuple[float, ...] = PUSH_RETRY_DELAYS_S

    # ── storage (blocking SQLite off the event loop) ──

    async def _read_token(self) -> str | None:
        def _run() -> str | None:
            with db_read(self._storage.db_path) as conn:
                row = conn.execute(
                    "SELECT password_enc FROM applink_credentials WHERE id = 1"
                ).fetchone()
                return str(row[0]) if row else None

        return await asyncio.to_thread(_run)

    async def _write_token(self, token: str | None) -> None:
        await asyncio.to_thread(applink_nodes.set_active_token, self._storage.db_path, token)

    async def _load_password(self) -> str | None:
        """Decrypted password, or None when absent or unreadable (logged once)."""
        token = await self._read_token()
        if token is None:
            return None
        try:
            return await asyncio.to_thread(self._box.decrypt, token, AAD)
        except SecretBoxError:
            if not self._unreadable_logged:
                self._unreadable_logged = True
                logger.warning("App Link password is unreadable; re-enter it")
            return None

    # ── public API ──

    async def set_password(self, password: str) -> None:
        value = normalize_password(password)
        push = getattr(self._client(), "push_applink_credentials", None)
        # The disabled stub has no push: store, exactly like an unreachable service.
        pushed = await push(value) if push is not None else None
        if pushed is False:
            msg = "the BLE service refused the password"
            raise ValueError(msg)
        if pushed is None:
            logger.warning("App Link password stored; BLE service not reachable for the push")
        token = await asyncio.to_thread(self._box.encrypt, value, AAD)
        await self._write_token(token)
        self._unreadable_logged = False
        logger.info("App Link password stored")

    async def clear_password(self) -> None:
        await self._write_token(None)
        clear = getattr(self._client(), "clear_applink_credentials", None)
        if clear is not None:
            await clear()
        logger.info("App Link password cleared")

    async def stored_password(self, host: str = "") -> str | None:
        """For the net console login: the node has one password for both services.

        The console may talk to another node than App Link does; a saved node's own password
        goes first.
        """
        token = await asyncio.to_thread(applink_nodes.console_token, self._storage.db_path, host)
        return await (self._load_password() if token is None else self._decrypt(token))

    async def is_set(self) -> bool:
        return await self._load_password() is not None

    async def push_to_ble_service(self) -> bool:
        """Push the stored password; False on any failure (never logs the value).

        While ble_service still reports `awaiting_credentials`, a failed push is retried
        with bounded backoff (cancellation propagates). A rejected password is not retried.
        Only the status hook uses this; a connect pushes once by itself.
        """
        for attempt in range(len(self.retry_delays) + 1):
            result = await self._push_once()
            if result is not None:
                return result
            if attempt == len(self.retry_delays) or not self._awaiting():
                return False
            await asyncio.sleep(self.retry_delays[attempt])
        return False

    def _awaiting(self) -> bool:
        status = getattr(self._client(), "status", None)
        return bool(getattr(status, "awaiting_credentials", False))

    async def _push_once(self) -> bool | None:
        """True pushed, False nothing to push or rejected, None failed (retryable)."""
        async with self._connect_lock:
            return await self._push_active()

    async def _push_active(self) -> bool | None:
        try:
            password = await self._load_password()
            client = self._client()
            if password is None or client is None:
                return False
            pushed = await client.push_applink_credentials(password)
        except Exception as exc:
            logger.warning("App Link password push failed (%s)", type(exc).__name__)
            return None
        return None if pushed is None else pushed is True

    # ── saved nodes ──

    async def nodes(self) -> list[dict[str, Any]]:
        """The saved nodes. A link that is older than the list is added to it first."""
        db = self._storage.db_path
        status = getattr(self._client(), "status", None)
        peer = getattr(status, "peer", None)
        if (
            isinstance(peer, str)
            and getattr(status, "transport", None) == "applink"
            and getattr(status, "state", None) == ConnectionState.CONNECTED
            and not self._connect_lock.locked()
            and not await asyncio.to_thread(applink_nodes.has_active, db)
        ):
            token = await self._read_token()
            if token is not None:
                await asyncio.to_thread(applink_nodes.activate_node, db, peer, token)
        return await asyncio.to_thread(applink_nodes.list_nodes, db)

    async def save_node(self, host: str, info: dict[str, Any], password: str | None) -> None:
        """Remember a node. A new password for the active node also goes to ble_service."""
        db = self._storage.db_path
        token = None
        if password is not None:
            value = normalize_password(password)
            token = await asyncio.to_thread(self._box.encrypt, value, AAD)
        clean = applink_nodes.clean_info(info)
        await asyncio.to_thread(applink_nodes.save_node, db, host, clean, token)
        if token is not None and any(n["active"] and n["host"] == host for n in await self.nodes()):
            self._unreadable_logged = False
            await self._push_once()

    async def delete_node(self, host: str) -> None:
        """Forget a node with its password; for the active one also in ble_service."""
        was_active = await asyncio.to_thread(applink_nodes.delete_node, self._storage.db_path, host)
        clear = getattr(self._client(), "clear_applink_credentials", None)
        if was_active and clear is not None:
            await clear()

    async def connect(
        self, host: str, forward: Callable[[], Awaitable[dict[str, Any]]]
    ) -> dict[str, Any]:
        """Run `forward` (the connect) with this node's own password in ble_service.

        The password becomes the active one only when the connect worked. After a failure the
        previous one goes back: ble_service may return to the previous node, and a wrong login
        there counts towards the node's lockout. A node without a password is never tried with
        another one, also not with the password stored before the node list existed: only the
        node that is connected with it is known to own it (`nodes` adds that one).
        """
        await self.nodes()
        if self._connect_lock.locked():
            return _refused("busy", "Another App Link connect is running")
        async with self._connect_lock:
            db = self._storage.db_path
            token = await asyncio.to_thread(applink_nodes.node_token, db, host)
            password = await self._decrypt(token) if token is not None else None
            if token is None or password is None:
                return _refused("no_password", "No App Link password is stored for this node")
            push = getattr(self._client(), "push_applink_credentials", None)
            if push is not None and await push(password) is not True:
                # It may still hold another node's password: do not log in with that one.
                return _refused("not_ready", "The BLE service is not reachable, try again")
            worked = False
            try:
                result = await forward()
                worked = result.get("success") is True
            finally:
                if not worked:
                    await self._push_active()
            if worked:
                await asyncio.to_thread(applink_nodes.activate_node, db, host, token)
            return result

    async def _decrypt(self, token: str) -> str | None:
        try:
            return await asyncio.to_thread(self._box.decrypt, token, AAD)
        except SecretBoxError:
            logger.warning("App Link password of a saved node is unreadable; re-enter it")
            return None


def _refused(code: str, message: str) -> dict[str, Any]:
    return {"success": False, "message": message, "error_code": code}

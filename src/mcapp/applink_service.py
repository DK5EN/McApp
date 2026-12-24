"""App Link password: validation, encrypted storage, push to ble_service.

McApp keeps the node's App Link password SecretBox-encrypted (associated data
`applink.password`) and pushes it to ble_service, which holds it in RAM only
(plan doc/plans/2026-12-11_1500-applink-transport-plan.md, decision Q1). The
value is never logged and no exception raised here contains it.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import Any

from . import util
from .secret_box import SecretBox, SecretBoxError
from .storage.constants import db_read, db_write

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
        def _run() -> None:
            with db_write(self._storage.db_path) as conn:
                if token is None:
                    conn.execute("DELETE FROM applink_credentials WHERE id = 1")
                else:
                    conn.execute(
                        "INSERT INTO applink_credentials (id, password_enc, updated_at)"
                        " VALUES (1, ?, ?) ON CONFLICT(id) DO UPDATE SET"
                        " password_enc = excluded.password_enc,"
                        " updated_at = excluded.updated_at",
                        (token, util.now_ms()),
                    )

        await asyncio.to_thread(_run)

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

    async def stored_password(self) -> str | None:
        """For the net console login: the node has one password for both services."""
        return await self._load_password()

    async def is_set(self) -> bool:
        return await self._load_password() is not None

    async def push_once(self) -> bool:
        """ONE push attempt for inline request paths; False on any failure.

        A user connect must not wait out the retry backoff (up to ~67 s, past the webapp's
        connect timeout); the status hook's `push_to_ble_service` owns the retries.
        """
        return await self._push_once() is True

    async def push_to_ble_service(self) -> bool:
        """Push the stored password; False on any failure (never logs the value).

        While ble_service still reports `awaiting_credentials`, a failed push is retried
        with bounded backoff (cancellation propagates). A rejected password is not retried.
        Only the status hook uses this; inline paths use `push_once`.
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

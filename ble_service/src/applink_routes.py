"""HTTP routes for App Link credentials and discovery (transport plan section 7).

`build_applink_router` is a factory so this module never imports `main`: the caller
passes the API-key dependency. The credentials route validates BY HAND because a
pydantic 422 would echo the request body, i.e. the plaintext password. Nothing here
logs, persists or returns the password.
"""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Awaitable, Callable
from typing import Any

from .applink_discovery import DiscoverResult, discover
from .applink_proto import normalize_password
from .weblite import APIRouter, Depends, HTTPException, Request

logger = logging.getLogger(__name__)

TIMEOUT_MIN = 0.5
TIMEOUT_MAX = 10.0
TIMEOUT_DEFAULT = 3.0


class CredentialStore:
    """The App Link password: RAM only, never persisted, never logged."""

    def __init__(self) -> None:
        self._password: str | None = None

    def set(self, password: str) -> None:
        self._password = normalize_password(password)

    def get(self) -> str | None:
        return self._password

    def clear(self) -> None:
        self._password = None

    @property
    def is_set(self) -> bool:
        return self._password is not None

    def __repr__(self) -> str:
        return f"CredentialStore(is_set={self.is_set})"


def _parse_timeout(request: Request) -> float:
    raw = request.query_params.get("timeout")
    if raw is None:
        return TIMEOUT_DEFAULT
    try:
        value = float(raw)
    except ValueError:
        raise HTTPException(status_code=400, detail="timeout must be a number") from None
    if not math.isfinite(value):
        raise HTTPException(status_code=400, detail="timeout must be a number")
    return min(TIMEOUT_MAX, max(TIMEOUT_MIN, value))


def build_applink_router(
    *,
    credentials: CredentialStore,
    api_key_dep: Callable[..., Any],
    discover_fn: Callable[[float], Awaitable[DiscoverResult]] = discover,
    on_credentials_set: Callable[[], Awaitable[None]] | None = None,
) -> APIRouter:
    router = APIRouter(dependencies=[Depends(api_key_dep)])

    @router.post("/api/applink/credentials")
    async def set_credentials(request: Request) -> dict[str, bool]:
        try:
            body = json.loads(await request.body())
        except (ValueError, RecursionError):
            raise HTTPException(status_code=400, detail="body must be a JSON object") from None
        password = body.get("password") if isinstance(body, dict) else None
        if not isinstance(password, str):
            raise HTTPException(status_code=400, detail="password must be a string")
        try:
            credentials.set(password)
        except ValueError:
            raise HTTPException(
                status_code=400, detail="password must be 1..14 printable ASCII characters"
            ) from None
        if on_credentials_set is not None:
            try:
                await on_credentials_set()
            except Exception:
                logger.exception("applink on_credentials_set callback failed")
        return {"ok": True}

    @router.delete("/api/applink/credentials")
    async def clear_credentials() -> dict[str, bool]:
        credentials.clear()
        return {"ok": True}

    @router.get("/api/applink/credentials")
    async def credentials_state() -> dict[str, bool]:
        return {"set": credentials.is_set}

    @router.get("/api/applink/discover")
    async def discover_nodes(request: Request) -> dict[str, Any]:
        result = await discover_fn(_parse_timeout(request))
        return {
            "nodes": [
                {"host": n.host, "port": n.port, "call": n.call, "fw": n.fw, "hw": n.hw, "al": n.al}
                for n in result.nodes
            ],
            "error": result.error,
        }

    return router

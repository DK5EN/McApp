"""App Link routes: password (PUT/GET/DELETE) and node discovery.

LAN-only like Node Admin: every route refuses a foreign Host or Origin with
Node Admin's own helpers. The PUT body is parsed by hand, never a pydantic
model: a 422 would echo the password in `input`. Plan:
doc/plans/2026-12-11_1500-applink-transport-plan.md section 2.
"""

from __future__ import annotations

import ipaddress
import json
from collections.abc import Callable, Sequence
from typing import Any

from ..applink_service import ApplinkService
from ..weblite import APIRouter, Depends, HTTPException, Request
from .node_admin import check_lan_request

_BODY_MAX_BYTES = 1024
_PASSWORD_INVALID = "invalid App Link password"  # noqa: S105 - an error text, not a secret
_DISCOVER_MIN_S = 0.5
_DISCOVER_MAX_S = 10.0
_PRIVATE_V4 = tuple(
    ipaddress.IPv4Network(n)
    for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16")
)


def is_applink_address(value: str) -> bool:
    """True for a literal private or link-local IPv4 address (no hostname, no loopback)."""
    try:
        ip = ipaddress.IPv4Address(value)
    except ValueError:
        return False
    return any(ip in net for net in _PRIVATE_V4)


async def prepare_applink_connect(
    request: Request,
    device_address: str,
    allowed_origins: Sequence[str],
    service: ApplinkService | None,
) -> None:
    """Gate an App Link connect (LAN-only, private IPv4 literal) and push the password first.

    ble_service holds the password in RAM only, so it must have it before the forward.
    One attempt only: the retrying push belongs to the status hook, not to a user request.
    """
    check_lan_request(request, allowed_origins, "App Link")
    if not is_applink_address(device_address):
        raise HTTPException(status_code=400, detail="App Link needs a private IPv4 address")
    if service is not None:
        await service.push_once()


def _parse_password(raw: bytes) -> str:
    """Extract the password; every failure is a generic 400 without any input."""
    invalid = HTTPException(status_code=400, detail=_PASSWORD_INVALID)
    if len(raw) > _BODY_MAX_BYTES:
        raise invalid
    try:
        data = json.loads(raw)
    except ValueError:
        raise invalid from None
    if (
        not isinstance(data, dict)
        or set(data) != {"password"}
        or not isinstance(data["password"], str)
    ):
        raise invalid
    return data["password"]


def build_applink_router(
    service: ApplinkService,
    get_ble_client: Callable[[], Any | None],
    allowed_origins: Callable[[], Sequence[str]] = lambda: (),
) -> APIRouter:
    async def _guard(request: Request) -> None:
        check_lan_request(request, allowed_origins(), "App Link")

    router = APIRouter(dependencies=[Depends(_guard)])

    @router.put("/api/applink/password")
    async def put_password(request: Request) -> dict[str, bool]:
        password = _parse_password(await request.body())
        try:
            await service.set_password(password)
        except ValueError:
            raise HTTPException(status_code=400, detail=_PASSWORD_INVALID) from None
        return {"set": True}

    @router.get("/api/applink/password")
    async def get_password() -> dict[str, bool]:
        return {"set": await service.is_set()}

    @router.delete("/api/applink/password")
    async def delete_password() -> dict[str, bool]:
        await service.clear_password()
        return {"set": False}

    @router.get("/api/applink/discover")
    async def discover(timeout: float = 3.0) -> dict[str, Any]:  # noqa: ASYNC109 - HTTP query
        client = get_ble_client()
        if client is None or not hasattr(client, "discover_applink"):
            raise HTTPException(status_code=503, detail="BLE client not available")
        clamped = min(max(timeout, _DISCOVER_MIN_S), _DISCOVER_MAX_S)
        try:
            result: dict[str, Any] = await client.discover_applink(clamped)
        except Exception:
            raise HTTPException(status_code=502, detail="App Link discovery failed") from None
        return result

    return router


__all__ = [
    "build_applink_router",
    "check_lan_request",
    "is_applink_address",
    "prepare_applink_connect",
]

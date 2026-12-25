"""App Link routes: password, saved nodes and node discovery.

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

from ..applink_service import ApplinkService, normalize_password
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


def check_applink_connect(
    request: Request, device_address: str, allowed_origins: Sequence[str]
) -> None:
    """Gate an App Link connect: LAN-only, private IPv4 literal."""
    check_lan_request(request, allowed_origins, "App Link")
    if not is_applink_address(device_address):
        raise HTTPException(status_code=400, detail="App Link needs a private IPv4 address")


async def connect_applink(
    ble: Any, service: ApplinkService | None, address: str, pin: int | None
) -> dict[str, Any]:
    """The connect forward, with this node's own password in ble_service."""

    async def _forward() -> dict[str, Any]:
        result: dict[str, Any] = await ble.ensure_connected(address, pin, "applink")
        return result

    return await _forward() if service is None else await service.connect(address, _forward)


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


def _parse_node(raw: bytes) -> tuple[str, dict[str, Any], str | None]:
    """(address, call/hw/fw, password or None); the password never appears in an error."""
    try:
        data = json.loads(raw) if len(raw) <= _BODY_MAX_BYTES else None
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="invalid node")
    host = data.get("host")
    if not isinstance(host, str) or not is_applink_address(host):
        raise HTTPException(status_code=400, detail="App Link needs a private IPv4 address")
    password = data.get("password")
    if password is not None and not isinstance(password, str):
        raise HTTPException(status_code=400, detail=_PASSWORD_INVALID)
    return host, data, password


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

    @router.get("/api/applink/nodes")
    async def get_nodes() -> dict[str, Any]:
        return {"nodes": await service.nodes()}

    @router.put("/api/applink/nodes")
    async def put_node(request: Request) -> dict[str, Any]:
        host, info, password = _parse_node(await request.body())
        if password is not None:
            try:
                normalize_password(password)
            except ValueError:
                raise HTTPException(status_code=400, detail=_PASSWORD_INVALID) from None
        try:
            await service.save_node(host, info, password)
        except ValueError:
            raise HTTPException(status_code=409, detail="Too many saved nodes") from None
        return {"nodes": await service.nodes()}

    @router.delete("/api/applink/nodes/{host}")
    async def delete_node(host: str) -> dict[str, Any]:
        await service.delete_node(host)
        return {"nodes": await service.nodes()}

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
    "check_applink_connect",
    "check_lan_request",
    "connect_applink",
    "is_applink_address",
]

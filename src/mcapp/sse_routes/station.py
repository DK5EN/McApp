"""GET/PUT /api/station: the callsign, position, name and info text, set in the browser.

No Origin/Host guard on purpose (ADR-0024). The body is parsed by hand so every refusal has the
one `{"detail": {"field", "message"}}` shape the setup page shows.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ..station_service import StationError, StationService, parse_body
from ..weblite import APIRouter, HTTPException, Request

if TYPE_CHECKING:
    from ..sse_handler import SSEManager


def build_station_router(manager: SSEManager) -> APIRouter:
    router = APIRouter()

    def service() -> StationService:
        svc: StationService | None = manager.station_service
        if svc is None:
            raise HTTPException(status_code=503, detail="Station setup not available")
        return svc

    @router.get("/api/station")
    async def get_station() -> dict[str, Any]:
        return service().state()

    @router.put("/api/station")
    async def put_station(request: Request) -> dict[str, Any]:
        svc = service()
        try:
            return await svc.put(parse_body(await request.body()))
        except StationError as exc:
            raise HTTPException(status_code=exc.status, detail=exc.detail) from None

    return router

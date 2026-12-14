"""Built-in suite: long-stale yearly telemetry entry and `hours` range validation.

Offline, injected clock. Each case names the rule whose removal it catches.
"""

from __future__ import annotations

import asyncio
from typing import Any, cast

import httpx

from .sse_routes import weather
from .sse_routes.weather import build_weather_router
from .telemetry_cache import TelemetryResponseCache
from .weblite import FastAPI

_HOUR = 3_600_000


class _Clock:
    def __init__(self) -> None:
        self.t = 0

    def __call__(self) -> int:
        return self.t


class _Storage:
    def __init__(self) -> None:
        self.bucketed = 0
        self.gate: asyncio.Event | None = None

    async def get_telemetry_chart_data(
        self, hours: int = 48, stats_hours: int | None = None
    ) -> bytes:
        self.bucketed += 1
        return b"{}"

    async def get_telemetry_chart_data_bucketed(self) -> bytes:
        self.bucketed += 1
        if self.gate is not None:
            await self.gate.wait()
        return b"v%d" % self.bucketed


class _Manager:
    def __init__(self) -> None:
        self.storage = _Storage()

    def require_storage(self) -> _Storage:
        return self.storage


def _yearly_cache(clock: _Clock) -> TelemetryResponseCache:
    """The cache exactly as the weather router builds it, with our clock."""
    return TelemetryResponseCache(
        clock=clock, max_stale_by_key={("yearly",): weather.YEARLY_MAX_STALE_MS}
    )


async def _yield(n: int = 5) -> None:
    for _ in range(n):
        await asyncio.sleep(0)


async def _cache_cases(results: list[tuple[str, bool]]) -> None:
    clock = _Clock()
    cache = _yearly_cache(clock)
    calls = 0
    gate = asyncio.Event()

    async def compute() -> bytes:
        nonlocal calls
        calls += 1
        if calls > 1:
            await gate.wait()
        return b"v%d" % calls

    await cache.get(("yearly",), compute)
    clock.t = 2 * _HOUR
    got = await asyncio.wait_for(cache.get(("yearly",), compute), 0.5)
    await _yield()
    results.append(("2 h old yearly entry is served at once", got == b"v1"))
    results.append(("2 h old yearly entry starts a background refresh", calls == 2))
    await cache.get(("yearly",), compute)
    await cache.get(("yearly",), compute)
    results.append(("refresh is single-flight", calls == 2))
    gate.set()
    await _yield()
    results.append(
        ("refresh result replaces the entry", await cache.get(("yearly",), compute) == b"v2")
    )

    clock.t += 25 * _HOUR
    gate.clear()
    waiter = asyncio.ensure_future(cache.get(("yearly",), compute))
    await _yield()
    results.append(
        ("25 h old yearly entry is recomputed while waiting", not waiter.done() and calls == 3)
    )
    gate.set()
    results.append(("25 h old yearly entry returns the new body", await waiter == b"v3"))

    other = TelemetryResponseCache(clock=clock, max_entries=2)

    async def val() -> bytes:
        return b"x"

    for i in range(6):
        await other.get(("k", i), val)
    results.append(("cache stays bounded", len(other._entries) == 2))


async def _route_cases(results: list[tuple[str, bool]]) -> None:
    mgr = _Manager()
    app = FastAPI()
    app.include_router(build_weather_router(cast(Any, mgr)))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        for q in (
            "hours=999999",
            "hours=0",
            "hours=-5",
            "hours=745",
            "hours=48&stats_hours=999999",
        ):
            r = await client.get(f"/api/telemetry?{q}")
            results.append((f"route: {q} answers 400", r.status_code == 400))
        results.append(("route: rejected requests never reach storage", mgr.storage.bucketed == 0))
        r = await client.get("/api/telemetry?hours=744")
        results.append(("route: hours=744 is accepted", r.status_code == 200))


def _wiring_case(results: list[tuple[str, bool]]) -> None:
    """The weather router must build its cache with the yearly stale limit."""
    seen: list[dict[str, Any]] = []
    real = TelemetryResponseCache
    namespace = vars(weather)

    def recording(*args: Any, **kwargs: Any) -> TelemetryResponseCache:
        seen.append(kwargs)
        return real(*args, **kwargs)

    namespace["TelemetryResponseCache"] = recording  # test hook
    try:
        weather.build_weather_router(cast(Any, _Manager()))
    finally:
        namespace["TelemetryResponseCache"] = real  # restore
    limits = [kw.get("max_stale_by_key") or {} for kw in seen]
    results.append(
        (
            "wiring: the router's cache keeps yearly entries 24 h",
            any(lim.get(("yearly",)) == weather.YEARLY_MAX_STALE_MS for lim in limits)
            and weather.YEARLY_MAX_STALE_MS == 24 * 3600 * 1000,
        )
    )


async def run_telemetry_cache_stale_tests() -> bool:
    """Run the suite. Returns True iff all cases pass."""
    results: list[tuple[str, bool]] = []
    await _cache_cases(results)
    await _route_cases(results)
    _wiring_case(results)
    for label, ok in results:
        print(f"    {'✅ PASS' if ok else '❌ FAIL'} | {label}")
    all_ok = all(ok for _, ok in results)
    print(f"    telemetry_cache_stale: {'PASS' if all_ok else 'FAIL'}")
    return all_ok

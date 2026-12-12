"""B29 regression: every connect path syncs the node clock once, in the background.

Fully offline; a fake adapter records calls. Drives the real
`ble_main._connect_and_initialize` and `ble_main._ensure_connected_post_init`, the
`/api/ble/settime` route and a `TransportManager` built over fake backends.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import sys
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
import transport_manager_tests as tmt

from ble_service.src import main as ble_main
from ble_service.src import post_connect, transport_manager
from ble_service.src.applink_routes import CredentialStore
from ble_service.src.ble_types import DISCONNECT_LOST, ConnectionState
from ble_service.src.config_routes import build_node_router
from ble_service.src.weblite import FastAPI


async def _plain_set_time(adapter: Any) -> bool:
    return bool(await adapter.set_time())


# Named lookups: a tree without the single-flight API fails the checks instead of crashing.
_locked: Callable[[Any], Awaitable[bool]] = getattr(
    post_connect, "set_time_locked", _plain_set_time
)


class FakeAdapter:
    """Records the post-connect call order; `set_time` behaviour is configurable."""

    is_busy = False
    is_connected = True
    last_time_sync_branch = "fake"

    def __init__(self, mode: str = "ok") -> None:
        self.mode = mode
        self.calls: list[str] = []
        self.cancelled = 0
        self.running = 0
        self.max_running = 0
        self.query_hangs = False

    def reset_bus(self) -> None:
        return None

    async def connect(self, mac: str) -> bool:
        return True

    async def start_notify(self) -> None:
        return None

    async def send_hello(self) -> bool:
        self.calls.append("hello")
        return True

    async def query_extended_registers(self) -> None:
        self.calls.append("query")
        if self.query_hangs:
            await asyncio.sleep(60)

    async def set_time(self) -> bool:
        self.calls.append("set_time")
        self.running += 1
        self.max_running = max(self.max_running, self.running)
        try:
            if self.mode == "raise":
                raise RuntimeError("boom")
            if self.mode == "drop":
                self.is_connected = False
                raise RuntimeError("link dropped")
            if self.mode == "hang":
                await asyncio.sleep(60)
            elif self.mode == "slow":
                await asyncio.sleep(0.05)
        except asyncio.CancelledError:
            self.cancelled += 1
            raise
        finally:
            self.running -= 1
        return True


class _Capture(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


class ManagedFake(tmt.FakeBle):
    """A session backend whose set_time hangs and whose link is always up."""

    is_connected = True  # type: ignore[assignment]  # fixture: the link never drops

    async def query_extended_registers(self) -> None:
        return None

    async def set_time(self) -> bool:
        await asyncio.sleep(60)
        return True


async def _settle() -> None:
    for _ in range(5):
        await asyncio.sleep(0)


def _task(adapter: Any) -> asyncio.Task[None] | None:
    getter = getattr(post_connect, "clock_sync_task", None)
    if getter is not None:
        task: asyncio.Task[None] | None = getter(adapter)
        return task
    return getattr(adapter, "_clock_sync_task", None)  # type: ignore[no-any-return]


async def _allow() -> bool:
    return True


async def _route_check(rec: Any) -> None:
    adapter: Any = FakeAdapter("slow")
    app = FastAPI()
    app.include_router(build_node_router(adapter_fn=lambda: adapter, api_key_dep=_allow))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
        bg = asyncio.create_task(_locked(adapter))
        await asyncio.sleep(0.01)
        resp = await client.post("/api/ble/settime")
        await bg
    rec(
        "route: /api/ble/settime never overlaps a running set_time",
        resp.status_code == 200
        and adapter.max_running == 1
        and adapter.calls.count("set_time") == 2,
    )


async def _manager_check(rec: Any) -> None:
    saved = transport_manager.create_backend
    built: list[Any] = []

    def factory(kind: str | None = None, **kwargs: Any) -> Any:
        backend = (
            tmt.create_backend("applink", **kwargs) if kind == "applink" else ManagedFake(**kwargs)
        )
        built.append(backend)
        return backend

    transport_manager.create_backend = factory  # type: ignore[assignment]  # restored below
    seen: list[Any] = []
    try:
        mgr = transport_manager.TransportManager(
            ble_kind="bluez",
            notification_callback=lambda _b: None,
            register_lookup=dict,
            hello_bytes=b"",
            credentials=CredentialStore(),
            on_disconnect=seen.append,
        )
        first: Any = mgr.build("ble")
        await post_connect.query_and_sync_clock(first)
        t1 = _task(first)
        await _settle()
        first._status.state = ConnectionState.CONNECTED  # else the drop is 'already handled'
        first._on_disconnect_detected(DISCONNECT_LOST)
        await _settle()
        rec(
            "disconnect cancels the sync task and still reports to main",
            t1 is not None and t1.cancelled() and len(seen) == 1,
        )

        second: Any = mgr.build("ble")
        await post_connect.query_and_sync_clock(second)
        t2 = _task(second)
        await _settle()
        await mgr.switch("applink")
        await _settle()
        rec("switch cancels the old backend's sync task", t2 is not None and t2.cancelled())
    finally:
        transport_manager.create_backend = saved  # type: ignore[assignment]


async def run_clock_sync_tests() -> bool:  # noqa: PLR0915 - flat check list
    ok = True

    def rec(name: str, cond: bool) -> None:
        nonlocal ok
        print(f"  [{'PASS' if cond else 'FAIL'}] clock_sync: {name}")
        ok = ok and cond

    saved = (
        ble_main.HELLO_SETTLE_DELAY_S,
        ble_main.POST_CONNECT_SETTLE_S,
        ble_main.state.ble_adapter,
        ble_main.state.post_connect_init,
    )
    ble_main.HELLO_SETTLE_DELAY_S = 0
    ble_main.POST_CONNECT_SETTLE_S = 0
    capture = _Capture()
    pc_logger = logging.getLogger(post_connect.__name__)
    pc_logger.addHandler(capture)
    try:
        a: Any = FakeAdapter()
        ble_main.state.ble_adapter = a
        res = await ble_main._connect_and_initialize("AA:BB")
        await _settle()
        rec(
            "connect path: one set_time after query",
            res and a.calls == ["hello", "query", "set_time"],
        )

        b: Any = FakeAdapter()
        await ble_main._ensure_connected_post_init(b)
        await _settle()
        rec("ensure path: one set_time after query", b.calls == ["hello", "query", "set_time"])

        h: Any = FakeAdapter("hang")
        t0 = asyncio.get_running_loop().time()
        await asyncio.wait_for(ble_main._ensure_connected_post_init(h), timeout=2)
        rec("hanging set_time does not delay the init", asyncio.get_running_loop().time() - t0 < 1)
        await _settle()
        prev = _task(h)
        # a reconnect cancels the still-running previous sync
        await ble_main._ensure_connected_post_init(h)
        await _settle()
        rec(
            "reconnect cancels the previous sync",
            prev is not None and h.cancelled == 1 and prev.cancelled(),
        )
        rec("exactly one live sync after reconnect", h.calls.count("set_time") == 2)
        post_connect.cancel_clock_sync(h)
        await _settle()

        r: Any = FakeAdapter("raise")
        await ble_main._ensure_connected_post_init(r)
        rtask = _task(r)
        await _settle()
        warnings = [x for x in capture.records if x.levelno == logging.WARNING]
        rec(
            "raising set_time stays in the task (no exception) and logs one WARNING",
            rtask is not None
            and rtask.done()
            and not rtask.cancelled()
            and rtask.exception() is None
            and len(warnings) == 1
            and "time sync failed" in warnings[0].getMessage(),
        )

        capture.records.clear()
        d: Any = FakeAdapter("drop")
        await ble_main._ensure_connected_post_init(d)
        await _settle()
        rec(
            "sync failing because the link dropped logs DEBUG, not WARNING",
            "set_time" in d.calls
            and not [x for x in capture.records if x.levelno >= logging.WARNING],
        )

        # deadline cancel of the post-init still schedules the sync
        q: Any = FakeAdapter()
        q.query_hangs = True
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(post_connect.query_and_sync_clock(q), timeout=0.05)
        await _settle()
        rec("deadline-cancelled query still schedules the sync", "set_time" in q.calls)

        # two overlapping set_time_locked calls never run set_time concurrently
        c: Any = FakeAdapter("slow")
        await asyncio.gather(_locked(c), _locked(c))
        rec(
            "overlapping set_time_locked calls are serialised",
            c.calls.count("set_time") == 2 and c.max_running == 1,
        )
        # background sync racing the route's call (legacy connect path)
        c2: Any = FakeAdapter("slow")
        await post_connect.query_and_sync_clock(c2)
        await asyncio.sleep(0.01)
        await _locked(c2)
        await _settle()
        rec("background sync and a route call never overlap", c2.max_running == 1)

        await _route_check(rec)
        await _manager_check(rec)
    finally:
        pc_logger.removeHandler(capture)
        (
            ble_main.HELLO_SETTLE_DELAY_S,
            ble_main.POST_CONNECT_SETTLE_S,
            ble_main.state.ble_adapter,
            ble_main.state.post_connect_init,
        ) = saved
    return ok


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(run_clock_sync_tests()) else 1)

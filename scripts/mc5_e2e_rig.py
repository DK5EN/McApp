"""Test rig of `scripts/mc5_e2e.py`: fake node in this process, real backend in a subprocess.

The backend runs through `scripts/mc5_demo.sh backend` in a fresh /tmp directory on port 2981 and
can be stopped and started again with the same state. Its SSE stream `/events` is collected in a
`Hub`; every wait is a condition on that hub (woken by an event or by the node), not a sleep.
"""

# ruff: noqa: PLR2004 - HTTP statuses in the rig are literal

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import os
import signal
import socket
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import uvicorn
from mc5_fake_node import FakeNode
from mc5_fake_scenarios import PEERS
from mc5_fake_service import build_app

REPO = Path(__file__).resolve().parent.parent
API = "http://127.0.0.1:2981"
ORIGIN = "http://127.0.0.1:5197"
TIMEOUT_S = 30.0


class Hub:
    """Events of the backend's SSE stream, and a wait that wakes on every new event."""

    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []
        self.cond = asyncio.Condition()

    async def add(self, name: str, payload: dict[str, Any]) -> None:
        async with self.cond:
            self.events.append((name, payload))
            self.cond.notify_all()

    async def poke(self) -> None:
        async with self.cond:
            self.cond.notify_all()

    async def until(self, pred: Callable[[], bool], within: float = TIMEOUT_S) -> bool:
        try:
            async with self.cond:
                await asyncio.wait_for(self.cond.wait_for(pred), within)
        except TimeoutError:
            return False
        return True

    def named(self, name: str, start: int = 0) -> list[dict[str, Any]]:
        return [p for n, p in self.events[start:] if n == name]

    def transfer(self, xid: int, state: str, start: int = 0) -> dict[str, Any] | None:
        found = [t for t in self.named("mc5:transfer", start) if t["xid"] == xid]
        return next((t for t in found if t["state"] == state), None)


class Rig:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.hub = Hub()
        self.node = FakeNode(speed=200_000.0)
        self.http = httpx.AsyncClient(base_url=API, timeout=20.0)
        self.proc: asyncio.subprocess.Process | None = None
        self.sse: asyncio.Task[None] | None = None
        self.server: uvicorn.Server | None = None
        self.server_task: asyncio.Task[None] | None = None
        self.port = 0
        self.runs = 0

    async def start_node(self) -> None:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = int(sock.getsockname()[1])
        loop = asyncio.get_running_loop()
        self.node.on_change = lambda: loop.create_task(self.hub.poke())
        cfg = uvicorn.Config(
            build_app(self.node), host="127.0.0.1", port=self.port, log_level="warning"
        )
        self.server = uvicorn.Server(cfg)
        self.server_task = asyncio.create_task(self.server.serve())

    async def start_backend(self) -> None:
        self.runs += 1
        log = (self.root / f"backend{self.runs}.log").open("wb")
        self.proc = await asyncio.create_subprocess_exec(
            "bash",
            str(REPO / "scripts" / "mc5_demo.sh"),
            "backend",
            str(self.root / "demo"),
            str(self.port),
            ORIGIN,
            stdout=log,
            stderr=asyncio.subprocess.STDOUT,
            start_new_session=True,
        )
        for _ in range(300):
            if self.proc.returncode is not None:
                raise RuntimeError(f"backend ended early, see {log.name}")
            with contextlib.suppress(httpx.HTTPError):
                if (await self.http.get("/api/mc5/state")).status_code == 200:
                    break
            await asyncio.sleep(0.2)
        else:
            raise RuntimeError("backend did not answer")
        mark = len(self.hub.events)
        self.sse = asyncio.create_task(self._read_events())
        await self.hub.until(lambda: self.node.consumers > 0)
        if not (await self.state())["available"]:  # the node answers the first QUERY
            await self.hub.until(
                lambda: any(s["available"] for s in self.hub.named("mc5:state", mark))
            )

    async def _read_events(self) -> None:
        name = ""
        with contextlib.suppress(httpx.HTTPError):
            async with httpx.AsyncClient(base_url=API, timeout=httpx.Timeout(None)) as client:  # noqa: SIM117
                async with client.stream("GET", "/events") as resp:
                    async for line in resp.aiter_lines():
                        if line.startswith("event:"):
                            name = line[6:].strip()
                        elif line.startswith("data:") and name.startswith("mc5:"):
                            await self.hub.add(name, json.loads(line[5:]))

    async def stop_backend(self) -> None:
        if self.proc is not None and self.proc.returncode is None:
            os.killpg(self.proc.pid, signal.SIGTERM)  # a process group this script started
            try:
                await asyncio.wait_for(self.proc.wait(), 20)
            except TimeoutError:
                os.killpg(self.proc.pid, signal.SIGKILL)
                await self.proc.wait()
        if self.sse is not None:
            self.sse.cancel()
            await asyncio.gather(self.sse, return_exceptions=True)
        await self.hub.until(lambda: self.node.consumers == 0, 10)

    async def stop_all(self) -> None:
        await self.stop_backend()
        await self.http.aclose()
        if self.server is not None and self.server_task is not None:
            self.server.should_exit = True
            await self.server_task

    # ------------------------------------------------------------ helpers

    async def state(self) -> dict[str, Any]:
        return (await self.http.get("/api/mc5/state")).json()  # type: ignore[no-any-return]

    async def post(self, path: str, **body: Any) -> httpx.Response:
        return await self.http.post(path, json=body)

    async def send_object(self, kind: str, fmt: int, name: str, data: bytes) -> httpx.Response:
        return await self.post(
            "/api/mc5/transfers",
            dst=PEERS[0],
            kind=kind,
            format=fmt,
            name=name,
            data_base64=base64.b64encode(data).decode(),
        )

    async def listen(self, mode: int) -> None:
        mark = len(self.hub.events)
        await self.post("/api/mc5/listen", mode=mode)
        await self.hub.until(
            lambda: any(s["listen"] == mode for s in self.hub.named("mc5:state", mark))
        )

    def objects_by(self, objs: list[dict[str, Any]], **want: Any) -> list[dict[str, Any]]:
        return [o for o in objs if all(o[k] == v for k, v in want.items())]


class Checks:
    def __init__(self) -> None:
        self.results: list[tuple[bool, str]] = []

    def __call__(self, name: str, ok: bool, detail: object = "") -> bool:
        self.results.append((ok, name))
        print(f"{'ok  ' if ok else 'FAIL'} {name}" + ("" if ok else f"  -> {detail!r}"), flush=True)
        return ok

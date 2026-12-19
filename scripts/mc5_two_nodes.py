#!/usr/bin/env python3
"""MeshCom 5 through two McApps and two real nodes (bench, INSTRUMENT not needed).

    uv run python scripts/mc5_two_nodes.py --env FILE --tx DK5EN-1=HOST --rx DK5EN-92=HOST [--keep]

Each side is the real chain: ble_service (App Link) and the McApp backend, both on the loopback
with their state in a fresh /tmp directory. The App Link passwords come from FILE
(`MC_PW_<CALL>=...`, `-` as `_`) and are never printed. Traffic goes only as direct messages
between the two own nodes. Sends a key, signed messages (normal and EMCOM), confirms the key at
the receiver, and an image that must arrive byte for byte. Both nodes go back to listen mode 4.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import contextlib
import os
import shutil
import signal
import socket
import sys
import tempfile
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import httpx
from mc5_fake_scenarios import make_png

REPO = Path(__file__).resolve().parent.parent
BENCH = ("DK5EN-1", "DK5EN-14", "DK5EN-90", "DK5EN-92")
ORIGIN = "http://127.0.0.1:5197"
HTTP_OK = 200


def password(env: Path, call: str) -> str:
    key = f"MC_PW_{call.replace('-', '_')}="
    for line in env.read_text().splitlines():
        if line.startswith(key):
            return line[len(key) :].strip().strip("\"'")
    raise SystemExit(f"{call}: no {key[:-1]} in {env}")


async def until(fn: Callable[[], Awaitable[Any]], within: float, step: float = 0.5) -> Any:
    """The first true value of fn, or its last value when the time is over."""
    end = time.monotonic() + within
    while True:
        with contextlib.suppress(httpx.HTTPError):
            got = await fn()
            if got or time.monotonic() > end:
                return got
        if time.monotonic() > end:
            return None
        await asyncio.sleep(step)


class Side:
    """ble_service and McApp of one node."""

    def __init__(self, call: str, host: str, root: Path, index: int) -> None:
        self.call, self.host, self.dir = call, host, root / call
        self.ble_port, self.api_port = 18091 + index, 2991 + index
        self.ble = httpx.AsyncClient(base_url=f"http://127.0.0.1:{self.ble_port}", timeout=60)
        self.api = httpx.AsyncClient(base_url=f"http://127.0.0.1:{self.api_port}", timeout=30)
        self.procs: list[asyncio.subprocess.Process] = []

    async def _spawn(self, name: str, *cmd: str, **env: str) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        with (self.dir / f"{name}.log").open("wb") as log:
            self.procs.append(
                await asyncio.create_subprocess_exec(
                    *cmd,
                    cwd=REPO,
                    env=os.environ | env,
                    stdout=log,
                    stderr=asyncio.subprocess.STDOUT,
                    start_new_session=True,
                )
            )

    async def start(self, pw: str) -> None:
        await self._spawn(
            "ble_service",
            sys.executable,
            "-m",
            "ble_service.src.main",
            BLE_SERVICE_HOST="127.0.0.1",
            BLE_SERVICE_PORT=str(self.ble_port),
            BLE_SERVICE_API_KEY="disabled",
            BLE_AUTO_CONNECT="false",
            BLE_STATE_FILE=str(self.dir / "ble_state.json"),
        )
        if not await until(lambda: self._ok(self.ble, "/health"), 30):
            raise RuntimeError(f"{self.call}: ble_service did not start, see {self.dir}")
        await self.ble.post("/api/applink/credentials", json={"password": pw})
        res = await self.ble.post(
            "/api/ble/ensure_connected",
            json={"device_address": socket.gethostbyname(self.host), "transport": "applink"},
        )
        status = (await self.ble.get("/api/ble/status")).json()
        if not status["connected"]:
            raise RuntimeError(f"{self.call}: no App Link, {res.status_code} {res.text[:200]}")
        print(f"{self.call}: App Link connected", flush=True)
        await self._spawn(
            "backend",
            "bash",
            str(REPO / "scripts" / "mc5_demo.sh"),
            "backend",
            str(self.dir / "mcapp"),
            str(self.ble_port),
            ORIGIN,
            MC5_CALL=self.call,
            MC5_API_PORT=str(self.api_port),
        )
        if not await until(lambda: self._ok(self.api, "/api/mc5/state"), 90):
            raise RuntimeError(f"{self.call}: McApp did not start, see {self.dir}")

    @staticmethod
    async def _ok(client: httpx.AsyncClient, path: str) -> bool:
        return (await client.get(path)).status_code == HTTP_OK

    async def get(self, path: str) -> Any:
        return (await self.api.get(path)).json()

    async def listen(self, mode: int) -> dict[str, Any] | None:
        async def ready() -> dict[str, Any] | None:
            st = await self.get("/api/mc5/state")
            return st if st["listen"] == mode and st["call"] == self.call else None

        for _ in range(3):
            await self.api.post("/api/mc5/listen", json={"mode": mode})
            if st := await until(ready, 15):
                return st  # type: ignore[no-any-return]
        return None

    async def stop(self) -> None:
        for proc in reversed(self.procs):  # process groups this script started
            if proc.returncode is None:
                os.killpg(proc.pid, signal.SIGTERM)
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(proc.wait(), 20)
            if proc.returncode is None:
                os.killpg(proc.pid, signal.SIGKILL)
        await self.ble.aclose()
        await self.api.aclose()


async def scenario(tx: Side, rx: Side) -> bool:
    ok_all = True

    def check(name: str, ok: object, detail: object = "") -> None:
        nonlocal ok_all
        ok_all &= bool(ok)
        print(f"{'ok  ' if ok else 'FAIL'} {name}  {detail}", flush=True)

    for side in (tx, rx):
        st = await side.listen(5)
        check(
            f"{side.call}: listens for MeshCom 5, all functions on",
            st and all(st["features"].values()),
        )

    key = (await tx.api.post("/api/mc5/keys/own", json={})).json()
    t0 = time.monotonic()
    sent = await tx.api.post("/api/mc5/keys/own/send", json={})

    async def key_there() -> Any:
        known = (await rx.get("/api/mc5/keys"))["known"]
        return [k for k in known if k["fingerprint"] == key["fingerprint"]]

    got = await until(key_there, 90)
    check("key by radio", got, f"{sent.status_code}, {time.monotonic() - t0:.1f} s")
    if got:
        conf = await rx.api.post(f"/api/mc5/keys/{tx.call}/{key['fingerprint']}/confirm", json={})
        check(
            "key confirmed by the user of the receiver", conf.status_code == HTTP_OK, conf.text[:80]
        )

    for prio, what in ((0, "normal"), (1, "EMCOM"), (2, "EMCOM urgent")):
        before = {p["msg_id"] for p in await rx.get("/api/mc5/proofs")}
        t0 = time.monotonic()
        text = f"TEST {what} {int(time.time()) % 100000}"
        body = {"dst": rx.call, "text": text, "priority": prio, "sign": True}
        res = await tx.api.post("/api/mc5/text", json=body)

        async def proven(old: set[int] = before) -> Any:
            new = [p for p in await rx.get("/api/mc5/proofs") if p["msg_id"] not in old]
            return [p for p in new if p["state"] == "confirmed"]

        done = await until(proven, 150)
        check(
            f"{what} message, signature confirmed",
            done,
            f"{res.status_code}, {time.monotonic() - t0:.1f} s",
        )

    png = make_png()
    t0 = time.monotonic()
    body = {"dst": rx.call, "kind": "image", "format": 4, "name": "bench.png"}
    res = await tx.api.post(
        "/api/mc5/transfers", json=body | {"data_base64": base64.b64encode(png).decode()}
    )

    async def stored() -> Any:
        objs = await rx.get("/api/mc5/objects")
        return [o for o in objs if o["direction"] == "in" and o["name"] == "bench.png"]

    objs = await until(stored, 600, 1)
    data = b""
    if objs:
        data = (await rx.api.get(f"/api/mc5/objects/{objs[0]['id']}/content")).content
    took = f"{res.status_code}, {len(png)} bytes, {time.monotonic() - t0:.1f} s"
    check("image byte for byte", data == png, took)
    for side in (tx, rx):
        check(f"{side.call}: back to listen 4", await side.listen(4))
    return ok_all


async def run(a: argparse.Namespace) -> int:
    root = Path(tempfile.mkdtemp(prefix="mc5-two-nodes."))
    sides = [Side(call, host, root, i) for i, (call, host) in enumerate((a.tx, a.rx))]
    ok = False
    try:
        for side in sides:
            await side.start(password(a.env, side.call))
        ok = await scenario(*sides)
    finally:
        for side in sides:
            await side.stop()
        if a.keep or not ok:
            print(f"state and logs: {root}")
        else:
            shutil.rmtree(root)
    print("all checks passed" if ok else "FAILED")
    return 0 if ok else 1


def pair(text: str) -> tuple[str, str]:
    call, _, host = text.partition("=")
    if call not in BENCH or not host:
        raise argparse.ArgumentTypeError(f"own bench node as CALL=HOST, one of {', '.join(BENCH)}")
    return call, host


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--env", type=Path, required=True)
    ap.add_argument("--tx", type=pair, required=True)
    ap.add_argument("--rx", type=pair, required=True)
    ap.add_argument("--keep", action="store_true", help="keep state and logs")
    return asyncio.run(run(ap.parse_args()))


if __name__ == "__main__":
    sys.exit(main())

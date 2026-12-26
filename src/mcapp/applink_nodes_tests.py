"""Saved App Link nodes: own password per node, and never one node's password at another.

Fully offline: a stub BLE client, a temp DB, the real routers. The stub logs in with whatever
password was pushed last, as ble_service does.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
import tempfile
from pathlib import Path
from typing import Any

import httpx

from .applink_service import ApplinkService
from .applink_service_tests import _Capture, _Env, _Manager, _StubClient
from .ble_client import BLEStatus, ConnectionState
from .commands.constants import has_console
from .sse_routes.applink import build_applink_router
from .sse_routes.deploy import build_deploy_router
from .stall_middleware import _BODY_WITHHELD_EXACT
from .weblite import FastAPI

A, B, C = "192.168.1.10", "192.168.1.11", "192.168.1.12"
PW = {A: "secretA", B: "secretB", C: "secretC"}


class _Node(_StubClient):
    """`ram` is ble_service's one password; `logins` lists (address, password tried)."""

    def __init__(self) -> None:
        super().__init__()
        self.ram: str | None = None
        self.logins: list[tuple[str, str | None]] = []
        self.down: set[str] = set()
        self.gate: asyncio.Event | None = None
        self.status = BLEStatus()

    async def push_applink_credentials(self, password: str) -> bool | None:
        if self.push_result:
            self.ram = password
        return await super().push_applink_credentials(password)

    async def clear_applink_credentials(self) -> bool:
        self.ram = None
        return await super().clear_applink_credentials()

    async def ensure_connected(self, *args: Any) -> dict[str, Any]:
        host = args[0]
        if self.gate is not None:
            await self.gate.wait()
        if host in self.down:
            return {"success": False, "message": "x", "error_code": "connect_failed"}
        self.logins.append((host, self.ram))
        ok = PW.get(host) == self.ram
        return {"success": ok, "message": "", "error_code": None if ok else "auth_failed"}


class _Rig:
    """The real routers over a stub node, plus the few calls every case needs."""

    def __init__(self, env: _Env, node: _Node, client: httpx.AsyncClient) -> None:
        self.env, self.node, self.c = env, node, client
        self.svc: ApplinkService = env.service

    async def connect(self, host: str) -> dict[str, Any]:
        body = {"device_address": host, "transport": "applink"}
        answer: dict[str, Any] = (await self.c.post("/api/ble/ensure_connected", json=body)).json()
        return answer

    async def save(self, host: str, **info: Any) -> Any:
        return await self.c.put("/api/applink/nodes", json={"host": host, **info})

    async def nodes(self) -> dict[str, dict[str, Any]]:
        rows = (await self.c.get("/api/applink/nodes")).json()["nodes"]
        return {r["host"]: r for r in rows}

    def active_password(self) -> str | None:
        token = self.env.raw_token()
        return None if token is None else self.env.box.decrypt(token, "applink.password")


async def _connect_cases(rig: _Rig, rec: Any) -> None:
    """Whose password goes where when a connect works or fails."""
    node = rig.node
    r = await rig.connect(A)
    rec("no password at all: no_password, no login", r["error_code"] == "no_password")

    # A box from before the list: one stored password, and nobody knows whose it is.
    await rig.svc.set_password(PW[A])
    r = await rig.connect(B)
    rec(
        "the password from before the node list is not tried at any node",
        r["error_code"] == "no_password" and not node.logins and not await rig.nodes(),
    )
    # The link is up: it is that node's password, also when a connect is the first call.
    node.status.transport, node.status.peer = "applink", A
    node.status.state = ConnectionState.CONNECTED
    r = await rig.connect(A)
    rec("the connected node of an older install can reconnect", r["success"])
    node.logins.clear()
    got = await rig.nodes()
    rec("the connected node of an older install joins the list", got[A]["active"])
    rec("and keeps its password", got[A]["password_set"])

    r = await rig.connect(B)
    rec(
        "a node without a password is not tried with another node's",
        r["error_code"] == "no_password" and not node.logins and node.ram == PW[A],
    )

    r1 = await rig.save(B, call="dk5en-1", hw="HELTEC_V3", fw="4.41a", password=PW[B])
    got = await rig.nodes()
    rec(
        "saving another node leaves the running link's password alone",
        r1.status_code == 200 and node.ram == PW[A] and rig.active_password() == PW[A],
    )
    rec("node facts are kept", (got[B]["call"], got[B]["hw"]) == ("DK5EN-1", "HELTEC_V3"))
    rec("no password in any answer", not any(p in r1.text for p in PW.values()))

    node.down = {B}
    await rig.connect(B)
    rec(
        "failed connect: the previous password is back, stored and in ble_service",
        node.ram == PW[A] and rig.active_password() == PW[A] and (await rig.nodes())[A]["active"],
    )
    node.down = set()
    await rig.save(C, call="DK5EN-2", password="wrong")
    await rig.connect(C)
    rec("wrong password: one login, then the previous one is back", node.ram == PW[A])
    rec("exactly one login at C", [h for h, _ in node.logins].count(C) == 1)

    ok = await rig.connect(B)
    got = await rig.nodes()
    rec("connect with the own password works", ok["success"] and node.logins[-1] == (B, PW[B]))
    rec(
        "the connected node becomes the one to return to",
        got[B]["active"] and not got[A]["active"] and rig.active_password() == PW[B],
    )
    node.status.peer = B


async def _race_cases(rig: _Rig, rec: Any) -> None:
    """Two connects, or a push, at the same time."""
    node = rig.node
    # Two connects at once: the second is refused, its password never reaches ble_service.
    node.gate = asyncio.Event()
    first = asyncio.create_task(rig.connect(A))
    await asyncio.sleep(0.05)
    second = await rig.connect(B)
    push = asyncio.create_task(rig.svc.push_to_ble_service())
    await asyncio.sleep(0.05)
    during = node.ram
    node.gate.set()
    done = await first
    await push
    node.gate = None
    rec("a second connect is refused as busy", second["error_code"] == "busy")
    rec("no push gets between password and login", during == PW[A] and done["success"])

    node.push_result = None
    before = len(node.logins)
    r = await rig.connect(B)
    rec("password not taken: no login", not r["success"] and len(node.logins) == before)
    node.push_result = True


async def _list_cases(rig: _Rig, rec: Any) -> None:
    """Moved nodes, the console login, deleting, bad input."""
    node = rig.node
    # DHCP moves a node, and another one takes over an address.
    await rig.save("192.168.1.20", call="DK5EN-1")
    got = await rig.nodes()
    rec("new address, same call: moved with its password", B not in got)
    rec("password moved along", got["192.168.1.20"]["password_set"])
    await rig.save("192.168.1.20", call="DL1ABC-1")
    got = await rig.nodes()
    rec(
        "another call at a known address: old password gone",
        not got["192.168.1.20"]["password_set"],
    )

    rec(
        "console: the node's own password by name",
        await rig.svc.stored_password("dk5en-2.local") == "wrong",
    )
    rec(
        "console: unknown address takes the active one", await rig.svc.stored_password("x") == PW[A]
    )

    await rig.save(A, password="changedA")
    rec("new password of the active node reaches ble_service", node.ram == "changedA")
    rec("and is the active one", rig.active_password() == "changedA")
    await rig.c.delete(f"/api/applink/nodes/{A}")
    rec(
        "deleting the active node clears its password",
        node.ram is None and rig.env.raw_token() is None,
    )

    bad = [
        await rig.save("8.8.8.8"),
        await rig.save("node.local"),
        await rig.save(A, password="x" * 15),
        await rig.save(A, password=5),
        await rig.c.put("/api/applink/nodes", content=b"{" + b"secretA"),
    ]
    rec(
        "bad input is a 400 without echo",
        all(x.status_code == 400 and "secretA" not in x.text for x in bad),
    )
    evil = {"host": "evil.example.com"}
    codes = [
        (await rig.c.get("/api/applink/nodes", headers=evil)).status_code,
        (await rig.c.put("/api/applink/nodes", json={"host": A}, headers=evil)).status_code,
        (await rig.c.delete(f"/api/applink/nodes/{A}", headers=evil)).status_code,
    ]
    rec("foreign Host refused", codes == [403, 403, 403])
    for i in range(40):
        last = await rig.save(f"10.0.0.{i + 1}")
    rec("the list is capped", last.status_code == 409 and len(await rig.nodes()) <= 32)


async def _cases(tmp: Path, rec: Any) -> None:
    env = _Env(tmp)
    node = _Node()
    env.client = node
    await env.open()
    app = FastAPI()
    manager: Any = _Manager(node, env.service)
    app.include_router(build_applink_router(env.service, lambda: node))
    app.include_router(build_deploy_router(manager))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as c:
        rig = _Rig(env, node, c)
        await _connect_cases(rig, rec)
        await _race_cases(rig, rec)
        await _list_cases(rig, rec)
    with sqlite3.connect(env.storage.db_path) as conn:
        dump = "\n".join(conn.iterdump())
    rec("no password in the database file", not any(p in dump for p in PW.values()))
    rec("the body is withheld from stall records", "/api/applink/nodes" in _BODY_WITHHELD_EXACT)
    await env.storage.close()


async def run_applink_nodes_tests() -> bool:
    """Return True iff every saved-node case passes."""
    results: list[tuple[str, bool]] = []
    capture = _Capture()
    logging.getLogger().addHandler(capture)
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            await _cases(Path(tmp), lambda label, ok: results.append((label, bool(ok))))
    finally:
        logging.getLogger().removeHandler(capture)
    leaked = any(p in line for line in capture.lines for p in PW.values())
    results.append(("no password in the log", not leaked))
    for label, ok in results:
        if has_console or not ok:
            print(f"{'PASS' if ok else 'FAIL'} | {label}")
    return all(ok for _, ok in results)


if __name__ == "__main__":
    raise SystemExit(0 if asyncio.run(run_applink_nodes_tests()) else 1)

"""Self-tests for scripts/applink_fake_node.py (the App Link loopback fixture).

Fully offline, loopback only, no pytest. Uses a minimal raw websockets client defined here.
"""

from __future__ import annotations

import asyncio
import json
import pathlib
import sys
import time
from collections.abc import Awaitable, Callable
from typing import Any

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from applink_fake_node import SUBPROTOCOL, FakeApplinkNode
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, InvalidStatus
from websockets.typing import Subprotocol

VECTORS = (
    pathlib.Path(__file__).resolve().parent.parent / "ble_service" / "src" / "applink_vectors.json"
)
SEC = Subprotocol(SUBPROTOCOL)
PASSWORD = "secret"


def _mac(password: str, nonce: str) -> str:
    import hashlib
    import hmac

    key = password.rstrip(" ").encode()
    return hmac.new(key, b"MCAPPLINK1" + bytes.fromhex(nonce), hashlib.sha256).hexdigest()


async def _open(port: int, path: str = "/applink") -> ClientConnection:
    return await connect(
        f"ws://127.0.0.1:{port}{path}", subprotocols=[SEC], ping_interval=None, open_timeout=2
    )


async def _login(
    port: int, password: str = PASSWORD
) -> tuple[ClientConnection, dict[str, Any], dict[str, Any]]:
    ws = await _open(port)
    chal = json.loads(await asyncio.wait_for(ws.recv(), 2))
    await ws.send(json.dumps({"t": "auth", "mac": _mac(password, chal["nonce"])}))
    reply = json.loads(await asyncio.wait_for(ws.recv(), 2))
    return ws, chal, reply


async def _closed_code(ws: ClientConnection) -> int:
    try:
        while True:
            await asyncio.wait_for(ws.recv(), 2)
    except ConnectionClosed:
        assert ws.close_code is not None
        return ws.close_code


async def _with_node(node: FakeApplinkNode, body: Callable[[int], Awaitable[None]]) -> None:
    port = await node.start()
    try:
        await body(port)
    finally:
        await node.stop()


async def _t_login_ok() -> None:
    vec = json.loads(VECTORS.read_text())["mac_vectors"][0]
    node = FakeApplinkNode(vec["password"])

    async def body(port: int) -> None:
        ws, chal, ok = await _login(port, vec["password"])
        assert chal["t"] == "chal"
        assert chal["v"] == 2
        assert len(chal["nonce"]) == 32
        assert chal["call"] == "DK5EN-1"
        assert ws.subprotocol == SUBPROTOCOL
        assert ok["t"] == "ok"
        assert ok["mtu"] == 257
        assert ok["caps"] == ["bye", "status"]
        assert isinstance(ok["boot"], int)
        assert node.logins_ok == 1
        await ws.close()

    await _with_node(node, body)


async def _t_oracle_matches_vectors() -> None:
    from applink_fake_node import expected_mac

    for vec in json.loads(VECTORS.read_text())["mac_vectors"]:
        assert expected_mac(vec["password"], vec["nonce"]) == vec["mac"], vec["name"]


async def _t_wrong_password() -> None:
    node = FakeApplinkNode()

    async def body(port: int) -> None:
        ws, _, reply = await _login(port, "nope")
        assert reply == {"t": "err", "code": "auth"}
        assert await _closed_code(ws) == 4401
        assert node.logins_failed == 1

    await _with_node(node, body)


async def _t_bad_subprotocol_and_path() -> None:
    node = FakeApplinkNode()

    async def body(port: int) -> None:
        cases: list[tuple[list[Subprotocol] | None, str, int]] = [
            ([Subprotocol("other.1")], "/applink", 400),
            (None, "/applink", 400),
            ([SEC], "/nope", 404),
        ]
        for protocols, path, status in cases:
            seen: int | None = None
            try:
                await connect(
                    f"ws://127.0.0.1:{port}{path}", subprotocols=protocols, open_timeout=2
                )
            except InvalidStatus as exc:
                seen = exc.response.status_code
            assert seen == status, (path, seen)

    await _with_node(node, body)


async def _t_login_timeout_and_binary_before_ok() -> None:
    node = FakeApplinkNode(login_timeout_s=0.2)

    async def body(port: int) -> None:
        ws = await _open(port)
        await ws.recv()
        await ws.send(json.dumps({"t": "ping"}))  # ignored during the challenge
        assert await _closed_code(ws) == 4408
        ws2 = await _open(port)
        await ws2.recv()
        await ws2.send(b"\x02\x10")
        assert await _closed_code(ws2) == 4401

    await _with_node(node, body)


async def _t_refuse_logins() -> None:
    # The real node answers the client's `auth`, then errs and closes (alHandleAuth):
    # 4429 -> locked, 4403 -> disabled, anything else -> auth. It never closes right after chal.
    for close_code, err_code in ((4403, "disabled"), (4429, "locked"), (4401, "auth")):
        node = FakeApplinkNode()
        node.refuse_logins_with = close_code

        async def body(port: int, close_code: int = close_code, err_code: str = err_code) -> None:
            ws = await _open(port)
            chal = json.loads(await ws.recv())
            assert chal["t"] == "chal"
            try:
                await asyncio.wait_for(ws.recv(), 0.3)
                raise AssertionError("node spoke or closed before the client's auth")
            except TimeoutError:
                pass
            await ws.send(json.dumps({"t": "auth", "mac": _mac(PASSWORD, chal["nonce"])}))
            assert json.loads(await asyncio.wait_for(ws.recv(), 2)) == {
                "t": "err",
                "code": err_code,
            }
            assert await _closed_code(ws) == close_code

        await _with_node(node, body)


async def _t_hello_burst_and_oversize() -> None:
    burst = (b"\x44\x01\x00\x00", b"\x40\x02\x00\x00")
    node = FakeApplinkNode(burst=burst)

    async def body(port: int) -> None:
        ws, _, _ = await _login(port)
        await ws.send(b"\x02\x10")
        got = [await asyncio.wait_for(ws.recv(), 2) for _ in burst]
        assert tuple(got) == burst
        assert node.received == [b"\x02\x10"]
        await node.send_frame(b"\x40\x09")
        assert await asyncio.wait_for(ws.recv(), 2) == b"\x40\x09"
        await ws.send(b"\x00" * 301)
        assert await _closed_code(ws) == 1009

    await _with_node(node, body)


async def _t_heartbeat_and_silence() -> None:
    node = FakeApplinkNode(hb_interval_s=0.1, silence_s=0.35)

    async def body(port: int) -> None:
        ws, _, _ = await _login(port)
        assert json.loads(await asyncio.wait_for(ws.recv(), 2)) == {"t": "hb"}
        assert await _closed_code(ws) == 4408
        node.set_silent(True)
        ws2, _, _ = await _login(port)
        try:
            await asyncio.wait_for(ws2.recv(), 0.6)
            raise AssertionError("silent node must not send")
        except TimeoutError:
            pass
        assert ws2.close_code is None

    await _with_node(node, body)


async def _t_takeover_and_version1() -> None:
    node = FakeApplinkNode()

    async def body(port: int) -> None:
        first, _, _ = await _login(port)
        second, _, _ = await _login(port)
        bye = json.loads(await asyncio.wait_for(first.recv(), 2))
        assert bye == {"t": "bye", "reason": "takeover", "by": "lan", "ip": "127.0.0.1"}
        assert await _closed_code(first) == 4409
        await node.close_session(1001, {"reason": "reboot", "back": 15})
        assert json.loads(await asyncio.wait_for(second.recv(), 2))["reason"] == "reboot"
        assert await _closed_code(second) == 1001

    await _with_node(node, body)
    v1 = FakeApplinkNode(version=1)

    async def body1(port: int) -> None:
        ws, chal, ok = await _login(port)
        assert chal["v"] == 1
        assert ok == {"t": "ok", "mtu": 257}
        await ws.close()

    await _with_node(v1, body1)


async def run_applink_fake_node_tests() -> bool:
    tests = [
        _t_login_ok,
        _t_oracle_matches_vectors,
        _t_wrong_password,
        _t_bad_subprotocol_and_path,
        _t_login_timeout_and_binary_before_ok,
        _t_refuse_logins,
        _t_hello_burst_and_oversize,
        _t_heartbeat_and_silence,
        _t_takeover_and_version1,
    ]
    ok = True
    for test in tests:
        t0 = time.monotonic()
        try:
            await asyncio.wait_for(test(), 10)
        except Exception as exc:  # report every failure, keep running
            ok = False
            print(f"FAIL {test.__name__}: {type(exc).__name__}: {exc}")
        else:
            print(f"ok   {test.__name__} ({time.monotonic() - t0:.2f}s)")
    return ok


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(run_applink_fake_node_tests()) else 1)

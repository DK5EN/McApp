"""Loopback fake MeshCom node speaking the App Link protocol (test fixture only).

Contract: MeshCom-Firmware docs/applink-api-contract.md sections 2-4 and 7. The login MAC is
computed here with hmac/hashlib on purpose: an independent oracle, never the client module.
Binds 127.0.0.1 on an ephemeral port only.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import secrets
import time
from typing import Any

from websockets.asyncio.server import Server, ServerConnection, serve
from websockets.datastructures import Headers
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Request, Response

SUBPROTOCOL = "meshcom-applink.1"
PATH = "/applink"
MAX_IN = 300
MTU = 257
HELLO_ID = 0x10


def expected_mac(password: str, nonce_hex: str) -> str:
    key = password.rstrip(" ").encode()
    return hmac.new(key, b"MCAPPLINK1" + bytes.fromhex(nonce_hex), hashlib.sha256).hexdigest()


class FakeApplinkNode:
    def __init__(  # noqa: PLR0913  # frozen constructor API (plan section 7)
        self,
        password: str = "secret",  # noqa: S107  # test fixture default
        *,
        call: str = "DK5EN-1",
        fw: str = "4.41a.12.10",
        hw: str = "HELTEC_V3",
        version: int = 2,
        caps: tuple[str, ...] = ("bye", "status"),
        burst: tuple[bytes, ...] = (),
        hb_interval_s: float = 15.0,
        silence_s: float = 45.0,
        login_timeout_s: float = 10.0,
    ) -> None:
        self.password = password
        self.call = call
        self.fw = fw
        self.hw = hw
        self.version = version
        self.caps = caps
        self.burst = burst
        self.hb_interval_s = hb_interval_s
        self.silence_s = silence_s
        self.login_timeout_s = login_timeout_s
        self.received: list[bytes] = []
        self.logins_ok = 0
        self.logins_failed = 0
        self.refuse_logins_with: int | None = None
        # Both client slots busy: the firmware answers the upgrade with a bare HTTP 503
        # (applink_esp32.cpp alHttpReject(503)).
        self.reject_handshake_503 = False
        # Send a control message with an unknown `t` before `chal` and before `ok`.
        self.send_unknown_t = False
        self._boot = secrets.randbits(32)
        self._silent = False
        self._server: Server | None = None
        self._session: ServerConnection | None = None

    async def start(self) -> int:
        self._server = await serve(
            self._handler,
            "127.0.0.1",
            0,
            process_request=self._process_request,
            subprotocols=[SUBPROTOCOL],  # type: ignore[list-item]  # str literal is a Subprotocol NewType
            max_size=1 << 20,
            ping_interval=None,
            compression=None,
        )
        return int(self._server.sockets[0].getsockname()[1])

    async def stop(self) -> None:
        if self._server is None:
            return
        self._server.close(close_connections=True)
        await self._server.wait_closed()
        self._server = None
        self._session = None

    def set_silent(self, silent: bool) -> None:
        self._silent = silent

    async def send_frame(self, data: bytes) -> None:
        if self._session is not None:
            await self._session.send(data)

    async def close_session(self, code: int, bye: dict[str, Any] | None = None) -> None:
        ws = self._session
        if ws is None:
            return
        await self._close(ws, code, bye)

    @staticmethod
    async def _close(ws: ServerConnection, code: int, bye: dict[str, Any] | None = None) -> None:
        with contextlib.suppress(ConnectionClosed):
            if bye is not None:
                await ws.send(json.dumps({"t": "bye", **bye}, separators=(",", ":")))
            await ws.close(code)

    def _process_request(self, _ws: ServerConnection, request: Request) -> Response | None:
        if self.reject_handshake_503:
            headers = Headers([("Connection", "close"), ("Content-Length", "0")])
            return Response(503, "Service Unavailable", headers, b"")
        offered = [p.strip() for p in request.headers.get("Sec-WebSocket-Protocol", "").split(",")]
        if request.path != PATH:
            return Response(404, "Not Found", Headers(), b"not found\n")
        if SUBPROTOCOL not in offered:
            return Response(400, "Bad Request", Headers(), b"bad subprotocol\n")
        return None

    async def _handler(self, ws: ServerConnection) -> None:
        nonce = secrets.token_hex(16)
        chal: dict[str, Any] = {
            "t": "chal",
            "v": self.version,
            "nonce": nonce,
            "call": self.call,
            "fw": self.fw,
            "hw": self.hw,
        }
        try:
            if self.send_unknown_t:
                await ws.send('{"t":"future-thing","x":1}')
            await ws.send(json.dumps(chal, separators=(",", ":")))
            if not await self._login(ws, nonce):
                return
            previous = self._session
            self._session = ws
            if previous is not None:
                bye = {"reason": "takeover", "by": "lan", "ip": "127.0.0.1"}
                await self._close(previous, 4409, bye)
            ok: dict[str, Any] = {"t": "ok", "mtu": MTU}
            if self.version != 1:
                ok["caps"] = list(self.caps)
                ok["boot"] = self._boot
            if self.send_unknown_t:
                await ws.send('{"t":"future-thing","x":2}')
            await ws.send(json.dumps(ok, separators=(",", ":")))
            self.logins_ok += 1
            await self._serve_session(ws)
        except ConnectionClosed:
            pass
        finally:
            if self._session is ws:
                self._session = None

    async def _login(self, ws: ServerConnection, nonce: str) -> bool:
        deadline = time.monotonic() + self.login_timeout_s
        while True:
            try:
                async with asyncio.timeout_at(
                    asyncio.get_running_loop().time() + max(0.0, deadline - time.monotonic())
                ):
                    msg = await ws.recv()
            except TimeoutError:
                await ws.close(4408)
                return False
            if isinstance(msg, bytes):
                await ws.close(4401)
                return False
            try:
                body = json.loads(msg)
            except ValueError:
                continue
            if not isinstance(body, dict) or body.get("t") != "auth":
                continue  # only auth counts during the challenge
            if self.refuse_logins_with is not None:
                # Real node (alHandleAuth): answers the auth, then errs and closes.
                close = self.refuse_logins_with
                err = {4429: "locked", 4403: "disabled"}.get(close, "auth")
                await ws.send(json.dumps({"t": "err", "code": err}, separators=(",", ":")))
                await ws.close(close)
                return False
            mac = body.get("mac")
            if isinstance(mac, str) and hmac.compare_digest(
                mac, expected_mac(self.password, nonce)
            ):
                return True
            self.logins_failed += 1
            await ws.send('{"t":"err","code":"auth"}')
            await ws.close(4401)
            return False

    async def _serve_session(self, ws: ServerConnection) -> None:
        loop = asyncio.get_running_loop()
        last_rx = loop.time()
        next_hb = last_rx + self.hb_interval_s
        while True:
            now = loop.time()
            wait = 0.05 if self._silent else max(0.0, min(next_hb, last_rx + self.silence_s) - now)
            try:
                msg = await asyncio.wait_for(ws.recv(), timeout=wait)
            except TimeoutError:
                now = loop.time()
                if self._silent:
                    last_rx = now
                    next_hb = now + self.hb_interval_s
                    continue
                if now >= last_rx + self.silence_s:
                    await ws.close(4408)
                    return
                if now >= next_hb:
                    await ws.send('{"t":"hb"}')
                    next_hb = now + self.hb_interval_s
                continue
            if self._silent:
                continue
            last_rx = loop.time()
            data = msg if isinstance(msg, bytes) else msg.encode()
            if len(data) > MAX_IN:
                await ws.close(1009)
                return
            if isinstance(msg, bytes):
                self.received.append(msg)
                if len(msg) > 1 and msg[1] == HELLO_ID:
                    for frame in self.burst:
                        await ws.send(frame)

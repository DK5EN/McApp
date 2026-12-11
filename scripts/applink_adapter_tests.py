"""Startup suite for the App Link backend (`ble_adapter_applink.ApplinkAdapter`).

Fully offline: every case talks to `FakeApplinkNode` on 127.0.0.1 (ephemeral port).
Mutation notes: `_test_takeover` fails if the reader calls the disconnect callback
twice or not at all; `_test_own_disconnect_no_callback` fails if disconnect() stops
forgetting the socket before it closes it.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import pathlib
import socket
import subprocess
import sys
import time
from collections.abc import Awaitable, Callable
from typing import Any
from unittest.mock import patch

_HERE = pathlib.Path(__file__).resolve().parent
_REPO_ROOT = _HERE.parent
for _p in (str(_REPO_ROOT), str(_HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from applink_fake_node import FakeApplinkNode  # noqa: E402 - needs the sys.path bootstrap above

from ble_service.src import ble_adapter_applink as applink_mod  # noqa: E402 - same
from ble_service.src.ble_adapter_applink import ApplinkAdapter  # noqa: E402 - same
from ble_service.src.ble_types import (  # noqa: E402 - same
    BackendUnsupportedError,
    ConnectionState,
    DisconnectInfo,
)
from mcapp.commands.constants import has_console  # noqa: E402 - same

Record = Callable[[str, bool], None]
HOST = "127.0.0.1"
WAIT_S = 3.0


class Rig:
    """One fake node plus one adapter that records callbacks."""

    def __init__(self, node: FakeApplinkNode, password: str | None = "secret") -> None:  # noqa: S107
        self.node = node
        self.frames: list[bytes] = []
        self.infos: list[DisconnectInfo] = []
        self.got = asyncio.Event()
        self.gone = asyncio.Event()
        self.port = 0
        self.password = password
        self.adapter: ApplinkAdapter | None = None

    async def start(self) -> ApplinkAdapter:
        self.port = await self.node.start()

        def on_frame(data: bytes) -> None:
            self.frames.append(data)
            self.got.set()

        self.adapter = ApplinkAdapter(
            notification_callback=on_frame,
            password_lookup=lambda: self.password,
            port=self.port,
            host_allowed=lambda _h: True,  # loopback is outside the private-LAN allowlist
        )

        def on_gone(info: DisconnectInfo) -> None:
            self.infos.append(info)
            self.gone.set()

        self.adapter._disconnect_callback = on_gone
        return self.adapter

    async def stop(self) -> None:
        if self.adapter is not None:
            await self.adapter.disconnect()
        await self.node.stop()


def _free_port() -> int:
    with socket.socket() as s:
        s.bind((HOST, 0))
        return int(s.getsockname()[1])


async def _test_login_ok(rec: Record) -> None:
    rig = Rig(FakeApplinkNode(call="DK5EN-9"))
    ad = await rig.start()
    try:
        ok = await ad.connect(HOST)
        dev = ad.status.device
        rec("login ok -> CONNECTED", ok and ad.status.state == ConnectionState.CONNECTED)
        rec("device name is chal call", dev is not None and dev.name == "DK5EN-9")
        rec("device address is host", dev is not None and dev.address == HOST)
        rec("backend identity", (ad.name, ad.address_kind) == ("applink", "ip"))
    finally:
        await rig.stop()


async def _test_firmware_v1(rec: Record) -> None:
    rig = Rig(FakeApplinkNode(version=1))
    ad = await rig.start()
    try:
        rec("firmware v1 (no caps/boot) logs in", await ad.connect(HOST) and ad.login is not None)
    finally:
        await rig.stop()


async def _test_wrong_password(rec: Record) -> None:
    rig = Rig(FakeApplinkNode(), password="wrong")
    ad = await rig.start()
    try:
        res = await ad.ensure_connected(HOST)
        info = ad.last_disconnect
        rec("wrong password -> False", not res.success and ad.status.state == ConnectionState.ERROR)
        rec("auth_failed stop=True", info is not None and info.code == "auth_failed" and info.stop)
        rec(
            "login stage, error_name auth_failed",
            (res.stage, res.error_name) == ("login", "auth_failed"),
        )
    finally:
        await rig.stop()


async def _test_no_password(rec: Record) -> None:
    node = FakeApplinkNode()
    rig = Rig(node, password=None)
    ad = await rig.start()
    try:
        res = await ad.ensure_connected(HOST)
        rec(
            "no password -> credentials/no_password",
            not res.success and (res.stage, res.error_name) == ("credentials", "no_password"),
        )
        rec("no password: fake saw no auth", node.logins_failed == 0 and node.logins_ok == 0)
        info = ad.last_disconnect
        rec(
            "no password -> last_disconnect no_password/stop",
            info is not None and (info.code, info.stop) == ("no_password", True),
        )
    finally:
        await rig.stop()


async def _test_refusals(rec: Record) -> None:
    for close, code, stop, retry in (
        (4403, "applink_off", True, None),
        (4429, "locked_out", False, 60.0),
    ):
        node = FakeApplinkNode()
        node.refuse_logins_with = close
        rig = Rig(node)
        ad = await rig.start()
        try:
            res = await ad.ensure_connected(HOST)
            info = ad.last_disconnect
            rec(
                f"{close} -> {code}",
                not res.success
                and res.stage == "login"
                and info is not None
                and (info.code, info.stop, info.retry_after_s) == (code, stop, retry),
            )
        finally:
            await rig.stop()


async def _test_refused_port(rec: Record) -> None:
    ad = ApplinkAdapter(
        password_lookup=lambda: "secret", port=_free_port(), host_allowed=lambda _h: True
    )
    res = await ad.ensure_connected(HOST)
    info = ad.last_disconnect
    rec("closed port -> refused", not res.success and res.stage == "connect")
    rec("refused info", info is not None and info.code == "refused" and not info.stop)


async def _test_round_trip(rec: Record) -> None:
    big = bytes([0x00, 0x40]) + bytes(range(255))  # 257 bytes
    small = b"\x05\x40abc"
    rig = Rig(FakeApplinkNode(burst=(small, big)))
    ad = await rig.start()
    try:
        await ad.connect(HOST)
        rec("hello write ok", await ad.send_hello())
        deadline = asyncio.get_running_loop().time() + WAIT_S
        while len(rig.frames) < 2 and asyncio.get_running_loop().time() < deadline:
            rig.got.clear()
            with_timeout = asyncio.wait_for(rig.got.wait(), WAIT_S)
            try:
                await with_timeout
            except TimeoutError:
                break
        rec("fake received hello bytes", rig.node.received[:1] == [ad.hello_bytes])
        rec("burst byte-identical incl. 257 bytes", rig.frames == [small, big])
        await ad._gatt_write(bytes(300))  # firmware APPLINK_MAX_IN: exactly 300 is accepted
        await asyncio.sleep(0.1)
        rec("300-byte write accepted", len(rig.node.received[-1]) == 300)
        oversize = bytes(301)
        n_before = len(rig.node.received)
        try:
            await ad._gatt_write(oversize)
            refused = False
        except ValueError:
            refused = True
        await asyncio.sleep(0.1)
        rec("oversize write refused unsent", refused and len(rig.node.received) == n_before)
        rec("still connected after refusal", ad.is_connected)
    finally:
        await rig.stop()


async def _test_heartbeat_answered(rec: Record) -> None:
    rig = Rig(FakeApplinkNode(hb_interval_s=0.1, silence_s=0.5))
    ad = await rig.start()
    try:
        await ad.connect(HOST)
        try:
            await asyncio.wait_for(rig.gone.wait(), 1.2)
            closed = True
        except TimeoutError:
            closed = False
        rec("heartbeat answered: node did not close", not closed and ad.is_connected)
    finally:
        await rig.stop()


async def _test_silence_watchdog(rec: Record) -> None:
    node = FakeApplinkNode(hb_interval_s=30.0)
    rig = Rig(node)
    ad = await rig.start()
    ad.silence_s = 0.3
    try:
        await ad.connect(HOST)
        await asyncio.wait_for(rig.gone.wait(), WAIT_S)
        await asyncio.sleep(0.2)
        info = rig.infos[0] if rig.infos else None
        rec("silence -> callback exactly once", len(rig.infos) == 1)
        rec(
            "silence -> lost / heartbeat timeout",
            info is not None
            and (info.code, info.stop, info.detail) == ("lost", False, "heartbeat timeout"),
        )
        rec("silence -> DISCONNECTED", ad.status.state == ConnectionState.DISCONNECTED)
    finally:
        await rig.stop()


async def _test_takeover(rec: Record) -> None:
    rig = Rig(FakeApplinkNode())
    ad = await rig.start()
    try:
        await ad.connect(HOST)
        await rig.node.close_session(4409, {"reason": "takeover", "by": "lan", "ip": "127.0.0.1"})
        await asyncio.wait_for(rig.gone.wait(), WAIT_S)
        await asyncio.sleep(0.2)
        info = rig.infos[0] if rig.infos else None
        rec("4409 -> callback exactly once", len(rig.infos) == 1)
        rec(
            "4409 -> taken_over stop detail 'lan 127.0.0.1'",
            info is not None
            and (info.code, info.stop, info.detail) == ("taken_over", True, "lan 127.0.0.1"),
        )
    finally:
        await rig.stop()


async def _test_own_disconnect_no_callback(rec: Record) -> None:
    rig = Rig(FakeApplinkNode())
    ad = await rig.start()
    try:
        await ad.connect(HOST)
        done = await ad.disconnect()
        await asyncio.sleep(0.2)
        rec(
            "own disconnect -> DISCONNECTED",
            done and ad.status.state == ConnectionState.DISCONNECTED,
        )
        rec("own disconnect -> no callback", rig.infos == [])
    finally:
        await rig.stop()


class SlowOkNode(FakeApplinkNode):
    """Fake node that holds back its `ok` until `release` is set or the client leaves."""

    def __init__(self) -> None:
        super().__init__()
        self.in_login = asyncio.Event()
        self.release = asyncio.Event()
        self.ws: Any = None

    async def _login(self, ws: Any, nonce: str) -> bool:
        ok = await super()._login(ws, nonce)
        if ok:
            self.ws = ws
            self.in_login.set()
            waits = {
                asyncio.ensure_future(ws.wait_closed()),
                asyncio.ensure_future(self.release.wait()),
            }
            _, pending = await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
            for fut in pending:
                fut.cancel()
        return ok


async def _closed(ws: Any) -> bool:
    """True when the server side of `ws` saw the socket close."""
    try:
        await asyncio.wait_for(ws.wait_closed(), 1.0)
    except TimeoutError:
        return False
    return True


async def _test_disconnect_mid_login(rec: Record) -> None:
    node = SlowOkNode()
    rig = Rig(node)
    ad = await rig.start()
    try:
        task = asyncio.create_task(ad.ensure_connected(HOST))
        await asyncio.wait_for(node.in_login.wait(), WAIT_S)
        done = await asyncio.wait_for(ad.disconnect(), WAIT_S)
        node.release.set()
        res = await asyncio.wait_for(task, WAIT_S)
        rec(
            "disconnect mid-login -> DISCONNECTED",
            done and ad.status.state == ConnectionState.DISCONNECTED,
        )
        rec("disconnect mid-login: connect reports failure", not res.success)
        rec(
            "disconnect mid-login: no reader, no socket", ad._reader_task is None and ad._ws is None
        )
        rec("disconnect mid-login: server saw the close", await _closed(node.ws))
        info = ad.last_disconnect
        rec(
            "disconnect mid-login: user/stop",
            info is not None and (info.code, info.stop) == ("user", True),
        )
        rec("disconnect mid-login: no callback", rig.infos == [])
    finally:
        await rig.stop()


async def _test_cancel_mid_login(rec: Record) -> None:
    node = SlowOkNode()
    rig = Rig(node)
    ad = await rig.start()
    try:
        task = asyncio.create_task(ad.ensure_connected(HOST))
        await asyncio.wait_for(node.in_login.wait(), WAIT_S)
        task.cancel()
        try:
            await task
            cancelled = False
        except asyncio.CancelledError:
            cancelled = True
        rec("cancelled connect re-raises", cancelled)
        rec(
            "cancelled connect -> DISCONNECTED, no challenge",
            ad.status.state == ConnectionState.DISCONNECTED and ad.challenge is None,
        )
        rec("cancelled connect: server saw the close", await _closed(node.ws))
    finally:
        await rig.stop()


async def _test_handshake_classes(rec: Record) -> None:
    async def hang_up(_r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
        w.close()

    server = await asyncio.start_server(hang_up, HOST, 0)
    try:
        port = int(server.sockets[0].getsockname()[1])
        ad = ApplinkAdapter(
            password_lookup=lambda: "secret", port=port, host_allowed=lambda _h: True
        )
        res = await ad.ensure_connected(HOST)
        info = ad.last_disconnect
        rec(
            "accept-then-close -> lost, no stop",
            not res.success and info is not None and (info.code, info.stop) == ("lost", False),
        )
    finally:
        server.close()
        await server.wait_closed()
    node = FakeApplinkNode()
    rig = Rig(node)
    ad = await rig.start()
    saved = applink_mod.APPLINK_PATH
    applink_mod.APPLINK_PATH = "/nope"
    try:
        res = await ad.ensure_connected(HOST)
        info = ad.last_disconnect
        rec(
            "wrong path (404) -> protocol, stop",
            not res.success and info is not None and (info.code, info.stop) == ("protocol", True),
        )
    finally:
        applink_mod.APPLINK_PATH = saved
        await rig.stop()


async def _test_node_busy_503(rec: Record) -> None:
    node = FakeApplinkNode()
    node.reject_handshake_503 = True
    rig = Rig(node)
    ad = await rig.start()
    try:
        res = await ad.ensure_connected(HOST)
        info = ad.last_disconnect
        rec(
            "503 handshake -> node_busy, retry in 10 s, no stop",
            not res.success
            and res.error_name == "node_busy"
            and info is not None
            and (info.code, info.stop, info.retry_after_s) == ("node_busy", False, 10.0),
        )
    finally:
        await rig.stop()


async def _test_unknown_t_skipped(rec: Record) -> None:
    node = FakeApplinkNode()
    node.send_unknown_t = True
    rig = Rig(node)
    ad = await rig.start()
    try:
        rec(
            "unknown t before chal and ok is skipped",
            await ad.connect(HOST) and ad.login is not None,
        )
    finally:
        await rig.stop()


async def _test_host_allowlist(rec: Record) -> None:
    node = FakeApplinkNode()
    port = await node.start()
    try:
        ad = ApplinkAdapter(password_lookup=lambda: "secret", port=port)  # default allowlist
        raised = False
        try:
            res = await ad.ensure_connected(HOST)
        except ValueError:
            raised = True
            res = None
        rec(
            "default adapter refuses 127.0.0.1, zero logins",
            (raised or (res is not None and not res.success)) and node.logins_ok == 0,
        )
        rec("connect() refuses 127.0.0.1", not await _safe_connect(ad) and node.logins_ok == 0)
        rec(
            "normalize_address refuses public",
            _raises_value(lambda: ad.normalize_address("8.8.8.8")),
        )
        rec("normalize_address accepts LAN", ad.normalize_address(" 192.168.1.5 ") == "192.168.1.5")
    finally:
        await node.stop()


async def _safe_connect(ad: ApplinkAdapter) -> bool:
    try:
        return await ad.connect(HOST)
    except ValueError:
        return False


def _raises_value(fn: Callable[[], object]) -> bool:
    try:
        fn()
    except ValueError:
        return True
    return False


async def _test_disconnect_race_peer_close(rec: Record) -> None:
    # (a) the peer closes while disconnect() is still cancelling the keepalive
    rig = Rig(FakeApplinkNode())
    ad = await rig.start()
    try:
        await ad.connect(HOST)
        real = ad._keepalive_task
        if real is not None:
            real.cancel()
        release = asyncio.Event()

        async def slow_keepalive() -> None:
            try:
                await asyncio.sleep(100)
            except asyncio.CancelledError:
                await release.wait()
                raise

        ad._keepalive_task = asyncio.create_task(slow_keepalive())
        reader = ad._reader_task
        await asyncio.sleep(0)
        dtask = asyncio.create_task(ad.disconnect())
        await asyncio.sleep(0)
        rec("race a: disconnect is in flight", ad.status.state == ConnectionState.DISCONNECTING)
        await rig.node.close_session(1001)
        if reader is not None:
            await asyncio.wait_for(asyncio.gather(reader, return_exceptions=True), WAIT_S)
        release.set()
        await asyncio.wait_for(dtask, WAIT_S)
        rec("race a: peer close during disconnect -> no callback", rig.infos == [])
        rec("race a: ends DISCONNECTED", ad.status.state == ConnectionState.DISCONNECTED)
    finally:
        await rig.stop()


async def _test_disconnect_race_queued_write(rec: Record) -> None:
    # a write queued behind the A0 gap hits "Not connected" mid-disconnect
    rig = Rig(FakeApplinkNode())
    ad = await rig.start()
    try:
        await ad.connect(HOST)
        frame = bytes([4, 0xA0]) + b"ab"
        first = await ad.write(frame)
        writer = asyncio.create_task(ad.write(frame))  # sleeps out the A0 gap
        await asyncio.sleep(0)
        gate = asyncio.Event()
        orig_close = ad._close_quietly

        async def slow_close(ws: Any, code: int) -> None:
            await gate.wait()
            await orig_close(ws, code)

        ad._close_quietly = slow_close  # type: ignore[method-assign]  # test hook
        dtask = asyncio.create_task(ad.disconnect())
        await asyncio.sleep(0)
        rec("race b: disconnect is in flight", ad.status.state == ConnectionState.DISCONNECTING)
        wrote = await asyncio.wait_for(writer, WAIT_S)
        gate.set()
        await asyncio.wait_for(dtask, WAIT_S)
        rec("race b: first write ok, queued write fails", first and not wrote)
        rec("race b: queued write during disconnect -> no callback", rig.infos == [])
    finally:
        await rig.stop()


async def _test_reader_failures(rec: Record) -> None:
    rig = Rig(FakeApplinkNode())
    ad = await rig.start()
    try:
        await ad.connect(HOST)
        calls: list[bytes] = []
        two = asyncio.Event()

        def raising(data: bytes) -> None:
            calls.append(data)
            if len(calls) == 2:
                two.set()
            raise RuntimeError("callback boom")

        ad.notification_callback = raising
        await rig.node.send_frame(b"\x03\x40a")
        await rig.node.send_frame(b"\x03\x40b")
        await asyncio.wait_for(two.wait(), WAIT_S)
        rec(
            "raising notification callback keeps the session",
            ad.is_connected and rig.infos == [] and len(calls) == 2,
        )
    finally:
        await rig.stop()
    rig = Rig(FakeApplinkNode())
    ad = await rig.start()
    saved = applink_mod.parse_control

    def broken(_msg: str) -> Any:
        raise RuntimeError("reader boom")

    try:
        await ad.connect(HOST)
        server_ws = rig.node._session
        applink_mod.parse_control = broken
        assert server_ws is not None
        await server_ws.send('{"t":"hb"}')
        await asyncio.wait_for(rig.gone.wait(), WAIT_S)
        rec("reader failure -> lost callback once", [i.code for i in rig.infos] == ["lost"])
        rec(
            "reader failure closes the socket with 1011",
            await _closed(server_ws) and server_ws.close_code == 1011,
        )
    finally:
        applink_mod.parse_control = saved
        await rig.stop()


async def _test_close_codes(rec: Record) -> None:
    cases: list[
        tuple[str, int, dict[str, Any] | None, tuple[str, bool, float | None, str | None]]
    ] = [
        (
            "1001 + bye reboot back 15",
            1001,
            {"reason": "reboot", "back": 15},
            ("lost", False, 15.0, "reboot"),
        ),
        (
            "bye takeover then 1001: close code wins",
            1001,
            {"reason": "takeover", "by": "lan", "ip": "127.0.0.1"},
            ("lost", False, None, "takeover"),
        ),
        ("4408 -> lost", 4408, None, ("lost", False, None, None)),
    ]
    for label, close, bye, want in cases:
        rig = Rig(FakeApplinkNode())
        ad = await rig.start()
        try:
            await ad.connect(HOST)
            await rig.node.close_session(close, bye)
            await asyncio.wait_for(rig.gone.wait(), WAIT_S)
            await asyncio.sleep(0.1)
            info = rig.infos[0] if rig.infos else None
            got = None if info is None else (info.code, info.stop, info.retry_after_s, info.detail)
            rec(f"{label}: once, {want[0]}", len(rig.infos) == 1 and got == want)
        finally:
            await rig.stop()
    rig = Rig(FakeApplinkNode())
    ad = await rig.start()
    try:
        await ad.connect(HOST)
        await rig.node.close_session(4408)
        await asyncio.wait_for(rig.gone.wait(), WAIT_S)
        rig.gone.clear()
        again = await ad.connect(HOST)
        rec("reconnect on the same adapter after a loss", again and ad.is_connected)
        await rig.node.close_session(1001)
        await asyncio.wait_for(rig.gone.wait(), WAIT_S)
        await asyncio.sleep(0.1)
        rec(
            "second session close -> exactly one more callback",
            [i.code for i in rig.infos] == ["lost", "lost"],
        )
    finally:
        await rig.stop()


async def _test_unsupported(rec: Record) -> None:
    ad = ApplinkAdapter()
    raised = 0
    for call in (ad.pair, ad.unpair):
        try:
            await call(HOST)
        except BackendUnsupportedError:
            raised += 1
    rec("pair/unpair unsupported", raised == 2)
    rec("scan empty", await ad.scan() == [])
    try:
        ad.normalize_address("example.com")
        bad = False
    except ValueError:
        bad = True
    rec("non-IPv4 address rejected", bad and ad.normalize_address(" 10.0.0.1 ") == "10.0.0.1")


def _test_lazy_import(rec: Record) -> None:
    code = (
        "import sys; import ble_service.src.ble_adapter_applink; "
        "sys.exit(1 if 'websockets' in sys.modules else 0)"
    )
    res = subprocess.run(  # noqa: S603 - fixed argv
        [sys.executable, "-c", code],
        check=False,
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )
    rec("import does not load websockets", res.returncode == 0)


def _test_factory(rec: Record) -> None:
    from ble_service.src.ble_backend import create_backend

    backend = create_backend("applink")
    rec("factory builds ApplinkAdapter", isinstance(backend, ApplinkAdapter))
    rec("factory default is never applink", create_backend("bluez").name != "applink")


async def _test_no_subprotocol_rejected(rec: Record) -> None:
    from websockets.asyncio.server import ServerConnection, serve

    async def silent(ws: ServerConnection) -> None:
        await ws.wait_closed()  # never sends chal

    async with serve(silent, HOST, 0) as server:  # selects no subprotocol
        port = int(next(iter(server.sockets)).getsockname()[1])
        ad = ApplinkAdapter(
            password_lookup=lambda: "secret", port=port, host_allowed=lambda _h: True
        )
        t0 = time.monotonic()
        ok = await ad.connect(HOST)
        took = time.monotonic() - t0
    info = ad.last_disconnect
    rec(
        "missing subprotocol -> protocol stop, at once",
        not ok and info is not None and info.code == "protocol" and info.stop and took < 3.0,
    )


async def _test_ignores_env_proxy(rec: Record) -> None:
    """A node on the LAN is reached directly, never through HTTP(S)_PROXY from the env."""
    dead = f"http://{HOST}:{_free_port()}"
    env = dict.fromkeys(("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"), dead)
    env |= {"NO_PROXY": "", "no_proxy": ""}
    rig = Rig(FakeApplinkNode())
    ad = await rig.start()
    try:
        with patch.dict(os.environ, env):
            ok = await ad.connect(HOST)
        rec("env proxy set (closed port): login still goes direct", ok and rig.node.logins_ok == 1)
    finally:
        await rig.stop()


async def _test_disconnect_cancel_safe(rec: Record) -> None:
    class HangingWs:
        async def close(self, code: int = 1000) -> None:
            await asyncio.sleep(30)

    ad = ApplinkAdapter()
    ad._ws = HangingWs()
    ad._status.state = ConnectionState.CONNECTED
    task = asyncio.create_task(ad.disconnect())
    await asyncio.sleep(0.05)
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    rec(
        "cancelled disconnect still ends DISCONNECTED",
        ad.status.state == ConnectionState.DISCONNECTED,
    )


async def run_applink_adapter_tests() -> bool:
    """Run the App Link backend suite. True iff every case passed."""
    if has_console:
        print("\n🧪 Testing applink_adapter:")
        print("=" * 55)
    results: list[tuple[str, bool]] = []

    def _record(label: str, ok: bool) -> None:
        results.append((label, ok))
        if has_console:
            print(f"{'✅ PASS' if ok else '❌ FAIL'} | {label}")

    cases: list[Callable[[Record], Awaitable[None]]] = [
        _test_login_ok,
        _test_firmware_v1,
        _test_wrong_password,
        _test_no_password,
        _test_refusals,
        _test_refused_port,
        _test_round_trip,
        _test_heartbeat_answered,
        _test_silence_watchdog,
        _test_takeover,
        _test_own_disconnect_no_callback,
        _test_disconnect_mid_login,
        _test_cancel_mid_login,
        _test_handshake_classes,
        _test_node_busy_503,
        _test_unknown_t_skipped,
        _test_host_allowlist,
        _test_disconnect_race_peer_close,
        _test_disconnect_race_queued_write,
        _test_reader_failures,
        _test_close_codes,
        _test_unsupported,
        _test_no_subprotocol_rejected,
        _test_disconnect_cancel_safe,
        _test_ignores_env_proxy,
    ]
    for case in cases:
        try:
            await asyncio.wait_for(case(_record), timeout=15)
        except Exception as e:  # a crashing case is a failed case, not a dead suite
            _record(f"{case.__name__} raised {type(e).__name__}: {e}", False)
    try:
        _test_factory(_record)
    except Exception as e:
        _record(f"factory raised {type(e).__name__}: {e}", False)
    try:
        _test_lazy_import(_record)
    except Exception as e:
        _record(f"lazy import raised {type(e).__name__}: {e}", False)

    passed = sum(1 for _, ok in results if ok)
    if has_console:
        print(f"\n🧪 applink_adapter Summary: {passed}/{len(results)} tests passed")
        print("=" * 55)
    return passed == len(results)


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(run_applink_adapter_tests()) else 1)

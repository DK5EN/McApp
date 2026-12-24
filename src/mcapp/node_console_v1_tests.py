"""A whole DBG session with a node that writes the new log format (`~1`).

Real sockets against the fake console of `node_console_tests`: masking, parsing,
session state and the notices in the order the RF monitor shows them.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from typing import Any

from .commands.constants import has_console
from .node_console import NodeConsoleSession
from .node_console_tests import _console_texts, _FakeConsole, _new_session, _wait_until
from .wire_monitor import WireMonitor

Recorder = Callable[[str, bool], None]
Body = Callable[[_FakeConsole, NodeConsoleSession, WireMonitor], Awaitable[None]]

_BOOT = "~1 2.150 0 I sys.boot reset=1 cause=POWERON"
_CLOCK = "~1 9.500 1 I sys.clock time=2026-12-23T12:05:00 src=ntp"
_PKT = (
    "~1 10.250 2 I rx.pkt via=log len=64 type=! msg=E9F11102 hop=02 srv=0 track=1 mesh=00 "
    'src=DK5EN-91 path=DK5EN-92 dst=* rssi=-112 snr=-7 text="4800.00N/01100.00E-Test"'
)
_OLD = "[MC-DBG] CAD_FREE attempt=1"


async def _session(body: Body, loradebug: str = "on", **timings: Any) -> None:
    console = _FakeConsole(loradebug=loradebug, txcapture="on")
    await console.start()
    monitor = WireMonitor()
    session = _new_session(monitor, console, **timings)
    try:
        await session.start()
        await _wait_until(lambda: "connected" in " ".join(_console_texts(monitor)))
        await asyncio.sleep(0.4)  # past the --info window: the main read loop runs
        await body(console, session, monitor)
    finally:
        # Before the console: its stop() waits for open connections, so a body that
        # raised would hang the run instead of failing it.
        await session.stop()
        await _wait_until(lambda: session.state == "idle", timeout_s=5.0)
        await console.stop()


async def _seen(monitor: WireMonitor, text: str) -> bool:
    return await _wait_until(lambda: text in _console_texts(monitor))


def _frame(monitor: WireMonitor, text: str) -> dict[str, Any]:
    for env in monitor._console_ring:
        if env["frame"].get("msg") == text:
            return dict(env["frame"])
    return {}


async def _test_old_to_new(record: Recorder) -> None:
    async def body(console: _FakeConsole, _s: NodeConsoleSession, monitor: WireMonitor) -> None:
        for line in (_OLD, _BOOT, _CLOCK, _PKT):
            await console.send_line(line)
        record("mixed session: every line arrives", await _seen(monitor, _PKT))
        old = _frame(monitor, _OLD).get("parsed", {})
        record(
            "mixed session: the old line keeps its old shape",
            old
            == {
                "family": "mc-dbg",
                "kind": "CAD_FREE",
                "node_time": None,
                "noise": True,
                "severity": "info",
                "fields": {"attempt": 1},
            },
        )
        boot, pkt = (_frame(monitor, line).get("parsed", {}) for line in (_BOOT, _PKT))
        record("no node time before sys.clock", boot.get("node_time", "?") is None)
        record("node time after sys.clock", pkt.get("node_time") == "12:05:00")
        record("packet reaches the monitor", pkt.get("packet", {}).get("msg_id") == "E9F11102")
        texts = " ".join(_console_texts(monitor))
        record("no false notice", " lost" not in texts and "restarted" not in texts)
        record("the envelope is JSON", bool(json.dumps(_frame(monitor, _PKT))))

    await _session(body)


async def _test_gap_and_reboot(record: Recorder) -> None:
    async def body(console: _FakeConsole, _s: NodeConsoleSession, monitor: WireMonitor) -> None:
        last = "~1 1.000 0 I sys.ready eth=0"
        for line in ("~1 50.000 7 D tx.done rc=0", "~1 51.000 11 D tx.done rc=0", last):
            await console.send_line(line)
        await _seen(monitor, last)
        texts = _console_texts(monitor)
        gap, reboot = "3 log lines lost", "node restarted"
        record("gap is shown before the line after it", gap in texts)
        record(
            "order: gap, line, restart, line",
            gap in texts
            and reboot in texts
            and texts.index(gap)
            < texts.index("~1 51.000 11 D tx.done rc=0")
            < texts.index(reboot)
            < texts.index(last),
        )
        record("a notice carries no parsed", "parsed" not in _frame(monitor, gap))

    await _session(body)


async def _test_held_total_comes_out_in_silence(record: Recorder) -> None:
    async def body(console: _FakeConsole, session: NodeConsoleSession, mon: WireMonitor) -> None:
        for n in (1, 3, 6):  # the first gap is reported at once, the second is held back
            await console.send_line(f"~1 {n}.000 {n} D tx.done rc=0")
        await _seen(mon, "~1 6.000 6 D tx.done rc=0")
        record("second gap is held back", "2 log lines lost" not in _console_texts(mon))
        tracker = session._lines._tracker
        # Instead of five seconds of waiting.
        tracker._reported_at = (tracker._reported_at or 0.0) - 5.0
        record("and shown without a further line", await _seen(mon, "2 log lines lost"))

    await _session(body)


async def _test_no_gap_across_connections(record: Recorder) -> None:
    async def body(console: _FakeConsole, session: NodeConsoleSession, mon: WireMonitor) -> None:
        await console.send_line("~1 5.000 5 D tx.done rc=0")
        await _seen(mon, "~1 5.000 5 D tx.done rc=0")
        await session.stop()
        await _wait_until(lambda: session.state == "idle", timeout_s=5.0)
        await session.start()
        await _wait_until(lambda: console.connections_accepted == 2 and session.state == "active")
        await asyncio.sleep(0.4)
        line = "~1 95.000 400 D tx.done rc=0"
        await console.send_line(line)
        await _seen(mon, line)
        record(
            "lines missed between two sessions are no loss",
            not any("lost" in t for t in _console_texts(mon)),
        )

    await _session(body)


async def _test_secrets(record: Recorder) -> None:
    lines = (
        '~1 20.000 1 D sys.cmd text="ONE:<--webpwd hunter2>"',
        r'~1 20.001 2 D ble.tx text="{\"TYP\":\"SN1\",\"WSPWD\":\"hunter2\"}"',
        r'~1 20.002 3 D sys.cmd text="--setpwd hun\"ter2 hunter2"',
        "~1 20.003 4 D sys.cmd text=--webpwd_hunter2",
    )

    async def body(console: _FakeConsole, _s: NodeConsoleSession, monitor: WireMonitor) -> None:
        for line in lines:
            await console.send_line(line)
        end = "~1 21.000 5 D tx.done rc=0"
        await console.send_line(end)
        await _seen(monitor, end)
        dump = json.dumps([env["frame"] for env in monitor._console_ring])
        record("no secret in msg or parsed", "hunter2" not in dump and "ter2" not in dump)
        parsed = [
            env["frame"].get("parsed", {})
            for env in monitor._console_ring
            if str(env["frame"].get("msg", "")).startswith("~1 20.")
        ]
        record("masked lines still parse", len(parsed) == len(lines))
        record("and are not marked as cut", not any("broken" in p for p in parsed))

    await _session(body)


async def _test_cut_and_unknown(record: Recorder) -> None:
    async def body(console: _FakeConsole, _s: NodeConsoleSession, monitor: WireMonitor) -> None:
        await console.send_raw(b'~1 30.000 1 I ext.tx kind=ack text="cut in the')
        cut = '~1 30.000 1 I ext.tx kind=ack text="cut in the'
        await _seen(monitor, cut)  # flushed after the silence
        await console.send_line(' middle"')
        for _ in range(2):
            await console.send_line("~2 31.000 2 I something else")
        end = "~1 32.000 2 D tx.done rc=0"
        await console.send_line(end)
        await _seen(monitor, end)
        record(
            "a flushed half line is broken", _frame(monitor, cut)["parsed"].get("broken") is True
        )
        rest = _frame(monitor, ' middle"').get("parsed", {})
        record("its rest is plain text", rest.get("family") == "other" and "format" not in rest)
        notes = [t for t in _console_texts(monitor) if "unknown log format ~2" in t]
        record("another version is reported once", len(notes) == 1)

    await _session(body)


async def _test_hostile_lines(record: Recorder) -> None:
    reg = r'{"a":"\ud800","b":"--webpwd geheim77"}'
    lines = (
        '~1 40.000 1 I rx.pkt via=rf text="' + reg.replace("\\", "\\\\").replace('"', '\\"') + '"',
        reg,
        "BTCODE " + "7" * 5000,
        '{"a":' + "[" * 1200 + "]" * 1200 + ',"b":"--webpwd geheim77"}',
    )

    async def body(console: _FakeConsole, session: NodeConsoleSession, mon: WireMonitor) -> None:
        for line in lines:
            await console.send_line(line)
        end = "~1 41.000 2 D tx.done rc=0"
        await console.send_line(end)
        record("a later line still arrives", await _seen(mon, end))
        record("and the session is alive", session.state == "active")
        record("nothing secret reached the monitor", "geheim77" not in str(_console_texts(mon)))

    await _session(body)


async def _dropped_half_line(record: Recorder, label: str, *, time_limit: bool) -> None:
    """A half line is dropped at the stop; the node's next number then shows a gap."""

    async def body(console: _FakeConsole, session: NodeConsoleSession, mon: WireMonitor) -> None:
        await asyncio.sleep(0.6)  # both --info windows of the flag setup are over
        first, last = "~1 1.000 1 D tx.done rc=0", "~1 3.000 3 D tx.done rc=0"
        await console.send_line(first)
        await _seen(mon, first)
        if time_limit:
            # Instead of waiting: the limit is over, the next read notices it.
            session.since = (session.since or 0) - session.max_session_s * 1000
        await console.send_raw(b"~1 2.000 2 D tx.do")
        if not time_limit:
            await asyncio.sleep(0.2)  # the half line is in the session's buffer
            await session.stop()
        await _wait_until(lambda: "--loradebug off" in console.commands, interval=0.005)
        await console.send_raw(f"ne rc=0\r\n{last}\r\n".encode())
        record(f"{label}: a line read while restoring arrives", await _seen(mon, last))
        record(
            f"{label}: our own gap is not reported",
            not any("lost" in t for t in _console_texts(mon)),
        )

    await _session(body, loradebug="off", idle_flush_s=5.0)


async def _test_total_before_eof(record: Recorder) -> None:
    async def body(console: _FakeConsole, session: NodeConsoleSession, mon: WireMonitor) -> None:
        for n in (1, 3, 50):
            await console.send_line(f"~1 {n}.000 {n} D tx.done rc=0")
        await _seen(mon, "~1 50.000 50 D tx.done rc=0")
        writer = console.current_writer
        if writer is not None:
            writer.close()
        await _wait_until(lambda: "state: error" in _console_texts(mon))
        texts = _console_texts(mon)
        held, state = "46 log lines lost", "state: error"
        record(
            "a held-back total comes out before the connection goes",
            held in texts and state in texts and texts.index(held) < texts.index(state),
        )

    await _session(body)


async def _login(node: str, config: str, stored: str | Exception | None) -> tuple[str, str]:
    """State and everything visible after a login against a node with password `node`."""

    async def lookup() -> str | None:
        if isinstance(stored, Exception):
            raise stored
        return stored

    console = _FakeConsole(password=node)
    await console.start()
    monitor = WireMonitor()
    session = _new_session(monitor, console, password=config)
    session.stored_password = lookup
    try:
        await session.start()
        await _wait_until(lambda: session.state in ("active", "error"))
        return session.state, f"{session.status()}{_console_texts(monitor)}"
    finally:
        await session.stop()
        await _wait_until(lambda: session.state in ("idle", "error"), timeout_s=5.0)
        await console.stop()


async def _test_stored_password(record: Recorder) -> None:
    """The password from the web page wins; the config file counts only without one."""
    state, seen = await _login("from-page", config="", stored="from-page")
    record("password from the web page logs in", state == "active")
    record("password from the web page is never shown", "from-page" not in seen)
    state, _ = await _login("from-page", config="old-config", stored="from-page")
    record("password from the web page wins over the config file", state == "active")
    state, _ = await _login("in-config", config="in-config", stored=None)
    record("without one the config file still counts", state == "active")
    state, _ = await _login("in-config", config="in-config", stored=OSError("disk"))
    record("an unreadable store falls back to the config file", state == "active")
    state, _ = await _login("right", config="", stored="wrong")
    record("a wrong stored password ends in an error", state == "error")


async def run_node_console_v1_tests() -> bool:
    """Return True iff every whole-session case for the new log format passes."""
    results: list[bool] = []

    def record(label: str, ok: bool) -> None:
        results.append(ok)
        if has_console:
            print(f"{'PASS' if ok else 'FAIL'} | {label}")

    await _test_old_to_new(record)
    await _test_gap_and_reboot(record)
    await _test_held_total_comes_out_in_silence(record)
    await _test_no_gap_across_connections(record)
    await _test_secrets(record)
    await _test_cut_and_unknown(record)
    await _test_hostile_lines(record)
    await _dropped_half_line(record, "user stop", time_limit=False)
    await _dropped_half_line(record, "time limit", time_limit=True)
    await _test_total_before_eof(record)
    await _test_stored_password(record)
    if has_console:
        print(f"\nNode console, new log format: {sum(results)}/{len(results)} tests passed")
    return all(results)

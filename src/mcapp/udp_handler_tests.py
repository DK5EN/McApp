"""In-process regression suite for `udp_handler` (moved out of the module to
keep it under its size pin)."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import socket
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import udp_handler as _udp_module
from .runtime_state import save_runtime_state
from .udp_handler import (
    _MAX_TRACKED_SOURCE_IPS,
    _TARGET_CHANGE_COOLDOWN_S,
    UDPHandler,
    logger,
)

_MIN_CALLS_TO_PROVE_RECOVERY = 2

# Fixed sender port used to shape realistic (ip, port) source-address tuples
# below — Extern-UDP always talks to :1799, only the source IP varies.
_TEST_SENDER_PORT = 1799


class _RecordingLogHandler(logging.Handler):
    """Captures LogRecords emitted on this module's `logger` for assertions
    on WARNING dedup (see the anti-flap / source-IP-cap tests below). WARNING
    is already at/above the default effective level with no `setup_logging()`
    call made (scripts/run_startup_tests.py never calls it), so no level
    surgery is needed to observe these records.
    """

    def __init__(self) -> None:
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


class _StubIdentityRouter:
    """Minimal stand-in exposing only `my_callsign` — all `_current_my_callsign`
    reads via `getattr`, so this is enough to drive the "positively identified
    source" path without constructing a real MessageRouter."""

    def __init__(self, my_callsign: str | None) -> None:
        self.my_callsign = my_callsign


async def _test_listen_loop_recovers_from_processing_exception() -> bool:
    """C-01 regression: an exception from one datagram must not permanently kill the listen loop.

    Exercises the real `_listen_loop` (bound to a loopback socket) with a processing
    callback that raises on the first datagram, then verifies a second datagram still
    gets through.
    """
    handler = UDPHandler(listen_port=0, target_host="127.0.0.1", target_port=0)
    handler.listen_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    handler.listen_socket.bind(("127.0.0.1", 0))
    handler.listen_socket.setblocking(False)
    port = handler.listen_socket.getsockname()[1]
    handler._running = True

    call_count = 0

    # Param names must match `_process_received_message(self, data, addr)`
    # exactly (not `_data`/`_addr`) — mypy's method-assign compatibility check
    # is name-sensitive (LSP-style), so a mismatched name turns this into a
    # plain "assignment" error instead of the expected "method-assign" one.
    async def _flaky(data: bytes, addr: tuple[str, int]) -> None:
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise RuntimeError("simulated processing failure")

    handler._process_received_message = _flaky  # type: ignore[method-assign]

    async def _wait_until(predicate: Callable[[], bool], max_wait_s: float = 2.0) -> None:
        # Polling a plain counter mutated by the _flaky callback above, not an
        # internal coroutine handoff — there's no asyncio.Event to await here,
        # so a deadline poll (rather than ASYNC110's suggested Event) is the fit.
        loop = asyncio.get_event_loop()
        deadline = loop.time() + max_wait_s
        while not predicate() and loop.time() < deadline:  # noqa: ASYNC110 - see comment above
            await asyncio.sleep(0.02)

    task = asyncio.create_task(handler._listen_loop())
    sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sender.sendto(b"{}", ("127.0.0.1", port))
        await _wait_until(lambda: call_count >= 1)
        sender.sendto(b"{}", ("127.0.0.1", port))
        await _wait_until(lambda: call_count >= _MIN_CALLS_TO_PROVE_RECOVERY)
    finally:
        sender.close()
        handler._running = False
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        if handler.listen_socket:
            handler.listen_socket.close()

    return call_count >= _MIN_CALLS_TO_PROVE_RECOVERY


async def _test_target_learning_and_debounce(record: Callable[[str, bool], None]) -> None:
    """First inbound datagram from a private IP adopts it as the target; a
    second datagram from the SAME IP must neither re-log nor re-persist."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        handler = UDPHandler(
            listen_port=0,
            target_host="dk5en-14.local",
            target_port=_TEST_SENDER_PORT,
            runtime_state_path=Path(tmp_dir) / "runtime.json",
        )
        persisted: list[str] = []

        async def _spy(ip_str: str) -> None:
            persisted.append(ip_str)

        handler._persist_learned_target = _spy  # type: ignore[method-assign]
        try:
            await handler._process_received_message(b"{}", ("192.168.68.57", _TEST_SENDER_PORT))
            record(
                "target learning: first datagram from a private IP adopts it as the target",
                handler.target_address == ("192.168.68.57", _TEST_SENDER_PORT)
                and persisted == ["192.168.68.57"],
            )

            await handler._process_received_message(b"{}", ("192.168.68.57", _TEST_SENDER_PORT))
            record(
                "target learning: a second datagram from the SAME IP does not re-persist",
                persisted == ["192.168.68.57"],
            )
        finally:
            handler.send_socket.close()


async def _test_untrusted_sources_ignored(record: Callable[[str, bool], None]) -> None:
    """IPv6, malformed, and loopback sources must never change the target."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        handler = UDPHandler(
            listen_port=0,
            target_host="dk5en-14.local",
            target_port=_TEST_SENDER_PORT,
            runtime_state_path=Path(tmp_dir) / "runtime.json",
        )
        try:
            for label, addr in (
                ("IPv6", ("fe80::1", _TEST_SENDER_PORT)),
                ("malformed", ("not-an-ip", _TEST_SENDER_PORT)),
                ("loopback", ("127.0.0.1", _TEST_SENDER_PORT)),
            ):
                await handler._process_received_message(b"{}", addr)
                record(
                    f"target learning: {label} source is ignored, target unchanged",
                    handler.target_address == ("dk5en-14.local", _TEST_SENDER_PORT),
                )
        finally:
            handler.send_socket.close()


def _test_config_fallback_before_first_datagram(record: Callable[[str, bool], None]) -> None:
    """With no inbound datagram yet, the configured target is still used."""
    handler = UDPHandler(listen_port=0, target_host="dk5en-14.local", target_port=_TEST_SENDER_PORT)
    try:
        record(
            "target learning: with no inbound datagram yet, the configured target is used",
            handler.target_address == ("dk5en-14.local", _TEST_SENDER_PORT),
        )
    finally:
        handler.send_socket.close()


async def _test_anti_flap_multiple_unidentified_sources(
    record: Callable[[str, bool], None],
) -> None:
    """BORDER CASE: two nodes send inbound UDP to :1799 at the same time. The
    learned target must not flip between them; the second (unexpected)
    sender gets a deduplicated WARNING, not a takeover."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        handler = UDPHandler(
            listen_port=0,
            target_host="dk5en-14.local",
            target_port=_TEST_SENDER_PORT,
            runtime_state_path=Path(tmp_dir) / "runtime.json",
        )
        capture = _RecordingLogHandler()
        logger.addHandler(capture)
        try:
            await handler._process_received_message(b"{}", ("192.168.68.57", _TEST_SENDER_PORT))
            record(
                "anti-flap: the first unidentified sender is adopted as the target",
                handler.target_address[0] == "192.168.68.57",
            )

            for _ in range(3):
                await handler._process_received_message(b"{}", ("192.168.68.58", _TEST_SENDER_PORT))
            record(
                "anti-flap: a second, different unidentified sender never steals the target "
                "(sent 3x)",
                handler.target_address[0] == "192.168.68.57",
            )

            warnings = [
                r
                for r in capture.records
                if r.levelno == logging.WARNING and "unexpected source" in r.getMessage()
            ]
            record(
                "anti-flap: the unexpected-source WARNING fires once per distinct IP, "
                "not per packet",
                len(warnings) == 1,
            )
        finally:
            logger.removeHandler(capture)
            handler.send_socket.close()


async def _test_identified_source_overrides_and_is_sticky(
    record: Callable[[str, bool], None],
) -> None:
    """A frame whose `src` matches our own LIVE callsign positively
    identifies the node: it overrides even an already-locked target, and —
    once adopted — is itself sticky against further unidentified traffic."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        handler = UDPHandler(
            listen_port=0,
            target_host="dk5en-14.local",
            target_port=_TEST_SENDER_PORT,
            message_router=_StubIdentityRouter("DK5EN-98"),
            runtime_state_path=Path(tmp_dir) / "runtime.json",
        )
        try:
            # An unidentified sender locks the target first ("first_seen").
            await handler._process_received_message(b"{}", ("192.168.68.57", _TEST_SENDER_PORT))
            record(
                "identified source: an unidentified sender locks the target first",
                handler.target_address[0] == "192.168.68.57",
            )

            # A DIFFERENT IP, but its frame's `src` is our own (lower-case,
            # to also prove the strip_relay_path upper-casing normalization):
            # overrides the already-locked target.
            identified_frame = json.dumps({"type": "pos", "src": "dk5en-98"}).encode()
            await handler._process_received_message(
                identified_frame, ("192.168.68.99", _TEST_SENDER_PORT)
            )
            record(
                "identified source: a positively-identified frame overrides an "
                "already-locked target",
                handler.target_address[0] == "192.168.68.99",
            )

            # A THIRD, unidentified sender must not steal it back.
            await handler._process_received_message(b"{}", ("192.168.68.57", _TEST_SENDER_PORT))
            record(
                "identified source: once identified, the target is sticky against "
                "unidentified traffic",
                handler.target_address[0] == "192.168.68.99",
            )
        finally:
            handler.send_socket.close()


async def _test_source_ip_cap_bounds_tracking(record: Callable[[str, bool], None]) -> None:
    """Bounded-set cap: an unauthenticated flood of distinct source IPs must
    not grow `known_source_ips` (or the warning log) without limit."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        handler = UDPHandler(
            listen_port=0,
            target_host="dk5en-14.local",
            target_port=_TEST_SENDER_PORT,
            runtime_state_path=Path(tmp_dir) / "runtime.json",
        )
        capture = _RecordingLogHandler()
        logger.addHandler(capture)
        try:
            for i in range(_MAX_TRACKED_SOURCE_IPS + 5):
                await handler._process_received_message(
                    b"{}", (f"192.168.68.{i + 10}", _TEST_SENDER_PORT)
                )

            status = handler.source_ip_status()
            record(
                "source-IP cap: known_source_ips never exceeds the bound",
                len(status["known_source_ips"]) == _MAX_TRACKED_SOURCE_IPS,
            )
            cap_warnings = [
                r
                for r in capture.records
                if r.levelno == logging.WARNING and "tracking cap" in r.getMessage()
            ]
            record(
                "source-IP cap: the cap-reached WARNING fires exactly once, "
                "not per overflow packet",
                len(cap_warnings) == 1,
            )
        finally:
            logger.removeHandler(capture)
            handler.send_socket.close()


async def _test_status_reports_multiple_sources(record: Callable[[str, bool], None]) -> None:
    """`source_ip_status()` is what GET /api/status (sse_routes/stream.py) surfaces."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        handler = UDPHandler(
            listen_port=0,
            target_host="dk5en-14.local",
            target_port=_TEST_SENDER_PORT,
            runtime_state_path=Path(tmp_dir) / "runtime.json",
        )
        try:
            await handler._process_received_message(b"{}", ("192.168.68.57", _TEST_SENDER_PORT))
            await handler._process_received_message(b"{}", ("192.168.68.58", _TEST_SENDER_PORT))
            status = handler.source_ip_status()
            record(
                "source_ip_status: reports the active target and every distinct source seen",
                status["target"] == "192.168.68.57"
                and set(status["known_source_ips"]) == {"192.168.68.57", "192.168.68.58"}
                and status["multiple_sources"] is True,
            )
        finally:
            handler.send_socket.close()


async def _test_default_handler_never_writes_runtime_state(
    record: Callable[[str, bool], None],
) -> None:
    """A `UDPHandler` built WITHOUT an explicit `runtime_state_path` must
    perform ZERO runtime-state writes, even when it does learn a target.

    This is the fail-safe inversion: the parameter used to default to the real
    `RUNTIME_PATH`, so `udp_parsing_tests.py` — which feeds a datagram from
    `192.168.68.88`, a trusted private IPv4 inside the operator's own subnet —
    silently attempted to write `{"MESHCOM_IOT_TARGET": "192.168.68.88"}` into
    `/var/lib/mcapp/runtime.json`. The spy below is proven live by the second
    handler, which passes a path and MUST record a write; without that half,
    "no calls" could just mean "the spy was never wired up".
    """
    calls: list[tuple[dict[str, Any], Path | None]] = []

    def _spy(updates: dict[str, Any], path: Path | None = None) -> None:
        calls.append((updates, path))

    original = save_runtime_state
    setattr(_udp_module, "save_runtime_state", _spy)  # noqa: B010 - deliberate monkeypatch
    try:
        default_handler = UDPHandler(
            listen_port=0, target_host="dk5en-14.local", target_port=_TEST_SENDER_PORT
        )
        try:
            await default_handler._process_received_message(
                b"{}", ("192.168.68.88", _TEST_SENDER_PORT)
            )
        finally:
            default_handler.send_socket.close()
        record(
            "runtime-state safety: a handler built without an explicit path performs ZERO writes",
            calls == [],
        )
        record(
            "runtime-state safety: ...while still learning the target in-process",
            default_handler.target_address[0] == "192.168.68.88",
        )

        with tempfile.TemporaryDirectory() as tmp_dir:
            explicit_path = Path(tmp_dir) / "runtime.json"
            opted_in = UDPHandler(
                listen_port=0,
                target_host="dk5en-14.local",
                target_port=_TEST_SENDER_PORT,
                runtime_state_path=explicit_path,
            )
            try:
                await opted_in._process_received_message(
                    b"{}", ("192.168.68.88", _TEST_SENDER_PORT)
                )
            finally:
                opted_in.send_socket.close()
        record(
            "runtime-state safety: the spy IS live — opting in with a path does write "
            "MESHCOM_IOT_TARGET to that path",
            calls == [({"MESHCOM_IOT_TARGET": "192.168.68.88"}, explicit_path)],
        )
    finally:
        setattr(_udp_module, "save_runtime_state", original)  # noqa: B010 - deliberate monkeypatch


async def _test_untrusted_source_is_diagnosable(record: Callable[[str, bool], None]) -> None:
    """A source rejected for target learning must say so in the log, once per
    distinct address and bounded. A silent `return` left an operator whose
    node is on a routed address (or reaches us over IPv6) staring at a target
    that never learns, with nothing explaining why."""
    handler = UDPHandler(listen_port=0, target_host="dk5en-14.local", target_port=_TEST_SENDER_PORT)
    capture = _RecordingLogHandler()
    logger.addHandler(capture)
    try:
        for _ in range(3):
            await handler._process_received_message(b"{}", ("fe80::1", _TEST_SENDER_PORT))
        await handler._process_received_message(b"{}", ("8.8.8.8", _TEST_SENDER_PORT))
        rejected = [
            r
            for r in capture.records
            if r.levelno == logging.WARNING and "not eligible for outbound-target" in r.getMessage()
        ]
        record(
            "untrusted source: the rejection is logged once per distinct address, not per packet",
            len(rejected) == 2,
        )
        record(
            "untrusted source: the rejected addresses are surfaced in source_ip_status()",
            handler.source_ip_status()["untrusted_source_ips"] == ["fe80::1", "8.8.8.8"],
        )

        for i in range(_MAX_TRACKED_SOURCE_IPS + 5):
            await handler._process_received_message(b"{}", (f"8.8.4.{i}", _TEST_SENDER_PORT))
        cap_warnings = [
            r
            for r in capture.records
            if r.levelno == logging.WARNING and "untrusted-source reporting cap" in r.getMessage()
        ]
        record(
            "untrusted source: reporting is bounded — the cap notice fires exactly once",
            len(handler.source_ip_status()["untrusted_source_ips"]) == _MAX_TRACKED_SOURCE_IPS
            and len(cap_warnings) == 1,
        )
    finally:
        logger.removeHandler(capture)
        handler.send_socket.close()


async def _test_two_identified_senders_do_not_flap(record: Callable[[str, bool], None]) -> None:
    """BORDER CASE the identity rule cannot decide on its own: TWO senders that
    both positively identify as us (duplicate callsign / one node on two
    interfaces). Every such frame used to move the target, INFO-log it and
    schedule an atomic runtime.json rewrite — one SD-card write per
    unauthenticated inbound datagram.
    """
    with tempfile.TemporaryDirectory() as tmp_dir:
        handler = UDPHandler(
            listen_port=0,
            target_host="dk5en-14.local",
            target_port=_TEST_SENDER_PORT,
            message_router=_StubIdentityRouter("DK5EN-98"),
            runtime_state_path=Path(tmp_dir) / "runtime.json",
        )
        persisted: list[str] = []

        async def _spy(ip_str: str) -> None:
            persisted.append(ip_str)

        handler._persist_learned_target = _spy  # type: ignore[method-assign]
        capture = _RecordingLogHandler()
        logger.addHandler(capture)
        try:
            frame = json.dumps({"type": "pos", "src": "DK5EN-98"}).encode()
            await handler._process_received_message(frame, ("192.168.68.57", _TEST_SENDER_PORT))
            record(
                "identified flap: the first identified sender is adopted immediately "
                "(no cooldown on the confidence upgrade)",
                handler.target_address[0] == "192.168.68.57" and persisted == ["192.168.68.57"],
            )

            # The alternation deliberately ENDS on the challenger. An even
            # number of alternating frames would leave the target on .57
            # whether or not the cooldown exists, making the assertion below
            # vacuous — it passed with the fix reverted until this trailing
            # frame was added.
            for _ in range(6):
                await handler._process_received_message(frame, ("192.168.68.99", _TEST_SENDER_PORT))
                await handler._process_received_message(frame, ("192.168.68.57", _TEST_SENDER_PORT))
            await handler._process_received_message(frame, ("192.168.68.99", _TEST_SENDER_PORT))
            record(
                "identified flap: a second identified sender does not move the target "
                "once per datagram",
                handler.target_address[0] == "192.168.68.57",
            )
            record(
                "identified flap: no runtime.json rewrite per datagram (writes stay at 1)",
                persisted == ["192.168.68.57"],
            )
            flap_warnings = [
                r
                for r in capture.records
                if r.levelno == logging.WARNING and "being contested" in r.getMessage()
            ]
            record(
                "identified flap: the contention WARNING fires exactly once, not per datagram",
                len(flap_warnings) == 1,
            )
            record(
                "identified flap: the contention is counted in source_ip_status() so it "
                "survives the log scrolling away",
                handler.source_ip_status()["suppressed_target_changes"] == 7,
            )

            # The cooldown is a rate limit, NOT a permanent freeze: a genuine
            # later address change must still heal by itself. Rewinding the
            # monotonic stamp past the window is the same as waiting it out.
            handler._last_target_change_s = time.monotonic() - (_TARGET_CHANGE_COOLDOWN_S + 1)
            await handler._process_received_message(frame, ("192.168.68.99", _TEST_SENDER_PORT))
            record(
                "identified flap: once the cooldown expires a genuine address change still "
                "heals (rate limit, not a permanent freeze)",
                handler.target_address[0] == "192.168.68.99",
            )
        finally:
            logger.removeHandler(capture)
            handler.send_socket.close()


class _RaisingSendSocket:
    """Duck-typed stand-in for the one socket surface `send_message` touches.
    A real `socket.socket`'s `sendto` attribute is read-only (cannot be
    monkeypatched on the instance), so `send_message`'s failure path is
    exercised via a fake `send_socket` object instead of a real one.
    """

    def fileno(self) -> int:
        return 1  # anything != -1, so _ensure_send_socket won't replace us

    def sendto(self, *_args: Any, **_kwargs: Any) -> int:
        raise socket.gaierror("simulated: nodename nor servname provided, or not known")


async def _test_send_message_propagates_socket_errors(
    record: Callable[[str, bool], None],
) -> None:
    """A sendto() failure (socket.gaierror, an OSError subclass) must
    propagate to the caller instead of being logged and swallowed — this is
    what makes main.py's `_send_via_udp` operator-visible error path live."""
    handler = UDPHandler(listen_port=0, target_host="127.0.0.1", target_port=0)
    real_socket = handler.send_socket
    handler.send_socket = _RaisingSendSocket()  # type: ignore[assignment]
    raised = False
    try:
        await handler.send_message({"type": "msg", "dst": "20", "msg": "hi"})
    except OSError:
        raised = True
    finally:
        real_socket.close()
    record(
        "send_message: a sendto() failure propagates to the caller instead of being swallowed",
        raised,
    )


async def run_startup_tests() -> bool:
    """Run every udp_handler-level regression/behavior suite; return True iff
    all pass. Wired into scripts/run_startup_tests.py as `run_udp_handler_tests`.
    """
    results: list[tuple[str, bool]] = []

    def _record(label: str, ok: bool) -> None:
        results.append((label, ok))
        print(f"    {'✅ PASS' if ok else '❌ FAIL'} | {label}")

    _record(
        "Listen loop survives a mid-loop exception",
        await _test_listen_loop_recovers_from_processing_exception(),
    )
    await _test_target_learning_and_debounce(_record)
    await _test_untrusted_sources_ignored(_record)
    _test_config_fallback_before_first_datagram(_record)
    await _test_anti_flap_multiple_unidentified_sources(_record)
    await _test_identified_source_overrides_and_is_sticky(_record)
    await _test_source_ip_cap_bounds_tracking(_record)
    await _test_status_reports_multiple_sources(_record)
    await _test_default_handler_never_writes_runtime_state(_record)
    await _test_untrusted_source_is_diagnosable(_record)
    await _test_two_identified_senders_do_not_flap(_record)
    await _test_send_message_propagates_socket_errors(_record)

    passed = sum(1 for _, ok in results if ok)
    total = len(results)
    return passed == total

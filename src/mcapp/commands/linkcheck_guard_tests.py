"""Guard tests for LinkCheckMixin: P-07 (bare-call blocklist), P-12 (pong
origin must be the target), P-28 (stop pops only its own session).

Reuses the harness of `linkcheck_session_tests`. Nothing transmits: the fake
router only records sends. Frames are live-shaped (`src_type: "ble_remote"`,
hex echo msg_id, negative decimal pong token).

Run headless:
    uv run python -c "import asyncio, sys; \
from mcapp.commands.linkcheck_guard_tests import run_linkcheck_guard_tests; \
sys.exit(0 if asyncio.run(run_linkcheck_guard_tests()) else 1)"
"""

import asyncio

from .linkcheck import LinkCheckSession
from .linkcheck_session_tests import (
    _NEGATIVE_ECHO_MSG_ID,
    _NEGATIVE_PONG_TOKEN,
    _ble_pong,
    _echo,
    _make_harness,
    _start,
)


async def _test_bare_blocklist_refuses_ssid() -> list[tuple[str, bool]]:
    h = _make_harness()
    h.blocked_callsigns = {"DK5EN"}
    ok, msg = await h.start_link_check("DK5EN-7", 1, h.my_callsign)
    await asyncio.sleep(0)
    router = h.message_router
    return [
        ("P-07 bare entry blocks an SSID of it: refused", ok is False and "blocked" in msg),
        ("P-07 refusal leaves no session", "DK5EN-7" not in h.link_sessions),
        ("P-07 nothing was sent", not router.udp_sent and not router.ble_sent),
    ]


async def _test_exact_ssid_entry_only_blocks_that_ssid() -> list[tuple[str, bool]]:
    h = _make_harness()
    h.blocked_callsigns = {"DL2JA-2"}
    ok_other = await _start(h, "DL2JA-3")
    ok_blocked, _ = await h.start_link_check("DL2JA-2", 1, h.my_callsign)
    await h.stop_link_check("DL2JA-3")
    return [
        ("P-07 SSID entry leaves a sibling SSID startable", ok_other),
        ("P-07 SSID entry still blocks exactly itself", ok_blocked is False),
    ]


async def _test_pong_from_third_station() -> list[tuple[str, bool]]:
    h = _make_harness()
    await _start(h, "DL2JA-2")
    await h.handle_link_check_frame(_echo("DL2JA-2", _NEGATIVE_ECHO_MSG_ID))
    attempt = h.link_sessions["DL2JA-2"].attempts[-1]
    await h.handle_link_check_frame(_ble_pong("DB0HOB-12", _NEGATIVE_PONG_TOKEN))
    third_ignored = not attempt.resolved
    await h.handle_link_check_frame(_ble_pong("DL2JA-2", _NEGATIVE_PONG_TOKEN))
    target_counts = attempt.resolved
    await h.stop_link_check("DL2JA-2")
    return [
        ("P-12 pong from a third station does not complete the attempt", third_ignored),
        ("P-12 the target's own pong still completes it", target_counts),
    ]


async def _test_stop_pops_only_own_session() -> list[tuple[str, bool]]:
    h = _make_harness()
    await _start(h, "DL2JA-2")
    old = h.link_sessions["DL2JA-2"]
    newer = LinkCheckSession(target="DL2JA-2", requester="x", total=1, started_ms=0)

    async def slow_cancel() -> None:
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            # The driver's finally released the key, then a new check started
            # before stop_link_check resumed.
            h.link_sessions.pop("DL2JA-2", None)
            h.link_sessions["DL2JA-2"] = newer
            raise

    real = old.driver_task
    assert real is not None
    real.cancel()
    await asyncio.gather(real, return_exceptions=True)
    h.link_sessions["DL2JA-2"] = old
    old.driver_task = asyncio.create_task(slow_cancel())
    await asyncio.sleep(0)
    stopped = await h.stop_link_check("DL2JA-2")
    kept = h.link_sessions.get("DL2JA-2") is newer
    h.link_sessions.clear()
    return [
        ("P-28 stop reports it stopped the old session", stopped),
        ("P-28 a session started in between survives the stop", kept),
    ]


async def run_linkcheck_guard_tests() -> bool:
    results: list[tuple[str, bool]] = []
    for test in (
        _test_bare_blocklist_refuses_ssid,
        _test_exact_ssid_entry_only_blocks_that_ssid,
        _test_pong_from_third_station,
        _test_stop_pops_only_own_session,
    ):
        results.extend(await test())
    for label, passed in results:
        print(f"{'PASS' if passed else 'FAIL'} | {label}")
    ok = all(p for _, p in results)
    print(f"linkcheck_guard: {'PASS' if ok else 'FAIL'}")
    return ok

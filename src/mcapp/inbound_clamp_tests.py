"""Regression suite for the inbound clamps (review P-10, P-11, P-15, P-21)."""

from typing import Any

from .backpressure import RecentOutbound, nack_text
from .internet_feed import map_feed_message
from .internet_positions import _clean_position
from .udp_handler import _normalize_altitude_to_meters
from .util import now_ms


def _run(results: list[tuple[str, bool]]) -> None:
    now_s = now_ms() // 1000

    pos: dict[str, Any] = {"call": "DK5EN-1", "lat": 48.1, "lon": 11.5, "lastSeenUnix": now_s}
    results.append(("P-10 current position kept", _clean_position(pos) is not None))
    pos["lastSeenUnix"] = now_s + 3600
    results.append(("P-10 position one hour ahead refused", _clean_position(pos) is None))

    msg: dict[str, Any] = {
        "msgId": "0000002A",
        "from": "DK5EN-1",
        "to": "*",
        "text": "hi",
        "timeUnix": now_s,
    }
    results.append(("P-15 current message mapped", map_feed_message(msg) is not None))
    msg["timeUnix"] = now_s + 2 * 86400
    results.append(("P-15 message two days ahead refused", map_feed_message(msg) is None))

    frame: dict[str, Any] = {"src": "DK5EN-1", "alt": "abc"}
    try:
        _normalize_altitude_to_meters(frame)
        ok = "alt" not in frame and frame["src"] == "DK5EN-1"
    except Exception:
        ok = False
    results.append(("P-21 string alt dropped, frame kept", ok))
    good: dict[str, Any] = {"alt": 1000}
    _normalize_altitude_to_meters(good)
    results.append(("P-21 numeric alt converted", good["alt"] == 305))

    ro = RecentOutbound()
    for text in ('say "hi"', "back\\", "trailing "):
        ro.add({"dst": "DK5EN-1", "msg": text}, now=1000)
        shown = nack_text(text).rstrip()  # BLE strips the trailing space
        results.append(
            (f"P-11 BLE match {text!r}", ro.match("DK5EN-1", shown, now=1000) is not None)
        )


def run_inbound_clamp_tests() -> bool:
    """Returns True iff all pass."""
    results: list[tuple[str, bool]] = []
    _run(results)
    for label, ok in results:
        print(f"    {'PASS' if ok else 'FAIL'} | {label}")
    all_ok = all(ok for _, ok in results)
    print(f"    inbound_clamp: {'PASS' if all_ok else 'FAIL'}")
    return all_ok

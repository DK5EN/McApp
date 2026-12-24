"""Regression suite for the MECP rules (`mecp.py`): spam filter exemption and push alerts.

The shared corpora (suppression v7, push v14) are replayed by `suppression_tests` and `push_tests`.
This suite covers what they cannot: the predicates' edges and the real dispatcher.
"""

from __future__ import annotations

from typing import Any, cast

from .mecp import alert_reaches, is_mecp_alert, is_mecp_text
from .push_delivery import PushDispatcher
from .push_tests import _FAKE_VAPID
from .storage.suppression import is_suppressed, policy_from_parts, view_from_row

# Each row: the text, then the verdict of `is_mecp_text` and of `is_mecp_alert`.
_TEXTS = (
    ("MECP/0/M01", True, True),
    ("MECP/1/M01 M02 3pax", True, True),
    ("MECP/2/M01", True, False),
    ("MECP/3/D01", True, False),
    ("MECP/0/M01 T02 D01{087", True, False),
    ("MECP/0/M01{087", True, True),
    ("MECP/0/M01 D011", True, True),
    ("[EMCOM!] MECP/1/M01", False, True),
    ("[EMCOM!] MECP/0/D01", False, False),
    ("MECP/4/M01", False, False),
    ("MECP/0/M011", False, False),
    ("MECP/0/M01\n", False, False),
    (" MECP/0/M01", False, False),
    ("", False, False),
)
_TARGETS = (
    ("*", True),
    ("232", True),
    ("#TAG", True),
    ("OE1ABC-1", True),
    ("OE1ABC-2", False),
    ("", False),
)


class _Storage:
    async def list_push_subscriptions(self) -> list[dict[str, Any]]:
        return [
            {"endpoint": "https://e", "filter": {"dm": False, "groups": ["9"], "broadcast": False}}
        ]


async def _delivered(texts: list[tuple[str, str]], blocked: set[str] | None = None) -> list[str]:
    """What the real dispatcher queues at once for messages sent to `dst` inside one window."""
    dispatcher = PushDispatcher(storage=cast("Any", _Storage()), vapid=_FAKE_VAPID, now=lambda: 0.0)
    for i, (dst, text) in enumerate(texts):
        await dispatcher.handle_mesh_message(
            {"type": "msg", "src": "DL1ABC-7", "dst": dst, "msg": text, "msg_id": f"0000000{i}"},
            "OE1ABC-1",
            blocked,
        )
    out: list[str] = []
    while not dispatcher._queue.empty():
        out.append(dispatcher._queue.get_nowait()[1]["text"])
    return out


async def run_mecp_tests() -> bool:
    results: list[tuple[str, bool]] = []

    def record(name: str, ok: bool) -> None:
        results.append((name, ok))
        if not ok:
            print(f"  FAIL: {name}")

    for text, mecp, alert in _TEXTS:
        record(f"is_mecp_text {text!r}", is_mecp_text(text) is mecp)
        record(f"is_mecp_alert {text!r}", is_mecp_alert(text) is alert)
    for target, expected in _TARGETS:
        record(f"alert_reaches {target!r}", alert_reaches(target, "OE1ABC-1") is expected)

    strict = policy_from_parts({"enabled": True, "minInfoScore": 0.5}, ["hospital"], {})
    for text, hidden in (("MECP/0/M01 hospital", False), ("hospital", True), ("hi", True)):
        view = view_from_row({"msg": text, "info_score": 0.1})
        record(f"strict filter on {text!r}", is_suppressed(view, strict) is hidden)

    record(
        "an alert passes the filter and an open window, a drill and a foreign DM do not",
        await _delivered(
            [
                ("9", "first"),
                ("9", "second, held back by the open window"),
                ("232", "MECP/0/M01 2pax"),
                ("*", "MECP/1/T05"),
                ("232", "MECP/0/D01 M01"),
                ("OE3XYZ-7", "MECP/0/M02"),
                ("232", "MECP/2/M03"),
            ]
        )
        == ["first", "MECP/0/M01 2pax", "MECP/1/T05"],
    )
    record(
        "an alert from a blocked station does not push",
        await _delivered([("232", "MECP/0/M01")], {"DL1ABC"}) == [],
    )

    failed = [name for name, ok in results if not ok]
    print(f"mecp: {len(results) - len(failed)}/{len(results)} checks passed")
    return not failed

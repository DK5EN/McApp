"""Back-pressure notices (gap plan P3): the node's own-call `QRT/QTA/QRS/QRV`
and `... NOT SENT - <text>` frames (app_offline flag) are not chat. Driven
through the real router publish path with real storage on a temp DB.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from .backpressure import RecentOutbound, classify_notice, nack_text, not_sent_text
from .commands.constants import has_console
from .main import MessageRouter
from .sqlite_storage import create_sqlite_storage
from .wire_monitor import WireMonitor

OWN = "DK5EN-98"


def _frame(msg: str, **over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "type": "msg",
        "src": OWN,
        "dst": "DL1ABC-1",
        "msg": msg,
        "app_offline": True,
        "src_type": "ble_remote",
        "msg_id": "AABBCC01",
        "timestamp": 1_800_000_000_000,
    }
    base.update(over)
    return base


# The firmware's exact wording (`bpNoticeText`, `bpNackPrefix`, backpressure.h).
QRS = "QRS - slow down, TX buffer is filling"
QRT = "QRT - stopping to accept new messages, TX buffer full"
QTA = "QTA - message discarded, TX buffer full"
QRV = "QRV - ready again, TX buffer clear"
NOTICES = (QRS, QRT, QTA, QRV)


def _udp_frame(msg: str, **over: Any) -> dict[str, Any]:
    """`externNoticeJson` (extern_notice_json.h): no app_offline key, src_type lora."""
    base: dict[str, Any] = {
        "src_type": "lora",
        "type": "msg",
        "src": OWN,
        "dst": "DL1ABC-1",
        "msg": msg,
        "msg_id": "00000042",
        "firmware": 35,
        "fw_sub": "p",
        "rssi": 0,
        "snr": 0,
    }
    base.update(over)
    return base


def fw_nack(prefix: str, text: str) -> str:
    """The node's `bpNackCompose`: cut at 120 bytes (UTF-8 safe), '...', controls to spaces."""
    raw = text.encode("utf-8")
    cut = raw[:120].decode("utf-8", errors="ignore") if len(raw) > 120 else text
    body = "".join(" " if (ch in '"\\' or ord(ch) < 0x20) else ch for ch in cut)
    return prefix + body + ("..." if len(raw) > 120 else "")


def _classify_cases() -> list[tuple[str, bool]]:
    n = classify_notice
    return [
        ("C1 QRT nack classified", n(_frame("QRT NOT SENT - hello"), OWN) == "QRT NOT SENT"),
        ("C1b QTA nack classified", n(_frame("QTA NOT SENT - hi"), OWN) == "QTA NOT SENT"),
        (
            "C2 the four exact notice texts classified",
            [n(_frame(t), OWN) for t in NOTICES] == ["QRS", "QRT", "QTA", "QRV"],
        ),
        ("C2b bare Q-code is not a firmware shape", n(_frame("QRS"), OWN) is None),
        ("C3 bare 'NOT SENT - ' is not a firmware shape", n(_frame("NOT SENT - hi"), OWN) is None),
        (
            "C4 own SSID sibling with the exact notice is not our node",
            n(_frame(QRT, src="DK5EN-14"), OWN) is None,
        ),
        (
            "C4b own SSID sibling 'QRT, 73' is chat",
            n(_frame("QRT, 73", src="DK5EN-14"), OWN) is None,
        ),
        ("C4c own call matches case-insensitively", n(_frame(QRT, src="dk5en-98"), OWN) == "QRT"),
        ("C5 foreign sender ignored", n(_frame(QRT, src="DL1ABC-1"), OWN) is None),
        (
            "C6 neither flag nor lora ignored",
            n(_frame(QRT, app_offline=False, src_type="ble_remote"), OWN) is None,
        ),
        (
            "C7 truthy but not True ignored",
            n(_frame(QRT, app_offline=1, src_type="ble"), OWN) is None,
        ),
        ("C8 own call 'QRT now' typed by a human", n(_frame("QRT now"), OWN) is None),
        ("C8b own call 'QRT, 73 all' with the flag", n(_frame("QRT, 73 all"), OWN) is None),
        ("C9 ordinary own text ignored", n(_frame("hello QRT"), OWN) is None),
        ("C10 no own call", n(_frame(QRT), None) is None),
        (
            "C11 original text extracted",
            not_sent_text(_frame("QRT NOT SENT - hi there")) == "hi there",
        ),
        ("C12 UDP shape (src_type lora, no flag) classified", n(_udp_frame(QRT), OWN) == "QRT"),
        (
            "C13 UDP nack classified",
            n(_udp_frame("QTA NOT SENT - hello"), OWN) == "QTA NOT SENT",
        ),
        (
            "C14 UDP 'QRT, 73' from own call is chat",
            n(_udp_frame("QRT, 73 all"), OWN) is None,
        ),
    ]


async def _outbound(router: MessageRouter, dst: str, msg: str) -> None:
    async def _send(_data: dict[str, Any]) -> str | None:
        return None

    await router._handle_outbound({"data": {"dst": dst, "msg": msg, "type": "msg"}}, "udp", _send)


class _Rig:
    """A real router on a temp DB with the events a test needs to look at."""

    def __init__(self, storage: Any, router: MessageRouter, monitor: WireMonitor) -> None:
        self.storage, self.router, self.monitor = storage, router, monitor
        self.chat: list[dict[str, Any]] = []
        self.status: list[dict[str, Any]] = []

    async def rows(self) -> int:
        rows = await self.storage._query("SELECT COUNT(*) AS n FROM messages")
        return int(rows[0]["n"])

    def failed(self) -> list[dict[str, Any]]:
        return [s for s in self.status if s.get("send_failed")]


async def _rig(tmp: Path) -> _Rig:
    storage = await create_sqlite_storage(tmp / "bp.db")
    router = MessageRouter(storage)
    router.set_callsign(OWN)
    monitor = WireMonitor()
    monitor.router = router
    router.wire_monitor = monitor
    rig = _Rig(storage, router, monitor)

    async def _chat(routed: dict[str, Any]) -> None:  # stands in for SSE/command subscribers
        rig.chat.append(routed["data"])

    async def _status(routed: dict[str, Any]) -> None:
        rig.status.append(routed["data"])

    router.subscribe("ble_notification", _chat)
    router.subscribe("mesh_message", _chat)
    router.subscribe("msg_status", _status)
    return rig


async def _router_cases(rig: _Rig) -> list[tuple[str, bool]]:
    router, monitor, chat = rig.router, rig.monitor, rig.chat
    _rows, _failed = rig.rows, rig.failed

    await _outbound(router, "DL1ABC-1", "hello")
    await router.publish("ble", "ble_notification", _frame("QRT NOT SENT - hello"))
    failed = _failed()
    out = [
        ("R1 exactly one send_failed", len(failed) == 1),
        (
            "R2 send_failed matches the ORIGINAL dst + msg",
            bool(failed)
            and failed[0]["dst"] == "DL1ABC-1"
            and failed[0]["msg"] == "hello"
            and failed[0]["src"] == OWN,
        ),
        ("R3 no messages row", await _rows() == 0),
        ("R4 no chat subscriber event", chat == []),
        (
            "R5 monitor envelope dropped/backpressure",
            bool(monitor._ring)
            and monitor._ring[-1]["verdict"] == "dropped"
            and monitor._ring[-1]["reason"] == "backpressure",
        ),
    ]
    out += await _udp_cases(rig)
    return out


async def _udp_cases(rig: _Rig) -> list[tuple[str, bool]]:
    router, monitor, chat, status = rig.router, rig.monitor, rig.chat, rig.status
    _rows, _failed = rig.rows, rig.failed
    out: list[tuple[str, bool]] = []
    # The default path: the webapp sends via Extern-UDP, the node answers on UDP.
    status.clear()
    await _outbound(router, "DL1ABC-1", "via udp")
    await router.publish("udp", "mesh_message", _udp_frame("QTA NOT SENT - via udp"))
    failed = _failed()
    out.append(
        (
            "R9 UDP-shaped nack: one send_failed with the original, no row, no chat",
            len(failed) == 1
            and failed[0]["msg"] == "via udp"
            and failed[0]["src"] == OWN
            and await _rows() == 0
            and chat == [],
        )
    )
    # A long text with umlauts, a quote and a newline: the node cuts and rewrites it.
    status.clear()
    long_text = "Grüße aus Wien " * 9 + 'sagt "Max"\nEnde'
    await _outbound(router, "DL1ABC-1", long_text)
    notice = fw_nack("QRT NOT SENT - ", long_text)
    await router.publish("udp", "mesh_message", _udp_frame(notice))
    failed = _failed()
    out.append(
        (
            "R10 cut + rewritten nack still yields the ORIGINAL text",
            len(failed) == 1 and failed[0]["msg"] == long_text and notice.endswith("..."),
        )
    )
    status.clear()
    await router.publish("udp", "mesh_message", _udp_frame("QRT NOT SENT - never sent by us"))
    failed = _failed()
    out.append(
        (
            "R11 unmatched nack (stale or not ours) publishes no send_failed",
            failed == [],
        )
    )
    status.clear()
    await _outbound(router, "DL1ABC-1", "--passwd hunter2")
    await router.publish("udp", "mesh_message", _udp_frame("QTA NOT SENT - --passwd hunter2"))
    out.append(
        (
            "R12 nack of a secret command: send_failed masked",
            len(_failed()) == 1
            and "hunter2" not in json.dumps(status)
            and "hunter2" not in json.dumps(list(monitor._ring)),
        )
    )
    status.clear()
    await router.publish("ble", "ble_notification", _frame(QRS))
    await router.publish("udp", "mesh_message", _udp_frame(QRV))
    out.append(
        (
            "R6 exact QRS/QRV notices: absorbed, no send_failed, no row",
            not status and await _rows() == 0,
        )
    )

    chat.clear()
    await router.publish("ble", "ble_notification", _frame("real own text", app_offline=False))
    out.append(
        ("R7 non-notice own message stored + delivered", await _rows() == 1 and len(chat) == 1)
    )
    await router.publish(
        "ble", "ble_notification", _frame("QRT chat from me", app_offline=False, msg_id="AABBCC02")
    )
    out.append(("R8 QRT text without the flag is chat", await _rows() == 2 and len(chat) == 2))
    await router.publish(
        "ble", "ble_notification", _frame("QRT, 73 all", src="DK5EN-14", msg_id="AABBCC03")
    )
    out.append(("R13 SSID sibling 'QRT, 73 all' with the 0x20 flag is chat", await _rows() == 3))
    await router.publish("ble", "ble_notification", _frame("QRT now", msg_id="AABBCC04"))
    await router.publish("udp", "mesh_message", _udp_frame("QRT, 73", msg_id="00000043"))
    out.append(("R14 own call, human 'QRT' text is chat", await _rows() == 5))
    before = len(rig.failed())
    await router.publish("ble", "ble_notification", _frame("QTA NOT SENT - never sent by us"))
    out.append(
        ("R15 a nack nobody recently sent publishes no send_failed", len(rig.failed()) == before)
    )
    return out


def _ring_cases() -> list[tuple[str, bool]]:
    """Advisor round 2: brace escape, dst as sent, 60 s window."""
    ring = RecentOutbound()
    ring.add({"dst": "dl1abc-1", "msg": "see {x} ok"}, now=1_000)
    escaped = nack_text("see (x} ok")  # sendMessage escapes '{' in a DM before composing
    hit = ring.match("DL1ABC-1", escaped, now=2_000)
    ring.add({"dst": "DL1ABC-1", "msg": "{ping} {a}"}, now=1_000)
    tag = ring.match("DL1ABC-1", nack_text("{ping} (a}"), now=2_000)
    return [
        (
            "B1 a DM with '{' still matches (firmware escapes it to '(')",
            hit == ("dl1abc-1", "see {x} ok"),
        ),
        ("B2 the dst comes back exactly as sent", hit is not None and hit[0] == "dl1abc-1"),
        ("B3 a leading {ping} tag is not escaped", tag == ("DL1ABC-1", "{ping} {a}")),
        (
            "B4 an entry older than 60 s never matches",
            ring.match("DL1ABC-1", escaped, now=62_000) is None,
        ),
    ]


async def run_backpressure_tests() -> bool:
    """Return True iff every back-pressure notice guard passes."""
    if has_console:
        print("\n🧪 Testing back-pressure notice absorption:")
        print("=" * 55)
    results = _classify_cases() + _ring_cases()
    with tempfile.TemporaryDirectory() as tmp:
        rig = await _rig(Path(tmp))
        results += await _router_cases(rig)
        await rig.storage.close()
    for label, ok in results:
        if has_console:
            print(f"{'✅ PASS' if ok else '❌ FAIL'} | {label}")
    passed = sum(1 for _, ok in results if ok)
    if has_console:
        print(f"\n🧪 Back-pressure Summary: {passed}/{len(results)} tests passed")
    return passed == len(results)

"""Node back-pressure notices (phone-interface spec 5.4, gap plan P3).

When the radio TX ring is full the node tells the sender over the transport it
used, with ordinary text frames FROM ITS OWN CALL: the ring state (`QRS`,
`QRT`, `QTA`, `QRV`) and, per lost message, `QRT NOT SENT - <text>` /
`QTA NOT SENT - <text>`. On BLE the frame carries the app_offline flag (0x20,
also the catch-up flag, spec 652); on Extern-UDP (the webapp's default path)
`externNoticeJson` sends `src_type: "lora"`, the node call, rssi/snr 0 and no
flag. They are not chat: stored as such they showed up as own bubbles.

Detection is deliberately narrow, because a human can type `QRT, 73 all` from
the same call or another SSID: the sender is the node's EXACT call
(case-insensitive, SSID included) and the text is one of the firmware's
literals (`bpNoticeText`, `bpNackPrefix`, backpressure.h). The firmware refuses
to transmit that wording itself (`bpIsOwnWording`), so a human cannot produce it.

`NOT SENT - <text>` names the message that did not leave, so it is answered
with the existing `send_failed` event (payload of
`MessageRouter._publish_send_failed`, matched by the webapp through
`markSendFailed(dst, msg)`). The node cuts that text (`bpNackCompose`: 120
bytes UTF-8 safe, `...` appended, control bytes, `"` and `\\` turned into
spaces), so `RecentOutbound` remembers what mcapp sent and recovers the
original; without a match the cut text is all there is (the webapp then adds a
failed bubble for it).
"""

from __future__ import annotations

from collections import deque
from typing import Any

from .util import now_ms

QRS = "QRS - slow down, TX buffer is filling"
QRT = "QRT - stopping to accept new messages, TX buffer full"
QTA = "QTA - message discarded, TX buffer full"
QRV = "QRV - ready again, TX buffer clear"
_NOTICE_CODE = {QRS: "QRS", QRT: "QRT", QTA: "QTA", QRV: "QRV"}
_NACK_PREFIX = {"QRT NOT SENT - ": "QRT NOT SENT", "QTA NOT SENT - ": "QTA NOT SENT"}

NOT_SENT_REASON = "node back-pressure: not sent"
NACK_TEXT_MAX = 120  # BP_NACK_TEXT_MAX, bytes
RECENT_OUTBOUND_MAX = 64
_SPACE = 0x20  # bytes below it are control bytes


def classify_notice(frame: dict[str, Any], own_call: str | None) -> str | None:
    """Notice code (`QRS`/`QRT`/`QTA`/`QRV`, `QRT NOT SENT`/`QTA NOT SENT`) or None.

    The sender must be the node's exact call, the frame either carry the
    app_offline flag (boolean True) or be the Extern-UDP shape
    (`src_type == "lora"`), and the text one of the firmware's literals.
    """
    src, msg = frame.get("src"), frame.get("msg")
    if not own_call or not isinstance(src, str) or not isinstance(msg, str):
        return None
    if src.upper() != own_call.upper():
        return None
    if frame.get("app_offline") is not True and frame.get("src_type") != "lora":
        return None
    code = _NOTICE_CODE.get(msg)
    if code is None:
        code = next((c for prefix, c in _NACK_PREFIX.items() if msg.startswith(prefix)), None)
    return code


def not_sent_text(frame: dict[str, Any]) -> str | None:
    """The (node-cut) message text of a `... NOT SENT - <text>` notice."""
    msg = frame.get("msg")
    if isinstance(msg, str):
        for prefix in _NACK_PREFIX:
            if msg.startswith(prefix):
                return msg[len(prefix) :]
    return None


def nack_text(text: str) -> str:
    """What the node shows for `text` in a nack (`bpNackCompose`), prefix excluded."""
    raw = text.encode("utf-8")
    cut = len(raw) > NACK_TEXT_MAX
    body = raw[:NACK_TEXT_MAX].decode("utf-8", errors="ignore") if cut else text
    body = "".join(" " if ch in '"\\' or ord(ch) < _SPACE else ch for ch in body)
    return body + "..." if cut else body


RECENT_OUTBOUND_WINDOW_MS = 60_000  # a nack replayed after a reconnect is older


def _dm_escape(text: str) -> str:
    """`sendMessage` turns '{' into '(' in a DM before composing a nack, except
    a leading `{ping}`/`{SET}` tag (`dmTextEscapeFrom`, dm_text_escape.h)."""
    start = next((len(t) for t in ("{ping}", "{SET}") if text.startswith(t)), 0)
    return text[:start] + text[start:].replace("{", "(")


class RecentOutbound:
    """The last outbound chat texts, to recover the original behind a nack."""

    def __init__(self) -> None:
        self._items: deque[tuple[int, str, str]] = deque(maxlen=RECENT_OUTBOUND_MAX)

    def add(self, data: dict[str, Any], now: int | None = None) -> None:
        dst, msg = data.get("dst"), data.get("msg")
        if isinstance(dst, str) and isinstance(msg, str) and msg:
            self._items.append((now_ms() if now is None else now, dst, msg))

    def match(self, dst: Any, shown: str, now: int | None = None) -> tuple[str, str] | None:
        """(dst as sent, text) of the newest send to `dst` the node shows as `shown`."""
        if not isinstance(dst, str):
            return None
        oldest = (now_ms() if now is None else now) - RECENT_OUTBOUND_WINDOW_MS
        for sent_at, item_dst, msg in reversed(self._items):
            if sent_at < oldest or item_dst.upper() != dst.upper():
                continue
            if shown.rstrip() in (nack_text(msg).rstrip(), nack_text(_dm_escape(msg)).rstrip()):
                return item_dst, msg
        return None

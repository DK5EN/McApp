"""Text side of the MeshCom 5 service: markers, parts, own echoes, proof batches.

Contract: docs/mc5-app-api.md.

Pure: injected clock, no I/O, no logging. Every text here comes from the radio and is untrusted.
Text of a `0x40` frame: `[EMCOM] ` or `[EMCOM!] `, then `(2/3) `, then the text, then an ACK request
`{123`. Parts of one long text have consecutive counters (id AND 0x3FF), so a group is the sender,
the destination, the total and (counter minus part index).
"""

from __future__ import annotations

import re
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass

from .proof import MAX_MESSAGES_PER_PROOF, WINDOW_SECONDS, ProofItem

COUNTER_MASK = 0x3FF
COUNTER_MODULUS = 1000  # the firmware counts 0 to 999 (long_text.h ltGroupKey)
MAX_PARTS = 16
MAX_GROUPS = 200
PROOF_DELAY_S = 60.0
PENDING_TTL_S = 600.0
HELD_ECHOES = 50
HELD_ECHO_TTL_S = 120.0  # longer than the repeats (50 s) that fetch a lost SENT
MIN_PARTS = 2

_MARKERS = (("[EMCOM!] ", 2), ("[EMCOM] ", 1))
_PART_RE = re.compile(r"^\(([1-9]\d?)/([1-9]\d?)\) ")
_ACK_RE = re.compile(r"\{\d{3}$")


@dataclass(frozen=True, slots=True)
class ParsedText:
    priority: int
    part: int  # 1 to total; 1 for a whole message
    total: int  # 1 for a whole message
    text: str


@dataclass(frozen=True, slots=True)
class Message:
    """One whole message: id of its first part, priority of its marker, parts joined."""

    call: str
    dest: str
    msg_id: int
    priority: int
    text: str
    parts: int


def parse_text(msg: str) -> ParsedText:
    """Marker, part number and ACK request taken off once each; a prefix is cut only when
    at least one character of text stays behind it."""
    ack = _ACK_RE.search(msg)
    body = msg[: ack.start()] if ack else msg
    priority = 0
    for marker, value in _MARKERS:
        if body.startswith(marker) and len(body) > len(marker):
            body = body[len(marker) :]
            priority = value
            break
    part, total = 1, 1
    m = _PART_RE.match(body)
    if m is not None and len(body) > m.end():
        k, n = int(m.group(1)), int(m.group(2))
        if MIN_PARTS <= n <= MAX_PARTS and 1 <= k <= n:
            part, total = k, n
            body = body[m.end() :]
    return ParsedText(priority, part, total, body)


@dataclass(slots=True)
class _Group:
    since: float
    parts: dict[int, tuple[int, int, str]]  # part -> (id, priority, text)


class Assembler:
    """Collects the parts of long texts, in any order; a whole message comes out once."""

    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._groups: OrderedDict[tuple[str, str, int, int], _Group] = OrderedDict()

    def expire(self) -> None:
        now = self._clock()
        for key in [k for k, g in self._groups.items() if now - g.since > WINDOW_SECONDS]:
            del self._groups[key]

    def add(self, call: str, dest: str, msg_id: int, parsed: ParsedText) -> Message | None:
        if parsed.total == 1:
            return Message(call, dest, msg_id, parsed.priority, parsed.text, 1)
        self.expire()
        key = (
            call,
            dest,
            parsed.total,
            ((msg_id & COUNTER_MASK) - (parsed.part - 1)) % COUNTER_MODULUS,
        )
        group = self._groups.get(key)
        if group is None:
            group = self._groups[key] = _Group(self._clock(), {})
            while len(self._groups) > MAX_GROUPS:
                self._groups.popitem(last=False)
        group.parts[parsed.part] = (msg_id, parsed.priority, parsed.text)
        if len(group.parts) < parsed.total:
            return None
        del self._groups[key]
        first_id, priority, _ = group.parts[1]
        text = "".join(group.parts[k][2] for k in range(1, parsed.total + 1))
        return Message(call, dest, first_id, priority, text, parsed.total)


@dataclass(slots=True)
class _Pending:
    created: float
    sent_id: int | None = None
    parts: int = 0


class OwnTexts:
    """Texts sent with a signature: SENT and the echo of every part come in any order.

    Matched by the message id from SENT only, never by words."""

    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._pending: dict[int, _Pending] = {}
        self._echoes: list[tuple[float, Message]] = []

    def expect(self, ref: int) -> None:
        self._pending[ref] = _Pending(self._clock())

    def forget(self, ref: int) -> None:
        self._pending.pop(ref, None)

    def knows(self, ref: int) -> bool:
        return ref in self._pending

    def expire(self) -> list[int]:
        """Message ids of texts that went out but whose echo never came: they get no signature."""
        now = self._clock()
        lost: list[int] = []
        for ref in [r for r, p in self._pending.items() if now - p.created > PENDING_TTL_S]:
            sent_id = self._pending.pop(ref).sent_id
            if sent_id is not None:
                lost.append(sent_id)
        self._echoes = [(t, m) for t, m in self._echoes if now - t <= HELD_ECHO_TTL_S]
        return lost

    def on_sent(self, ref: int, parts: int, msg_id: int) -> Message | None:
        pend = self._pending.get(ref)
        if pend is None:
            return None
        pend.sent_id, pend.parts = msg_id, parts
        return self._match(ref, pend)

    def on_echo(self, message: Message) -> Message | None:
        self._echoes.append((self._clock(), message))
        del self._echoes[:-HELD_ECHOES]
        for ref, pend in list(self._pending.items()):
            found = self._match(ref, pend)
            if found is not None:
                return found
        return None

    def _match(self, ref: int, pend: _Pending) -> Message | None:
        if pend.sent_id is None:
            return None
        for i, (_, msg) in enumerate(self._echoes):
            if msg.parts == pend.parts and (msg.msg_id ^ pend.sent_id) & 0xFFFFF3FF == 0:
                del self._echoes[i]
                del self._pending[ref]
                return msg
        return None


class ProofBatch:
    """Up to 10 signed messages wait for one proof: sent at once for urgent, else at 10 or 60 s."""

    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._items: list[ProofItem] = []
        self._since = 0.0

    def __len__(self) -> int:
        return len(self._items)

    def add(self, item: ProofItem, *, urgent: bool) -> bool:
        """True when the batch is to be sent now."""
        if not self._items:
            self._since = self._clock()
        self._items.append(item)
        return urgent or len(self._items) >= MAX_MESSAGES_PER_PROOF

    def due(self) -> bool:
        return bool(self._items) and self._clock() - self._since >= PROOF_DELAY_S

    def take(self) -> list[ProofItem]:
        items, self._items = (
            self._items[:MAX_MESSAGES_PER_PROOF],
            self._items[MAX_MESSAGES_PER_PROOF:],
        )
        if self._items:
            self._since = self._clock()
        return items

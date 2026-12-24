"""One outgoing and one incoming transfer, seen from the app (contract: doc/mc5.md).

Pure: no I/O of its own, the clock and the transfer numbers are injected and the blocks of an
incoming object go through a `BlockStore`. Every node frame is untrusted: a frame that does
not fit the open transfer is ignored (`on_frame` never raises), a bad offer is answered with
CANCEL. Named exceptions: `TransferError`, `TransferBusyError` (start while one runs, a subclass),
`StoreError` (raised by a store that refuses a block; `Transfers` catches it).

Names of the effects: `Send` (bytes for the node), `Progress` (state text as in the HTTP
`Transfer`, `reason` a `Reason` number or an unknown one), `Stored` (an incoming object is
finished and checked; it can repeat once for the same id after a restart).
"""

from __future__ import annotations

import hashlib
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from . import link
from .link import Direction, Kind, Reason, State

OUT_RETRIES = 3
OUT_FIRST_TIMEOUT = 10.0  # s without any reaction of the node to TX_START
OUT_IDLE_TIMEOUT = 120.0  # s of silence in a running transfer: the node may have forgotten it
IN_IDLE_TIMEOUT = 600.0
BUSY_RETRY_S = 10.0  # same TX_START again while the node answers ERROR 2
BUSY_MAX_S = 600.0
REFUSED_KEEP = 64
XID_REUSE_S = 600.0
XID_TRIES = 16
MAX_BLOCKS = link.INDEX_MAX + 1
_LIMITS = {Kind.IMAGE: link.LIMIT_IMAGE, Kind.VOICE: link.LIMIT_VOICE, Kind.FILE: link.LIMIT_FILE}
_STATE_TEXT = {
    State.ACCEPTED: "accepted",
    State.IN_PROGRESS: "in_progress",
    State.DONE: "done",
    State.REFUSED: "refused",
    State.CANCELLED: "cancelled",
    State.FAILED: "failed",
}
_TERMINAL = {State.DONE, State.REFUSED, State.CANCELLED, State.FAILED}

ObjectKey = tuple[str, int, bytes]  # sender call, transfer number, digest


class TransferError(ValueError):
    """The caller asked for something a transfer cannot do."""


class TransferBusyError(TransferError):
    """An outgoing transfer is running already."""


class StoreError(Exception):
    """A store could not keep a block."""


@dataclass(frozen=True, slots=True)
class ObjectMeta:
    kind: int
    format: int
    size: int
    block_length: int
    name: str


@dataclass(frozen=True, slots=True)
class Send:
    frame: bytes


@dataclass(frozen=True, slots=True)
class Progress:
    direction: Direction
    xid: int
    peer: str
    state: str  # accepted in_progress done refused cancelled failed waiting
    reason: int
    done: int
    total: int
    meta: ObjectMeta | None


@dataclass(frozen=True, slots=True)
class Stored:
    object_id: int
    key: ObjectKey
    meta: ObjectMeta


Effect = Send | Progress | Stored


class BlockStore(Protocol):
    def open(self, key: ObjectKey, meta: ObjectMeta) -> bytes | None: ...
    def put(self, key: ObjectKey, index: int, data: bytes) -> None: ...
    def finish(self, key: ObjectKey) -> int | None: ...
    def drop(self, key: ObjectKey) -> None: ...


def clean_name(name: str) -> str:
    """A name from the radio is data: no slash, no control character, at most 40 bytes."""
    text = "".join(
        "_" if c in "/\\" else c for c in name if unicodedata.category(c) not in ("Cc", "Cs")
    )
    while len(text.encode("utf-8")) > link.MAX_NAME_BYTES:
        text = text[:-1]
    return text


def block_count(size: int, block_length: int) -> int:
    return -(-size // block_length)


def have_bits(have: bytes, total: int) -> int:
    return sum(have[i // 8] >> (7 - i % 8) & 1 for i in range(total))


def _full_map(total: int) -> bytes:
    out = bytearray(link.HAVE_MAP_BYTES)
    for i in range(total):
        out[i // 8] |= 0x80 >> (i % 8)
    return bytes(out)


def _mask(have: bytes, total: int) -> bytes:
    keep = _full_map(total)
    return bytes(a & b for a, b in zip(have, keep, strict=True))


@dataclass(slots=True)
class _Out:
    xid: int
    dest: str
    meta: ObjectMeta
    data: bytes
    total: int
    digest: bytes
    since: float
    reacted: bool = False
    tries: int = 0
    lost: bool = False
    announced_lost: bool = False
    accepted: bool = False  # the node ran it (TX_NEED / TX_STATE): ERROR 2 is late then
    busy_since: float | None = None  # first ERROR 2 for TX_START
    state: str = "waiting"
    done: int = 0


@dataclass(slots=True)
class _In:
    xid: int
    key: ObjectKey
    meta: ObjectMeta
    total: int
    have: bytes
    since: float
    lost: bool = False


class Transfers:
    def __init__(
        self,
        store: BlockStore,
        clock: Callable[[], float],
        new_xid: Callable[[], int],
        *,
        is_blocked: Callable[[str], bool] = lambda _call: False,
    ) -> None:
        self._store = store
        self._is_blocked = is_blocked
        self._clock = clock
        self._new_xid = new_xid
        self._out: _Out | None = None
        self._in: _In | None = None
        self._block_length = link.MAX_BLOCK
        self._used_xids: dict[int, float] = {}
        self._finished: set[ObjectKey] = set()
        self._refused: dict[ObjectKey, None] = {}  # refused offers already shown

    # ------------------------------------------------------------ helpers
    def _idle(self, item: _Out | _In) -> float:
        now = self._clock()
        item.since = min(item.since, now)  # the clock went back: start the count again
        return now - item.since

    def _out_progress(self, out: _Out, state: str, reason: int = 0) -> Progress:
        out.state = state
        return Progress(
            Direction.OUTGOING, out.xid, out.dest, state, reason, out.done, out.total, out.meta
        )

    def _in_progress(self, inc: _In, state: str, reason: int = 0) -> Progress:
        done = have_bits(inc.have, inc.total)
        return Progress(
            Direction.INCOMING, inc.xid, inc.key[0], state, reason, done, inc.total, inc.meta
        )

    def _tx_start_frame(self, out: _Out) -> bytes:
        m = out.meta
        return link.build_tx_start(
            out.xid,
            kind=m.kind,
            fmt=m.format,
            size=m.size,
            digest=out.digest,
            dest=out.dest,
            name=m.name,
        )

    def _pick_xid(self, now: float) -> int:
        self._used_xids = {x: t for x, t in self._used_xids.items() if 0 <= now - t < XID_REUSE_S}
        for _ in range(XID_TRIES):
            xid = self._new_xid()
            if 1 <= xid <= link.U16_MAX and xid not in self._used_xids:
                self._used_xids[xid] = now
                return xid
        raise TransferError("no free transfer number")

    # ------------------------------------------------------------ outgoing
    def start(
        self, dest: str, kind: Kind, fmt: int, name: str, data: bytes
    ) -> tuple[int, list[Effect]]:
        if self._out is not None:
            raise TransferBusyError("an outgoing transfer is running")
        digest = hashlib.sha256(data).digest()[: link.DIGEST_BYTES]
        total = block_count(len(data), self._block_length)
        if total > MAX_BLOCKS:
            raise TransferError("object needs more than 255 blocks")
        now = self._clock()
        meta = ObjectMeta(int(kind), int(fmt), len(data), self._block_length, name)
        xid = self._pick_xid(now)
        out = _Out(xid, dest, meta, bytes(data), total, digest, now)
        try:
            frame = self._tx_start_frame(out)  # ValueError: the contract forbids a value
        except ValueError:
            self._used_xids.pop(xid, None)
            raise
        self._out = out
        return xid, [Send(frame), self._out_progress(out, "waiting")]

    def cancel(self, direction: Direction, xid: int) -> list[Effect]:
        out, inc = self._out, self._in
        if direction == Direction.OUTGOING and out is not None and out.xid == xid:
            self._out = None
            # a node that answered ERROR 2 never took the transfer: no CANCEL for it
            cancel = (
                []
                if out.busy_since is not None
                else [Send(link.build_cancel(xid, Direction.OUTGOING))]
            )
            return [*cancel, self._out_progress(out, "cancelled", Reason.STOPPED_BY_USER)]
        if direction == Direction.INCOMING and inc is not None and inc.xid == xid:
            self._in = None
            self._store.drop(inc.key)
            return [
                Send(link.build_cancel(xid, Direction.INCOMING)),
                self._in_progress(inc, "cancelled", Reason.STOPPED_BY_USER),
            ]
        return []

    def _on_tx_need(self, f: link.TxNeed) -> list[Effect]:
        out = self._out
        if f.xid < 1:
            return []
        if out is None or out.xid != f.xid:
            return [Send(link.build_cancel(f.xid, Direction.OUTGOING))]
        out.lost = False
        out.since = self._clock()
        out.accepted, out.busy_since, out.tries = True, None, 0
        effects: list[Effect] = []
        if not out.reacted or out.state in ("waiting", "accepted"):
            out.reacted = True
            effects.append(self._out_progress(out, "in_progress"))
        bl = out.meta.block_length
        first = f.index
        last = min(f.index + f.count, out.total)
        for i in range(first, last):
            block = out.data[i * bl : (i + 1) * bl]
            effects.append(Send(link.build_tx_data(out.xid, i, block, block_length=bl)))
        return effects

    def _on_tx_state(self, f: link.TxState) -> list[Effect]:
        out = self._out
        if out is None or out.xid != f.xid:
            return []
        out.lost = False
        out.reacted = out.accepted = True
        out.busy_since, out.tries = None, 0
        out.since = self._clock()
        out.done = min(f.done, out.total)
        text = _STATE_TEXT[f.state]
        if f.state in _TERMINAL:
            self._out = None
            if f.state == State.DONE:
                out.done = out.total
        return [self._out_progress(out, text, f.reason)]

    def _fail_out(self, out: _Out, reason: int) -> list[Effect]:
        self._out = None
        return [self._out_progress(out, "failed", reason)]

    # ------------------------------------------------------------ incoming
    def _refuse_in(
        self, xid: int, reason: int, peer: str, meta: ObjectMeta | None, digest: bytes = b""
    ) -> list[Effect]:
        if xid < 1:
            return []
        out: list[Effect] = [Send(link.build_cancel(xid, Direction.INCOMING))]
        key: ObjectKey = (peer, xid, bytes(digest))
        if key not in self._refused:  # the same offer again: CANCEL, but no new row
            self._refused[key] = None
            while len(self._refused) > REFUSED_KEEP:
                del self._refused[next(iter(self._refused))]
            out.append(Progress(Direction.INCOMING, xid, peer, "refused", reason, 0, 0, meta))
        return out

    def _on_rx_offer(self, f: link.RxOffer) -> list[Effect]:
        if f.xid < 1:
            return []
        name = clean_name(f.name)
        sender = "".join(c for c in f.sender if c.isprintable() and c not in "/\\").strip()
        if sender and self._is_blocked(sender):  # no ledger entry, nothing shown
            return [Send(link.build_cancel(f.xid, Direction.INCOMING))]
        limit = _LIMITS.get(f.kind, 0)
        bl = f.block_length
        ok = (
            bool(sender)
            and len(sender.encode("utf-8")) <= link.STR8_MAX
            and 1 <= f.size <= limit
            and 1 <= bl <= link.MAX_BLOCK
            and block_count(f.size, bl) <= MAX_BLOCKS
        )
        meta = ObjectMeta(int(f.kind), f.format, f.size, bl, name)
        if not ok:
            return self._refuse_in(f.xid, Reason.BAD_FRAME, sender, None, f.digest)
        effects: list[Effect] = []
        old = self._in
        if old is not None and old.xid != f.xid:  # the node moved on; parts stay on disk
            effects.append(self._in_progress(old, "cancelled"))
            self._in = None
        key: ObjectKey = (sender, f.xid, bytes(f.digest))
        try:
            have = self._store.open(key, meta)
        except (StoreError, OSError):
            have = None
        total = block_count(f.size, bl)
        if have is None or len(have) != link.HAVE_MAP_BYTES:
            return effects + self._refuse_in(f.xid, Reason.SENDER_BLOCKED, sender, meta, f.digest)
        have = _mask(have, total)
        self._refused.pop(key, None)
        inc = _In(f.xid, key, meta, total, have, self._clock())
        self._in = inc
        effects.append(Send(link.build_rx_have(f.xid, have)))
        if have_bits(have, total) == total:
            return effects + self._complete(inc)
        effects.append(self._in_progress(inc, "accepted"))
        return effects

    def _on_rx_data(self, f: link.RxData) -> list[Effect]:
        inc = self._in
        if inc is None or inc.xid != f.xid or f.index >= inc.total:
            return []
        bl = inc.meta.block_length
        want = min(bl, inc.meta.size - f.index * bl)
        if len(f.data) != want:
            return []
        inc.lost = False
        inc.since = self._clock()
        bit = 0x80 >> (f.index % 8)
        if not inc.have[f.index // 8] & bit:
            try:
                self._store.put(inc.key, f.index, bytes(f.data))
            except (StoreError, OSError):
                self._in = None
                return [
                    Send(link.build_cancel(inc.xid, Direction.INCOMING)),
                    self._in_progress(inc, "failed", Reason.BAD_FRAME),
                ]
            have = bytearray(inc.have)
            have[f.index // 8] |= bit
            inc.have = bytes(have)
        effects: list[Effect] = [Send(link.build_rx_ack(inc.xid, f.index))]
        if have_bits(inc.have, inc.total) == inc.total:
            return effects + self._complete(inc)
        effects.append(self._in_progress(inc, "in_progress"))
        return effects

    def _complete(self, inc: _In) -> list[Effect]:
        self._in = None
        try:
            object_id = self._store.finish(inc.key)
        except (StoreError, OSError):
            object_id = None
            wrong = False
        else:
            wrong = object_id is None
        if object_id is None:
            reason = Reason.DIGEST_WRONG if wrong else Reason.BAD_FRAME
            done = [Send(link.build_rx_done(inc.xid, digest_ok=False))] if wrong else []
            return [*done, self._in_progress(inc, "failed", reason)]
        effects: list[Effect] = [Send(link.build_rx_done(inc.xid, digest_ok=True))]
        if inc.key not in self._finished:
            self._finished.add(inc.key)
            effects.append(Stored(object_id, inc.key, inc.meta))
        inc.have = _full_map(inc.total)
        effects.append(self._in_progress(inc, "done"))
        return effects

    def _on_rx_state(self, f: link.RxState) -> list[Effect]:
        inc = self._in
        if inc is None or inc.xid != f.xid:
            return []
        inc.since = self._clock()
        inc.lost = False
        if f.state == State.DONE:  # only our own finish ends an incoming transfer
            return []
        if f.state in _TERMINAL:
            self._in = None  # the parts stay: the sender can offer the object again
        return [self._in_progress(inc, _STATE_TEXT[f.state], f.reason)]

    # ------------------------------------------------------------ node
    def _on_state(self, f: link.State_) -> list[Effect]:
        effects: list[Effect] = []
        if 1 <= f.block_length <= link.MAX_BLOCK:
            self._block_length = f.block_length
        out, inc = self._out, self._in
        if f.listen_mode != link.ListenMode.MC5:
            if out is not None:
                effects += self._fail_out(out, Reason.NOT_LISTENING_MC5)
            if inc is not None:
                self._in = None
                effects.append(self._in_progress(inc, "failed", Reason.NOT_LISTENING_MC5))
            return effects
        now = self._clock()
        if out is not None and out.lost:
            out.lost = False
            out.announced_lost = False
            out.since = now
            if f.tx_xid == out.xid:
                out.accepted, out.busy_since = True, None
                effects.append(self._out_progress(out, "in_progress" if out.reacted else "waiting"))
            else:  # the node forgot it: start again from TX_START
                out.reacted, out.tries, out.busy_since = False, 0, None
                effects += [Send(self._tx_start_frame(out)), self._out_progress(out, "waiting")]
        if inc is not None and inc.lost:
            inc.lost = False
            inc.since = now
            if f.rx_xid != inc.xid:
                self._in = None
                effects.append(self._in_progress(inc, "failed", Reason.TIMEOUT))
        return effects

    def _on_error(self, f: link.ErrorFrame) -> list[Effect]:
        out, inc = self._out, self._in
        if (
            out is not None
            and f.reference == out.xid
            and f.operation
            in (
                link.Op.TX_START,
                link.Op.TX_DATA,
            )
        ):
            if f.operation == link.Op.TX_DATA and f.reason == Reason.BAD_FRAME:
                return []  # asked twice, answered twice: the transfer goes on, TX_STATE ends it
            if f.operation == link.Op.TX_START and f.reason == Reason.OTHER_TRANSFER_RUNNING:
                return self._on_busy(out)
            return self._fail_out(out, f.reason)
        rx_ops = (link.Op.RX_ACK, link.Op.RX_DONE, link.Op.RX_HAVE)
        if inc is not None and f.reference == inc.xid and f.operation in rx_ops:
            self._in = None
            return [self._in_progress(inc, "failed", f.reason)]
        return []

    def _on_busy(self, out: _Out) -> list[Effect]:
        """ERROR 2 for TX_START: the node is busy, the same frame goes again (see `tick`)."""
        if out.accepted or out.busy_since is not None:
            return []  # late (after our resent TX_START) or a repeat: nothing new
        out.busy_since = out.since = self._clock()
        out.tries = 0
        return [self._out_progress(out, "waiting", Reason.OTHER_TRANSFER_RUNNING)]

    def _drop_blocked(self) -> list[Effect]:
        inc = self._in
        if inc is None or not self._is_blocked(inc.key[0]):
            return []
        self._in = None
        self._store.drop(inc.key)
        return [
            Send(link.build_cancel(inc.xid, Direction.INCOMING)),
            self._in_progress(inc, "cancelled", Reason.STOPPED_BY_USER),
        ]

    def on_frame(self, frame: link.NodeFrame) -> list[Effect]:
        handler = {
            link.TxNeed: self._on_tx_need,
            link.TxState: self._on_tx_state,
            link.RxOffer: self._on_rx_offer,
            link.RxData: self._on_rx_data,
            link.RxState: self._on_rx_state,
            link.State_: self._on_state,
            link.ErrorFrame: self._on_error,
        }.get(type(frame))
        effects = self._drop_blocked()
        if handler is not None:
            effects += handler(frame)  # type: ignore[operator]  # keyed by type
        return effects

    def node_lost(self) -> None:
        """The link is down: keep everything, stop the timers until the node says STATE."""
        if self._out is not None:
            self._out.lost = True
        if self._in is not None:
            self._in.lost = True

    def tick(self) -> list[Effect]:
        effects: list[Effect] = self._drop_blocked()
        out, inc = self._out, self._in
        if out is not None:
            if out.busy_since is not None and not out.lost:
                effects += self._retry_busy(out)
            elif out.lost:
                if not out.announced_lost:
                    out.announced_lost = True
                    effects.append(self._out_progress(out, "waiting"))
            else:
                limit = OUT_IDLE_TIMEOUT if out.reacted else OUT_FIRST_TIMEOUT
                if self._idle(out) >= limit:
                    effects += self._retry_out(out)
        if inc is not None and not inc.lost and self._idle(inc) >= IN_IDLE_TIMEOUT:
            self._in = None
            effects.append(self._in_progress(inc, "failed", Reason.TIMEOUT))
        return effects

    def _retry_busy(self, out: _Out) -> list[Effect]:
        now = self._clock()
        out.busy_since = min(out.busy_since or now, now)
        if now - out.busy_since >= BUSY_MAX_S:
            self._out = None
            return [self._out_progress(out, "failed", Reason.OTHER_TRANSFER_RUNNING)]
        if self._idle(out) >= BUSY_RETRY_S:
            out.since = now
            return [Send(self._tx_start_frame(out))]
        return []

    def _retry_out(self, out: _Out) -> list[Effect]:
        if out.tries >= OUT_RETRIES:
            self._out = None
            return [
                Send(link.build_cancel(out.xid, Direction.OUTGOING)),
                self._out_progress(out, "failed", Reason.TIMEOUT),
            ]
        out.tries += 1
        out.reacted = False
        out.since = self._clock()
        return [Send(self._tx_start_frame(out))]

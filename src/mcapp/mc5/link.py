"""Codec for the 0x4D link between the app and a MeshCom node (contract: docs/mc5-app-api.md).

App to node frame: length (whole frame), 0x4D, operation 0x01..0x7F, fields.
Node to app frame: 0x4D, length (whole frame), operation 0x81..0xFF, fields.
Integers are little endian. Pure functions, no I/O, no logging: texts, names and
proof bodies are untrusted and never leave this module except in the returned objects.

Builders raise ValueError for a value the contract forbids. `parse_node_frame` returns
None for a frame that is not 0x4D or has an operation this version does not know, and
raises NodeFrameError (a ValueError) for a damaged frame. Bytes after the given length
and extra fields at the end of a frame are ignored.
"""

from __future__ import annotations

import enum
import struct
import unicodedata
from dataclasses import dataclass
from typing import TypeVar

LINK_TYPE = 0x4D
MAX_FRAME = 244
MAX_BLOCK = 180
MAX_NAME_BYTES = 40
MAX_TEXT = 2400
LIMIT_IMAGE = 25_000
LIMIT_FILE = 25_000
LIMIT_VOICE = 9_000
HAVE_MAP_BYTES = 32
KEY_BODY_BYTES = 101
PROOF_BODY_MIN = 73 + 12
PROOF_BODY_MAX = 73 + 12 * 10
DIGEST_BYTES = 8
U16_MAX = 0xFFFF
INDEX_MAX = 254
STR8_MAX = 255
HEADER = 3
_E = TypeVar("_E", bound=enum.IntEnum)


class Kind(enum.IntEnum):
    IMAGE = 1
    VOICE = 2
    FILE = 3


class Format(enum.IntEnum):
    OTHER = 0
    JPEG = 1
    WEBP = 2
    AVIF = 3
    PNG = 4
    CODEC2_1200 = 16
    CODEC2_700C = 17
    OPUS = 18


class State(enum.IntEnum):
    ACCEPTED = 1
    IN_PROGRESS = 2
    DONE = 3
    REFUSED = 4
    CANCELLED = 5
    FAILED = 6


class Reason(enum.IntEnum):
    NONE = 0
    NO_APP_AT_RECEIVER = 1
    OTHER_TRANSFER_RUNNING = 2
    TOO_BIG = 3
    SENDER_BLOCKED = 4
    DIGEST_WRONG = 5
    TIMEOUT = 6
    STOPPED_BY_USER = 7
    NO_WAY_FOUND = 8
    NOT_LISTENING_MC5 = 9
    BAD_FRAME = 10
    UNKNOWN_TRANSFER = 11
    TOO_OFTEN = 12


class Feature(enum.IntFlag):
    EMCOM_PRIORITY = 1 << 0
    EMCOM_PROOF_KEY = 1 << 1
    IMAGE = 1 << 2
    VOICE = 1 << 3
    FILE = 1 << 4


class Priority(enum.IntEnum):
    NORMAL = 0
    EMCOM = 1
    EMCOM_URGENT = 2


class Direction(enum.IntEnum):
    OUTGOING = 0
    INCOMING = 1


class ListenMode(enum.IntEnum):
    MC4 = 4
    MC5 = 5


class Op(enum.IntEnum):
    QUERY = 0x01
    SEND_TEXT = 0x02
    TX_START = 0x03
    TX_DATA = 0x04
    CANCEL = 0x05
    RX_ACK = 0x06
    RX_DONE = 0x07
    PROOF_TX = 0x08
    KEY_TX = 0x09
    RX_HAVE = 0x0A
    STATE = 0x81
    SENT = 0x82
    TX_NEED = 0x83
    TX_STATE = 0x84
    RX_OFFER = 0x85
    RX_DATA = 0x86
    RX_STATE = 0x87
    PROOF_RX = 0x88
    KEY_RX = 0x89
    ERROR = 0x8A


class NodeFrameError(ValueError):
    """A node frame starts with 0x4D and a known operation but is damaged."""


# ---------------------------------------------------------------- app to node


def _u16(value: int, what: str) -> bytes:
    if not 0 <= value <= U16_MAX:
        raise ValueError(f"{what} out of range")
    return struct.pack("<H", value)


def _xid(value: int) -> bytes:
    if not 1 <= value <= U16_MAX:
        raise ValueError("transfer number must be 1..65535")
    return struct.pack("<H", value)


def _index(value: int) -> bytes:
    if not 0 <= value <= INDEX_MAX:
        raise ValueError("block index must be 0..254")
    return bytes([value])


def _str8(value: bytes, what: str) -> bytes:
    if len(value) > STR8_MAX:
        raise ValueError(f"{what} too long")
    return bytes([len(value)]) + value


def _frame(op: Op, body: bytes) -> bytes:
    total = len(body) + HEADER
    if total > MAX_FRAME:
        raise ValueError("frame longer than 244 bytes")
    return bytes([total, LINK_TYPE, int(op)]) + body


def _check_name(name: str) -> bytes:
    raw = name.encode("utf-8")
    if len(raw) > MAX_NAME_BYTES:
        raise ValueError("name longer than 40 bytes")
    if "/" in name or "\\" in name or any(unicodedata.category(c) == "Cc" for c in name):
        raise ValueError("name has a slash, backslash or control character")
    return raw


def _check_dest_callsign(dest: str) -> bytes:
    raw = dest.encode("utf-8")
    if not raw or dest == "*" or raw.isdigit() or any(c <= " " or c == "\x7f" for c in dest):
        raise ValueError("a transfer goes to one callsign only")
    return raw


@dataclass(frozen=True, slots=True)
class SendTextPart:
    """One SEND_TEXT frame; the text of a part may end inside a character."""

    reference: int
    priority: Priority
    dest: bytes
    more: bool
    data: bytes
    number: int  # of the piece, from 0

    def encode(self) -> bytes:
        if not self.dest:
            raise ValueError("destination is empty")
        if self.more and not self.data:
            raise ValueError("more = 1 needs text")
        body = (
            _u16(self.reference, "reference")
            + bytes([int(Priority(self.priority))])
            + _str8(self.dest, "destination")
            + bytes([self.number << 1 | self.more])
            + self.data
        )
        return _frame(Op.SEND_TEXT, body)


@dataclass(frozen=True, slots=True)
class TxStart:
    xid: int
    kind: Kind
    format: Format
    size: int
    digest: bytes
    dest: str
    name: str

    def encode(self) -> bytes:
        limit = {Kind.IMAGE: LIMIT_IMAGE, Kind.VOICE: LIMIT_VOICE, Kind.FILE: LIMIT_FILE}[
            Kind(self.kind)
        ]
        if not 1 <= self.size <= limit:
            raise ValueError("size out of range for this kind")
        if len(self.digest) != DIGEST_BYTES:
            raise ValueError("digest must be 8 bytes")
        body = (
            _xid(self.xid)
            + bytes([int(self.kind), int(Format(self.format))])
            + struct.pack("<I", self.size)
            + self.digest
            + _str8(_check_dest_callsign(self.dest), "destination")
            + _str8(_check_name(self.name), "name")
        )
        return _frame(Op.TX_START, body)


def build_query() -> bytes:
    return _frame(Op.QUERY, b"")


def build_send_text(
    reference: int,
    priority: int,
    dest: str,
    text: str | bytes,
    *,
    max_text: int = MAX_TEXT,
) -> list[bytes]:
    """Return one or more SEND_TEXT frames; the parts joined give the text byte for byte."""
    raw = text.encode("utf-8") if isinstance(text, str) else bytes(text)
    if len(raw) > max_text:
        raise ValueError("text longer than the node accepts")
    dest_raw = dest.encode("utf-8")
    prio = Priority(priority)
    room = MAX_FRAME - (3 + 2 + 1 + 1 + len(dest_raw) + 1)
    if not dest_raw or room < 1:
        raise ValueError("destination empty or too long")
    chunks = [raw[i : i + room] for i in range(0, len(raw), room)] or [b""]
    last = len(chunks) - 1
    return [
        SendTextPart(reference, prio, dest_raw, i < last, c, i).encode()
        for i, c in enumerate(chunks)
    ]


def build_tx_start(  # noqa: PLR0913  # one keyword per field of the frame
    xid: int, *, kind: int, fmt: int, size: int, digest: bytes, dest: str, name: str
) -> bytes:
    return TxStart(xid, Kind(kind), Format(fmt), size, digest, dest, name).encode()


def build_tx_data(xid: int, index: int, data: bytes, *, block_length: int = MAX_BLOCK) -> bytes:
    if not 1 <= len(data) <= min(block_length, MAX_BLOCK):
        raise ValueError("block must have 1 to 180 bytes")
    return _frame(Op.TX_DATA, _xid(xid) + _index(index) + data)


def build_cancel(xid: int, direction: int) -> bytes:
    return _frame(Op.CANCEL, _xid(xid) + bytes([int(Direction(direction))]))


def build_rx_ack(xid: int, index: int) -> bytes:
    return _frame(Op.RX_ACK, _xid(xid) + _index(index))


def build_rx_done(xid: int, *, digest_ok: bool) -> bytes:
    return _frame(Op.RX_DONE, _xid(xid) + bytes([0 if digest_ok else 1]))


def build_proof_tx(reference: int, body: bytes) -> bytes:
    if not PROOF_BODY_MIN <= len(body) <= PROOF_BODY_MAX:
        raise ValueError("proof body must have 85 to 193 bytes (1 to 10 messages)")
    return _frame(Op.PROOF_TX, _u16(reference, "reference") + body)


def build_key_tx(reference: int, body: bytes) -> bytes:
    if len(body) != KEY_BODY_BYTES:
        raise ValueError("key body must be 101 bytes")
    return _frame(Op.KEY_TX, _u16(reference, "reference") + body)


def build_rx_have(xid: int, have_map: bytes) -> bytes:
    if len(have_map) != HAVE_MAP_BYTES:
        raise ValueError("map must be 32 bytes")
    return _frame(Op.RX_HAVE, _xid(xid) + have_map)


# ---------------------------------------------------------------- node to app


@dataclass(frozen=True, slots=True)
class State_:
    """STATE (0x81), also sent unasked when the listen mode changes."""

    api_version: int
    listen_mode: ListenMode
    features: Feature
    block_length: int
    text_max: int
    image_limit: int
    voice_limit: int
    file_limit: int
    tx_xid: int
    rx_xid: int
    callsign: str


@dataclass(frozen=True, slots=True)
class Sent:
    reference: int
    result: int
    parts: int
    message_id: int


@dataclass(frozen=True, slots=True)
class TxNeed:
    xid: int
    index: int
    count: int


@dataclass(frozen=True, slots=True)
class TxState:
    xid: int
    state: State
    reason: int  # Reason, or a number this version does not know
    done: int
    total: int


@dataclass(frozen=True, slots=True)
class RxOffer:
    xid: int
    sender: str
    kind: Kind
    format: int  # Format, or a number this version does not know
    size: int
    block_length: int
    digest: bytes
    name: str


@dataclass(frozen=True, slots=True)
class RxData:
    xid: int
    index: int
    data: bytes


@dataclass(frozen=True, slots=True)
class RxState:
    xid: int
    state: State
    reason: int  # Reason, or a number this version does not know
    done: int
    total: int


@dataclass(frozen=True, slots=True)
class ProofRx:
    sender: str
    body: bytes


@dataclass(frozen=True, slots=True)
class KeyRx:
    sender: str
    body: bytes


@dataclass(frozen=True, slots=True)
class ErrorFrame:
    operation: int
    reference: int
    reason: int  # Reason, or a number this version does not know


NodeFrame = (
    State_ | Sent | TxNeed | TxState | RxOffer | RxData | RxState | ProofRx | KeyRx | ErrorFrame
)


class _Reader:
    """Bounds-checked cursor over the fields of one frame."""

    __slots__ = ("_buf", "_pos")

    def __init__(self, buf: bytes) -> None:
        self._buf = buf
        self._pos = 0

    def take(self, n: int) -> bytes:
        end = self._pos + n
        if n < 0 or end > len(self._buf):
            raise NodeFrameError("frame too short")
        chunk = self._buf[self._pos : end]
        self._pos = end
        return chunk

    def u8(self) -> int:
        return self.take(1)[0]

    def u16(self) -> int:
        return int(struct.unpack("<H", self.take(2))[0])

    def u32(self) -> int:
        return int(struct.unpack("<I", self.take(4))[0])

    def text(self) -> str:
        raw = self.take(self.u8())
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            raise NodeFrameError("text is not UTF-8") from None

    def rest(self) -> bytes:
        chunk = self._buf[self._pos :]
        self._pos = len(self._buf)
        return chunk


def _enum(cls: type[_E], value: int) -> _E:
    try:
        return cls(value)
    except ValueError:
        raise NodeFrameError(f"{cls.__name__} {value} unknown") from None


def _soft(cls: type[_E], value: int) -> int:
    """Reason and format may grow in later nodes: an unknown number is kept as it is."""
    try:
        return cls(value)
    except ValueError:
        return value


def _p_state(r: _Reader) -> NodeFrame:
    api = r.u8()
    mode = _enum(ListenMode, r.u8())
    features = Feature(r.u32())
    return State_(
        api, mode, features, r.u8(), r.u16(), r.u32(), r.u32(), r.u32(), r.u16(), r.u16(), r.text()
    )


def _p_sent(r: _Reader) -> NodeFrame:
    return Sent(r.u16(), r.u8(), r.u8(), r.u32())


def _p_tx_need(r: _Reader) -> NodeFrame:
    return TxNeed(r.u16(), r.u8(), r.u8())


def _p_tx_state(r: _Reader) -> NodeFrame:
    return TxState(r.u16(), _enum(State, r.u8()), _soft(Reason, r.u8()), r.u8(), r.u8())


def _p_rx_offer(r: _Reader) -> NodeFrame:
    xid, sender = r.u16(), r.text()
    kind, fmt = _enum(Kind, r.u8()), _soft(Format, r.u8())
    return RxOffer(xid, sender, kind, fmt, r.u32(), r.u8(), r.take(DIGEST_BYTES), r.text())


def _p_rx_data(r: _Reader) -> NodeFrame:
    return RxData(r.u16(), r.u8(), r.rest())


def _p_rx_state(r: _Reader) -> NodeFrame:
    return RxState(r.u16(), _enum(State, r.u8()), _soft(Reason, r.u8()), r.u8(), r.u8())


def _p_proof_rx(r: _Reader) -> NodeFrame:
    return ProofRx(r.text(), r.rest())


def _p_key_rx(r: _Reader) -> NodeFrame:
    return KeyRx(r.text(), r.rest())


def _p_error(r: _Reader) -> NodeFrame:
    return ErrorFrame(r.u8(), r.u16(), _soft(Reason, r.u8()))


_PARSERS = {
    Op.STATE: _p_state,
    Op.SENT: _p_sent,
    Op.TX_NEED: _p_tx_need,
    Op.TX_STATE: _p_tx_state,
    Op.RX_OFFER: _p_rx_offer,
    Op.RX_DATA: _p_rx_data,
    Op.RX_STATE: _p_rx_state,
    Op.PROOF_RX: _p_proof_rx,
    Op.KEY_RX: _p_key_rx,
    Op.ERROR: _p_error,
}


def parse_node_frame(data: bytes) -> NodeFrame | None:
    """Parse one node to app frame.

    None: not a 0x4D frame, or an operation this version does not know.
    NodeFrameError: a 0x4D frame that is shorter than it says or has a bad field.
    """
    if not data or data[0] != LINK_TYPE:
        return None
    if len(data) < HEADER or data[1] < HEADER or data[1] > len(data):
        raise NodeFrameError("bad frame length")
    try:
        op = Op(data[2])
    except ValueError:
        return None
    parser = _PARSERS.get(op)
    if parser is None:
        return None
    return parser(_Reader(bytes(data[3 : data[1]])))

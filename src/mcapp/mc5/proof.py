"""EMCOM signature: Ed25519 proofs for messages and key bodies (docs/mc5-app-api.md).

Reference implementation: other app authors copy the behaviour, so the layout is spelled out.
Pure functions plus one small in-memory class (`ProofBook`). No files, no logging: keys, texts and
bodies are untrusted or secret and never leave this module except in the returned objects.

Byte layout (all integers big endian, `0` is one zero byte, `|` joins bytes, strings are UTF-8):

    masked id    = id AND 0xFFFFF3FF                     (bits 10 and 11 are dropped)
    key number   = SHA-256(public key)[:4]
    fingerprint  = SHA-256(public key)[:8] as hex, 4 groups of 4 digits ("d75a 9801 82b1 0ab7")
    hash input   = "MC5E1" | 0 | call | 0 | u32 masked id | u8 priority | destination | 0 | text
    message hash = SHA-256(hash input)[:8]
    proof body   = key number | u32 UTC | u8 count (1..10) | count x (u32 masked id | 8 bytes hash)
                   | 64 bytes signature      (ONE signature at the end; 73 + 12 * count bytes)
    proof signed = "MC5P1" | 0 | call | 0 | key number | u32 UTC | u8 count | count x (id | hash)
                   (the proof body without its last 64 bytes, "MC5P1" | 0 | call | 0 in front)
    key body     = u8 flags (bit 0 revoked) | u32 created | 32 bytes public key
                   | 64 bytes signature                                        (101 bytes)
    key signed   = "MC5K1" | 0 | call | 0 | u8 flags | u32 created | public key
                   (signed by the key itself: the self-signature)

`call` is the sender with SSID as written (`DK5EN-1`); `DK5EN` and `DK5EN-1` are different senders
and nothing here changes the case. Every malformed input raises `ProofError` (a ValueError), nothing
else. A signature that does not verify is not malformed input: verify functions return False.

Storing the private key is not done here. The 32 bytes from `export_private_key` are the whole
secret: the caller must write them to a file with mode 600 (owner read/write only), never log them.
"""

from __future__ import annotations

import enum
import hashlib
import struct
from collections import OrderedDict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from time import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

ID_MASK = 0xFFFFF3FF
MAX_MESSAGES_PER_PROOF = 10
KEY_NUMBER_BYTES = 4
HASH_BYTES = 8
SIGNATURE_BYTES = 64
PUBLIC_KEY_BYTES = 32
SEED_BYTES = 32
KEY_BODY_BYTES = 1 + 4 + PUBLIC_KEY_BYTES + SIGNATURE_BYTES
ITEM_BYTES = 4 + HASH_BYTES
PROOF_HEAD_BYTES = KEY_NUMBER_BYTES + 4 + 1
MAX_CALL_BYTES = 40
FLAG_REVOKED = 0x01
WINDOW_SECONDS = 30 * 60
MAX_PROOFS = 100
MAX_UNKNOWN_PER_CALL = 10  # proofs without a known key: junk must not push out the good ones
MAX_MESSAGES = 500
_U32_MAX = 0xFFFFFFFF
_TAG_MESSAGE = b"MC5E1"
_TAG_PROOF = b"MC5P1"
_TAG_KEY = b"MC5K1"


class ProofError(ValueError):
    """Malformed input: wrong type, wrong length, value out of range, text that is not UTF-8."""


@dataclass(frozen=True)
class KeyPair:
    """An Ed25519 key pair. `seed` is the secret: never log it, store it with mode 600."""

    seed: bytes = field(repr=False)
    public_key: bytes


@dataclass(frozen=True)
class ProofItem:
    """One signed message in a proof: the masked id and the 8 byte message hash."""

    msg_id: int
    message_hash: bytes


@dataclass(frozen=True)
class Proof:
    """A parsed proof body. `signature` is checked by `verify_proof`, not by the parser."""

    key_number: bytes
    utc: int
    items: tuple[ProofItem, ...]
    signature: bytes


@dataclass(frozen=True)
class KeyBody:
    """A parsed key body. `signature` is checked by `verify_key_body`, not by the parser."""

    flags: int
    created: int
    public_key: bytes
    signature: bytes

    @property
    def revoked(self) -> bool:
        return bool(self.flags & FLAG_REVOKED)


# --- input checks ------------------------------------------------------------------------------


def _need_bytes(value: object, size: int | None, what: str) -> bytes:
    if not isinstance(value, (bytes, bytearray)):
        raise ProofError(f"{what} must be bytes")
    data = bytes(value)
    if size is not None and len(data) != size:
        raise ProofError(f"{what} must be {size} bytes, got {len(data)}")
    return data


def _need_int(value: object, high: int, what: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= high:
        raise ProofError(f"{what} must be an integer from 0 to {high}")
    return value


def _utf8(value: object, what: str, *, no_nul: bool) -> bytes:
    if not isinstance(value, str):
        raise ProofError(f"{what} must be text")
    try:
        data = value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ProofError(f"{what} is not valid UTF-8 text") from exc
    if no_nul and b"\x00" in data:
        raise ProofError(f"{what} must not contain a zero byte")
    return data


def _call_bytes(call: object) -> bytes:
    data = _utf8(call, "callsign", no_nul=True)
    if not 1 <= len(data) <= MAX_CALL_BYTES:
        raise ProofError(f"callsign must be 1 to {MAX_CALL_BYTES} bytes")
    return data


def _u32(value: int) -> bytes:
    return struct.pack(">I", value)


def mask_id(msg_id: int) -> int:
    """Drop bits 10 and 11 of a message id (a repeated personal message changes them)."""
    return _need_int(msg_id, _U32_MAX, "message id") & ID_MASK


# --- keys --------------------------------------------------------------------------------------


def make_key_pair() -> KeyPair:
    """Make a new random Ed25519 key pair."""
    return import_private_key(Ed25519PrivateKey.generate().private_bytes_raw())


def export_private_key(pair: KeyPair) -> bytes:
    """The 32 secret bytes (RFC 8032 seed). Store with mode 600, never log."""
    return pair.seed


def import_private_key(seed: bytes) -> KeyPair:
    """Rebuild a key pair from the 32 bytes of `export_private_key`."""
    data = _need_bytes(seed, SEED_BYTES, "private key")
    private = Ed25519PrivateKey.from_private_bytes(data)
    public = private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    return KeyPair(seed=data, public_key=public)


def key_number(public_key: bytes) -> bytes:
    """First 4 bytes of SHA-256(public key)."""
    return hashlib.sha256(_need_bytes(public_key, PUBLIC_KEY_BYTES, "public key")).digest()[
        :KEY_NUMBER_BYTES
    ]


def fingerprint(public_key: bytes) -> str:
    """First 8 bytes of SHA-256(public key) as 4 groups of 4 lowercase hex digits."""
    digest = (
        hashlib.sha256(_need_bytes(public_key, PUBLIC_KEY_BYTES, "public key")).digest()[:8].hex()
    )
    return " ".join(digest[i : i + 4] for i in range(0, 16, 4))


def _sign(pair: KeyPair, data: bytes) -> bytes:
    return Ed25519PrivateKey.from_private_bytes(pair.seed).sign(data)


def _check(public_key: bytes, signature: bytes, data: bytes) -> bool:
    try:
        Ed25519PublicKey.from_public_bytes(public_key).verify(signature, data)
    except (InvalidSignature, ValueError):
        return False
    return True


# --- messages ----------------------------------------------------------------------------------


def message_hash_input(call: str, msg_id: int, priority: int, destination: str, text: str) -> bytes:
    """The exact bytes hashed for a message (text without marker, part number, ACK request)."""
    return b"".join(
        (
            _TAG_MESSAGE,
            b"\x00",
            _call_bytes(call),
            b"\x00",
            _u32(mask_id(msg_id)),
            bytes([_need_int(priority, 255, "priority")]),
            _utf8(destination, "destination", no_nul=True),
            b"\x00",
            _utf8(text, "text", no_nul=False),
        )
    )


def message_hash(call: str, msg_id: int, priority: int, destination: str, text: str) -> bytes:
    """The 8 byte message hash."""
    return hashlib.sha256(message_hash_input(call, msg_id, priority, destination, text)).digest()[
        :HASH_BYTES
    ]


# --- proofs ------------------------------------------------------------------------------------


def _items_bytes(items: Sequence[ProofItem]) -> bytes:
    if not 1 <= len(items) <= MAX_MESSAGES_PER_PROOF:
        raise ProofError(f"a proof covers 1 to {MAX_MESSAGES_PER_PROOF} messages")
    parts = []
    for item in items:
        parts.append(_u32(_need_int(item.msg_id, _U32_MAX, "message id") & ID_MASK))
        parts.append(_need_bytes(item.message_hash, HASH_BYTES, "message hash"))
    return b"".join(parts)


def proof_signed_bytes(call: str, number: bytes, utc: int, items: Sequence[ProofItem]) -> bytes:
    """The exact bytes a proof signature covers."""
    packed = _items_bytes(items)
    return b"".join(
        (
            _TAG_PROOF,
            b"\x00",
            _call_bytes(call),
            b"\x00",
            _need_bytes(number, KEY_NUMBER_BYTES, "key number"),
            _u32(_need_int(utc, _U32_MAX, "time")),
            bytes([len(items)]),
            packed,
        )
    )


def build_proof_body(pair: KeyPair, call: str, utc: int, items: Sequence[ProofItem]) -> bytes:
    """Sign `items` (1 to 10) as `call` at time `utc` and return the proof body."""
    number = key_number(pair.public_key)
    signature = _sign(pair, proof_signed_bytes(call, number, utc, items))
    return b"".join((number, _u32(utc), bytes([len(items)]), _items_bytes(items), signature))


def parse_proof_body(body: bytes) -> Proof:
    """Split a proof body. The length must be exact and ids masked; the signature is not checked."""
    data = _need_bytes(body, None, "proof body")
    if len(data) < PROOF_HEAD_BYTES + ITEM_BYTES + SIGNATURE_BYTES:
        raise ProofError("proof body too short")
    count = data[8]
    if not 1 <= count <= MAX_MESSAGES_PER_PROOF:
        raise ProofError("proof count out of range")
    if len(data) != PROOF_HEAD_BYTES + ITEM_BYTES * count + SIGNATURE_BYTES:
        raise ProofError("proof body length does not match its count")
    items = []
    for i in range(count):
        at = PROOF_HEAD_BYTES + ITEM_BYTES * i
        (msg_id,) = struct.unpack(">I", data[at : at + 4])
        if msg_id & ~ID_MASK:
            raise ProofError("message id in a proof must have bits 10 and 11 cleared")
        items.append(ProofItem(msg_id, data[at + 4 : at + ITEM_BYTES]))
    (utc,) = struct.unpack(">I", data[4:8])
    return Proof(data[:4], utc, tuple(items), data[-SIGNATURE_BYTES:])


def verify_proof(call: str, proof: Proof, public_key: bytes) -> bool:
    """True iff `proof` was signed as `call` by `public_key` (the key number must match too)."""
    if key_number(public_key) != proof.key_number:
        return False
    return _check(
        public_key,
        proof.signature,
        proof_signed_bytes(call, proof.key_number, proof.utc, proof.items),
    )


# --- key bodies --------------------------------------------------------------------------------


def key_signed_bytes(call: str, flags: int, created: int, public_key: bytes) -> bytes:
    """The exact bytes a key self-signature covers."""
    return b"".join(
        (
            _TAG_KEY,
            b"\x00",
            _call_bytes(call),
            b"\x00",
            bytes([_need_int(flags, 255, "flags")]),
            _u32(_need_int(created, _U32_MAX, "created time")),
            _need_bytes(public_key, PUBLIC_KEY_BYTES, "public key"),
        )
    )


def build_key_body(pair: KeyPair, call: str, created: int, *, revoked: bool = False) -> bytes:
    """The self-signed key body (101 bytes) for `call`; `revoked=True` withdraws the key."""
    flags = FLAG_REVOKED if revoked else 0
    signature = _sign(pair, key_signed_bytes(call, flags, created, pair.public_key))
    return bytes([flags]) + _u32(created) + pair.public_key + signature


def parse_key_body(body: bytes) -> KeyBody:
    """Split a key body (exactly 101 bytes); the self-signature is not checked here."""
    data = _need_bytes(body, KEY_BODY_BYTES, "key body")
    (created,) = struct.unpack(">I", data[1:5])
    return KeyBody(data[0], created, data[5:37], data[37:])


_P = 2**255 - 19
_Y8 = int.from_bytes(
    bytes.fromhex("26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc05"), "little"
)
# y of the 8 points of small order, whatever the sign bit and whether or not the number is reduced
_SMALL_ORDER_Y = frozenset({0, 1, _P - 1, _Y8, _P - _Y8})


def is_weak_key(public_key: bytes) -> bool:
    """A point of small order. Anyone can write a signature such a key accepts for any message."""
    y = int.from_bytes(public_key, "little") & (2**255 - 1)
    return y % _P in _SMALL_ORDER_Y


def verify_key_body(call: str, key: KeyBody) -> bool:
    """True iff the key signed its own flags, creation time and public key as `call`."""
    return not is_weak_key(key.public_key) and _check(
        key.public_key,
        key.signature,
        key_signed_bytes(call, key.flags, key.created, key.public_key),
    )


# --- the book ----------------------------------------------------------------------------------


class State(enum.Enum):
    """What the app shows for a message."""

    NOT_SIGNED = "not signed"
    SIGNED_UNKNOWN = "signed, unknown"
    CONFIRMED = "confirmed"
    WRONG_KEY = "wrong key"
    OLD = "old"


# Best first: a valid proof of the confirmed key always wins, then the warning, then the rest.
_RANK = (State.CONFIRMED, State.WRONG_KEY, State.SIGNED_UNKNOWN, State.OLD, State.NOT_SIGNED)


@dataclass
class _Known:
    key: KeyBody
    revoked: bool


@dataclass
class _Held:
    call: str
    proof: Proof
    received: float
    old: bool


@dataclass
class _Msg:
    message_hash: bytes
    received: float


class ProofBook:
    """Recent messages, recent proofs and known keys. In memory only; nothing is persisted.

    Messages and proofs are kept 30 minutes from their arrival (at most 500 messages, at most 100
    proofs, the oldest go first). Keys stay. A proof and its message may arrive in either order: the
    state is worked out when asked. A proof whose key is not known yet is held unverified and counts
    as not signed until the key arrives. The app decides which key is confirmed (`confirm_key`)
    after the user compared the fingerprint; a second key for a callsign never takes over by itself.

    `clock` returns UTC seconds (default: the system clock); tests inject their own.
    """

    def __init__(self, clock: Callable[[], float] = time) -> None:
        self._clock = clock
        self._messages: OrderedDict[tuple[str, int], _Msg] = OrderedDict()
        self._proofs: OrderedDict[tuple[str, bytes], _Held] = OrderedDict()
        self._keys: dict[str, dict[bytes, _Known]] = {}
        self._confirmed: dict[str, bytes] = {}

    def _expire(self) -> float:
        now = self._clock()
        while (
            self._messages and now - next(iter(self._messages.values())).received > WINDOW_SECONDS
        ):
            self._messages.popitem(last=False)
        while self._proofs and now - next(iter(self._proofs.values())).received > WINDOW_SECONDS:
            self._proofs.popitem(last=False)
        return now

    # keys

    def add_key(self, call: str, body: bytes) -> bool:
        """Take a key body heard by radio or loaded from the app's own storage.

        False (and nothing kept) when the self-signature is wrong, or the key number collides with
        a different key of the same callsign. A revocation sticks: a later body without the flag
        does not undo it. Held proofs of this key that do not verify are dropped.
        """
        key = parse_key_body(body)
        if not verify_key_body(call, key):
            return False
        number = key_number(key.public_key)
        known = self._keys.setdefault(call, {})
        old = known.get(number)
        if old is not None and old.key.public_key != key.public_key:
            return False
        if old is None:
            known[number] = _Known(key, key.revoked)
        elif key.revoked:
            old.revoked = True
        for slot in [
            s
            for s, held in self._proofs.items()
            if s[0] == call and held.proof.key_number == number
        ]:
            if not self._verified(self._proofs[slot]):
                del self._proofs[slot]
        return True

    def confirm_key(self, call: str, number: bytes) -> None:
        """The user compared the fingerprint: this is now the confirmed key of `call`."""
        _call_bytes(call)
        if number not in self._keys.get(call, {}):
            raise ProofError("unknown key")
        self._confirmed[call] = number

    def unconfirm_key(self, call: str) -> None:
        """The user withdraws the confirmation of `call`."""
        self._confirmed.pop(call, None)

    def confirmed_key(self, call: str) -> bytes | None:
        """Key number of the confirmed key of `call`, if any (even a revoked one)."""
        return self._confirmed.get(call)

    def known_keys(self, call: str) -> list[bytes]:
        """Key numbers heard for `call`."""
        return list(self._keys.get(call, {}))

    # messages and proofs

    def add_message(
        self, call: str, msg_id: int, priority: int, destination: str, text: str
    ) -> bytes:
        """Remember a message (shown as not signed); returns its hash. Same call and id replace."""
        digest = message_hash(call, msg_id, priority, destination, text)
        now = self._expire()
        slot = (call, mask_id(msg_id))
        self._messages.pop(slot, None)
        self._messages[slot] = _Msg(digest, now)
        while len(self._messages) > MAX_MESSAGES:
            self._messages.popitem(last=False)
        return digest

    def add_proof(self, call: str, body: bytes) -> bool:
        """Take a proof from sender `call`. False when it is dropped: it does not verify against
        the known key, or it replays one already held. Held unverified while the key is unknown."""
        _call_bytes(call)
        proof = parse_proof_body(body)
        now = self._expire()
        slot = (call, proof.signature)
        if slot in self._proofs:
            return False
        held = _Held(call, proof, now, abs(now - proof.utc) > WINDOW_SECONDS)
        if proof.key_number in self._keys.get(call, {}) and not self._verified(held):
            return False
        self._proofs[slot] = held
        known = self._keys.get(call, {})
        unknown = [
            s for s, h in self._proofs.items() if s[0] == call and h.proof.key_number not in known
        ]
        for old_slot in unknown[:-MAX_UNKNOWN_PER_CALL]:
            del self._proofs[old_slot]
        while len(self._proofs) > MAX_PROOFS:
            self._proofs.popitem(last=False)
        return True

    def _verified(self, held: _Held) -> bool:
        known = self._keys.get(held.call, {}).get(held.proof.key_number)
        if known is None:
            return False
        return verify_proof(held.call, held.proof, known.key.public_key)

    def state(self, call: str, msg_id: int) -> State:
        """State of a message given to `add_message` (NOT_SIGNED if unknown or expired)."""
        _call_bytes(call)
        self._expire()
        msg = self._messages.get((call, mask_id(msg_id)))
        if msg is None:
            return State.NOT_SIGNED
        wanted = ProofItem(mask_id(msg_id), msg.message_hash)
        best = State.NOT_SIGNED
        for (sender, _), held in self._proofs.items():
            if sender != call or wanted not in held.proof.items or not self._verified(held):
                continue
            verdict = self._classify(held)
            if _RANK.index(verdict) < _RANK.index(best):
                best = verdict
        return best

    def _classify(self, held: _Held) -> State:
        number = held.proof.key_number
        if self._keys[held.call][number].revoked:
            return State.WRONG_KEY
        confirmed = self._confirmed.get(held.call)
        if (
            confirmed is not None
            and confirmed != number
            and not self._keys[held.call][confirmed].revoked
        ):
            return State.WRONG_KEY
        if held.old:
            return State.OLD
        return State.CONFIRMED if confirmed == number else State.SIGNED_UNKNOWN

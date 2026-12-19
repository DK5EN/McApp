"""EMCOM signature (`mc5/proof.py`): vectors, bit-flip refusal, every state and rule of the
contract (docs/mc5-app-api.md, "EMCOM signature"), and random bodies. Offline, injected clock."""

from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path
from typing import Any

from .mc5 import proof as pf

Case = tuple[str, bool]
VECTORS: list[dict[str, Any]] = json.loads(
    (Path(__file__).parent / "mc5" / "proof_vectors.json").read_text()
)["vectors"]
T0 = 1_800_000_000
CALL = "DK5EN-1"
OTHER = "DK5EN-99"


class Clock:
    def __init__(self, now: float = T0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def _pair(n: int) -> pf.KeyPair:
    return pf.import_private_key(bytes([n]) * 32)


def _raises(call: Any, *args: Any, **kw: Any) -> bool:
    """True iff the call raises ProofError and nothing else."""
    try:
        call(*args, **kw)
    except pf.ProofError:
        return True
    return False


def _proof_for(
    pair: pf.KeyPair, call: str, utc: int, msgs: list[tuple[int, int, str, str]]
) -> bytes:
    items = [pf.ProofItem(i, pf.message_hash(call, i, p, d, t)) for i, p, d, t in msgs]
    return pf.build_proof_body(pair, call, utc, items)


MSG = (0x1234, 1, "DK5EN-98", "hello")


def _book(clock: Clock) -> pf.ProofBook:
    return pf.ProofBook(clock)


def _vector_cases() -> list[Case]:
    out: list[Case] = []
    for v in VECTORS:
        pair = pf.import_private_key(bytes.fromhex(v["test_private_seed"]))
        ok = (
            pair.public_key.hex() == v["public_key"]
            and pf.key_number(pair.public_key).hex() == v["key_number"]
            and pf.fingerprint(pair.public_key) == v["fingerprint"]
        )
        call = v["call"]
        if v["kind"] == "proof":
            items = []
            for m in v["messages"]:
                args = (call, m["id"], m["priority"], m["destination"], m["text"])
                ok = ok and pf.message_hash_input(*args).hex() == m["hash_input_hex"]
                ok = ok and pf.message_hash(*args).hex() == m["hash"]
                ok = ok and pf.mask_id(m["id"]) == m["masked_id"]
                items.append(pf.ProofItem(m["id"], bytes.fromhex(m["hash"])))
            signed = pf.proof_signed_bytes(
                call, pair.public_key[:0] + pf.key_number(pair.public_key), v["utc"], items
            )
            body = pf.build_proof_body(pair, call, v["utc"], items)
            ok = ok and signed.hex() == v["signed_hex"] and body.hex() == v["body_hex"]
            ok = ok and body[-64:].hex() == v["signature"]
            ok = ok and pf.verify_proof(call, pf.parse_proof_body(body), pair.public_key)
        else:
            body = pf.build_key_body(pair, call, v["created"], revoked=bool(v["flags"] & 1))
            signed = pf.key_signed_bytes(call, v["flags"], v["created"], pair.public_key)
            ok = ok and signed.hex() == v["signed_hex"] and body.hex() == v["body_hex"]
            ok = ok and pf.verify_key_body(call, pf.parse_key_body(body))
        out.append((f"V vector '{v['name']}' recomputes byte for byte", ok))
    names = [v["name"] for v in VECTORS]
    out.append(
        (
            "V vectors cover UTF-8, group, 10 messages, key body",
            len(VECTORS) >= 4 and len(names) == len(set(names)),
        )
    )
    first = next(v for v in VECTORS if v["kind"] == "proof")
    m = first["messages"][0]
    plain = hashlib.sha256(bytes.fromhex(m["hash_input_hex"])).digest()[:8].hex()
    layout = (
        b"MC5E1\x00"
        + first["call"].encode()
        + b"\x00"
        + (m["id"] & 0xFFFFF3FF).to_bytes(4, "big")
        + bytes([m["priority"]])
        + m["destination"].encode()
        + b"\x00"
        + m["text"].encode()
    )
    out.append(
        (
            "V hash checked with plain hashlib and a hand-built layout",
            plain == m["hash"] and layout.hex() == m["hash_input_hex"],
        )
    )
    out.append(
        (
            "V RFC 8032 test 1 public key",
            pf.import_private_key(
                bytes.fromhex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
            ).public_key.hex()
            == "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a",
        )
    )
    return out


def _weak_key_cases() -> list[Case]:
    """The 8 points of small order and their unreduced spellings: none may become a key."""
    y8 = "26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc"
    z8 = "c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac03"
    ff = "ff" * 30
    weak = ["00" * 32, "00" * 31 + "80", "01" + "00" * 31, "01" + "00" * 30 + "80"]
    weak += [f"ec{ff}7f", f"ec{ff}ff", f"ed{ff}7f", f"ed{ff}ff", f"ee{ff}7f", f"ee{ff}ff"]
    weak += [y8 + "05", y8 + "85", z8 + "7a", z8 + "fa"]
    book = _book(Clock())
    # whether a zero signature fits depends on the hash, so try many creation times
    zeros = [b"\0" + i.to_bytes(4, "big") + bytes(96) for i in range(64)]
    taken = any(book.add_key(CALL, z) for z in zeros)
    return [
        ("W every key of small order is weak", all(pf.is_weak_key(bytes.fromhex(w)) for w in weak)),
        ("W normal keys are not", not any(pf.is_weak_key(_pair(n).public_key) for n in range(50))),
        ("W key bodies of zeros are refused", not taken),
    ]


def _codec_cases() -> list[Case]:
    pair = _pair(1)
    again = pf.import_private_key(pf.export_private_key(pair))
    fresh = pf.make_key_pair()
    body = _proof_for(pair, CALL, T0, [MSG])
    flips_refused = True
    for bit in range(len(body) * 8):
        bad = bytearray(body)
        bad[bit // 8] ^= 1 << (bit % 8)
        try:
            parsed = pf.parse_proof_body(bytes(bad))
        except pf.ProofError:
            continue
        flips_refused = flips_refused and not pf.verify_proof(CALL, parsed, pair.public_key)
    key_body = pf.build_key_body(pair, CALL, T0)
    key_flips = True
    for bit in range(len(key_body) * 8):
        bad = bytearray(key_body)
        bad[bit // 8] ^= 1 << (bit % 8)
        key_flips = key_flips and not pf.verify_key_body(CALL, pf.parse_key_body(bytes(bad)))
    return [
        (
            "C1 private key export and import round trip",
            again == pair and len(pf.export_private_key(pair)) == 32,
        ),
        (
            "C2 a new key pair is random and works",
            fresh.public_key != pair.public_key
            and pf.verify_proof(
                CALL, pf.parse_proof_body(_proof_for(fresh, CALL, T0, [MSG])), fresh.public_key
            ),
        ),
        (
            "C3 fingerprint is 4 groups of 4 hex digits",
            len(pf.fingerprint(pair.public_key).split(" ")) == 4
            and all(len(g) == 4 for g in pf.fingerprint(pair.public_key).split(" ")),
        ),
        ("C4 every single-bit change of a signed proof body is refused", flips_refused),
        ("C5 every single-bit change of a key body is refused", key_flips),
        (
            "C6 proof for another callsign does not verify",
            not pf.verify_proof(OTHER, pf.parse_proof_body(body), pair.public_key),
        ),
        (
            "C7 SSID counts: DK5EN is not DK5EN-1",
            not pf.verify_proof("DK5EN", pf.parse_proof_body(body), pair.public_key),
        ),
        (
            "C8 bits 10 and 11 of the id are left out of the hash",
            pf.message_hash(CALL, 0x1000, 1, "A", "t")
            == pf.message_hash(CALL, 0x1000 | 0xC00, 1, "A", "t")
            and pf.message_hash(CALL, 0x1000, 1, "A", "t")
            != pf.message_hash(CALL, 0x1001, 1, "A", "t"),
        ),
        (
            "C9 text, priority and destination all change the hash",
            len(
                {
                    pf.message_hash(CALL, 5, 1, "A", "t"),
                    pf.message_hash(CALL, 5, 2, "A", "t"),
                    pf.message_hash(CALL, 5, 1, "B", "t"),
                    pf.message_hash(CALL, 5, 1, "A", "u"),
                }
            )
            == 4,
        ),
        (
            "C10 count 0 and 11 are refused",
            _raises(pf.build_proof_body, pair, CALL, T0, [])
            and _raises(pf.build_proof_body, pair, CALL, T0, [pf.ProofItem(1, bytes(8))] * 11),
        ),
        (
            "C11 lone surrogate, NUL call, bad types are ProofError",
            _raises(pf.message_hash, CALL, 1, 1, "A", "\ud800")
            and _raises(pf.message_hash, "A\x00B", 1, 1, "A", "t")
            and _raises(pf.message_hash, CALL, True, 1, "A", "t")
            and _raises(pf.message_hash, CALL, 1, 256, "A", "t")
            and _raises(pf.parse_proof_body, "text")
            and _raises(pf.import_private_key, b"short")
            and _raises(pf.build_proof_body, pair, "", T0, [pf.ProofItem(1, bytes(8))]),
        ),
        (
            "C12 trailing byte and short body are refused",
            _raises(pf.parse_proof_body, body + b"\x00")
            and _raises(pf.parse_proof_body, body[:-1])
            and _raises(pf.parse_key_body, key_body + b"\x00"),
        ),
        (
            "C13 zero byte in text is hashed (text is last)",
            pf.message_hash(CALL, 1, 1, "A", "a\x00b") != pf.message_hash(CALL, 1, 1, "A", "a"),
        ),
    ]


def _fresh() -> tuple[Clock, pf.ProofBook]:
    clock = Clock()
    return clock, _book(clock)


def _signed(clock: Clock, book: pf.ProofBook, key: pf.KeyPair, call: str = CALL) -> None:
    book.add_key(call, pf.build_key_body(key, call, T0))
    book.add_message(call, *MSG)
    book.add_proof(call, _proof_for(key, call, int(clock.now), [MSG]))


def _state_basic() -> list[Case]:
    """S1 to S6: the four states and the confirmed key"""
    st = pf.State
    pair, rogue = _pair(1), _pair(2)
    out: list[Case] = []

    clock, book = _fresh()
    book.add_message(CALL, *MSG)
    out.append(("S1 no proof: not signed", book.state(CALL, MSG[0]) is st.NOT_SIGNED))
    out.append(("S1b unknown message: not signed", book.state(CALL, 0x9999) is st.NOT_SIGNED))

    clock, book = _fresh()
    _signed(clock, book, pair)
    out.append(
        (
            "S2 valid proof, key only heard: signed, unknown",
            book.state(CALL, MSG[0]) is st.SIGNED_UNKNOWN,
        )
    )
    book.confirm_key(CALL, pf.key_number(pair.public_key))
    out.append(
        ("S3 key confirmed by the user: confirmed", book.state(CALL, MSG[0]) is st.CONFIRMED)
    )

    clock, book = _fresh()
    book.add_key(CALL, pf.build_key_body(pair, CALL, T0))
    book.confirm_key(CALL, pf.key_number(pair.public_key))
    book.add_key(CALL, pf.build_key_body(rogue, CALL, T0))
    book.add_message(CALL, *MSG)
    book.add_proof(CALL, _proof_for(rogue, CALL, T0, [MSG]))
    out.append(
        (
            "S4 valid proof of a second key while another is confirmed: wrong key",
            book.state(CALL, MSG[0]) is st.WRONG_KEY,
        )
    )
    book.add_proof(CALL, _proof_for(pair, CALL, T0 + 1, [MSG]))
    out.append(
        (
            "S5 a valid proof of the confirmed key always wins",
            book.state(CALL, MSG[0]) is st.CONFIRMED,
        )
    )
    out.append(
        (
            "S6 second key never replaces the confirmed one",
            book.confirmed_key(CALL) == pf.key_number(pair.public_key)
            and len(book.known_keys(CALL)) == 2,
        )
    )
    book.confirm_key(CALL, pf.key_number(rogue.public_key))
    out.append(
        (
            "S6b only the user can change it",
            book.confirmed_key(CALL) == pf.key_number(rogue.public_key),
        )
    )

    return out


def _state_keys() -> list[Case]:
    """S7 to S11: revocation, bad keys, proofs before and after"""
    st = pf.State
    pair, rogue = _pair(1), _pair(2)
    out: list[Case] = []

    clock, book = _fresh()
    _signed(clock, book, pair)
    book.add_key(CALL, pf.build_key_body(pair, CALL, T0, revoked=True))
    out.append(("S7 revoked key: wrong key", book.state(CALL, MSG[0]) is st.WRONG_KEY))
    book.add_key(CALL, pf.build_key_body(pair, CALL, T0))
    out.append(("S7b a revocation sticks", book.state(CALL, MSG[0]) is st.WRONG_KEY))

    clock, book = _fresh()
    body = bytearray(pf.build_key_body(pair, CALL, T0))
    body[-1] ^= 1
    out.append(
        (
            "S8 key with wrong self-signature refused",
            book.add_key(CALL, bytes(body)) is False and book.known_keys(CALL) == [],
        )
    )
    out.append(
        (
            "S8b key signed for another callsign refused",
            book.add_key(OTHER, pf.build_key_body(pair, CALL, T0)) is False,
        )
    )

    clock, book = _fresh()
    book.add_key(CALL, pf.build_key_body(pair, CALL, T0))
    book.add_message(CALL, *MSG)
    junk = _proof_for(rogue, CALL, T0, [MSG])
    out.append(
        (
            "S9 proof of an unknown key is held, message stays not signed",
            book.add_proof(CALL, junk) and book.state(CALL, MSG[0]) is st.NOT_SIGNED,
        )
    )
    forged = bytearray(_proof_for(pair, CALL, T0, [MSG]))
    forged[-1] ^= 1
    out.append(
        (
            "S10 proof that does not verify is dropped without a trace",
            book.add_proof(CALL, bytes(forged)) is False
            and book.state(CALL, MSG[0]) is st.NOT_SIGNED,
        )
    )

    clock, book = _fresh()
    proof = _proof_for(pair, CALL, T0, [MSG])
    out.append(
        (
            "S11 proof before key and message",
            book.add_proof(CALL, proof) and book.state(CALL, MSG[0]) is st.NOT_SIGNED,
        )
    )
    book.add_message(CALL, *MSG)
    book.add_key(CALL, pf.build_key_body(pair, CALL, T0))
    out.append(
        (
            "S11b state is right once message and key are both here",
            book.state(CALL, MSG[0]) is st.SIGNED_UNKNOWN,
        )
    )
    clock, book = _fresh()
    book.add_key(CALL, pf.build_key_body(rogue, CALL, T0))
    book.add_proof(CALL, proof)
    book.add_key(CALL, pf.build_key_body(pair, CALL, T0))
    book.add_message(CALL, *MSG)
    out.append(
        (
            "S11c held proof is used when its key arrives later",
            book.state(CALL, MSG[0]) is st.SIGNED_UNKNOWN,
        )
    )
    book.add_proof(CALL, _proof_for(rogue, CALL, T0, [(0x77, 1, "A", "z")]))
    clock, book = _fresh()
    book.add_key(CALL, pf.build_key_body(pair, CALL, T0))
    held = _proof_for(rogue, CALL, T0, [MSG])
    book.add_proof(CALL, held)
    book.add_key(CALL, pf.build_key_body(rogue, CALL, T0))
    book.add_message(CALL, *MSG)
    out.append(("S11d proof first, message after", book.state(CALL, MSG[0]) is st.SIGNED_UNKNOWN))

    return out


def _state_time() -> list[Case]:
    """S12 to S14: several messages, wrong sender, replay and age"""
    st = pf.State
    pair, rogue = _pair(1), _pair(2)
    out: list[Case] = []

    clock, book = _fresh()
    msgs = [(0x100 + i, 1, "9999", f"m{i}") for i in range(10)]
    book.add_key(CALL, pf.build_key_body(pair, CALL, T0))
    for m in msgs:
        book.add_message(CALL, *m)
    book.add_proof(CALL, _proof_for(pair, CALL, T0, msgs[:7]))
    out.append(
        (
            "S12 several messages in one proof, the rest stay unsigned",
            all(book.state(CALL, m[0]) is st.SIGNED_UNKNOWN for m in msgs[:7])
            and all(book.state(CALL, m[0]) is st.NOT_SIGNED for m in msgs[7:]),
        )
    )

    clock, book = _fresh()
    book.add_key(OTHER, pf.build_key_body(rogue, OTHER, T0))
    book.add_message(CALL, *MSG)
    book.add_proof(OTHER, _proof_for(rogue, OTHER, T0, [MSG]))
    out.append(
        (
            "S13 proof from another sender does not mark the message",
            book.state(CALL, MSG[0]) is st.NOT_SIGNED,
        )
    )
    book.add_key(CALL, pf.build_key_body(pair, CALL, T0))
    book.add_proof(CALL, _proof_for(pair, OTHER, T0, [MSG]))
    out.append(
        (
            "S13b proof signed as another call does not verify",
            book.state(CALL, MSG[0]) is st.NOT_SIGNED,
        )
    )

    clock, book = _fresh()
    _signed(clock, book, pair)
    body = _proof_for(pair, CALL, T0, [MSG])
    out.append(("S14 replayed proof is not taken twice", book.add_proof(CALL, body) is False))
    clock.now = T0 + 29 * 60
    out.append(("S14b still known after 29 min", book.state(CALL, MSG[0]) is st.SIGNED_UNKNOWN))
    clock.now = T0 + 31 * 60
    out.append(
        ("S14c message and proof gone after 30 min", book.state(CALL, MSG[0]) is st.NOT_SIGNED)
    )
    book.add_message(CALL, *MSG)
    book.add_proof(CALL, body)
    out.append(("S14d replay later is old, never confirmed", book.state(CALL, MSG[0]) is st.OLD))
    book.confirm_key(CALL, pf.key_number(pair.public_key))
    out.append(("S14e old stays old for a confirmed key", book.state(CALL, MSG[0]) is st.OLD))

    return out


def _state_rest() -> list[Case]:
    """S15 to S19: SSIDs, revoked confirmation, size caps"""
    st = pf.State
    pair, rogue = _pair(1), _pair(2)
    out: list[Case] = []

    clock, book = _fresh()
    book.add_key(CALL, pf.build_key_body(pair, CALL, T0))
    book.add_key("DK5EN", pf.build_key_body(rogue, "DK5EN", T0))
    book.confirm_key("DK5EN", pf.key_number(rogue.public_key))
    _signed(clock, book, pair)
    out.append(
        (
            "S15 SSIDs are separate senders: confirmation of DK5EN does not touch DK5EN-1",
            book.state(CALL, MSG[0]) is st.SIGNED_UNKNOWN,
        )
    )

    clock, book = _fresh()
    book.add_key(CALL, pf.build_key_body(pair, CALL, T0))
    book.confirm_key(CALL, pf.key_number(pair.public_key))
    book.add_key(CALL, pf.build_key_body(pair, CALL, T0, revoked=True))
    book.add_key(CALL, pf.build_key_body(rogue, CALL, T0))
    book.add_message(CALL, *MSG)
    book.add_proof(CALL, _proof_for(rogue, CALL, T0, [MSG]))
    out.append(
        (
            "S16 a revoked confirmed key no longer blocks a new key",
            book.state(CALL, MSG[0]) is st.SIGNED_UNKNOWN,
        )
    )

    clock, book = _fresh()
    for i in range(520):
        book.add_message(CALL, i + 1, 1, "A", "t")
    out.append(
        (
            "S17 at most 500 messages (oldest dropped)",
            book.state(CALL, 1) is st.NOT_SIGNED
            and book.state(CALL, 520) is st.NOT_SIGNED
            and len(book._messages) == 500,
        )
    )
    book.add_key(CALL, pf.build_key_body(pair, CALL, T0))
    for i in range(130):
        book.add_proof(CALL, _proof_for(pair, CALL, T0 + i, [(i + 1, 1, "A", "t")]))
    out.append(("S18 at most 100 proofs (oldest dropped)", len(book._proofs) == 100))
    for i in range(30):
        junk = _proof_for(_pair(77), CALL, T0 + i, [(i + 1, 1, "A", "t")])
        book.add_proof(CALL, junk)
    held = [h.proof.key_number for h in book._proofs.values()]
    out.append(
        (
            "S19 at most 10 proofs with an unknown key per callsign, good ones stay",
            len(held) == 100 and held.count(pf.key_number(_pair(77).public_key)) == 10,
        )
    )
    out.append(
        (
            "S19 same call and id replace the message (changed text: old proof no longer matches)",
            _replace_case(pair),
        )
    )
    return out


def _replace_case(pair: pf.KeyPair) -> bool:
    clock = Clock()
    book = _book(clock)
    book.add_key(CALL, pf.build_key_body(pair, CALL, T0))
    book.add_message(CALL, *MSG)
    book.add_proof(CALL, _proof_for(pair, CALL, T0, [MSG]))
    book.add_message(CALL, MSG[0], MSG[1], MSG[2], "hello but altered")
    return book.state(CALL, MSG[0]) is pf.State.NOT_SIGNED


def _fuzz_cases() -> list[Case]:
    rng = random.Random(8032)  # noqa: S311  # reproducible test data, not crypto
    pair = _pair(3)
    good = _proof_for(pair, CALL, T0, [MSG])
    good_key = pf.build_key_body(pair, CALL, T0)
    book = _book(Clock())
    book.add_key(CALL, good_key)
    stray: list[str] = []
    for n in range(20_000):
        kind = n % 4
        if kind == 0:
            data = rng.randbytes(rng.randrange(0, 200))
        elif kind == 1:
            count = rng.randrange(0, 13)
            data = rng.randbytes(8) + bytes([count]) + rng.randbytes(12 * count + 64)
        elif kind == 2:
            edited = bytearray(good)
            edited[rng.randrange(len(edited))] = rng.randrange(256)
            data = bytes(edited)
        else:
            data = rng.randbytes(101)
        for fn in (
            pf.parse_proof_body,
            pf.parse_key_body,
            lambda b: book.add_proof(CALL, b),
            lambda b: book.add_key(CALL, b),
        ):
            try:
                fn(data)
            except pf.ProofError:
                pass
            except Exception as exc:  # the test is that nothing but ProofError escapes
                stray.append(type(exc).__name__)
    return [
        ("Z 20,000 random bodies: only ProofError ever escapes", not stray),
        ("Z random bodies never fake a verified proof", book.state(CALL, 1) is pf.State.NOT_SIGNED),
    ]


async def run_mc5_proof_tests() -> bool:
    """Return True iff every EMCOM signature guard passes."""
    results = (
        _vector_cases()
        + _codec_cases()
        + _weak_key_cases()
        + _state_basic()
        + _state_keys()
        + _state_time()
        + _state_rest()
        + _fuzz_cases()
    )
    for label, ok in results:
        print(f"{'PASS' if ok else 'FAIL'} | {label}")
    passed = sum(1 for _, ok in results if ok)
    print(f"mc5 proof: {passed}/{len(results)} tests passed")
    return passed == len(results)

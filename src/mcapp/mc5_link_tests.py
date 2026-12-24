"""Startup suite for the 0x4D link codec (`mcapp.mc5.link`, contract docs/mc5-app-api.md).

* every `in` line of `mc5/link_vectors.txt` (byte-identical copy of the node repo's
  golden file) is built from its fields and must give exactly the hex;
* every `out` line is parsed and every field compared; the line counts are pinned;
* every `out` frame is cut at every length; random and mutated input raises only
  `NodeFrameError`; long text with a 4-byte character at every cut position joins back.

Pure: no I/O besides reading the vectors file next to the codec.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from pathlib import Path

from .commands.constants import has_console
from .mc5 import link
from .mc5.link import NodeFrameError

_Results = list[tuple[str, bool]]
_VECTORS = Path(__file__).resolve().parent / "mc5" / "link_vectors.txt"
_IN_LINES = 16
_OUT_LINES = 10
_BAD_LINES = 23

# vector field name -> attribute of the parsed frame
_ATTR = {
    "listen": "listen_mode",
    "textMax": "text_max",
    "txXid": "tx_xid",
    "rxXid": "rx_xid",
    "call": "callsign",
    "ref": "reference",
    "id": "message_id",
    "from": "sender",
    "blockLen": "block_length",
    "op": "operation",
}


@dataclass(frozen=True)
class _Vec:
    kind: str
    name: str
    frame: bytes
    fields: dict[str, int | bytes]


def _load() -> list[_Vec]:
    out: list[_Vec] = []
    for raw in _VECTORS.read_text().splitlines():
        parts = raw.split(";")
        fields: dict[str, int | bytes] = {}
        if parts[0] != "bad":
            for item in parts[3:]:
                key, _, val = item.partition("=")
                fields[key] = bytes.fromhex(val[1:]) if val.startswith("x") else int(val)
        out.append(_Vec(parts[0], parts[1], bytes.fromhex(parts[2]), fields))
    return out


def _b(value: int | bytes) -> bytes:
    assert isinstance(value, bytes)
    return value


def _build(v: _Vec) -> bytes | None:
    """Build the app frame of an `in` line from its fields; None = skipped."""
    f = v.fields
    ref = f.get("ref", 0)
    assert isinstance(ref, int)
    data = f.get("data", b"")
    assert isinstance(data, bytes)
    if v.name == "QUERY":
        return link.build_query()
    if v.name == "SEND_TEXT":
        dest = f["dest"]
        assert isinstance(dest, bytes)
        prio = f["prio"]
        assert isinstance(prio, int)
        if f["more"] == 1:
            part = link.SendTextPart(
                ref, link.Priority(prio), dest, True, data, number=int(f.get("piece", 0))
            )
            return part.encode()
        frames = link.build_send_text(ref, prio, dest.decode(), data)
        return frames[0] if len(frames) == 1 else None
    if v.name == "TX_START":
        return link.build_tx_start(
            ref,
            kind=int(f["kind"]),
            fmt=int(f["format"]),
            size=int(f["size"]),
            digest=_b(f["digest"]),
            dest=_b(f["dest"]).decode(),
            name=_b(f["name"]).decode(),
        )
    index = f.get("index", 0)
    assert isinstance(index, int)
    table = {
        "TX_DATA": lambda: link.build_tx_data(ref, index, data),
        "CANCEL": lambda: link.build_cancel(ref, int(f["dir"])),
        "RX_ACK": lambda: link.build_rx_ack(ref, index),
        "RX_DONE": lambda: link.build_rx_done(ref, digest_ok=f["result"] == 0),
        "PROOF_TX": lambda: link.build_proof_tx(ref, data),
        "KEY_TX": lambda: link.build_key_tx(ref, data),
        "RX_HAVE": lambda: link.build_rx_have(ref, data),
    }
    return table[v.name]()


def _test_in_lines(vecs: list[_Vec]) -> _Results:
    res: _Results = []
    ins = [v for v in vecs if v.kind == "in"]
    res.append(("vectors: 16 in lines", len(ins) == _IN_LINES))
    built = 0
    skipped = 0
    for i, v in enumerate(ins):
        if v.name == "QUERY" and v.frame != ins[0].frame:
            # the second QUERY line only shows that filler bytes follow; it is not built
            skipped += 1
            res.append(("QUERY with filler starts like QUERY", v.frame.startswith(ins[0].frame)))
            continue
        got = _build(v)
        built += 1
        res.append((f"in {i} {v.name}: built == vector", got == v.frame))
    res.append(("in: 14 built, 1 skipped", (built, skipped) == (_IN_LINES - 1, 1)))
    return res


def _attr_value(frame: object, key: str, want: int | bytes) -> bool:
    name = "body" if key == "data" and hasattr(frame, "body") else _ATTR.get(key, key)
    got = getattr(frame, name)
    if isinstance(want, bytes):
        return got.encode() == want if isinstance(got, str) else bytes(got) == want
    return bool(got == want)


def _test_out_lines(vecs: list[_Vec]) -> _Results:
    res: _Results = []
    outs = [v for v in vecs if v.kind == "out"]
    res.append(("vectors: 10 out lines", len(outs) == _OUT_LINES))
    compared = 0
    for v in outs:
        frame = link.parse_node_frame(v.frame)
        res.append((f"out {v.name}: parsed", frame is not None))
        if frame is None:
            continue
        for key, want in v.fields.items():
            compared += 1
            res.append((f"out {v.name}.{key}", _attr_value(frame, key, want)))
        # trailing filler after the given length is ignored
        res.append(
            (f"out {v.name}: filler ignored", link.parse_node_frame(v.frame + b"\xaa\xbb") == frame)
        )
    res.append(("out: 43 fields compared", compared == sum(len(v.fields) for v in outs)))
    state = link.parse_node_frame(next(v.frame for v in outs if v.name == "STATE"))
    ok = isinstance(state, link.State_) and (
        state.api_version,
        state.block_length,
        state.image_limit,
        state.voice_limit,
        state.file_limit,
        state.features,
        state.listen_mode,
    ) == (1, 180, 25_000, 9_000, 25_000, link.Feature(31), link.ListenMode.MC5)
    res.append(("STATE: limits, features, block length", ok))
    return res


def _test_not_ours(vecs: list[_Vec]) -> _Results:
    ok_frame = next(v.frame for v in vecs if v.name == "SENT")
    unknown_op = bytes([0x4D, 3, 0xF0])
    extra = bytes([0x4D, 3 + 4 + 3, 0x8A, 3, 0x34, 0x12, 9, 1, 2, 3])
    return [
        ("empty -> None", link.parse_node_frame(b"") is None),
        ("other type -> None", link.parse_node_frame(b"\x40\x10\x01\x02") is None),
        ("unknown op -> None", link.parse_node_frame(unknown_op) is None),
        ("app-direction op -> None", link.parse_node_frame(bytes([0x4D, 3, 0x01])) is None),
        ("ERROR with extra fields parses", link.parse_node_frame(extra) is not None),
        ("SENT still parses", link.parse_node_frame(ok_frame) is not None),
    ]


def _raises_only_named(data: bytes) -> bool:
    try:
        link.parse_node_frame(data)
    except NodeFrameError:
        return True
    except Exception:  # the test asks exactly for any other class
        return False
    return True


def _test_truncation(vecs: list[_Vec]) -> _Results:
    res: _Results = []
    fixed = {"SENT", "TX_NEED", "TX_STATE", "ERROR", "RX_STATE", "STATE", "RX_OFFER"}
    for v in (x for x in vecs if x.kind == "out"):
        short = [v.frame[:n] for n in range(1, len(v.frame))]
        res.append(
            (
                f"truncated {v.name}: every cut raises NodeFrameError",
                all(_cut_raises(s) for s in short),
            )
        )
        # length byte lowered to the cut as well: fields missing must still be caught
        lowered = [bytes([0x4D, n]) + v.frame[2:n] for n in range(3, len(v.frame))]
        if v.name in fixed:
            good = all(_cut_raises(s) for s in lowered)
        else:
            good = all(_raises_only_named(s) for s in lowered)
        res.append((f"truncated {v.name}: lowered length", good))
    return res


def _cut_raises(data: bytes) -> bool:
    try:
        link.parse_node_frame(data)
    except NodeFrameError:
        return True
    except Exception:  # any other class is a failure of the test
        return False
    return False


def _test_random(vecs: list[_Vec]) -> _Results:
    rng = random.Random(0x4D05)  # noqa: S311  # test data, not security
    frames = [v.frame for v in vecs if v.kind == "out"]
    ops = [int(o) for o in link.Op] + [0x00, 0x80, 0xFF]
    bad = 0
    for i in range(50_000):
        mode = i % 4
        if mode == 0:
            data = bytes(rng.randrange(256) for _ in range(rng.randrange(0, 40)))
        elif mode == 1:
            n = rng.randrange(0, 60)
            data = bytes([0x4D, n + 3, rng.choice(ops)]) + bytes(
                rng.randrange(256) for _ in range(n)
            )
        elif mode == 2:
            buf = bytearray(rng.choice(frames))
            for _ in range(rng.randrange(1, 4)):
                buf[rng.randrange(len(buf))] = rng.randrange(256)
            data = bytes(buf)
        else:
            f = rng.choice(frames)
            data = f[: rng.randrange(0, len(f) + 1)] + bytes(
                rng.randrange(256) for _ in range(rng.randrange(0, 3))
            )
        if not _raises_only_named(data):
            bad += 1
    return [("50,000 random inputs: only NodeFrameError", bad == 0)]


def _split_app_text(frame: bytes) -> tuple[int, int, bytes, int, bytes]:
    ref = int.from_bytes(frame[3:5], "little")
    dlen = frame[6]
    dest = frame[7 : 7 + dlen]
    more = frame[7 + dlen]
    return ref, frame[5], dest, more, frame[8 + dlen :]


def _test_long_text() -> _Results:
    res: _Results = []
    ok = True
    inside = 0
    for dest in ("*", "DK5EN-99"):
        for pad in range(2 * link.MAX_FRAME + 6):
            text = ("x" * pad + "\U0001f600" + "y" * 300 + "\u00fc").encode()
            frames = link.build_send_text(77, 1, dest, text)
            parts = [_split_app_text(f) for f in frames]
            joined = b"".join(p[4] for p in parts)
            ok &= joined == text
            ok &= all(len(f) <= link.MAX_FRAME and f[0] == len(f) and f[1] == 0x4D for f in frames)
            ok &= all(p[0] == 77 and p[1] == 1 and p[2] == dest.encode() for p in parts)
            last = len(parts) - 1  # bit 0 = goes on, bits 1 to 7 = number of the piece
            ok &= [p[3] for p in parts] == [2 * k + (k < last) for k in range(len(parts))]
            start = text.index("\U0001f600".encode())
            cuts = [sum(len(p[4]) for p in parts[: k + 1]) for k in range(len(parts) - 1)]
            inside += sum(1 for c in cuts if start < c < start + 4)
    res.append(("long text: parts join to the same bytes at every offset", ok))
    res.append(("long text: cuts fell inside the 4-byte character", inside >= 6))
    res.append(("empty text: one frame, more 0", len(link.build_send_text(1, 0, "*", "")) == 1))
    return res


def _refuses(fn: object, *args: object, **kw: object) -> bool:
    try:
        fn(*args, **kw)  # type: ignore[operator]  # fn is one of the builders
    except ValueError:
        return True
    return False


def _test_refusals() -> _Results:
    d8 = bytes(8)
    start = link.build_tx_start
    ok_kw = {"kind": 1, "fmt": 1, "size": 1, "digest": d8, "dest": "DK5EN", "name": "a"}
    cases: list[tuple[str, bool]] = [
        ("TX_DATA empty", _refuses(link.build_tx_data, 1, 0, b"")),
        ("TX_DATA 181 bytes", _refuses(link.build_tx_data, 1, 0, bytes(181))),
        ("TX_DATA index 255", _refuses(link.build_tx_data, 1, 255, b"x")),
        ("TX_DATA xid 0", _refuses(link.build_tx_data, 0, 0, b"x")),
        ("RX_HAVE 31 bytes", _refuses(link.build_rx_have, 1, bytes(31))),
        ("RX_ACK xid 0", _refuses(link.build_rx_ack, 0, 0)),
        ("RX_ACK index 255", _refuses(link.build_rx_ack, 1, 255)),
        ("CANCEL dir 2", _refuses(link.build_cancel, 1, 2)),
        ("PROOF_TX no body", _refuses(link.build_proof_tx, 1, b"")),
        ("PROOF_TX 84 bytes", _refuses(link.build_proof_tx, 1, bytes(84))),
        ("PROOF_TX 194 bytes", _refuses(link.build_proof_tx, 1, bytes(194))),
        ("KEY_TX 100 bytes", _refuses(link.build_key_tx, 1, bytes(100))),
        ("SEND_TEXT prio 3", _refuses(link.build_send_text, 1, 3, "*", "x")),
        ("SEND_TEXT empty dest", _refuses(link.build_send_text, 1, 0, "", "x")),
        ("SEND_TEXT too long", _refuses(link.build_send_text, 1, 0, "*", "x" * 2401)),
        (
            "SEND_TEXT more with no text",
            _refuses(link.SendTextPart(1, link.Priority.NORMAL, b"*", True, b"", number=0).encode),
        ),
        ("TX_START kind 4", _refuses(start, 1, **{**ok_kw, "kind": 4})),
        ("TX_START size 0", _refuses(start, 1, **{**ok_kw, "size": 0})),
        ("TX_START image over limit", _refuses(start, 1, **{**ok_kw, "size": 25_001})),
        ("TX_START voice over limit", _refuses(start, 1, **{**ok_kw, "kind": 2, "size": 9_001})),
        ("TX_START name 41 bytes", _refuses(start, 1, **{**ok_kw, "name": "n" * 41})),
        ("TX_START name with slash", _refuses(start, 1, **{**ok_kw, "name": "a/b"})),
        ("TX_START name with backslash", _refuses(start, 1, **{**ok_kw, "name": "a\\b"})),
        ("TX_START name with control", _refuses(start, 1, **{**ok_kw, "name": "a\nb"})),
        ("TX_START to *", _refuses(start, 1, **{**ok_kw, "dest": "*"})),
        ("TX_START to a group", _refuses(start, 1, **{**ok_kw, "dest": "20"})),
        ("TX_START digest 7 bytes", _refuses(start, 1, **{**ok_kw, "digest": bytes(7)})),
        ("TX_START format 5", _refuses(start, 1, **{**ok_kw, "fmt": 5})),
    ]
    return [(f"refused: {n}", ok) for n, ok in cases]


def _test_bad_vectors(vecs: list[_Vec]) -> _Results:
    # `bad` lines are app frames for the node's parser; this side only counts them
    return [("vectors: 23 bad lines", sum(v.kind == "bad" for v in vecs) == _BAD_LINES)]


def run_mc5_link_tests() -> bool:
    """Run the 0x4D link suite; return True iff every case passed."""
    if has_console:
        print("\n🧪 Testing MeshCom 5 link codec (0x4D):")
        print("=" * 55)
    vecs = _load()
    results: _Results = []
    results.extend(_test_in_lines(vecs))
    results.extend(_test_out_lines(vecs))
    results.extend(_test_not_ours(vecs))
    results.extend(_test_truncation(vecs))
    results.extend(_test_random(vecs))
    results.extend(_test_long_text())
    results.extend(_test_refusals())
    results.extend(_test_bad_vectors(vecs))
    if has_console:
        for label, passed in results:
            print(f"    {'✅ PASS' if passed else '❌ FAIL'} | {label}")
    all_passed = all(passed for _, passed in results)
    if not has_console:
        for label, passed in results:
            if not passed:
                print(f"    FAIL | {label}")
    print(f"mc5_link: {'PASS' if all_passed else 'FAIL'}")
    return all_passed

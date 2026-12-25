"""Scenarios, sample data and constants of the fake MeshCom 5 node (`scripts/mc5_fake_node.py`).

Every scenario drives a `Stage`: the few methods of the node it needs. Bytes come from
`mcapp.mc5.link` and `mcapp.mc5.proof`; the node to app frames from `mcapp.mc5_service_fake`.
"""

from __future__ import annotations

import hashlib
import random
import struct
import time
import zlib
from typing import Any, Protocol

from mcapp.ble_protocol_tests import MSG_TYPE_BYTE, _build_data_frame
from mcapp.mc5 import link, proof
from mcapp.mc5_service_fake import f_key, f_proof

OWN = "DK5EN-97"
PEERS = ("DK5EN-98", "DK5EN-99")
GROUP = "9999"
DEVICE = f"MC-0097-{OWN}"
BLOCK = 100  # the block length `f_state` announces
MARKERS = {0: "", 1: "[EMCOM] ", 2: "[EMCOM!] "}
NOISE = 24  # picture noise, sets the size of the PNG (about 12 kB)
MC4_SHARE = 0.6  # the switch to MeshCom 4 comes after this share of the image


REGISTERS: dict[str, dict[str, Any]] = {
    "I": {
        "TYP": "I",
        "FWVER": "4.41",
        "FWSUB": "a",
        "CALL": OWN,
        "ID": "0x0097",
        "HWID": 43,
        "BATP": 87,
        "BATV": 4.02,
        "GCB0": 20,
        "GCB1": 232,
    },
    "SN": {
        "TYP": "SN",
        "GW": 0,
        "MESH": 1,
        "BLED": True,
        "BTN": True,
        "MSF": 11,
        "MBW": 250,
        "MCR": 6,
    },
    "SE": {"TYP": "SE", "BME": True, "BMXF": True, "OW": True, "OWPIN": 5, "USERPIN": 0},
    "S1": {"TYP": "S1", "226": True, "226F": True, "WIND": True, "WINDP": 14, "WINDC": 2.4},
    "AN": {"TYP": "AN", "APN": 7},
    "W": {
        "TYP": "W",
        "TEMP": 21.4,
        "TOUT": 3.8,
        "HUM": 47.0,
        "PRES": 989.2,
        "QNH": 1013.4,
        "ALT": 190,
        "GAS": 0,
        "CO2": 0,
        "VBUS": 5.08,
        "VSHUNT": 3.1,
        "VAMP": 312.5,
        "VPOW": 1587,
        "WSPD": 12.4,
        "WGST": 21.0,
        "VOK": 0b10100111111,
        "VBAD": 0,
    },
    "G": {"TYP": "G", "LAT": 48.2082, "LON": 16.3738, "ALT": 190},
    "IO": {
        "TYP": "IO",
        "MCP23017": True,
        "AxOUT": "11000000",
        "AxVAL": "10000000",
        "BxOUT": "00000000",
        "BxVAL": "00000000",
    },
    "SA": {"TYP": "SA", "ATXT": "Fake node", "NAME": "Martin", "SYMID": "/", "SYMCD": "#"},
}


def now_ms() -> int:
    return int(time.time() * 1000)


class Stage(Protocol):
    arm_out: list[str]
    mc4_after: int | None
    blocks_moved: int

    def push(self, frame: bytes | dict[str, Any]) -> None: ...
    def chat(self, src: str, dst: str, text: str, msg_id: int | None = None) -> int: ...
    def next_id(self) -> int: ...
    def offer(self, sender: str, kind: int, fmt: int, name: str, data: bytes) -> int: ...


def chat_frame(src: str, dst: str, text: str, msg_id: int) -> bytes:
    """A real `@:` text frame (as the node hands it to ble_service) with a correct FCS."""
    body = f"{src}>".encode() + dst.encode() + b":" + text.encode()
    return _build_data_frame(MSG_TYPE_BYTE, msg_id, 0x03, body, (43, 3, 41, 43, 0x61, 0, 0))


def make_png(width: int = 96, height: int = 64, seed: int = 7) -> bytes:
    """A real PNG (gradient with noise) of about 12 kB."""
    rnd = random.Random(seed)  # noqa: S311  # test picture, not a secret
    rows = bytearray()
    for y in range(height):
        rows.append(1)  # filter "sub": each byte is the difference to its left neighbour
        left = (0, 0, 0)
        for x in range(width):
            base = (x * 255 // width, y * 255 // height, (x + y) * 255 // (width + height))
            pixel = tuple(min(255, max(0, v + rnd.randrange(-NOISE, NOISE + 1))) for v in base)
            rows += bytes((p - q) & 255 for p, q in zip(pixel, left, strict=True))
            left = (pixel[0], pixel[1], pixel[2])

    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = struct.pack(">I", zlib.crc32(kind + data))
        return struct.pack(">I", len(data)) + kind + data + crc

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(rows), 6)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def sample_object(what: str) -> tuple[int, int, str, bytes]:
    """kind, format, name, bytes of a demo object."""
    if what == "image":
        return link.Kind.IMAGE, link.Format.PNG, "picture.png", make_png()
    if what == "voice":  # 20 s at 1200 bit/s; noise, there is no Codec2 encoder here
        rnd = random.Random(11)  # noqa: S311  # test data
        return link.Kind.VOICE, link.Format.CODEC2_1200, "voice-20s.c2", rnd.randbytes(3000)
    text = "".join(f"Zeile {i}: Messprotokoll DK5EN-98, Kanal 1\n" for i in range(1, 41))
    return link.Kind.FILE, link.Format.OTHER, "notes.txt", text.encode()


def key_pair(label: str) -> proof.KeyPair:
    return proof.import_private_key(hashlib.sha256(b"mc5-fake-node/" + label.encode()).digest())


def _chat(node: Stage) -> dict[str, Any]:
    lines = [
        "Hallo, hier DK5EN-98, hoerst du mich?",
        "Wetter: sonnig, 18 Grad",
        "73 und bis spaeter",
    ]
    ids = [node.chat(PEERS[0], OWN, text) for text in lines]
    ids.append(node.chat(PEERS[0], GROUP, "Testrunde auf der Gruppe"))
    return {"ids": [f"{i:08X}" for i in ids]}


def _objects(node: Stage) -> dict[str, Any]:
    out = {}
    for what, sender in (("image", PEERS[0]), ("voice", PEERS[0]), ("file", PEERS[1])):
        kind, fmt, name, data = sample_object(what)
        out[what] = {"xid": node.offer(sender, kind, fmt, name, data), "size": len(data)}
    return out


def _refuse_fail(node: Stage) -> dict[str, Any]:
    node.arm_out = ["refuse", "fail"]
    return {"armed": node.arm_out}


def _mc4_midway(node: Stage) -> dict[str, Any]:
    kind, fmt, name, data = sample_object("image")
    node.mc4_after = node.blocks_moved + int(len(data) / BLOCK * MC4_SHARE)
    return {"xid": node.offer(PEERS[0], kind, fmt, name, data), "switch_after": node.mc4_after}


def _signed(
    node: Stage, who: tuple[str, proof.KeyPair | None], prio: int, text: str, age: int = 0
) -> dict[str, Any]:
    """A message from `call` (marker as on air), then its proof; the key is sent before."""
    call, pair = who
    mid = node.next_id()
    node.chat(call, OWN, MARKERS[prio] + text, mid)
    if pair is not None:
        digest = proof.message_hash(call, mid, prio, OWN, text)
        item = proof.ProofItem(proof.mask_id(mid), digest)
        body = proof.build_proof_body(pair, call, int(time.time()) - age, [item])
        node.push(f_proof(call, body))
    return {"call": call, "msg_id": proof.mask_id(mid), "priority": prio, "text": text}


def _key(node: Stage, call: str, label: str, *, revoked: bool = False) -> str:
    pair = key_pair(label)
    node.push(f_key(call, proof.build_key_body(pair, call, int(time.time()), revoked=revoked)))
    return proof.fingerprint(pair.public_key)


def _emcom(node: Stage) -> dict[str, Any]:
    """Every signature state. Confirming key `a` of DK5EN-98 turns signed_unknown into confirmed
    (two messages) and the message of `a2` into wrong_key; the revoked key is wrong_key at once."""
    c98, c99 = PEERS
    fps = {"DK5EN-98/a": _key(node, c98, "98a"), "DK5EN-98/a2": _key(node, c98, "98a2")}
    plan: list[tuple[str, str | None, int, str, str, str]] = [
        (c98, None, 1, "Lage: Strasse gesperrt, keine Signatur", "not_signed", "not_signed"),
        (c98, "98a", 1, "Lage: Strom ausgefallen im Ortsteil Nord", "signed_unknown", "confirmed"),
        (c98, "98a", 2, "DRINGEND: Person vermisst", "signed_unknown", "confirmed"),
        (c98, "98a2", 1, "Lage: anderer Schluessel", "signed_unknown", "wrong_key"),
    ]
    rows = []
    for call, label, prio, text, before, after in plan:
        pair = key_pair(label) if label else None
        rows.append({**_signed(node, (call, pair), prio, text), "before": before, "after": after})
    fps["DK5EN-99/revoked"] = _key(node, c99, "99r", revoked=True)
    urgent = _signed(node, (c99, key_pair("99r")), 2, "DRINGEND: Schluessel zurueckgezogen")
    rows.append({**urgent, "before": "wrong_key", "after": "wrong_key"})
    fps["DK5EN-99/b"] = _key(node, c99, "99b")
    old = _signed(node, (c99, key_pair("99b")), 1, "Lage: alter Nachweis", age=3600)
    rows.append({**old, "before": "signed_unknown", "after": "signed_unknown", "old": True})
    return {"fingerprints": fps, "messages": rows}


SCENARIOS = {
    "chat": _chat,
    "objects": _objects,
    "emcom": _emcom,
    "refuse_fail": _refuse_fail,
    "mc4_midway": _mc4_midway,
}


def play(node: Stage, scenario: str) -> dict[str, Any]:
    return SCENARIOS[scenario](node)

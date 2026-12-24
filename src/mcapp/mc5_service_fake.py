"""Fake node and environment of the MeshCom 5 service suites (`mc5_service_tests.py`,
`scripts/mc5_fake_node.py`): real 0x4D frames, a temp database and object store, a manual clock.
"""

from __future__ import annotations

import hashlib
import struct
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from .mc5 import link, proof
from .mc5.service import Mc5Service
from .mc5.service_view import Mc5Error
from .mc5.store import DiskStore
from .secret_box import SecretBox
from .sqlite_storage import create_sqlite_storage
from .sse_routes.mc5 import build_mc5_router
from .weblite import FastAPI

Cases = list[tuple[str, bool]]
_BASE = "http://localhost"
T0 = 1_800_000_000.0
PEER = "DL1ABC-5"
MARKER_TEXT = "SECRETTEXT-4711"
JPEG = b"\xff\xd8\xff\xe0" + bytes(range(246))


# ---------------------------------------------------------------- frames of the node


def _s(text: str) -> bytes:
    raw = text.encode()
    return bytes([len(raw)]) + raw


def _nf(op: int, body: bytes) -> bytes:
    return bytes([0x4D, 3 + len(body), op]) + body


def f_state(
    listen: int = 5, feats: int = 0x1F, tx: int = 0, rx: int = 0, call: str = "DK5EN-1"
) -> bytes:
    head = bytes([1, listen]) + struct.pack(
        "<IBHIIIHH", feats, 100, 2400, 25000, 9000, 25000, tx, rx
    )
    return _nf(0x81, head + _s(call))


def f_sent(ref: int, parts: int, msg_id: int, result: int = 0) -> bytes:
    return _nf(0x82, struct.pack("<HBBI", ref, result, parts, msg_id))


def f_error(op: int, ref: int, reason: int) -> bytes:
    return _nf(0x8A, bytes([op]) + struct.pack("<HB", ref, reason))


def f_tx_state(xid: int, state: int, done: int = 0, total: int = 0) -> bytes:
    return _nf(0x84, struct.pack("<HBBBB", xid, state, 0, done, total))


def f_rx_offer(xid: int, size: int, digest: bytes, name: str = "pic.jpg") -> bytes:
    body = struct.pack("<H", xid) + _s(PEER) + bytes([1, 1]) + struct.pack("<IB", size, 100)
    return _nf(0x85, body + digest + _s(name))


def f_rx_data(xid: int, index: int, data: bytes) -> bytes:
    return _nf(0x86, struct.pack("<HB", xid, index) + data)


def f_proof(sender: str, body: bytes) -> bytes:
    return _nf(0x88, _s(sender) + body)


def f_key(sender: str, body: bytes) -> bytes:
    return _nf(0x89, _s(sender) + body)


def msg_dict(src: str, dst: str, text: str, msg_id: int) -> dict[str, Any]:
    return {"type": "msg", "src": src, "dst": dst, "msg": text, "msg_id": f"{msg_id:08X}"}


def digest8(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()[:8]


def oracle_hash(call: str, msg_id: int, prio: int, dst: str, text: str) -> bytes:
    """The message hash written out from docs/mc5-app-api.md, not through proof.py."""
    raw = b"MC5E1\x00" + call.encode() + b"\x00" + struct.pack(">I", msg_id & 0xFFFFF3FF)
    return hashlib.sha256(raw + bytes([prio]) + dst.encode() + b"\x00" + text.encode()).digest()[:8]


def _zero() -> float:
    return 0.0


SENT_MEMORY = 4
SENT_MEMORY_S = 60.0


@dataclass
class Node:
    """Records what the app sends and, on `pump`, answers like the firmware would.

    SEND_TEXT follows `opSendText`: one collect buffer, piece 0 always starts a new text, a missing
    or doubled piece puts nothing on air and answers one ERROR 10 (the rest is swallowed), and the
    last 4 texts are remembered for 60 s: the same reference and text again gets the same SENT and
    no second message. `texts` is what went on air.
    """

    up: bool = True
    part_len: int = 100
    echo_order: list[int] | None = None
    sent_last: bool = False
    now: Callable[[], float] = _zero
    lose_sent: int = 0  # the next n SENT answers get lost
    sent: list[bytes] = field(default_factory=list)
    commands: list[str] = field(default_factory=list)
    texts: list[dict[str, Any]] = field(default_factory=list)
    errors: list[tuple[int, int]] = field(default_factory=list)  # (reference, reason) sent
    got: dict[int, dict[int, bytes]] = field(default_factory=dict)
    counter: int = 100
    _cursor: int = 0
    _col: dict[str, Any] | None = None
    _mem: list[tuple[int, int, int, float, int]] = field(default_factory=list)

    async def send_frame(self, frame: bytes) -> bool:
        if self.up:
            self.sent.append(frame)
        return self.up

    async def send_command(self, cmd: str) -> bool:
        if self.up:
            self.commands.append(cmd)
        return self.up

    def ops(self, op: int) -> list[bytes]:
        return [f for f in self.sent if f[2] == op]

    def react(self, f: bytes) -> list[bytes | dict[str, Any]]:
        op, body = f[2], f[3:]
        if op == link.Op.QUERY:
            return [f_state()]
        if op == link.Op.SEND_TEXT:
            return self._on_text(body)
        if op == link.Op.TX_START:
            xid, _, _, size = struct.unpack_from("<HBBI", body)
            self.got[xid] = {}
            return [f_tx_state(xid, 1), _nf(0x83, struct.pack("<HBB", xid, 0, -(-size // 100)))]
        if op == link.Op.TX_DATA:
            xid, idx = struct.unpack_from("<HB", body)
            self.got[xid][idx] = body[3:]
        return []

    def _bad(self, ref: int, more: int) -> list[bytes | dict[str, Any]]:
        self._col = {"ref": ref, "dead": True} if more else None
        self.errors.append((ref, 10))
        return [f_error(link.Op.SEND_TEXT, ref, 10)]

    def _on_text(self, body: bytes) -> list[bytes | dict[str, Any]]:
        ref, prio, dlen = struct.unpack_from("<HBB", body)
        dest = body[4 : 4 + dlen].decode().upper()
        more, piece, data = body[4 + dlen] & 1, body[4 + dlen] >> 1, body[5 + dlen :]
        col = self._col
        if piece == 0:
            col = self._col = {"ref": ref, "prio": prio, "dest": dest, "data": b"", "next": 0}
        elif col is not None and col.get("dead") and col["ref"] == ref:
            if not more:
                self._col = None
            return []
        elif (
            col is None
            or col["ref"] != ref
            or col.get("dead")
            or piece != col["next"]
            or (prio, dest) != (col["prio"], col["dest"])
        ):
            return self._bad(ref, more)
        if col is None:
            raise AssertionError("the collect buffer is set here")
        col["data"] += data
        col["next"] += 1
        if more:
            return []
        self._col = None
        return self._finish(ref, col)

    def _finish(self, ref: int, col: dict[str, Any]) -> list[bytes | dict[str, Any]]:
        text, dest, prio = col["data"].decode(), col["dest"], col["prio"]
        key = hash((dest, prio, text))
        for m_ref, m_key, m_id, m_at, m_parts in self._mem:
            if m_ref == ref and m_key == key and self.now() - m_at < SENT_MEMORY_S:
                return self._answer(ref, m_parts, m_id)  # the same message: no second one
        chunks = [text[i : i + self.part_len] for i in range(0, len(text), self.part_len)]
        n, base = len(chunks), self.counter
        self.counter += n
        marker = {0: "", 1: "[EMCOM] ", 2: "[EMCOM!] "}[prio]
        ack = "" if dest == "9999" else "{123"
        echoes: list[bytes | dict[str, Any]] = []
        for k, chunk in enumerate(chunks):
            part = f"({k + 1}/{n}) " if n > 1 else ""
            echoes.append(
                msg_dict("DK5EN-1", dest, marker + part + chunk + ack, 0x0A000000 + base + k)
            )
        self.texts.append({"id": 0x0A000000 + base, "prio": prio, "dest": dest, "text": text})
        self._mem = [*self._mem, (ref, key, 0x0A000000 + base, self.now(), n)][-SENT_MEMORY:]
        if self.echo_order is not None:
            echoes = [echoes[i] for i in self.echo_order]
        sent = self._answer(ref, n, 0x0A000000 + base)
        return [*echoes, *sent] if self.sent_last else [*sent, *echoes]

    def _answer(self, ref: int, parts: int, msg_id: int) -> list[bytes | dict[str, Any]]:
        if self.lose_sent > 0:
            self.lose_sent -= 1
            return []
        return [f_sent(ref, parts, msg_id)]

    async def pump(self, svc: Mc5Service) -> None:
        while self._cursor < len(self.sent):
            frame = self.sent[self._cursor]
            self._cursor += 1
            for item in self.react(frame):
                if isinstance(item, dict):
                    await svc.on_mesh_message({"data": item})
                else:
                    await svc.on_node_bytes(item)


class Env:
    def __init__(self, tmp: Path, db: str = "m.db", clock_start: float = T0) -> None:
        self.tmp, self.db = tmp, db
        self.t = [clock_start]
        self.node = Node(now=lambda: self.t[0])
        self.events: list[tuple[str, dict[str, Any]]] = []
        self.connected = True
        self.links = 1
        self.box = SecretBox(key_path=tmp / "secret.key", binding=b"board:TEST")
        self.svc: Mc5Service = None  # type: ignore[assignment]  # set by open()

    async def open(self) -> Env:
        storage = await create_sqlite_storage(self.tmp / self.db)
        self.storage = storage

        async def emit(name: str, payload: dict[str, Any]) -> None:
            self.events.append((name, payload))

        clock: Callable[[], float] = lambda: self.t[0]  # noqa: E731
        self.svc = Mc5Service(
            storage=storage,
            secret_box=self.box,
            store=DiskStore(self.tmp / "mc5", clock=clock),
            send_frame=self.node.send_frame,
            send_command=self.node.send_command,
            connected=lambda: self.connected,
            emit=emit,
            clock=clock,
            mono=clock,
            link_id=lambda: self.links,
            new_xid=lambda: 7,
            key_answer_s=0.02,  # the fake node answers at once or not at all
        )
        await self.svc.load()
        return self

    async def online(self) -> None:
        await self.svc.tick()
        await self.node.pump(self.svc)

    def advance(self, seconds: float) -> None:
        self.t[0] += seconds

    def names(self, name: str) -> list[dict[str, Any]]:
        return [p for n, p in self.events if n == name]

    def last_proof_state(self, call: str, msg_id: int) -> str | None:
        hex_id = proof.mask_id(msg_id)
        found = [
            p["state"]
            for p in self.names("mc5:proof")
            if p["call"] == call and p["msg_id"] == hex_id
        ]
        return found[-1] if found else None

    def client(self, headers: dict[str, str] | None = None) -> httpx.AsyncClient:
        app = FastAPI()
        app.include_router(build_mc5_router(self.svc))
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=_BASE, headers=headers or {}
        )


async def _refused(call: Any, status: int) -> bool:
    try:
        await call
    except Mc5Error as exc:
        return exc.status == status
    return False


def _proof_items(frame: bytes) -> tuple[proof.Proof, bytes]:
    body = frame[5:]
    return proof.parse_proof_body(body), body

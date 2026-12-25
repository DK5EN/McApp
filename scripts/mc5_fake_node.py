#!/usr/bin/env python3
"""Fake MeshCom 5 node behind a fake `ble_service` (demo and end-to-end fixture, loopback only).

Speaks the HTTP and event interface `src/mcapp/ble_client_remote.py` uses (`/api/ble/status`,
`registers`, `notifications`, `send`, `connect`, `disconnect`) and, behind it, a small node: own
call DK5EN-97, partners DK5EN-98 and DK5EN-99. Frames: `docs/mc5-app-api.md`. All bytes of the link
come from `mcapp.mc5.link` and `mcapp.mc5.proof` (app to node frames are only read here, by field
offsets); node to app frames reuse the builders of `mcapp.mc5_service_fake`.

    uv run python scripts/mc5_fake_node.py [--port 18081] [--listen 5] [--speed 1000] \
        [--autoplay chat,emcom,objects]

Control (POST/GET on the same port, JSON): `/sim/play` {scenario}, `/sim/offer`, `/sim/listen`
{mode}, `/sim/speed` {bytes_per_s}, `/sim/arm` {outgoing: [refuse|fail|ok], mc4_after_blocks},
`/sim/link` {up}, `/sim/state`, `/sim/frames?op=PROOF_TX`. Scenarios: chat, objects, emcom,
refuse_fail, mc4_midway. The HTTP layer is `scripts/mc5_fake_service.py`, scenarios and sample data
`scripts/mc5_fake_scenarios.py`.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import contextlib
import hashlib
import json
import struct
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from mc5_fake_scenarios import (
    BLOCK,
    DEVICE,
    MARKERS,
    OWN,
    REGISTERS,
    chat_frame,
    now_ms,
)
from mc5_fake_service import serve
from mc5_fake_topics import TopicSettings

from mcapp.mc5 import link
from mcapp.mc5_service_fake import _nf, f_rx_data, f_sent, f_state
from mcapp.register_types import COMMAND_REGISTERS

WINDOW = 16  # blocks per TX_NEED
PART_CHARS = 120
WAIT_S = 5.0
FEATURES_MC5 = 0x1F
LISTEN_MC5 = 5
LISTEN_MC4 = 4
KEYS_PER_HOUR = 3
KEY_WINDOW_S = 3600.0
TEXTS_KEPT = 4  # repeats of these get the same SENT
TEXT_WINDOW_S = 60.0
# ---------------------------------------------------------------- frames and objects


def _tx_state(xid: int, state: int, reason: int = 0, done: int = 0, total: int = 0) -> bytes:
    return _nf(0x84, struct.pack("<HBBBB", xid, state, reason, done, total))


def _tx_need(xid: int, first: int, count: int) -> bytes:
    return _nf(0x83, struct.pack("<HBB", xid, first, count))


def _rx_state(xid: int, state: int, reason: int, done: int, total: int) -> bytes:
    return _nf(0x87, struct.pack("<HBBBB", xid, state, reason, done, total))


def _error(op: int, ref: int, reason: int) -> bytes:
    return _nf(0x8A, struct.pack("<BHB", op, ref, reason))


def _str8(text: str) -> bytes:
    raw = text.encode()
    return bytes([len(raw)]) + raw


# ---------------------------------------------------------------- the node


@dataclass
class _Out:  # an object the app sends
    xid: int
    kind: int
    fmt: int
    size: int
    digest: bytes
    dest: str
    name: str
    total: int
    mode: str = "ok"
    blocks: dict[int, bytes] = field(default_factory=dict)
    expect: set[int] = field(default_factory=set)
    windows: int = 0
    task: asyncio.Task[None] | None = None


@dataclass
class _In:  # an object the node offers to the app
    xid: int
    sender: str
    kind: int
    fmt: int
    name: str
    data: bytes
    total: int
    digest: bytes
    acked: set[int] = field(default_factory=set)
    have: asyncio.Event = field(default_factory=asyncio.Event)
    ack: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task[None] | None = None


class FakeNode:
    def __init__(self, speed: float = 1000.0, listen: int = 5) -> None:
        self.speed, self.listen = speed, listen
        self.queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self.consumers = 0
        self.link_up = True
        self.connected = asyncio.Event()  # an app listened at least once
        self.log: list[dict[str, str]] = []
        self.on_change: Callable[[], None] | None = None  # after a frame of the app, a consumer
        self.texts: list[dict[str, Any]] = []
        self.out: _Out | None = None
        self.inc: _In | None = None
        self.offers: list[_In] = []
        self.arm_out: list[str] = []
        self.mc4_after: int | None = None
        self.blocks_moved = 0
        self.last_out: tuple[int, int, str, bytes] | None = None
        self.key_times: list[float] = []
        self.topics = TopicSettings()
        self._counter = 0
        self._xid = 0x0100
        # the one text being collected: (reference, priority, destination), next piece, bytes
        self._collect: tuple[tuple[int, int, str], int, bytes] | None = None
        self._sent_texts: list[tuple[tuple[int, int, str], bytes, float, bytes]] = []

    # ------------------------------------------------------------ to the app

    def changed(self) -> None:
        if self.on_change is not None:
            self.on_change()

    def push(self, frame: bytes | dict[str, Any]) -> None:
        """One notification for McApp; nothing is kept while no app listens (as the radio link)."""
        if isinstance(frame, dict):
            note = {"format": "json", "parsed": frame, "timestamp": now_ms()}
            note["raw_base64"] = base64.b64encode(json.dumps(frame).encode()).decode()
        else:
            note = {
                "format": "mc5" if frame[0] == link.LINK_TYPE else "binary",
                "timestamp": now_ms(),
                "raw_base64": base64.b64encode(frame).decode(),
                "raw_hex": frame.hex(),
            }
        if self.consumers and self.link_up:  # a dead link carries nothing
            self.queue.put_nowait(note)

    def set_link(self, *, up: bool) -> None:
        """The Bluetooth link of ble_service to the node goes down or comes back."""
        self.link_up = up
        if self.consumers:
            self.queue.put_nowait({"event_type": "status", **self.status()})

    def status(self) -> dict[str, Any]:
        return {
            "connected": self.link_up,
            "state": "connected" if self.link_up else "disconnected",
            "device_address": "AA:BB:CC:00:00:97",
            "device_name": DEVICE,
            "address_kind": "mac",
            "last_activity": time.time(),
            "reconnecting": False,
            "transport": "ble",
            "timestamp": now_ms(),
        }

    def next_id(self) -> int:
        """A message id; bits 10 and 11 stay clear and the low bits are free for the parts."""
        self._counter += 1
        return 0x2A000000 | ((self._counter << 12) & 0x00FFF000)

    def chat(self, src: str, dst: str, text: str, msg_id: int | None = None) -> int:
        mid = self.next_id() if msg_id is None else msg_id
        self.push(chat_frame(src, dst, text, mid))
        return mid

    def state_frame(self) -> bytes:
        feats = FEATURES_MC5 if self.listen == LISTEN_MC5 else 0
        tx, rx = (self.out.xid if self.out else 0), (self.inc.xid if self.inc else 0)
        return f_state(self.listen, feats, tx, rx, OWN)

    def set_listen(self, mode: int) -> None:
        if mode == self.listen:
            return
        self.listen = mode
        self._drop_transfers()
        self.push(self.state_frame())
        if mode == LISTEN_MC5:
            self.pump_offers()

    def _drop_transfers(self) -> None:
        here = asyncio.current_task()
        tasks = [self.out.task if self.out else None, self.inc.task if self.inc else None]
        for task in tasks:
            if task is not None and task is not here:
                task.cancel()
        self.out, self.inc, self.offers = None, None, []

    def moved(self) -> bool:
        """One block went over the air; True when this is the point to switch to MeshCom 4."""
        self.blocks_moved += 1
        if self.mc4_after is not None and self.blocks_moved >= self.mc4_after:
            self.mc4_after = None
            self.set_listen(4)
            return True
        return False

    # ------------------------------------------------------------ from the app

    def on_command(self, cmd: str) -> None:
        if cmd.startswith("--listen "):
            self.set_listen(5 if cmd.split()[1] == "5" else 4)
            return
        for packet in self.topics.answer(cmd):
            self.push(packet)
        self.topics.apply(cmd)
        for typ in COMMAND_REGISTERS.get(cmd.split(maxsplit=1)[0], ()):
            if typ in REGISTERS:
                self.push(REGISTERS[typ])

    def on_message(self, text: str, group: str) -> None:
        self.chat(OWN, group or "*", text)

    def on_app_frame(self, data: bytes) -> None:
        if len(data) < link.HEADER or data[1] != link.LINK_TYPE or data[0] > len(data):
            return
        op, body = data[2], data[3 : data[0]]
        try:
            name = link.Op(op).name
        except ValueError:
            name = f"0x{op:02X}"
        self.log.append({"op": name, "hex": data.hex()})
        self.changed()
        if op != link.Op.QUERY and self.listen != LISTEN_MC5:
            self.push(_error(op, struct.unpack_from("<H", body)[0] if len(body) > 1 else 0, 9))
            return
        handler = {
            link.Op.QUERY: self._on_query,
            link.Op.SEND_TEXT: self._on_text,
            link.Op.TX_START: self._on_tx_start,
            link.Op.TX_DATA: self._on_tx_data,
            link.Op.CANCEL: self._on_cancel,
            link.Op.RX_HAVE: self._on_rx_have,
            link.Op.RX_ACK: self._on_rx_ack,
            link.Op.RX_DONE: self._on_rx_done,
            link.Op.KEY_TX: self._on_key_tx,
        }.get(op)
        if handler is not None:
            handler(body)

    def _on_key_tx(self, body: bytes) -> None:
        """Three per hour, as the firmware (MC5_KEYS_PER_HOUR); silence means taken."""
        now = time.monotonic()
        self.key_times = [t for t in self.key_times if now - t < KEY_WINDOW_S]
        if len(self.key_times) >= KEYS_PER_HOUR:
            ref = struct.unpack_from("<H", body)[0]
            self.push(_error(link.Op.KEY_TX, ref, link.Reason.TOO_OFTEN))
            return
        self.key_times.append(now)

    def _on_query(self, _body: bytes) -> None:
        self.push(self.state_frame())
        inc = self.inc
        if inc is not None:  # the app was away: offer again and go on
            if inc.task is not None:
                inc.task.cancel()
            inc.task = asyncio.create_task(self._run_in(inc))

    def _on_text(self, body: bytes) -> None:
        ref, prio, dlen = struct.unpack_from("<HBB", body)
        dest = body[4 : 4 + dlen].decode()
        piece, data = body[4 + dlen], body[5 + dlen :]
        key = (ref, prio, dest)
        if piece >> 1 == 0:  # number 0 starts a new text, only one is collected
            self._collect = (key, 0, b"")
        if self._collect is None or self._collect[:2] != (key, piece >> 1):
            if self._collect is not None:
                self.push(_error(link.Op.SEND_TEXT, ref, link.Reason.BAD_FRAME))
            self._collect = None
            return
        raw = self._collect[2] + data
        self._collect = (key, (piece >> 1) + 1, raw) if piece & 1 else None
        if piece & 1:
            return
        now = time.monotonic()
        for k, t, at, sent in self._sent_texts[-TEXTS_KEPT:]:
            if (k, t) == (key, raw) and now - at < TEXT_WINDOW_S:
                self.push(sent)  # already on its way: the same answer, no second message
                return
        text = raw.decode()
        chunks = [text[i : i + PART_CHARS] for i in range(0, len(text), PART_CHARS)]
        n, first = len(chunks), self.next_id()
        ack = "" if dest.isdigit() else "{" + f"{self._counter % 1000:03d}"
        for k, chunk in enumerate(chunks):
            part = f"({k + 1}/{n}) " if n > 1 else ""
            self.chat(OWN, dest, MARKERS[prio] + part + chunk + ack, first + k)
        self.texts.append({"id": first, "prio": prio, "dest": dest, "text": text, "parts": n})
        self._sent_texts.append((key, raw, now, f_sent(ref, n, first)))
        self.push(f_sent(ref, n, first))

    # --- app sends an object

    def _on_tx_start(self, body: bytes) -> None:
        xid, kind, fmt, size = struct.unpack_from("<HBBI", body)
        digest, rest = body[8:16], body[16:]
        dest = rest[1 : 1 + rest[0]].decode()
        name = rest[2 + rest[0] : 2 + rest[0] + rest[1 + rest[0]]].decode()
        total = -(-size // BLOCK)
        if self.out is not None:
            self.push(_tx_state(xid, link.State.REFUSED, link.Reason.OTHER_TRANSFER_RUNNING))
            return
        mode = self.arm_out.pop(0) if self.arm_out else "ok"
        if mode == "refuse":
            self.push(_tx_state(xid, link.State.REFUSED, link.Reason.NO_APP_AT_RECEIVER, 0, total))
            return
        out = _Out(xid, kind, fmt, size, digest, dest, name, total, mode)
        self.out = out
        self.push(_tx_state(xid, link.State.ACCEPTED, 0, 0, total))
        self._need(out, 0)

    def _need(self, out: _Out, first: int) -> None:
        count = min(WINDOW, out.total - first)
        out.expect = set(range(first, first + count))
        self.push(_tx_need(out.xid, first, count))

    def _on_tx_data(self, body: bytes) -> None:
        xid, index = struct.unpack_from("<HB", body)
        out = self.out
        if out is None or out.xid != xid:
            self.push(_error(link.Op.TX_DATA, xid, link.Reason.UNKNOWN_TRANSFER))
            return
        out.blocks[index] = body[3:]
        out.expect.discard(index)
        if self.moved():
            return
        if not out.expect:
            out.task = asyncio.create_task(self._tx_window(out))

    async def _tx_window(self, out: _Out) -> None:
        await asyncio.sleep(WINDOW * BLOCK / self.speed)  # the airtime of the window
        if self.out is not out:
            return
        out.windows += 1
        done = len(out.blocks)
        if out.mode == "fail":
            self.out = None
            self.push(
                _tx_state(out.xid, link.State.FAILED, link.Reason.NO_WAY_FOUND, done, out.total)
            )
        elif done >= out.total:
            data = b"".join(out.blocks[i] for i in range(out.total))
            ok = hashlib.sha256(data).digest()[:8] == out.digest
            self.out = None
            if ok:
                self.last_out = (out.kind, out.fmt, out.name, data)
            state, reason = (
                (link.State.DONE, 0) if ok else (link.State.FAILED, link.Reason.DIGEST_WRONG)
            )
            self.push(_tx_state(out.xid, state, reason, done, out.total))
        else:
            self.push(_tx_state(out.xid, link.State.IN_PROGRESS, 0, done, out.total))
            self._need(out, done)

    def _on_cancel(self, body: bytes) -> None:
        xid, direction = struct.unpack_from("<HB", body)
        out, inc = self.out, self.inc
        if direction == link.Direction.OUTGOING and out is not None and out.xid == xid:
            self.out = None
            self.push(_tx_state(xid, link.State.CANCELLED, link.Reason.STOPPED_BY_USER))
        elif direction == link.Direction.INCOMING and inc is not None and inc.xid == xid:
            if inc.task is not None:
                inc.task.cancel()
            self.inc = None
            self.push(
                _rx_state(xid, link.State.CANCELLED, link.Reason.STOPPED_BY_USER, 0, inc.total)
            )
            self.pump_offers()

    # --- the node offers an object

    def offer(  # noqa: PLR0913  # one argument per field of RX_OFFER
        self,
        sender: str,
        kind: int,
        fmt: int,
        name: str,
        data: bytes,
        *,
        digest: bytes | None = None,
    ) -> int:
        self._xid += 1
        digest = digest or hashlib.sha256(data).digest()[:8]
        total = -(-len(data) // BLOCK)
        self.offers.append(_In(self._xid, sender, kind, fmt, name, data, total, digest))
        self.pump_offers()
        return self._xid

    def pump_offers(self) -> None:
        if self.listen == LISTEN_MC5 and self.inc is None and self.offers and self.consumers:
            self.inc = self.offers.pop(0)
            self.inc.task = asyncio.create_task(self._run_in(self.inc))

    def _rx_offer(self, inc: _In) -> bytes:
        head = struct.pack("<H", inc.xid) + _str8(inc.sender) + bytes([inc.kind, inc.fmt])
        size = struct.pack("<IB", len(inc.data), BLOCK)
        return _nf(0x85, head + size + inc.digest + _str8(inc.name))

    async def _run_in(self, inc: _In) -> None:
        """Offer, wait for the map, send the missing blocks in windows, wait for the acks."""
        inc.have.clear()
        self.push(self._rx_offer(inc))
        try:
            await asyncio.wait_for(inc.have.wait(), WAIT_S)
            while self.inc is inc:
                todo = [i for i in range(inc.total) if i not in inc.acked][:WINDOW]
                if not todo:
                    return  # all there: RX_DONE of the app ends it
                for i in todo:
                    self.push(f_rx_data(inc.xid, i, inc.data[i * BLOCK : (i + 1) * BLOCK]))
                    await asyncio.sleep(BLOCK / self.speed)
                    if self.moved() or self.inc is not inc:
                        return
                await asyncio.wait_for(self._acked(inc, todo), WAIT_S)
                self.push(_rx_state(inc.xid, link.State.IN_PROGRESS, 0, len(inc.acked), inc.total))
        except TimeoutError:
            return  # the app is away: its QUERY or RX_HAVE goes on

    @staticmethod
    async def _acked(inc: _In, todo: list[int]) -> None:
        while not set(todo) <= inc.acked:
            inc.ack.clear()
            await inc.ack.wait()

    def _on_rx_have(self, body: bytes) -> None:
        xid = struct.unpack_from("<H", body)[0]
        inc = self.inc
        if inc is None or inc.xid != xid:
            return
        have = body[2:34]
        inc.acked = {i for i in range(inc.total) if have[i // 8] >> (7 - i % 8) & 1}
        inc.have.set()
        inc.ack.set()

    def _on_rx_ack(self, body: bytes) -> None:
        xid, index = struct.unpack_from("<HB", body)
        if self.inc is not None and self.inc.xid == xid:
            self.inc.acked.add(index)
            self.inc.ack.set()

    def _on_rx_done(self, body: bytes) -> None:
        xid, result = struct.unpack_from("<HB", body)
        inc = self.inc
        if inc is None or inc.xid != xid:
            return
        self.inc = None
        if result == 0:
            self.push(_rx_state(xid, link.State.DONE, 0, inc.total, inc.total))
        else:
            self.push(_rx_state(xid, link.State.FAILED, link.Reason.DIGEST_WRONG, 0, inc.total))
        self.pump_offers()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--port", type=int, default=18081)
    ap.add_argument("--listen", type=int, choices=(4, 5), default=5)
    ap.add_argument("--speed", type=float, default=1000.0, help="bytes per second over the air")
    ap.add_argument("--autoplay", default="", help="scenarios played once after the app connects")
    args = ap.parse_args()
    autoplay = [s for s in args.autoplay.split(",") if s]
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(serve(FakeNode(args.speed, args.listen), args.port, autoplay))
    return 0


if __name__ == "__main__":
    sys.exit(main())

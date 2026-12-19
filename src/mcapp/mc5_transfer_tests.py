"""`mc5/transfer.py` against a fake node and a real `DiskStore`: both directions with loss,
duplicates and shuffled blocks, restart, take-over, limits, hostile input, 20,000 random
frames, clock jumps. Offline, injected clock."""

from __future__ import annotations

import dataclasses
import hashlib
import random
import struct
import tempfile
from pathlib import Path

from .mc5 import link
from .mc5.link import Direction, Kind, Reason, State
from .mc5.store import DiskStore
from .mc5.transfer import (
    Effect,
    ObjectKey,
    ObjectMeta,
    Progress,
    Send,
    Stored,
    StoreError,
    TransferBusyError,
    TransferError,
    Transfers,
)

Case = tuple[str, bool]
T0 = 1_800_000_000.0
NODE = link.State_(
    1, link.ListenMode.MC5, link.Feature(0x1F), 100, 2400, 25000, 9000, 25000, 0, 0, "DK5EN-1"
)


class Clock:
    def __init__(self, now: float = T0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


class Xids:
    def __init__(self, *values: int) -> None:
        self.values = list(values)
        self.n = 0

    def __call__(self) -> int:
        self.n += 1
        return self.values.pop(0) if self.values else self.n


def rnd(seed: int) -> random.Random:
    return random.Random(seed)  # noqa: S311  # reproducible test data


def sends(effects: list[Effect]) -> list[bytes]:
    return [e.frame for e in effects if isinstance(e, Send)]


def ops(effects: list[Effect]) -> list[int]:
    return [f[2] for f in sends(effects)]


def progress(effects: list[Effect]) -> list[Progress]:
    return [e for e in effects if isinstance(e, Progress)]


def stored(effects: list[Effect]) -> list[Stored]:
    return [e for e in effects if isinstance(e, Stored)]


def xid_of(frame: bytes) -> int:
    return int(struct.unpack_from("<H", frame, 3)[0])


def frames_ok(effects: list[Effect]) -> bool:
    return all(f[0] == len(f) <= link.MAX_FRAME and f[1] == link.LINK_TYPE for f in sends(effects))


def digest(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()[:8]


def offer(
    data: bytes, xid: int = 5, sender: str = "DL1ABC-1", name: str = "a.bin", bl: int = 100
) -> link.RxOffer:
    return link.RxOffer(xid, sender, Kind.FILE, 0, len(data), bl, digest(data), name)


def blocks(data: bytes, bl: int = 100) -> list[bytes]:
    return [data[i : i + bl] for i in range(0, len(data), bl)]


class Env:
    """A Transfers on a fresh store; `again()` is a restart on the same directory."""

    def __init__(
        self, root: Path, *, limits: tuple[int, int, int] = (10, 250_000, 50_000_000)
    ) -> None:
        self.root = root
        self.limits = limits
        self.clock = Clock()
        self.xids = Xids(11, 12, 13)
        self.again()

    def again(self) -> None:
        self.store = DiskStore(self.root, *self.limits, clock=self.clock)
        self.tr = Transfers(self.store, self.clock, self.xids)
        self.tr.on_frame(NODE)  # block length 100


def _outgoing_basic() -> list[Case]:
    data = rnd(1).randbytes(950)
    with tempfile.TemporaryDirectory() as d:
        env = Env(Path(d))
        tr = env.tr
        xid, eff = tr.start("DL9ZZZ-1", Kind.FILE, 0, "f.bin", data)
        want = link.build_tx_start(
            xid, kind=3, fmt=0, size=950, digest=digest(data), dest="DL9ZZZ-1", name="f.bin"
        )
        need = tr.on_frame(link.TxNeed(xid, 2, 3))
        again = tr.on_frame(link.TxNeed(xid, 2, 3))
        clip = tr.on_frame(link.TxNeed(xid, 9, 200))
        out_of_range = tr.on_frame(link.TxNeed(xid, 10, 1))
        unknown = tr.on_frame(link.TxNeed(777, 0, 1))
        zero = tr.on_frame(link.TxNeed(0, 0, 1))
        busy = False
        try:
            tr.start("DL9ZZZ-1", Kind.FILE, 0, "g", data)
        except TransferBusyError:
            busy = True
        done = tr.on_frame(link.TxState(xid, State.DONE, 0, 10, 10))
        xid2, _ = tr.start("DL9ZZZ-1", Kind.FILE, 0, "g", data)
        late = tr.on_frame(link.TxNeed(xid, 0, 1))
        return [
            ("out: first frame is TX_START with the digest", sends(eff)[0] == want),
            (
                "out: TX_NEED count 3 gives 3 TX_DATA with the right blocks",
                [f[6:] for f in sends(need) if f[2] == link.Op.TX_DATA] == blocks(data)[2:5],
            ),
            ("out: a repeated TX_NEED is answered again", sends(again) == sends(need)),
            (
                "out: count past the end is clipped to the last block",
                [f[5] for f in sends(clip)] == [9] and sends(clip)[0][6:] == blocks(data)[9],
            ),
            ("out: an index past the end gets nothing", sends(out_of_range) == []),
            (
                "out: TX_NEED of an unknown number is answered with CANCEL",
                sends(unknown) == [link.build_cancel(777, 0)],
            ),
            ("out: transfer number 0 is ignored", zero == []),
            ("out: a start while one runs is TransferBusyError", busy),
            (
                "out: TX_STATE done ends it",
                progress(done)[0].state == "done" and progress(done)[0].done == 10,
            ),
            ("out: the next start is allowed and takes the next number", xid2 != xid),
            ("out: TX_NEED of the finished transfer gets CANCEL", ops(late) == [link.Op.CANCEL]),
            ("out: every frame is within the frame limit", frames_ok(need + clip + eff)),
        ]


def _outgoing_loss() -> list[Case]:
    data = rnd(2).randbytes(8000)
    rng = rnd(3)
    with tempfile.TemporaryDirectory() as d:
        env = Env(Path(d))
        tr = env.tr
        xid, _ = tr.start("DL9ZZZ-1", Kind.FILE, 0, "f.bin", data)
        total = len(blocks(data))
        got: dict[int, bytes] = {}
        rounds = 0
        finished = False
        while not finished and rounds < 500:
            rounds += 1
            missing = [i for i in range(total) if i not in got]
            if not missing:
                eff = tr.on_frame(link.TxState(xid, State.DONE, 0, total, total))
                finished = progress(eff)[-1].state == "done"
                break
            first = missing[0]
            run = 1
            while first + run in missing and run < 7:
                run += 1
            for f in sends(tr.on_frame(link.TxNeed(xid, first, run))):
                if f[2] == link.Op.TX_DATA and rng.random() > 0.35:  # 35 percent loss
                    got[f[5]] = f[6:]
        rebuilt = b"".join(got[i] for i in sorted(got))
        return [
            ("out: object arrives complete over a lossy link", rebuilt == data and finished),
            ("out: a repeated TX_NEED costs no extra state", rounds > total // 7),
        ]


def _outgoing_retry() -> list[Case]:
    data = bytes(500)
    with tempfile.TemporaryDirectory() as d:
        env = Env(Path(d))
        tr, clk = env.tr, env.clock
        xid, eff = tr.start("DL9ZZZ-1", Kind.FILE, 0, "f", data)
        first = sends(eff)[0]
        clk.now += 9.9
        early = tr.tick()
        res: list[list[Effect]] = []
        for _ in range(3):
            clk.now += 10
            res.append(tr.tick())
        clk.now += 10
        final = tr.tick()
        late = tr.tick()
        # reaction after two retries resets the count
        env2 = Env(Path(d) / "b")
        t2, c2 = env2.tr, env2.clock
        x2, _ = t2.start("DL9ZZZ-1", Kind.FILE, 0, "f", data)
        for _ in range(2):
            c2.now += 10
            t2.tick()
        t2.on_frame(link.TxNeed(x2, 0, 1))
        c2.now += 11
        quiet = t2.tick()  # reacted: the longer limit now
        # clock jumps back: no retry until 10 s after the new time
        env3 = Env(Path(d) / "c")
        t3, c3 = env3.tr, env3.clock
        t3.start("DL9ZZZ-1", Kind.FILE, 0, "f", data)
        c3.now -= 5000
        back = t3.tick()
        c3.now += 9
        back2 = t3.tick()
        c3.now += 2
        back3 = t3.tick()
        return [
            ("out: nothing before 10 s", early == []),
            (
                "out: three retries of TX_START after 10 s each",
                [sends(r) for r in res] == [[first]] * 3,
            ),
            (
                "out: the fourth silence fails with timeout and CANCEL",
                ops(final) == [link.Op.CANCEL]
                and progress(final)[0].state == "failed"
                and progress(final)[0].reason == Reason.TIMEOUT,
            ),
            (
                "out: a failed transfer is gone",
                late == [] and tr.cancel(Direction.OUTGOING, xid) == [],
            ),
            ("out: a reaction of the node stops the short retry", quiet == []),
            (
                "out: a clock that goes back does not retry early",
                back == [] and back2 == [] and ops(back3) == [link.Op.TX_START],
            ),
        ]


def _outgoing_node_lost() -> list[Case]:
    data = bytes(500)
    with tempfile.TemporaryDirectory() as d:
        env = Env(Path(d))
        tr, clk = env.tr, env.clock
        xid, _ = tr.start("DL9ZZZ-1", Kind.FILE, 0, "f", data)
        tr.on_frame(link.TxNeed(xid, 0, 2))
        tr.node_lost()
        first = tr.tick()
        clk.now += 5000
        later = tr.tick()
        back = tr.on_frame(dataclasses.replace(NODE, tx_xid=xid))
        env2 = Env(Path(d) / "b")
        t2 = env2.tr
        x2, _ = t2.start("DL9ZZZ-1", Kind.FILE, 0, "f", data)
        t2.on_frame(link.TxNeed(x2, 0, 2))
        t2.node_lost()
        t2.tick()
        forgot = t2.on_frame(NODE)
        env3 = Env(Path(d) / "c")
        t3 = env3.tr
        x3, _ = t3.start("DL9ZZZ-1", Kind.FILE, 0, "f", data)
        mc4 = t3.on_frame(
            link.State_(
                1, link.ListenMode.MC4, link.Feature(0), 100, 2400, 0, 0, 0, 0, 0, "DK5EN-1"
            )
        )
        env4 = Env(Path(d) / "d")
        t4 = env4.tr
        x4, _ = t4.start("DL9ZZZ-1", Kind.FILE, 0, "f", data)
        err = t4.on_frame(link.ErrorFrame(int(link.Op.TX_START), x4, Reason.NOT_LISTENING_MC5))
        env5 = Env(Path(d) / "e")
        t5 = env5.tr
        x5, _ = t5.start("DL9ZZZ-1", Kind.FILE, 0, "f", data)
        t5.on_frame(link.TxNeed(x5, 0, 2))
        twice = t5.on_frame(link.ErrorFrame(int(link.Op.TX_DATA), x5, Reason.BAD_FRAME))
        goes_on = t5.on_frame(link.TxNeed(x5, 1, 1))
        gone = t5.on_frame(link.ErrorFrame(int(link.Op.TX_DATA), x5, 11))
        return [
            (
                "out: a block the node did not ask for any more does not end the transfer",
                twice == [] and ops(goes_on) == [link.Op.TX_DATA],
            ),
            (
                "out: unknown transfer number ends it",
                [p.state for p in progress(gone)] == ["failed"],
            ),
            (
                "out: link down is announced once as waiting",
                [p.state for p in progress(first)] == ["waiting"] and later == [],
            ),
            (
                "out: STATE with our number resumes without a new TX_START",
                ops(back) == [] and progress(back)[0].state == "in_progress",
            ),
            (
                "out: STATE with another number starts again with TX_START",
                ops(forgot) == [link.Op.TX_START],
            ),
            (
                "out: STATE in mode 4 fails the transfer",
                progress(mc4)[0].reason == Reason.NOT_LISTENING_MC5 and progress(mc4)[0].xid == x3,
            ),
            ("out: ERROR for TX_START fails the transfer", progress(err)[0].state == "failed"),
        ]


def feed(tr: Transfers, data: bytes, xid: int, rng: random.Random, *, dup: int = 5) -> list[Effect]:
    """Offer and deliver every block, shuffled with duplicates; no loss."""
    out = tr.on_frame(offer(data, xid))
    parts = blocks(data)
    order = list(range(len(parts)))
    rng.shuffle(order)
    order += rng.sample(order, min(dup, len(order)))
    for i in order:
        out += tr.on_frame(link.RxData(xid, i, parts[i]))
    return out


def _incoming_full() -> list[Case]:
    data = rnd(4).randbytes(2345)
    with tempfile.TemporaryDirectory() as d:
        env = Env(Path(d))
        tr = env.tr
        first = tr.on_frame(offer(data))
        rng = rnd(5)
        parts = blocks(data)
        out: list[Effect] = []
        bad_len = tr.on_frame(link.RxData(5, 0, parts[0][:-1]))
        bad_len2 = tr.on_frame(link.RxData(5, 23, b"x" * 100))  # last block is 45 bytes
        bad_idx = tr.on_frame(link.RxData(5, 200, b"x" * 100))
        bad_xid = tr.on_frame(link.RxData(6, 0, parts[0]))
        order = list(range(len(parts)))
        rng.shuffle(order)
        lost = set(rng.sample(order, 6))
        for i in order:
            if i not in lost:
                out += tr.on_frame(link.RxData(5, i, parts[i]))
        mid = env.store.open(
            ("DL1ABC-1", 5, digest(data)), ObjectMeta(3, 0, len(data), 100, "a.bin")
        )
        for i in lost:
            out += tr.on_frame(link.RxData(5, i, parts[i]))
            out += tr.on_frame(link.RxData(5, i, parts[i]))
        done = [e for e in out if isinstance(e, Send) and e.frame[2] == link.Op.RX_DONE]
        acks = [f[5] for f in sends(out) if f[2] == link.Op.RX_ACK]
        st = stored(out)
        got = env.store.read(st[0].object_id) if st else None
        return [
            (
                "in: RX_OFFER is answered with RX_HAVE, all zero for a new object",
                sends(first) == [link.build_rx_have(5, bytes(32))],
            ),
            ("in: a wrong length is not acknowledged or stored", bad_len == [] and bad_len2 == []),
            (
                "in: an index past the end and a foreign number are ignored",
                bad_idx == [] and bad_xid == [],
            ),
            (
                "in: every block is acknowledged, duplicates again",
                sorted(set(acks)) == list(range(len(parts))) and len(acks) > len(parts),
            ),
            (
                "in: the map on disk had all blocks that were acknowledged",
                mid is not None and sum(b.bit_count() for b in mid) == len(parts) - len(lost),
            ),
            (
                "in: last block ends with RX_DONE 0 and one Stored",
                len(done) == 1
                and done[0].frame == link.build_rx_done(5, digest_ok=True)
                and len(st) == 1,
            ),
            (
                "in: the stored object equals the sent one",
                got is not None and got[1] == data and got[0].name == "a.bin",
            ),
            (
                "in: progress ends with done",
                progress(out)[-1].state == "done" and progress(out)[-1].done == len(parts),
            ),
            (
                "in: RX_DONE is the last frame after the last ACK",
                ops(out)[-2:] == [link.Op.RX_ACK, link.Op.RX_DONE],
            ),
            ("in: frames within the limit", frames_ok(out)),
        ]


def _incoming_restart() -> list[Case]:
    data = rnd(6).randbytes(1000)
    parts = blocks(data)
    with tempfile.TemporaryDirectory() as d:
        env = Env(Path(d))
        env.tr.on_frame(offer(data))
        for i in (1, 3, 4):
            env.tr.on_frame(link.RxData(5, i, parts[i]))
        env.again()  # restart in the middle
        eff = env.tr.on_frame(offer(data))
        have = sends(eff)[0][5:]
        rest = []
        for i in (0, 2, 5, 6, 7, 8, 9):
            rest += env.tr.on_frame(link.RxData(5, i, parts[i]))
        st = stored(rest)
        got = env.store.read(st[0].object_id) if st else None
        # take-over: a second Transfers on the same store sees the first one's blocks
        env2 = Env(Path(d) / "t")
        env2.tr.on_frame(offer(data))
        env2.tr.on_frame(link.RxData(5, 0, parts[0]))
        other = Transfers(env2.store, env2.clock, env2.xids)
        taken = other.on_frame(offer(data))
        # the finished object is offered again, after a restart too
        env.again()
        fin = env.tr.on_frame(offer(data))
        return [
            (
                "in: restart in the middle: RX_HAVE tells the blocks on disk",
                have[0] == 0b01011000 and have[1] == 0,
            ),
            (
                "in: the transfer ends after the restart with the right bytes",
                got is not None and got[1] == data,
            ),
            (
                "in: take-over: a new Transfers reports the blocks of the old one",
                sends(taken)[0][5] == 0b10000000,
            ),
            (
                "in: finished object offered again: RX_HAVE full and RX_DONE 0",
                ops(fin) == [link.Op.RX_HAVE, link.Op.RX_DONE]
                and sends(fin)[0][5:7] == b"\xff\xc0"
                and sends(fin)[1] == link.build_rx_done(5, digest_ok=True),
            ),
            ("in: still only one object on disk", len(env.store.list()) == 1),
        ]


def _incoming_wrong_digest() -> list[Case]:
    data = rnd(7).randbytes(450)
    forged = link.RxOffer(5, "DL1ABC-1", Kind.FILE, 0, 450, 100, bytes(8), "x")
    with tempfile.TemporaryDirectory() as d:
        env = Env(Path(d))
        env.tr.on_frame(forged)
        out: list[Effect] = []
        for i, b in enumerate(blocks(data)):
            out += env.tr.on_frame(link.RxData(5, i, b))
        return [
            (
                "in: wrong digest: RX_DONE 1, failed, nothing stored",
                link.build_rx_done(5, digest_ok=False) in sends(out)
                and progress(out)[-1].reason == Reason.DIGEST_WRONG
                and env.store.list() == []
                and stored(out) == [],
            ),
        ]


class FailingPut(DiskStore):
    def put(self, key: ObjectKey, index: int, data: bytes) -> None:
        raise StoreError("disk full")


def _store_refuses() -> list[Case]:
    data = bytes(300)
    with tempfile.TemporaryDirectory() as d:
        env = Env(Path(d), limits=(1, 250_000, 50_000_000))
        first = env.tr.on_frame(offer(data, 5))
        second = env.tr.on_frame(offer(bytes(301), 6))
        env2 = Env(Path(d) / "b")
        env2.store = FailingPut(Path(d) / "b", clock=env2.clock)
        env2.tr = Transfers(env2.store, env2.clock, env2.xids)
        env2.tr.on_frame(offer(data, 7))
        put = env2.tr.on_frame(link.RxData(7, 0, bytes(100)))
        env3 = Env(Path(d) / "c", limits=(10, 250_000, 50_000_000))
        env3.tr.on_frame(offer(data, 8))
        c = env3.tr.cancel(Direction.INCOMING, 8)
        again = env3.tr.cancel(Direction.INCOMING, 8)
        return [
            ("in: the first offer is accepted", ops(first) == [link.Op.RX_HAVE]),
            (
                "in: a store that refuses gets CANCEL incoming, state refused",
                sends(second) == [link.build_cancel(6, 1)]
                and progress(second)[-1].state == "refused",
            ),
            (
                "in: a store that cannot keep a block: CANCEL and no ACK",
                sends(put) == [link.build_cancel(7, 1)] and progress(put)[0].state == "failed",
            ),
            (
                "in: cancel by the user sends CANCEL incoming and drops the part",
                sends(c) == [link.build_cancel(8, 1)] and again == [],
            ),
        ]


def _incoming_state_and_hostile() -> list[Case]:
    data = bytes(300)
    out: list[Case] = []
    with tempfile.TemporaryDirectory() as d:
        env = Env(Path(d))
        env.tr.on_frame(offer(data, 5))
        done = env.tr.on_frame(link.RxState(5, State.DONE, 0, 3, 3))
        other = env.tr.on_frame(link.RxState(9, State.FAILED, 0, 0, 0))
        prog = env.tr.on_frame(link.RxState(5, State.IN_PROGRESS, 0, 1, 3))
        failed = env.tr.on_frame(link.RxState(5, State.FAILED, Reason.TIMEOUT, 1, 3))
        late = env.tr.on_frame(link.RxData(5, 0, bytes(100)))
        out.append(("in: RX_STATE done does not finish by itself", done == []))
        out.append(("in: RX_STATE of another number is ignored", other == []))
        out.append(
            (
                "in: RX_STATE in progress goes to the caller",
                progress(prog)[0].state == "in_progress",
            )
        )
        out.append(
            (
                "in: RX_STATE failed goes to the caller and closes it",
                progress(failed)[0].reason == Reason.TIMEOUT and late == [],
            )
        )
        bad = [
            offer(data, 0),
            offer(b"", 5),
            link.RxOffer(5, "A", Kind.FILE, 0, 25001, 100, bytes(8), ""),
            link.RxOffer(5, "A", Kind.VOICE, 0, 9001, 100, bytes(8), ""),
            link.RxOffer(5, "A", Kind.FILE, 0, 100, 0, bytes(8), ""),
            link.RxOffer(5, "A", Kind.FILE, 0, 100, 255, bytes(8), ""),
            link.RxOffer(5, "A", Kind.FILE, 0, 25000, 50, bytes(8), ""),
            link.RxOffer(5, "", Kind.FILE, 0, 100, 100, bytes(8), ""),
        ]
        res = [env.tr.on_frame(b) for b in bad]
        out.append(("in: offer with xid 0 is ignored", res[0] == []))
        out.append(
            (
                "in: bad offers are cancelled, never stored",
                all(ops(r) == [link.Op.CANCEL] for r in res[1:]) and env.store.list() == [],
            )
        )
        names = ["../../x", "", "\u00e4" * 20, "a/b\\c\x00", "z" * 300]
        for n, name in enumerate(names):
            env.tr.cancel(Direction.INCOMING, 5)
            body = bytes([n]) * 50
            r = env.tr.on_frame(offer(body, 20 + n, sender="../../etc/x", name=name))
            m = progress(r)[0].meta
            out.append(
                (
                    f"in: hostile name {name[:6]!r} becomes data without slash",
                    m is not None
                    and "/" not in m.name
                    and "\\" not in m.name
                    and len(m.name.encode()) <= 40,
                )
            )
        files = [p for p in Path(d).rglob("*") if p.is_file()]
        out.append(
            (
                "in: no file name from the radio",
                all("etc" not in p.name and p.stem != "x" for p in files),
            )
        )
    return out


def _clock_jumps() -> list[Case]:
    data = bytes(300)
    with tempfile.TemporaryDirectory() as d:
        env = Env(Path(d))
        env.tr.on_frame(offer(data, 5))
        env.clock.now -= 3600
        quiet = env.tr.tick()
        env.clock.now += 599
        quiet2 = env.tr.tick()
        env.clock.now += 2
        timeout = env.tr.tick()
        env2 = Env(Path(d) / "b")
        env2.tr.on_frame(offer(data, 5))
        env2.clock.now += 10_000_000
        jump = env2.tr.tick()
        env3 = Env(Path(d) / "c")
        env3.tr.on_frame(offer(data, 5))
        env3.tr.node_lost()
        env3.clock.now += 10_000
        lost = env3.tr.tick()
        env4 = Env(Path(d) / "d")
        env4.xids.values = [9, 9, 9, 10]
        a, _ = env4.tr.start("X", Kind.FILE, 0, "f", data)
        env4.tr.on_frame(link.TxState(a, State.DONE, 0, 3, 3))
        b, _ = env4.tr.start("X", Kind.FILE, 0, "f", data)
        return [
            (
                "clock: going back restarts the idle count, no timeout",
                quiet == [] and quiet2 == [] and progress(timeout)[0].reason == Reason.TIMEOUT,
            ),
            (
                "clock: a jump of years ends the idle transfer once, without an exception",
                [p.state for p in progress(jump)] == ["failed"],
            ),
            ("clock: no timer runs while the link is down", lost == []),
            ("clock: a transfer number is not used again within 10 minutes", a == 9 and b == 10),
        ]


def _fuzz() -> list[Case]:
    rng = rnd(20261219)
    named = 0
    other = 0
    bad_frames = 0
    with tempfile.TemporaryDirectory() as d:
        env = Env(Path(d), limits=(10_000, 10**9, 10**9))
        tr = env.tr
        data = rnd(8).randbytes(900)
        for n in range(20_000):
            env.clock.now += rng.choice([0.0, 0.5, 5.0, -20.0, 700.0])
            pick = rng.random()
            try:
                if pick < 0.35:
                    raw = bytes(
                        [link.LINK_TYPE, rng.randrange(3, 40), rng.choice(list(link.Op))]
                    ) + rng.randbytes(rng.randrange(0, 60))
                    frame = link.parse_node_frame(raw)
                elif pick < 0.7:
                    frame = _random_frame(rng, data)
                else:
                    frame = None
                    if n % 50 == 0:
                        try:
                            tr.start("DL9ZZZ-1", Kind.FILE, 0, "f", data)
                        except TransferError:  # busy, or a block length that needs > 255 blocks
                            named += 1
                effects = tr.on_frame(frame) if frame is not None else []
                effects += tr.tick()
                if n % 997 == 0:
                    tr.node_lost()
                if n % 1500 == 0:
                    env.again()
                if not frames_ok(effects):
                    bad_frames += 1
            except link.NodeFrameError:
                named += 1
            except Exception:  # the test counts every other exception
                other += 1
    return [
        ("fuzz: 20,000 random frames raise only the named exceptions", other == 0 and named > 0),
        ("fuzz: every frame sent is a valid frame", bad_frames == 0),
    ]


def _random_frame(rng: random.Random, data: bytes) -> link.NodeFrame:  # noqa: PLR0911  # one return per frame type
    xid = rng.choice([0, 1, 5, 11, 12, 65535, rng.randrange(0, 65536)])
    idx = rng.choice([0, 1, 9, 254, 255, rng.randrange(0, 256)])
    kind = rng.choice([Kind.FILE, Kind.IMAGE, Kind.VOICE])
    state = rng.choice(list(State))
    pick = rng.randrange(7)
    if pick == 0:
        return link.TxNeed(xid, idx, rng.randrange(0, 256))
    if pick == 1:
        return link.TxState(
            xid, state, rng.randrange(0, 256), rng.randrange(0, 256), rng.randrange(0, 256)
        )
    if pick == 2:
        sender = rng.choice(["DL1ABC-1", "../x", "", "\u00e4\x00", "A" * 40])
        size = rng.choice([1, 100, 900, 25000, 0, 99999, rng.randrange(0, 30000)])
        return link.RxOffer(
            xid,
            sender,
            kind,
            rng.randrange(0, 256),
            size,
            rng.choice([1, 100, 180, 0, 255]),
            rng.choice([digest(data), bytes(8)]),
            rng.choice(["a", "../b", ""]),
        )
    if pick == 3:
        return link.RxData(xid, idx, rng.randbytes(rng.choice([0, 1, 100, 180, 181])))
    if pick == 4:
        return link.RxState(xid, state, rng.randrange(0, 256), idx, idx)
    if pick == 5:
        return link.State_(
            1,
            rng.choice(list(link.ListenMode)),
            link.Feature(rng.randrange(0, 32)),
            rng.randrange(0, 256),
            1,
            1,
            1,
            1,
            rng.choice([0, 11, xid]),
            rng.choice([0, 5, xid]),
            "X",
        )
    return link.ErrorFrame(rng.choice([3, 4, 6, 7, 10]), xid, rng.randrange(0, 256))


def _busy(tr: Transfers, xid: int) -> list[Effect]:
    return tr.on_frame(link.ErrorFrame(int(link.Op.TX_START), xid, Reason.OTHER_TRANSFER_RUNNING))


def _outgoing_busy_more() -> list[Case]:
    data = bytes(500)
    with tempfile.TemporaryDirectory() as d:
        # node lost / STATE while waiting for a busy node
        e4 = Env(Path(d) / "e4")
        t4, c4 = e4.tr, e4.clock
        x4, _ = t4.start("DL9ZZZ-1", Kind.FILE, 0, "f", data)
        _busy(t4, x4)
        t4.node_lost()
        c4.now += 5000
        lost_tick = t4.tick()
        back = t4.on_frame(NODE)  # node forgot it
        c4.now += 10
        again4 = _busy(t4, x4)
        mc4 = t4.on_frame(
            link.State_(
                1, link.ListenMode.MC4, link.Feature(0), 100, 2400, 0, 0, 0, 0, 0, "DK5EN-1"
            )
        )
        # ERROR 2 in a transfer the node runs does not restart or fail it
        e5 = Env(Path(d) / "e5")
        t5, c5 = e5.tr, e5.clock
        x5, _ = t5.start("DL9ZZZ-1", Kind.FILE, 0, "f", data)
        t5.on_frame(link.TxNeed(x5, 0, 1))
        c5.now += 121
        retry = t5.tick()  # TX_START again
        in_run = _busy(t5, x5)
        c5.now += 1
        after = t5.tick()
        goes = t5.on_frame(link.TxNeed(x5, 1, 1))
        return [
            (
                "busy: link down while waiting announces once, STATE restarts the busy count",
                [p.state for p in progress(lost_tick)] == ["waiting"]
                and ops(back) == [link.Op.TX_START]
                and [(p.state, p.reason) for p in progress(again4)] == [("waiting", 2)],
            ),
            (
                "busy: STATE in mode 4 fails a waiting transfer",
                [p.state for p in progress(mc4)] == ["failed"],
            ),
            ("busy: resent TX_START for a running transfer", ops(retry) == [link.Op.TX_START]),
            (
                "busy: late ERROR 2 in a running transfer changes nothing",
                in_run == [] and after == [] and ops(goes) == [link.Op.TX_DATA],
            ),
        ]


def _outgoing_busy() -> list[Case]:
    data = bytes(500)
    with tempfile.TemporaryDirectory() as d:
        env = Env(Path(d))
        tr, clk = env.tr, env.clock
        xid, eff = tr.start("DL9ZZZ-1", Kind.FILE, 0, "f", data)
        start = sends(eff)[0]
        clk.now += 1
        first = _busy(tr, xid)
        resent: list[list[Effect]] = []
        for _ in range(5):  # silent-node counter must not run: 50 s > 3 x 10 s
            clk.now += 10
            resent.append(tr.tick())
            again = _busy(tr, xid)
        early = tr.tick()
        clk.now += 10
        accepted = tr.on_frame(link.TxNeed(xid, 0, 1))
        clk.now += 11  # the normal first timer, fresh after the accept
        quiet = tr.tick()
        # ten minutes in all, then failed with reason 2
        e2 = Env(Path(d) / "b")
        t2, c2 = e2.tr, e2.clock
        x2, _ = t2.start("DL9ZZZ-1", Kind.FILE, 0, "f", data)
        _busy(t2, x2)
        n = 0
        last: list[Progress] = []
        while not last and n < 100:
            c2.now += 10
            _busy(t2, x2)
            last = progress(t2.tick())
            n += 1
        later = t2.tick()
        # cancel while waiting: no CANCEL, number stays reserved
        e3 = Env(Path(d) / "c")
        t3 = e3.tr
        x3, _ = t3.start("DL9ZZZ-1", Kind.FILE, 0, "f", data)
        _busy(t3, x3)
        cx = t3.cancel(Direction.OUTGOING, x3)
        again3 = t3.start("DL9ZZZ-1", Kind.FILE, 0, "f", data)[0]
        # other reasons end it at once, also while waiting
        reasons = []
        for op, why in ((link.Op.TX_START, 3), (link.Op.TX_START, 9), (link.Op.TX_START, 1)):
            e = Env(Path(d) / f"r{int(op)}{why}")
            x, _ = e.tr.start("DL9ZZZ-1", Kind.FILE, 0, "f", data)
            _busy(e.tr, x)
            r = e.tr.on_frame(link.ErrorFrame(int(op), x, why))
            reasons.append([(p.state, p.reason) for p in progress(r)])
        return [
            (
                "busy: first ERROR 2 shows waiting with reason 2",
                [(p.state, p.reason) for p in progress(first)] == [("waiting", 2)]
                and sends(first) == [],
            ),
            (
                "busy: the same TX_START again every 10 s, past the silent-node limit",
                all(sends(r) == [start] and progress(r) == [] for r in resent) and early == [],
            ),
            ("busy: repeated ERROR 2 shows nothing new", again == []),
            (
                "busy: accepted by the node, normal timers start fresh",
                [p.state for p in progress(accepted)] == ["in_progress"] and quiet == [],
            ),
            (
                "busy: 10 minutes at most, then failed with reason 2",
                [(p.state, p.reason) for p in last] == [("failed", 2)] and n <= 61 and later == [],
            ),
            (
                "busy: cancel while waiting sends no CANCEL, the number stays reserved",
                [(p.state, p.reason) for p in progress(cx)] == [("cancelled", 7)]
                and sends(cx) == []
                and again3 != x3,
            ),
            (
                "busy: other TX_START reasons still end it",
                reasons == [[("failed", 3)], [("failed", 9)], [("failed", 1)]],
            ),
        ]


def _blocked() -> list[Case]:
    data = bytes(300)
    blocked: set[str] = set()

    def is_blocked(call: str) -> bool:
        return call in blocked

    with tempfile.TemporaryDirectory() as d:
        env = Env(Path(d))
        tr = Transfers(env.store, env.clock, env.xids, is_blocked=is_blocked)
        tr.on_frame(NODE)
        blocked.add("DL1ABC-1")
        offered = tr.on_frame(offer(data, 5, sender="DL1ABC-1"))
        same = tr.on_frame(offer(data, 5, sender=" DL1ABC-1 "))
        other = tr.on_frame(offer(data, 6, sender="DL2XYZ-1"))
        # blocked while it runs: next frame ends it
        blocked.add("DL2XYZ-1")
        ended = tr.on_frame(link.RxData(6, 0, bytes(100)))
        nothing = tr.on_frame(link.RxData(6, 1, bytes(100)))
        # the same by tick
        blocked.discard("DL2XYZ-1")
        tr.on_frame(offer(data, 7, sender="DL2XYZ-1"))
        blocked.add("DL2XYZ-1")
        by_tick = tr.tick()
        # outgoing is not affected
        blocked.add("DL9ZZZ-1")
        xid, _ = tr.start("DL9ZZZ-1", Kind.FILE, 0, "f", data)
        need = tr.on_frame(link.TxNeed(xid, 0, 1))
        # a blocked offer left no ledger entry: the store accepts it later
        blocked.clear()
        later = tr.on_frame(offer(data, 5, sender="DL1ABC-1"))
        return [
            (
                "blocked: offer answered with CANCEL incoming only, no Progress",
                sends(offered) == [link.build_cancel(5, 1)] and progress(offered) == [],
            ),
            (
                "blocked: the sender name is cleaned before the check",
                sends(same) == [link.build_cancel(5, 1)] and progress(same) == [],
            ),
            ("blocked: another sender is accepted", ops(other) == [link.Op.RX_HAVE]),
            (
                "blocked: running transfer ends on the next frame",
                sends(ended) == [link.build_cancel(6, 1)]
                and [(p.state, p.reason) for p in progress(ended)] == [("cancelled", 7)]
                and nothing == [],
            ),
            (
                "blocked: running transfer ends on the tick",
                sends(by_tick) == [link.build_cancel(7, 1)]
                and [p.state for p in progress(by_tick)] == ["cancelled"],
            ),
            ("blocked: outgoing transfers are not affected", ops(need) == [link.Op.TX_DATA]),
            (
                "blocked: no ledger entry, a later offer is accepted",
                ops(later) == [link.Op.RX_HAVE],
            ),
        ]


def _repeated_refusal() -> list[Case]:
    data = bytes(300)
    with tempfile.TemporaryDirectory() as d:
        env = Env(Path(d), limits=(1, 250_000, 50_000_000))
        env.tr.on_frame(offer(data, 5))
        first = env.tr.on_frame(offer(bytes(301), 6))
        second = env.tr.on_frame(offer(bytes(301), 6))
        third = env.tr.on_frame(offer(bytes(302), 7))
        return [
            (
                "refused: the first refusal shows a row",
                [p.state for p in progress(first)][-1:] == ["refused"],
            ),
            (
                "refused: the same offer again gets CANCEL but no new row",
                sends(second) == [link.build_cancel(6, 1)] and progress(second) == [],
            ),
            (
                "refused: another object still shows",
                [p.state for p in progress(third)][-1:] == ["refused"],
            ),
        ]


def run_mc5_transfer_tests() -> bool:
    """Run the transfer suite; return True iff every case passed."""
    results: list[Case] = []
    for part in (
        _outgoing_basic, _outgoing_loss, _outgoing_retry, _outgoing_node_lost,
        _incoming_full, _incoming_restart, _incoming_wrong_digest, _store_refuses,
        _incoming_state_and_hostile, _clock_jumps, _fuzz,
        _outgoing_busy, _outgoing_busy_more, _blocked, _repeated_refusal,
    ):  # fmt: skip
        results.extend(part())
    for label, passed in results:
        if not passed:
            print(f"    FAIL | {label}")
    ok = all(p for _, p in results)
    print(f"mc5_transfer: {'PASS' if ok else 'FAIL'} ({len(results)} cases)")
    return ok

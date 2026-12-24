"""Suite for the order of own texts on air (MeshCom 5): one unanswered text at a time, whole
pieces, queue by priority, a failed piece, the signature of a text whose SENT is lost, the inbox.

Offline: the fake node of `mc5_service_fake.py` models `opSendText` (one collect buffer, piece 0
starts a text, a hole is dropped, the last 4 texts are remembered for 60 s). Most checks read what
went "on air" there, not the service's insides.
"""

from __future__ import annotations

import asyncio
import logging
import random
import tempfile
from itertools import groupby
from pathlib import Path
from typing import Any, cast

import httpx

from .ble_client_mc5 import Mc5ClientMixin
from .ble_client_remote import BLEServiceError
from .mc5 import link, proof
from .mc5.service_send import REPEAT_AFTER_S
from .mc5.service_text import Message, OwnTexts
from .mc5.service_view import Mc5Error
from .mc5_service_fake import Cases, Env, f_error, f_sent, f_state, msg_dict

LONG = 500  # several SEND_TEXT pieces


def air(env: Env) -> list[str]:
    return [t["text"] for t in env.node.texts]


def refs(env: Env) -> list[int]:
    return [int.from_bytes(f[3:5], "little") for f in env.node.ops(link.Op.SEND_TEXT)]


def runs(env: Env) -> int:
    return len([k for k, _ in groupby(refs(env))])


def state_of(env: Env, text_id: str) -> tuple[str, str | None]:
    last = [p for p in env.names("mc5:text") if p["id"] == text_id][-1]
    return last["state"], last["reason"]


def slow(env: Env) -> None:
    """Every piece is a point where other tasks run."""
    real = env.node.send_frame

    async def hook(frame: bytes) -> bool:
        taken = await real(frame)
        await asyncio.sleep(0)
        return taken

    env.svc._send_frame = hook


async def _post(env: Env, text: str, prio: int = 0, *, sign: bool = False) -> dict[str, Any]:
    return await env.svc.send_text_tracked("9999", text, prio, sign=sign)


async def _order_cases(tmp: Path) -> Cases:
    out: Cases = []
    env = await Env(tmp, "o1.db").open()
    await env.online()
    slow(env)
    a, b = "A" * LONG, "B" * LONG
    ra, rb = await asyncio.gather(_post(env, a), _post(env, b))
    out.append(
        (
            "two POSTs at once: only the pieces of the first text went out, the second waits",
            len(set(refs(env))) == 1 and state_of(env, rb["id"]) == ("waiting", None),
        )
    )
    await env.node.pump(env.svc)
    out.append(
        (
            "... then both on air once, whole, in order, the node dropped nothing",
            air(env) == [a, b] and env.node.errors == [] and runs(env) == 2,
        )
    )
    out.append(
        (
            "... both sent",
            state_of(env, ra["id"])[0] == "sent" and state_of(env, rb["id"])[0] == "sent",
        )
    )
    # a repeat running while a POST comes in
    env = await Env(tmp, "o2.db").open()
    await env.online()
    env.node.lose_sent = 1
    await _post(env, a)
    await env.node.pump(env.svc)
    env.advance(REPEAT_AFTER_S + 1)
    slow(env)
    _, rb = await asyncio.gather(env.svc.tick(), _post(env, b))
    out.append(
        (
            "a repeat and a POST at once: nothing of the new text between the pieces",
            rb["ref"] not in refs(env),
        )
    )
    await env.node.pump(env.svc)
    out.append(("... the repeat is answered, then the new text goes", air(env) == [a, b]))
    return out


async def _queue_cases(tmp: Path) -> Cases:
    out: Cases = []
    env = await Env(tmp, "q1.db").open()
    await env.online()
    env.node.lose_sent = 1
    a = await _post(env, "A", 1)
    await env.node.pump(env.svc)
    c, d, e = await _post(env, "C", 0), await _post(env, "D", 1), await _post(env, "E", 1)
    out.append(
        (
            "a text with an unanswered one ahead returns at once and waits",
            len(set(refs(env))) == 1
            and all(state_of(env, x["id"]) == ("waiting", None) for x in (c, d, e)),
        )
    )
    env.advance(REPEAT_AFTER_S + 0.5)
    await env.svc.tick()
    await env.node.pump(env.svc)
    out.append(
        (
            "answer of the repeat frees the queue: priority first, then age",
            air(env) == ["A", "D", "E", "C"],
        )
    )
    out.append(("... all four sent", state_of(env, a["id"])[0] == "sent"))
    return out


async def _priority_cases(tmp: Path) -> Cases:
    out: Cases = []
    env = await Env(tmp, "q2.db").open()
    await env.online()
    env.node.lose_sent = 1
    low = await _post(env, "low", 0)
    await env.node.pump(env.svc)
    high = await _post(env, "high", 2)
    out.append(
        (
            "higher priority: the lower one gets no repeats (no_answer), the higher goes at once",
            state_of(env, low["id"]) == ("not_confirmed", "no_answer") and high["ref"] in refs(env),
        )
    )
    n = len(refs(env))
    await env.node.pump(env.svc)
    env.advance(REPEAT_AFTER_S + 1)
    await env.svc.tick()
    await env.node.pump(env.svc)
    out.append(
        (
            "... each text once on air, the low one never repeated",
            air(env) == ["low", "high"] and refs(env).count(low["ref"]) == n - 1,
        )
    )
    # 50 s: no repeat later, whatever the tick rhythm
    env = await Env(tmp, "q3.db").open()
    await env.online()
    env.node.lose_sent = 1
    t = await _post(env, "slow tick")
    await env.node.pump(env.svc)
    per_try = len(refs(env))
    counts = []
    for _ in range(4):  # one tick every 25 s
        env.advance(25)
        await env.svc.tick()
        counts.append(len(refs(env)))
    out.append(
        (
            "ticks 25 s apart: repeats at 25 s and 50 s, none after 50 s",
            counts == [per_try * 2, per_try * 3, per_try * 3, per_try * 3]
            and state_of(env, t["id"]) == ("not_confirmed", "no_answer"),
        )
    )
    # the repeat gets the same SENT: sent, once on air
    env = await Env(tmp, "q4.db").open()
    await env.online()
    env.node.lose_sent = 1
    t = await _post(env, "answer lost", 1)
    await env.node.pump(env.svc)
    env.advance(REPEAT_AFTER_S + 0.5)
    await env.svc.tick()
    await env.node.pump(env.svc)
    out.append(
        (
            "SENT lost: the repeat fetches it, sent, one message on air",
            state_of(env, t["id"])[0] == "sent" and air(env) == ["answer lost"],
        )
    )
    return out


async def _condition_cases(tmp: Path) -> Cases:
    out: Cases = []
    env = await Env(tmp, "c1.db").open()
    await env.online()
    env.node.lose_sent = 1
    a = await _post(env, "first")
    await env.node.pump(env.svc)
    b = await _post(env, "second")
    env.connected = False
    await env.svc.tick()
    out.append(
        (
            "link lost: the unanswered one is not_confirmed, the queued one not_sent",
            state_of(env, a["id"]) == ("not_confirmed", "link_lost")
            and state_of(env, b["id"])[0] == "not_sent"
            and b["ref"] not in refs(env)
            and air(env) == ["first"],
        )
    )
    env = await Env(tmp, "c2.db").open()
    await env.online()
    env.node.lose_sent = 1
    await _post(env, "first", 1)
    await env.node.pump(env.svc)
    b = await _post(env, "emcom", 1)
    await env.svc.on_node_bytes(f_state(listen=4, feats=0))
    await env.svc.tick()
    out.append(
        (
            "node left mode 5: the queued text is not_sent, reason named, nothing on air",
            state_of(env, b["id"]) == ("not_sent", "not_listening_mc5")
            and b["ref"] not in refs(env),
        )
    )
    # dismiss
    env = await Env(tmp, "c3.db").open()
    await env.online()
    env.node.lose_sent = 1
    await _post(env, "first")
    await env.node.pump(env.svc)
    q = await _post(env, "dismissed")
    keep = await _post(env, "kept")
    await env.svc.dismiss_text(q["id"])
    env.advance(REPEAT_AFTER_S + 0.5)
    await env.svc.tick()
    await env.node.pump(env.svc)
    out.append(
        (
            "a dismissed queued text never goes out, the next one does",
            air(env) == ["first", "kept"] and state_of(env, keep["id"])[0] == "sent",
        )
    )
    # dismiss while its pieces go out
    env = await Env(tmp, "c4.db").open()
    await env.online()
    real = env.node.send_frame
    seen: list[int] = []

    async def hook(frame: bytes) -> bool:
        taken = await real(frame)
        seen.append(1)
        if len(seen) == 2:
            for shown in env.svc.state()["texts"]:
                await env.svc.dismiss_text(shown["id"])
        return taken

    env.svc._send_frame = hook
    await _post(env, "D" * LONG)
    second = await _post(env, "after dismiss")
    await env.node.pump(env.svc)
    out.append(
        (
            "dismiss while the pieces go out: no mix, no error, the next text goes whole",
            "after dismiss" in air(env)
            and all(x in ("after dismiss", "D" * LONG) for x in air(env))
            and env.node.errors == []
            and state_of(env, second["id"])[0] == "sent",
        )
    )
    return out


async def _piece_cases(tmp: Path) -> Cases:
    out: Cases = []
    env = await Env(tmp, "p1.db").open()
    await env.online()
    real = env.node.send_frame
    sent_pieces = 0
    fail_at = 2

    async def flaky(frame: bytes) -> bool | None:
        nonlocal sent_pieces
        sent_pieces += 1
        if sent_pieces == fail_at:
            return False
        return await real(frame)

    env.svc._send_frame = flaky
    a = await _post(env, "F" * LONG)
    n = len(refs(env))
    out.append(
        (
            "a failed piece of the first try: not_confirmed link_lost, stop",
            n == 1 and state_of(env, a["id"]) == ("not_confirmed", "link_lost"),
        )
    )
    env.advance(REPEAT_AFTER_S * 5)
    await env.svc.tick()
    out.append(("... never repeated", len(refs(env)) == n and air(env) == []))
    env.svc._send_frame = real
    b = await _post(env, "next")
    await env.node.pump(env.svc)
    out.append(
        (
            "... the next text goes out whole under its own reference",
            air(env) == ["next"] and state_of(env, b["id"])[0] == "sent",
        )
    )
    return out


async def _repeat_break_cases(tmp: Path) -> Cases:
    out: Cases = []
    env = await Env(tmp, "p2.db").open()
    await env.online()
    real = env.node.send_frame
    env.node.lose_sent = 5
    a = await _post(env, "R" * LONG)
    await env.node.pump(env.svc)
    per_try = len(refs(env))
    calls = 0

    async def breaks(frame: bytes) -> bool | None:
        nonlocal calls
        calls += 1
        return False if calls == 2 else await real(frame)

    env.svc._send_frame = breaks
    env.advance(REPEAT_AFTER_S + 0.5)
    await env.svc.tick()
    after = len(refs(env))
    env.advance(REPEAT_AFTER_S * 3)
    await env.svc.tick()
    out.append(
        (
            "a repeat breaks in the middle: stop for good, no restart, not_confirmed",
            after == per_try + 1
            and len(refs(env)) == after
            and state_of(env, a["id"]) == ("not_confirmed", "link_lost"),
        )
    )
    # unknown outcome of the only piece
    env = await Env(tmp, "p3.db").open()
    await env.online()
    real = env.node.send_frame

    async def unknown(frame: bytes) -> bool | None:
        await real(frame)  # it arrived, the answer did not
        return None

    env.svc._send_frame = unknown
    a = await _post(env, "maybe")
    out.append(
        (
            "unknown outcome: not_confirmed link_lost, no repeat",
            state_of(env, a["id"]) == ("not_confirmed", "link_lost") and len(refs(env)) == 1,
        )
    )
    await env.node.pump(env.svc)
    out.append(
        (
            "... a later SENT still makes it sent",
            state_of(env, a["id"])[0] == "sent" and air(env) == ["maybe"],
        )
    )
    return out


async def _refuse_cases(tmp: Path) -> Cases:
    out: Cases = []
    env = await Env(tmp, "p4.db").open()
    await env.online()
    env.node.up = False
    refused = False
    try:
        await _post(env, "none")
    except Mc5Error as exc:
        refused = exc.status == 409
    out.append(
        (
            "surely not sent, nothing ahead: 409 and no entry",
            refused and not env.svc.state()["texts"],
        )
    )
    env.node.up = True
    env.node.lose_sent = 1
    await _post(env, "ahead")
    await env.node.pump(env.svc)
    env.node.up = False
    queued = await _post(env, "queued")
    out.append(("a queued text returns at once", queued["id"] != ""))
    env.node.up = True
    return out


async def _sign_cases(tmp: Path) -> Cases:
    out: Cases = []
    env = await Env(tmp, "s1.db").open()
    await env.online()
    await env.svc.own_key(replace=False)
    env.node.lose_sent = 1
    t = await _post(env, "signed", 1, sign=True)
    await env.node.pump(env.svc)
    env.advance(REPEAT_AFTER_S + 0.5)
    await env.svc.tick()
    await env.node.pump(env.svc)
    env.advance(61)
    await env.svc.tick()
    frames = env.node.ops(link.Op.PROOF_TX)
    items = proof.parse_proof_body(frames[0][5:]).items if frames else []
    out.append(
        (
            "signed text, SENT lost: the repeat fetches it, exactly one signature",
            state_of(env, t["id"])[0] == "sent" and len(frames) == 1 and len(items) == 1,
        )
    )
    # SENT never comes
    env = await Env(tmp, "s2.db").open()
    await env.online()
    await env.svc.own_key(replace=False)
    env.node.lose_sent = 99
    t = await _post(env, "never answered", 1, sign=True)
    for _ in range(8):
        env.advance(REPEAT_AFTER_S + 0.5)
        await env.svc.tick()
        await env.node.pump(env.svc)
    env.advance(700)
    await env.svc.tick()
    out.append(
        (
            "SENT never comes: not_confirmed, no signature",
            state_of(env, t["id"]) == ("not_confirmed", "no_answer")
            and not env.node.ops(link.Op.PROOF_TX),
        )
    )
    # an own echo never makes a text sent
    await env.svc.on_mesh_message(
        {"data": msg_dict("DK5EN-1", "9999", "[EMCOM] never answered", 0x0A0000AA)}
    )
    out.append(
        (
            "the echo of the words does not make it sent",
            state_of(env, t["id"])[0] == "not_confirmed",
        )
    )
    # OwnTexts: the echo is kept for the repeats (50 s) and matched by the id of SENT
    now = [1000.0]
    own = OwnTexts(lambda: now[0])
    own.expect(7)
    own.on_echo(Message("DK5EN-1", "9999", 0x0A000010, 1, "x", 1))
    now[0] += 50
    own.expire()
    got = own.on_sent(7, 1, 0x0A000010)
    own.expect(8)
    own.on_echo(Message("DK5EN-1", "9999", 0x0A000020, 1, "same words", 1))
    other = own.on_sent(8, 1, 0x0A000030)
    out.append(
        (
            "echo kept 50 s; only the id from SENT matches, not the words",
            got is not None and got.msg_id == 0x0A000010 and other is None,
        )
    )
    return out


def _lossy(env: Env, rng: random.Random) -> Any:
    real = env.node.send_frame

    async def lossy(frame: bytes) -> bool | None:
        r = rng.random()
        if r < 0.06:
            return False
        if r < 0.10:
            await real(frame)  # arrived, unknown to the app
            return None
        if r < 0.13:
            return None  # lost, unknown to the app
        return await real(frame)

    return lossy


async def _random_case(tmp: Path) -> Cases:
    """Many texts, lost pieces, lost SENT, reconnects, ticks: the invariants hold."""
    rng = random.Random(20261219)  # noqa: S311 - a seeded test generator, not a secret
    env = await Env(tmp, "r.db").open()
    await env.online()
    await env.svc.own_key(replace=False)
    real = env.node.send_frame
    env.svc._send_frame = _lossy(env, rng)
    posted: dict[str, str] = {}
    refused: set[str] = set()
    dismissed: set[str] = set()
    ids: list[str] = []
    for step in range(260):
        r = rng.random()
        if r < 0.35:
            text = f"T{step}:" + "x" * rng.choice([5, 60, 300, 700])
            try:
                res = await _post(env, text, rng.choice([0, 0, 1, 2]), sign=rng.random() < 0.2)
            except Mc5Error:
                refused.add(text)
                continue
            posted[res["id"]] = text
            ids.append(res["id"])
        elif r < 0.75:
            env.advance(rng.choice([0.5, 1, 3, 5.5, 7, 30]))
            await env.svc.tick()
            await env.node.pump(env.svc)
        elif r < 0.82:
            env.connected = False
            await env.svc.tick()
        elif r < 0.9:
            env.connected = True
            await env.online()
        elif r < 0.95:
            env.node.lose_sent += 1
        elif ids:
            gone = rng.choice(ids)
            try:
                await env.svc.dismiss_text(gone)
                dismissed.add(gone)
            except Mc5Error:
                pass
    env.svc._send_frame = real
    env.connected = True
    await env.online()
    for _ in range(500):
        if not any(t["state"] == "waiting" for t in env.svc.state()["texts"]):
            break
        env.advance(REPEAT_AFTER_S + 0.5)
        await env.svc.tick()
        await env.node.pump(env.svc)
    return _random_checks(env, posted, refused, dismissed)


def _random_checks(
    env: Env, posted: dict[str, str], refused: set[str], dismissed: set[str]
) -> Cases:
    final = {p["id"]: p for p in env.names("mc5:text")}
    on_air = air(env)
    return [
        ("random: each text at most once on air", len(on_air) == len(set(on_air))),
        ("random: nothing cut or mixed", set(on_air) <= {*posted.values()} and not env.node.errors),
        (
            "random: sent only if on air",
            all(p["text"] in on_air for p in final.values() if p["state"] == "sent"),
        ),
        (
            "random: not_sent only if not on air",
            all(p["text"] not in on_air for p in final.values() if p["state"] == "not_sent"),
        ),
        ("random: a refused POST is not on air", not (refused & set(on_air))),
        (
            "random: nothing stays waiting",
            not any(p["state"] == "waiting" for i, p in final.items() if i not in dismissed)
            and not any(t["state"] == "waiting" for t in env.svc.state()["texts"]),
        ),
        ("random: the run was not trivial", len(on_air) >= 10 and len(final) >= 40),
    ]


async def _error_cases(tmp: Path) -> Cases:
    env = await Env(tmp, "e.db").open()
    await env.online()
    t = await _post(env, "hi")
    await env.svc.on_node_bytes(f_error(link.Op.SEND_TEXT, t["ref"], 9))
    await env.svc.on_node_bytes(f_sent(t["ref"], 1, 5))
    return [
        (
            "an ERROR ends it: a later SENT does not revive it",
            state_of(env, t["id"])[0] == "not_sent",
        )
    ]


class _Records(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.rows: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.rows.append(record)


class _Probe:
    """Handlers of an inbox under test: they record, and can be held or made to fail."""

    def __init__(self) -> None:
        self.log: list[tuple[str, Any]] = []
        self.hold = False
        self.boom = False
        self.gate = asyncio.Event()

    async def on_frame(self, data: bytes) -> None:
        if self.hold:
            await self.gate.wait()
        if self.boom:
            self.boom = False
            raise RuntimeError("SECRET-handler-text")
        self.log.append(("f", data))

    async def on_text(self, message: dict[str, Any]) -> None:
        if self.hold:
            await self.gate.wait()
        self.log.append(("t", message["msg"]))


def _warnings(records: _Records) -> list[str]:
    return [r.getMessage() for r in records.rows if r.levelno >= logging.WARNING]


async def _inbox_cases(_tmp: Path) -> Cases:
    try:
        from .mc5.inbox import Mc5Inbox
    except ImportError:
        return [("the inbox module exists", False)]
    out: Cases = []
    probe = _Probe()
    records = _Records()
    logging.getLogger().addHandler(records)
    try:
        box = Mc5Inbox(probe.on_frame, probe.on_text, limit=4)
        await box.start()
        box.put_frame(b"1")
        box.put_text({"msg": "a"})
        box.put_frame(b"2")
        box.put_text({"msg": "b"})
        await box.drain()
        out.append(
            (
                "inbox: frames and texts in the order they came",
                probe.log == [("f", b"1"), ("t", "a"), ("f", b"2"), ("t", "b")],
            )
        )
        probe.log.clear()
        probe.hold = True
        box.put_frame(b"1")  # in the handler, blocked
        await asyncio.sleep(0)
        box.put_frame(b"2")
        box.put_text({"msg": "t1"})
        box.put_text({"msg": "t2"})
        box.put_frame(b"3")
        box.put_text({"msg": "SECRET-t3"})  # over the limit: the oldest text goes
        box.put_text({"msg": "t4"})
        said = _warnings(records)
        out.append(
            (
                "inbox: overflow logged once, without text",
                len(said) == 1 and "inbox" in said[0] and "SECRET" not in said[0],
            )
        )
        probe.hold = False
        probe.gate.set()
        await box.drain()
        out.append(
            (
                "inbox: overflow drops the oldest texts, never a frame",
                [v for k, v in probe.log if k == "f"] == [b"1", b"2", b"3"]
                and ("t", "t1") not in probe.log
                and ("t", "t4") in probe.log,
            )
        )
        probe.boom = True
        box.put_frame(b"x")
        box.put_frame(b"y")
        await box.drain()
        out.append(
            ("inbox: a failing handler does not end the worker", probe.log[-1] == ("f", b"y"))
        )
        out.append(
            (
                "inbox: its error is logged without the text",
                not any("SECRET-handler" in w for w in _warnings(records)),
            )
        )
        probe.hold, probe.gate = True, asyncio.Event()
        box.put_frame(b"stuck")
        await asyncio.sleep(0)
        await asyncio.wait_for(box.stop(), 5)
        box.put_frame(b"late")
        out.append(
            (
                "inbox: stop does not hang on a blocked handler; later input is dropped",
                ("f", b"late") not in probe.log,
            )
        )
        out += await _inbox_frames_only(Mc5Inbox, probe, records)
    finally:
        logging.getLogger().removeHandler(records)
    return out


async def _inbox_frames_only(factory: Any, probe: _Probe, records: _Records) -> Cases:
    """Only frames over the limit: the oldest frame goes, and it is said."""
    box = factory(probe.on_frame, probe.on_text, limit=2)
    probe.hold = True
    await box.start()
    before = len(_warnings(records))
    for n in range(5):
        box.put_frame(bytes([n]))
        await asyncio.sleep(0)
    said = len(_warnings(records)) > before
    probe.hold = False
    probe.gate.set()
    await box.stop()
    return [("inbox: only frames over the limit: logged, not silent", said)]


async def _inbox_service_cases(tmp: Path) -> Cases:
    env = await Env(tmp, "ib.db").open()
    if not hasattr(env.svc, "inbox"):
        return [("the service owns an inbox", False)]
    await env.svc.start()
    env.svc.inbox.put_frame(f_state())
    await env.svc.inbox.drain()
    up = env.svc.state()["available"]
    await asyncio.wait_for(env.svc.stop(), 5)
    return [("inbox: a frame put in reaches the service; stop ends both", up is True)]


class _Client(Mc5ClientMixin):
    def __init__(self, up: bool, answer: Any) -> None:
        self._up, self._answer = up, answer

    @property
    def is_connected(self) -> bool:
        return self._up

    async def _request(
        self,
        method: str,
        endpoint: str,
        data: dict[str, Any] | None = None,
        *,
        retries: int = 2,
    ) -> dict[str, Any]:
        if retries != 0:
            raise AssertionError("a MeshCom 5 frame is never sent again by the client")
        if isinstance(self._answer, BaseException):
            raise self._answer
        return cast("dict[str, Any]", self._answer)


def _wrapped(cause: BaseException) -> RuntimeError:
    err = RuntimeError("Connection error")
    err.__cause__ = cause
    return err


async def _outcome_cases(_tmp: Path) -> Cases:
    table: list[tuple[str, bool, Any, bool | None]] = [
        ("not connected", False, {"success": True}, False),
        ("sent", True, {"success": True}, True),
        ("a failed write", True, {"success": False}, None),
        ("HTTP 404", True, BLEServiceError("x", 404), False),
        ("HTTP 409", True, BLEServiceError("x", 409), None),
        ("HTTP 503", True, BLEServiceError("x", 503), None),
        ("connection refused", True, _wrapped(httpx.ConnectError("r")), False),
        ("time-out", True, _wrapped(httpx.ReadTimeout("t")), None),
        ("broken connection", True, _wrapped(httpx.RemoteProtocolError("p")), None),
        ("client stopped", True, httpx.HTTPError("BLE client stopped"), False),
    ]
    out: Cases = []
    for label, up, answer, want in table:
        got = await _Client(up, answer).send_mc5_frame(b"\x4d")
        out.append((f"send_mc5_frame: {label} is {want}", got is want))
    return out


async def run_mc5_send_order_tests() -> bool:
    """Return True iff the order, queue, piece and signature guards of own texts pass."""
    results: Cases = []
    with tempfile.TemporaryDirectory() as raw:
        for i, case in enumerate(
            (
                _order_cases,
                _queue_cases,
                _priority_cases,
                _condition_cases,
                _piece_cases,
                _repeat_break_cases,
                _refuse_cases,
                _sign_cases,
                _random_case,
                _error_cases,
                _inbox_cases,
                _inbox_service_cases,
                _outcome_cases,
            )
        ):
            sub = Path(raw) / f"s{i}"
            sub.mkdir()
            try:
                results += await case(sub)
            except Exception as exc:  # a broken case is a red line, the others still run
                results.append((f"{case.__name__} raised {type(exc).__name__}: {exc}", False))
    for label, ok in results:
        print(f"{'PASS' if ok else 'FAIL'} | {label}")
    passed = sum(1 for _, ok in results if ok)
    print(f"mc5 send order: {passed}/{len(results)} tests passed")
    return passed == len(results)

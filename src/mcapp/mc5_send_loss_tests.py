"""Loss and uncertainty on the way to the node (MeshCom 5): a text is never on air twice unasked,
never called not sent when it may be on air, its signature never vanishes silently, nothing hangs.
"""

from __future__ import annotations

import asyncio
import contextlib
import tempfile
from pathlib import Path
from typing import Any

from .ble_client import BLEStatus, ConnectionState
from .mc5 import link
from .mc5.service_proofs import PROOF_GIVE_UP_S, PROOF_RETRY_S
from .mc5.service_send import REPEAT_AFTER_S, TEXTS_KEEP_S, TEXTS_MAX
from .mc5.service_text import PENDING_TTL_S
from .mc5.service_view import Mc5Error
from .mc5_send_order_tests import LONG, air, refs, state_of
from .mc5_service_fake import Cases, Env, f_error, f_sent, f_state

TEXT = link.Op.SEND_TEXT
BATCH_S = 61  # a normal signed text goes into a proof after 60 s


async def _env(tmp: Path, name: str, *, key: bool = False) -> Env:
    env = await Env(tmp, f"{name}.db").open()
    await env.online()
    if key:
        await env.svc.own_key(replace=False)
    return env


async def _post(env: Env, text: str, prio: int = 0, **kw: Any) -> dict[str, Any]:
    return await env.svc.send_text_tracked("9999", text, prio, sign=kw.pop("sign", False), **kw)


async def _later(env: Env, seconds: float) -> None:
    env.advance(seconds)
    await env.svc.tick()
    await env.node.pump(env.svc)


async def _repeat_error_cases(tmp: Path) -> Cases:
    out: Cases = []
    for reason in (9, 10):
        env = await _env(tmp, f"r{reason}", key=True)
        env.node.lose_sent = 1
        t = await _post(env, "on air", 1, sign=True)
        await env.node.pump(env.svc)
        env.advance(REPEAT_AFTER_S + 1)
        await env.svc.tick()  # the repeat is out, the node refuses it
        await env.svc.on_node_bytes(f_error(TEXT, t["ref"], reason))
        out.append(
            (
                f"ERROR {reason} for a repeat: not_confirmed, the first try is on air",
                state_of(env, t["id"])[0] == "not_confirmed" and air(env) == ["on air"],
            )
        )
        await env.node.pump(env.svc)  # the SENT of the repeat comes after all
        await _later(env, BATCH_S)
        out.append(
            (
                "... a late SENT still makes it sent and signed",
                state_of(env, t["id"])[0] == "sent"
                and env.last_proof_state("DK5EN-1", env.node.texts[0]["id"]) == "confirmed",
            )
        )
    env = await _env(tmp, "first")
    t = await _post(env, "refused")
    await env.svc.on_node_bytes(f_error(TEXT, t["ref"], 10))
    out.append(("ERROR for the first try: not_sent", state_of(env, t["id"])[0] == "not_sent"))
    env = await _env(tmp, "other")
    t = await _post(env, "kept")
    await env.svc.on_node_bytes(f_error(link.Op.PROOF_TX, t["ref"], 6))
    out.append(
        (
            "ERROR of another operation changes no text",
            env.names("mc5:text")[-1]["state"] == "waiting",
        )
    )
    return out


async def _unknown_write_cases(tmp: Path) -> Cases:
    env = await _env(tmp, "w")
    real = env.node.send_frame

    async def unsure(frame: bytes) -> bool | None:
        await real(frame)
        return None

    env.svc._send_frame = unsure
    t = await _post(env, "written, no answer")
    out: Cases = [
        (
            "unknown outcome of the write: no refusal, not_confirmed",
            state_of(env, t["id"]) == ("not_confirmed", "link_lost"),
        )
    ]
    await env.node.pump(env.svc)
    out.append(("... its SENT makes it sent", state_of(env, t["id"])[0] == "sent"))
    return out


async def _proof_cases(tmp: Path) -> Cases:
    out: Cases = []
    env = await _env(tmp, "p1", key=True)
    await _post(env, "signed", 1, sign=True)
    await env.node.pump(env.svc)
    mid = env.node.texts[0]["id"]
    env.node.up = env.connected = False
    await _later(env, BATCH_S)
    none_yet = env.node.ops(link.Op.PROOF_TX) == []
    env.node.up = env.connected = True
    await _later(env, PROOF_RETRY_S + 1)
    out.append(
        (
            "link down when the proof is due: it goes out after the link is back",
            none_yet
            and len(env.node.ops(link.Op.PROOF_TX)) == 1
            and env.last_proof_state("DK5EN-1", mid) == "confirmed",
        )
    )
    # the node drops it (ERROR 6), then nothing gets through any more
    ref = int.from_bytes(env.node.ops(link.Op.PROOF_TX)[0][3:5], "little")
    env.node.up = False
    await env.svc.on_node_bytes(f_error(link.Op.PROOF_TX, ref, 6))
    await _later(env, PROOF_GIVE_UP_S + 1)
    out.append(
        (
            "... dropped later and never through again: not signed, and a notice",
            env.last_proof_state("DK5EN-1", mid) == "not_signed"
            and env.names("mc5:notice") == [{"what": "proof", "reason": "timeout"}],
        )
    )
    # SENT without any echo
    env = await _env(tmp, "p2", key=True)
    t = await _post(env, "no echo", 1, sign=True)
    await env.svc.on_node_bytes(f_sent(t["ref"], 1, 0x0A0000AA))
    await _later(env, PENDING_TTL_S + 1)
    out.append(
        (
            "SENT but never an echo: not signed, and a notice",
            env.last_proof_state("DK5EN-1", 0x0A0000AA) == "not_signed"
            and len(env.names("mc5:notice")) == 1,
        )
    )
    # waits long behind another text: the signature time starts when it goes out
    env = await _env(tmp, "p3", key=True)
    env.node.lose_sent = 99
    await _post(env, "blocker", 2)
    await env.node.pump(env.svc)
    late = await _post(env, "queued", 1, sign=True)
    entry = env.svc._out[late["id"]]
    known_early = env.svc._texts.knows(late["ref"])
    for e in env.svc._out.values():
        if e is not entry:
            await env.svc._set_text(e, "not_confirmed", "no_answer")
    env.node.lose_sent = 0
    env.advance(PENDING_TTL_S + 5)
    await env.svc.tick()
    await env.node.pump(env.svc)
    await _later(env, BATCH_S)
    out.append(
        (
            "signed text that waited over 10 minutes still gets its proof",
            not known_early
            and env.last_proof_state("DK5EN-1", env.node.texts[-1]["id"]) == "confirmed",
        )
    )
    # SENT later than the signature can wait
    env = await _env(tmp, "p4", key=True)
    t = await _post(env, "very late", 1, sign=True)
    for _ in range(5):
        env.advance(20)
        await env.svc.tick()
    env.advance(PENDING_TTL_S)
    await env.svc.tick()
    await env.svc.on_node_bytes(f_sent(t["ref"], 1, 0x0A0000BB))
    out.append(
        (
            "SENT after more than 10 minutes: sent, but told that the signature is missing",
            state_of(env, t["id"])[0] == "sent" and len(env.names("mc5:notice")) == 1,
        )
    )
    return out


async def _cancel_cases(tmp: Path) -> Cases:
    out: Cases = []
    env = await _env(tmp, "x1")
    real, gate = env.node.send_frame, asyncio.Event()
    seen: list[bytes] = []
    second = asyncio.Event()

    async def stuck(frame: bytes) -> bool:
        seen.append(frame)
        if len(seen) == 2:
            second.set()
            await gate.wait()
        return await real(frame)

    env.svc._send_frame = stuck
    task = asyncio.create_task(_post(env, "C" * LONG))
    await second.wait()
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    env.svc._send_frame = real
    shown = env.svc.state()["texts"][0]["state"]
    t = await _post(env, "next")
    await env.node.pump(env.svc)
    out.append(
        (
            "cancelled between two pieces: not_confirmed, the next text goes out",
            shown == "not_confirmed" and state_of(env, t["id"])[0] == "sent",
        )
    )
    # cancelled while the event of an evicted entry goes out
    env = await _env(tmp, "x2")
    for i in range(TEXTS_MAX):
        await _post(env, f"t{i}")
        await env.node.pump(env.svc)
    emit, hold = env.svc._emit, asyncio.Event()

    async def slow_emit(name: str, payload: dict[str, Any]) -> None:
        if payload.get("state") == "dismissed":
            await hold.wait()
        await emit(name, payload)

    env.svc._emit = slow_emit
    task = asyncio.create_task(_post(env, "evicts", client="c-1"))
    for _ in range(5):
        await asyncio.sleep(0)
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    env.svc._emit = emit
    again = await asyncio.wait_for(_post(env, "evicts", client="c-1"), 2)
    out.append(("cancelled at the eviction: the same client id does not wait", "id" in again))
    return out


async def _link_cases(tmp: Path) -> Cases:
    out: Cases = []
    env = await _env(tmp, "l1")
    env.node.lose_sent = 1
    t = await _post(env, "before the drop")
    await env.node.pump(env.svc)
    env.links += 1  # dropped and back between two ticks, the node restarted
    env.node._mem.clear()
    await _later(env, REPEAT_AFTER_S + 1)
    out.append(
        (
            "short drop between two ticks: no repeat, not_confirmed, once on air",
            air(env) == ["before the drop"]
            and state_of(env, t["id"]) == ("not_confirmed", "link_lost"),
        )
    )
    out.append(("... and the node is asked for its state again", len(env.node.ops(1)) == 2))
    # a new link in the middle of the pieces
    env = await _env(tmp, "l2")
    real = env.node.send_frame

    async def drop(frame: bytes) -> bool:
        taken = await real(frame)
        env.links += 1
        return taken

    env.svc._send_frame = drop
    t = await _post(env, "L" * LONG)
    out.append(
        (
            "new link between two pieces: the rest stays back",
            len(refs(env)) == 1 and state_of(env, t["id"]) == ("not_confirmed", "link_lost"),
        )
    )
    # slow pieces: a repeat must not end after the node forgot the text
    env = await _env(tmp, "l3")
    env.node.lose_sent = 1
    t = await _post(env, "S" * LONG)
    await env.node.pump(env.svc)
    env.advance(48)
    real = env.node.send_frame

    async def slow(frame: bytes) -> bool:
        env.advance(5)
        return await real(frame)

    env.svc._send_frame = slow
    await env.svc.tick()
    await env.node.pump(env.svc)
    out.append(
        (
            "slow repeat over the 50 s limit stops, once on air",
            len(air(env)) == 1 and state_of(env, t["id"]) == ("not_confirmed", "no_answer"),
        )
    )
    status = BLEStatus()
    status.state = ConnectionState.CONNECTED
    status.state = ConnectionState.CONNECTED
    one = status.links
    status.state = ConnectionState.DISCONNECTED
    status.state = ConnectionState.CONNECTED
    out.append(("BLEStatus counts every new connection once", (one, status.links) == (1, 2)))
    return out


async def _clock_case(tmp: Path) -> Cases:
    env = await _env(tmp, "t1")
    env.node.lose_sent = 1
    t = await _post(env, "clock set back")
    env.svc._clock = lambda: env.t[0] - 3600  # the system time was set back one hour
    await env.node.pump(env.svc)
    await _later(env, REPEAT_AFTER_S + 1)
    return [("system time set back: the repeat still comes", state_of(env, t["id"])[0] == "sent")]


async def _key_cases(tmp: Path) -> Cases:
    out: Cases = []
    key_op = link.Op.KEY_TX
    # unknown outcome of the revocation
    env = await _env(tmp, "k1", key=True)
    old = env.svc.keys()["own"]["fingerprint"]
    real = env.node.send_frame

    async def unsure(frame: bytes) -> bool | None:
        await real(frame)
        return None

    env.svc._send_frame = unsure
    answer = await env.svc.own_key(replace=True)
    env.svc._send_frame = real
    out.append(
        (
            "revocation with unknown outcome: the new key stays, the page may send again",
            answer.get("sent") is False and env.svc.keys()["own"]["fingerprint"] != old,
        )
    )
    before = len(env.node.ops(key_op))
    await env.svc.send_own_key()
    bodies = [f[5:] for f in env.node.ops(key_op)]
    out.append(
        (
            "... send again: the revocation first, then the new key",
            len(bodies) == before + 2 and bodies[before] == bodies[0] != bodies[before + 1],
        )
    )
    # the node drops the revocation later
    env = await _env(tmp, "k2", key=True)
    await env.svc.own_key(replace=True)
    revocation = env.node.ops(key_op)[0]
    await env.svc.on_node_bytes(f_error(key_op, int.from_bytes(revocation[3:5], "little"), 6))
    n = len(env.node.ops(key_op))
    await env.svc.send_own_key()
    out.append(
        (
            "revocation dropped later: send again sends it once more",
            [f[5:] for f in env.node.ops(key_op)][n] == revocation[5:],
        )
    )
    # a refused revocation: old key back, never revoked later, hourly guard kept
    env = await _env(tmp, "k3", key=True)
    await env.svc.send_own_key()
    old = env.svc.keys()["own"]["fingerprint"]
    real = env.node.send_frame

    async def refuse(frame: bytes) -> bool:
        taken = await real(frame)
        if frame[2] == key_op:
            await env.svc.on_node_bytes(f_error(key_op, int.from_bytes(frame[3:5], "little"), 12))
        return taken

    env.svc._send_frame = refuse
    status = 0
    try:
        await env.svc.own_key(replace=True)
    except Mc5Error as exc:
        status = exc.status
    env.svc._send_frame = real
    again = 0
    try:
        await env.svc.send_own_key()
    except Mc5Error as exc:
        again = exc.status
    out.append(
        (
            "refused revocation: the old key is back, nothing to revoke later, hourly guard kept",
            status == 429
            and again == 429
            and env.svc.keys()["own"]["fingerprint"] == old
            and env.svc._unrevoked is None,
        )
    )
    return out


async def _client_cases(tmp: Path) -> Cases:
    out: Cases = []
    env = await _env(tmp, "c1")
    first = await _post(env, "once", client="abc")
    await env.node.pump(env.svc)
    for i in range(TEXTS_MAX):
        await _post(env, f"f{i}")
        await env.node.pump(env.svc)
    gone = first["id"] not in env.svc._out
    n = len(air(env))
    again = await _post(env, "once", client="abc")
    out.append(
        (
            "client id of a sent text that was thrown out: not sent again, the page is told sent",
            gone
            and again == first
            and len(air(env)) == n
            and state_of(env, first["id"])[0] == "sent",
        )
    )
    env = await _env(tmp, "c2")
    t = await _post(env, "old", 1)
    await env.svc.on_node_bytes(f_error(TEXT, t["ref"], 8))
    await _later(env, TEXTS_KEEP_S + 1)
    out.append(
        (
            "expired after 24 h: the pages are told",
            state_of(env, t["id"])[0] == "dismissed" and env.svc.state()["texts"] == [],
        )
    )
    status = 0
    try:
        await _post(env, "half \ud800")
    except Mc5Error as exc:
        status = exc.status
    out.append(("half a surrogate pair is 422", status == 422))
    await env.svc.on_node_bytes(f_state(listen=4, feats=0))
    return out


async def run_mc5_send_loss_tests() -> bool:
    """Return True iff every loss and uncertainty case passes."""
    results: Cases = []
    with tempfile.TemporaryDirectory() as raw:
        for i, case in enumerate(
            (
                _repeat_error_cases,
                _unknown_write_cases,
                _proof_cases,
                _cancel_cases,
                _link_cases,
                _clock_case,
                _key_cases,
                _client_cases,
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
    print(f"mc5 send loss: {passed}/{len(results)} tests passed")
    return passed == len(results)

"""Small guards of the MeshCom 5 send path, each found by removing it: interleavings, the key
answer, the inbox count, a short drop of the link during a transfer."""

from __future__ import annotations

import asyncio
import tempfile
from collections.abc import Awaitable, Callable
from pathlib import Path

from .mc5 import link
from .mc5.inbox import Mc5Inbox
from .mc5.service_view import Mc5Error
from .mc5_send_loss_tests import BATCH_S, _env, _later, _post
from .mc5_send_order_tests import LONG, air, refs, state_of
from .mc5_service_fake import JPEG, Cases, Env, f_error, f_sent


def _ref(frame: bytes) -> int:
    return int.from_bytes(frame[3:5], "little")


async def _status(call: Awaitable[object]) -> int:
    try:
        await call
    except Mc5Error as exc:
        return exc.status
    return 200


def _after_first_piece(env: Env, then: Callable[[bytes], Awaitable[None]]) -> None:
    real, done = env.node.send_frame, [False]

    async def hook(frame: bytes) -> bool:
        taken = await real(frame)
        if not done[0]:
            done[0] = True
            await then(frame)
        return taken

    env.svc._send_frame = hook


async def _piece_cases(tmp: Path) -> Cases:
    out: Cases = []
    env = await _env(tmp, "a")

    async def dismiss(_frame: bytes) -> None:
        await env.svc.dismiss_text(env.svc.state()["texts"][0]["id"])

    _after_first_piece(env, dismiss)
    await _post(env, "D" * LONG)
    out.append(("dismissed after the first piece: the rest stays back", len(refs(env)) == 1))

    env2 = await _env(tmp, "b")

    async def refuse(frame: bytes) -> None:
        await env2.svc.on_node_bytes(f_error(link.Op.SEND_TEXT, _ref(frame), 10))

    _after_first_piece(env2, refuse)
    t = await _post(env2, "E" * LONG)
    out.append(
        (
            "refused after the first piece: the rest stays back, not_sent",
            len(refs(env2)) == 1 and state_of(env2, t["id"]) == ("not_sent", "bad_frame"),
        )
    )
    return out


async def _queue_cases(tmp: Path) -> Cases:
    out: Cases = []
    # the same client id while the first call still runs, and that one is refused
    env = await _env(tmp, "a")
    gate = asyncio.Event()

    async def down(_frame: bytes) -> bool:
        await gate.wait()
        return False

    env.svc._send_frame = down
    calls = [asyncio.create_task(_status(_post(env, "x", client="same"))) for _ in range(2)]
    for _ in range(5):
        await asyncio.sleep(0)
    gate.set()
    out.append(
        (
            "the same client id twice at once, refused: both get 409",
            await asyncio.gather(*calls) == [409, 409],
        )
    )
    # a queued text cannot be answered
    env = await _env(tmp, "b")
    env.node.lose_sent = 1
    first = await _post(env, "first")
    await env.node.pump(env.svc)
    queued = await _post(env, "queued")
    await env.svc.on_node_bytes(f_sent(queued["ref"], 1, 0x0A0000CC))
    out.append(
        (
            "SENT for a text that never went out changes nothing",
            state_of(env, queued["id"])[0] == "waiting",
        )
    )
    await env.svc.dismiss_text(first["id"])
    await env.node.pump(env.svc)
    out.append(
        (
            "dismissing the unanswered text lets the next one go at once",
            air(env) == ["first", "queued"],
        )
    )
    # the link dropped and came back: the node has not answered the query yet
    env = await _env(tmp, "c")
    env.node.lose_sent = 1
    await _post(env, "first")
    await env.node.pump(env.svc)
    queued = await _post(env, "queued")
    env.links += 1
    await env.svc.tick()
    out.append(
        (
            "short drop: a queued text does not go to a node whose state is unknown",
            state_of(env, queued["id"]) == ("not_sent", "link_lost")
            and queued["ref"] not in refs(env),
        )
    )
    # a dismissed row does not cost the signature of a text that went out
    env = await _env(tmp, "d", key=True)
    t = await _post(env, "signed", 1, sign=True)
    await env.svc.dismiss_text(t["id"])
    await env.node.pump(env.svc)
    await _later(env, BATCH_S)
    out.append(
        (
            "dismissed after it went out: its proof still goes",
            len(env.node.ops(link.Op.PROOF_TX)) == 1,
        )
    )
    return out


async def _key_cases(tmp: Path) -> Cases:
    out: Cases = []
    key_op = link.Op.KEY_TX
    env = await _env(tmp, "a", key=True)
    real = env.node.send_frame

    async def foreign(frame: bytes) -> bool:
        taken = await real(frame)
        if frame[2] == key_op:
            await env.svc.on_node_bytes(f_error(key_op, _ref(frame) + 99, 12))
        return taken

    env.svc._send_frame = foreign
    out.append(
        (
            "a refusal with another reference is not the answer",
            await _status(env.svc.send_own_key()) == 200,
        )
    )
    # the key went out an hour ago or less, then a replace whose new key does not get through
    env = await _env(tmp, "b", key=True)
    real_b, sent = env.node.send_frame, [0]
    await env.svc.send_own_key()

    async def second_lost(frame: bytes) -> bool:
        sent[0] += 1
        return await real_b(frame) if sent[0] == 1 else False

    env.svc._send_frame = second_lost
    answer = await env.svc.own_key(replace=True)
    env.svc._send_frame = real_b
    codes = [await _status(env.svc.send_own_key()) for _ in range(2)]
    out.append(
        (
            "new key not through after a replace: send again works at once, then the hour counts",
            answer.get("sent") is False and codes == [200, 429],
        )
    )

    # revocation unknown: sent again once, not for ever
    env = await _env(tmp, "c", key=True)
    real_c = env.node.send_frame

    async def unsure(frame: bytes) -> bool | None:
        await real_c(frame)
        return None

    env.svc._send_frame = unsure
    await env.svc.own_key(replace=True)
    env.svc._send_frame = real_c
    codes = [await _status(env.svc.send_own_key()) for _ in range(2)]
    out.append(
        ("the kept revocation goes out once more, then the hour counts", codes == [200, 429])
    )
    return out


async def _inbox_cases(_tmp: Path) -> Cases:
    seen: list[bytes] = []
    gate = asyncio.Event()

    async def on_frame(data: bytes) -> None:
        await gate.wait()
        seen.append(data)

    async def on_text(_message: object) -> None:
        return None

    box = Mc5Inbox(on_frame, on_text, limit=2)
    await box.start()
    for n in range(6):
        box.put_frame(bytes([n]))
        await asyncio.sleep(0)
    gate.set()
    drained = True
    try:
        await asyncio.wait_for(box.drain(), 1)
    except TimeoutError:
        drained = False
    await box.stop()
    box.put_frame(b"late")
    return [
        ("inbox: drain ends although frames were dropped", drained and seen[-1] == b"\x05"),
        ("inbox: nothing is kept after stop", len(box._queue) == 0),
    ]


async def _transfer_case(tmp: Path) -> Cases:
    env = await _env(tmp, "a")
    await env.svc.start_transfer("DL1ABC-5", "image", 1, "a.jpg", JPEG)
    lost: list[int] = []
    real = env.svc._tf.node_lost

    def spy() -> None:
        lost.append(1)
        real()

    env.svc._tf.node_lost = spy  # type: ignore[method-assign]  # test spy
    await env.svc.tick()
    quiet = not lost
    env.links += 1
    await env.svc.tick()
    return [
        ("short drop: the transfer engine is told that the node was gone", quiet and lost == [1])
    ]


async def run_mc5_send_guard_tests() -> bool:
    """Return True iff every guard holds."""
    results: Cases = []
    with tempfile.TemporaryDirectory() as raw:
        for i, case in enumerate(
            (_piece_cases, _queue_cases, _key_cases, _inbox_cases, _transfer_case)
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
    print(f"mc5 send guard: {passed}/{len(results)} tests passed")
    return passed == len(results)

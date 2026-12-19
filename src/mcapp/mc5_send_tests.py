"""Suite for the send states of own texts, key notices and the blocklist in the MeshCom 5 service.

Offline, like `mc5_service_tests.py`: fake node, temp database, manual clock.
"""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path
from typing import Any

from .mc5 import link, proof
from .mc5.service_send import REPEAT_AFTER_S, REPEATS, TEXTS_MAX
from .mc5.service_view import Mc5Error
from .mc5.transfer import ObjectMeta
from .mc5_service_fake import (
    PEER,
    Cases,
    Env,
    _nf,
    _refused,
    f_key,
    f_proof,
    f_sent,
    msg_dict,
)


def _err(op: int, ref: int, reason: int) -> bytes:
    return _nf(link.Op.ERROR, bytes([op]) + ref.to_bytes(2, "little") + bytes([reason]))


def _states(env: Env, text_id: str) -> list[str]:
    return [p["state"] for p in env.names("mc5:text") if p["id"] == text_id]


async def _state_cases(tmp: Path) -> Cases:
    env = await Env(tmp, "st.db").open()
    out: Cases = []
    await env.online()
    res = await env.svc.send_text_tracked("9999", "hello", 0, sign=False)
    out.append(
        (
            "tracked send returns ref and id; waiting event",
            set(res) == {"ref", "id"} and _states(env, res["id"]) == ["waiting"],
        )
    )
    await env.node.pump(env.svc)
    out.append(("SENT 0: state sent", _states(env, res["id"]) == ["waiting", "sent"]))
    ev = env.names("mc5:text")[-1]
    out.append(
        (
            "event fields",
            set(ev) == {"id", "state", "reason", "dst", "text", "priority", "sign", "client", "at"}
            and ev["client"] is None
            and ev["dst"] == "9999"
            and ev["reason"] is None,
        )
    )
    # SENT with a result
    r2 = await env.svc.send_text_tracked("9999", "two", 0, sign=False)
    await env.svc.on_node_bytes(f_sent(r2["ref"], 1, 5, result=link.Reason.TOO_BIG))
    last = env.names("mc5:text")[-1]
    out.append(("SENT with a result: not_sent, reason named", last["state"] == "not_sent"))
    out.append(("... reason is too_big", last["reason"] == "too_big"))
    # ERROR for SEND_TEXT
    r3 = await env.svc.send_text_tracked("9999", "three", 0, sign=False)
    await env.svc.on_node_bytes(_err(link.Op.SEND_TEXT, r3["ref"], link.Reason.NOT_LISTENING_MC5))
    last = env.names("mc5:text")[-1]
    out.append(
        (
            "ERROR for SEND_TEXT: not_sent with reason",
            last["id"] == r3["id"]
            and last["state"] == "not_sent"
            and last["reason"] == "not_listening_mc5",
        )
    )
    out.append(
        (
            "send_text still returns the int ref",
            isinstance(await env.svc.send_text("9999", "four", 0, sign=False), int),
        )
    )
    texts = env.svc.state()["texts"]
    out.append(
        (
            "state texts: sent ones for 60 s, failed ones stay",
            {t["id"] for t in texts} >= {res["id"], r2["id"], r3["id"]},
        )
    )
    env.advance(61)
    await env.svc.tick()
    ids = {t["id"] for t in env.svc.state()["texts"]}
    out.append(
        (
            "after 60 s the sent text is gone, the failed ones stay",
            res["id"] not in ids and r2["id"] in ids and r3["id"] in ids,
        )
    )
    await env.svc.dismiss_text(r2["id"])
    out.append(("dismiss", r2["id"] not in {t["id"] for t in env.svc.state()["texts"]}))
    out.append(("dismiss of an unknown id is 404", await _refused(env.svc.dismiss_text("x"), 404)))
    env.advance(86400)
    await env.svc.tick()
    out.append(("entries older than 24 h go", env.svc.state()["texts"] == []))
    # at most 50, oldest finished first
    for i in range(TEXTS_MAX + 5):
        await env.svc.send_text_tracked("9999", f"b{i}", 0, sign=False)
        await env.node.pump(env.svc)
        env.advance(1)
    out.append(("at most 50 entries", len(env.svc._out) == TEXTS_MAX))
    other = await Env(tmp, "st2.db").open()
    out.append(("id prefix differs per start", other.svc._text_prefix != env.svc._text_prefix))
    return out


async def _early_answer_cases(tmp: Path) -> Cases:
    """The answer overtakes the send call (BLE: the frame is on SSE before the POST returns)."""
    env = await Env(tmp, "early.db").open()
    await env.online()
    real = env.svc._send_frame

    async def send_and_answer(frame: bytes) -> bool | None:
        taken = await real(frame)
        await env.node.pump(env.svc)
        return taken

    env.svc._send_frame = send_and_answer
    res = await env.svc.send_text_tracked("9999", "fast", 1, sign=False)
    out: Cases = [("answer during the send: sent", _states(env, res["id"])[-1:] == ["sent"])]
    count = len(env.node.ops(link.Op.SEND_TEXT))
    env.advance(REPEAT_AFTER_S + 1)
    await env.svc.tick()
    out.append(("... and no repeat", len(env.node.ops(link.Op.SEND_TEXT)) == count))

    async def slow(frame: bytes) -> bool | None:
        env.svc._send_frame = real
        env.advance(REPEAT_AFTER_S + 1)
        await env.svc.tick()
        return await real(frame)

    env.svc._send_frame = slow
    await env.svc.send_text_tracked("9999", "slow", 1, sign=False)
    out.append(("no repeat while still sending", len(env.node.ops(link.Op.SEND_TEXT)) == count + 1))

    async def refuse(_frame: bytes) -> bool:
        return False

    env.svc._send_frame = real
    await env.node.pump(env.svc)  # nothing unanswered ahead any more
    env.svc._send_frame = refuse
    before = len(env.svc._out)
    refused = await _refused(env.svc.send_text_tracked("9999", "no", 0, sign=False), 409)
    out.append(("nothing taken: error and no entry", refused and len(env.svc._out) == before))
    return out


async def _repeat_cases(tmp: Path) -> Cases:
    env = await Env(tmp, "rep.db").open()
    out: Cases = []
    await env.online()
    res = await env.svc.send_text_tracked("9999", "x" * 250, 1, sign=False)  # several frames
    per_try = len(env.node.ops(link.Op.SEND_TEXT))
    out.append(("a long text is several frames", per_try >= 2))
    env.advance(REPEAT_AFTER_S - 0.5)
    await env.svc.tick()
    out.append(("no repeat before 5 s", len(env.node.ops(link.Op.SEND_TEXT)) == per_try))
    for n in range(1, REPEATS + 1):
        env.advance(0.5 if n == 1 else REPEAT_AFTER_S)
        await env.svc.tick()
        out.append(
            (
                f"repeat {n}: all frames again with the same reference",
                len(env.node.ops(link.Op.SEND_TEXT)) == per_try * (n + 1)
                and len({f[3:5] for f in env.node.ops(link.Op.SEND_TEXT)}) == 1,
            )
        )
    env.advance(REPEAT_AFTER_S)
    await env.svc.tick()
    out.append(
        (
            "after the last try: not_confirmed",
            _states(env, res["id"])[-1] == "not_confirmed"
            and len(env.node.ops(link.Op.SEND_TEXT)) == per_try * (REPEATS + 1),
        )
    )
    await env.svc.on_node_bytes(f_sent(res["ref"], 2, 9))
    out.append(("a late SENT makes it sent", _states(env, res["id"])[-1] == "sent"))
    # an own echo of the same words proves nothing: only SENT does
    r2 = await env.svc.send_text_tracked("DL1XYZ", "echo me", 1, sign=False)
    env.advance(REPEAT_AFTER_S * (REPEATS + 2))
    for _ in range(REPEATS + 2):
        await env.svc.tick()
        env.advance(REPEAT_AFTER_S)
    out.append(("second text not_confirmed", _states(env, r2["id"])[-1] == "not_confirmed"))
    await env.svc.on_mesh_message({"data": msg_dict("DK5EN-1", "DL1XYZ", "[EMCOM] echo me", 7)})
    out.append(("an own echo does not make it sent", _states(env, r2["id"])[-1] == "not_confirmed"))
    await env.svc.on_node_bytes(f_sent(r2["ref"], 1, 7))
    out.append(("SENT does", _states(env, r2["id"])[-1] == "sent"))
    return out


async def _link_cases(tmp: Path) -> Cases:
    env = await Env(tmp, "lk.db").open()
    out: Cases = []
    await env.online()
    res = await env.svc.send_text_tracked("9999", "lost", 0, sign=False)
    n = len(env.node.ops(link.Op.SEND_TEXT))
    env.connected = False
    env.advance(REPEAT_AFTER_S + 1)
    await env.svc.tick()
    out.append(
        (
            "link lost while waiting: not_confirmed with reason, no repeat",
            env.names("mc5:text")[-1]["reason"] == "link_lost"
            and len(env.node.ops(link.Op.SEND_TEXT)) == n,
        )
    )
    env.connected = True
    await env.online()
    res = await env.svc.send_text_tracked("9999", "mode", 0, sign=False)
    await env.svc.on_node_bytes(_state4())
    env.advance(REPEAT_AFTER_S + 1)
    await env.svc.tick()
    out.append(
        (
            "listen mode 4 while waiting: not_confirmed, no repeat",
            _states(env, res["id"])[-1] == "not_confirmed"
            and env.names("mc5:text")[-1]["reason"] == "not_listening_mc5",
        )
    )
    # fails at once
    env2 = await Env(tmp, "lk2.db").open()
    await env2.online()
    env2.node.up = False
    out.append(
        (
            "send that fails at once: 409, no entry",
            await _refused(env2.svc.send_text_tracked("9999", "x", 0, sign=False), 409)
            and env2.svc.state()["texts"] == [],
        )
    )
    # some frames of a long text out, then the link breaks
    sent = 0

    async def flaky(frame: bytes) -> bool:
        nonlocal sent
        sent += 1
        return sent <= 1

    env2.node.up = True
    env2.svc._send_frame = flaky
    res = await env2.svc.send_text_tracked("9999", "y" * 600, 0, sign=False)
    out.append(
        (
            "part of a long text out, then failure: not_confirmed, not lost",
            env2.svc.state()["texts"][0]["state"] == "not_confirmed"
            and env2.svc.state()["texts"][0]["id"] == res["id"],
        )
    )
    return out


def _state4() -> bytes:
    from .mc5_service_fake import f_state

    return f_state(listen=4, feats=0)


async def _key_cases(tmp: Path) -> Cases:
    env = await Env(tmp, "key.db").open()
    out: Cases = []
    await env.online()
    first = await env.svc.own_key(replace=False)
    await env.svc.send_own_key()
    ref = int.from_bytes(env.node.ops(link.Op.KEY_TX)[-1][3:5], "little")
    await env.svc.on_node_bytes(_err(link.Op.KEY_TX, ref, link.Reason.TIMEOUT))
    out.append(
        (
            "late KEY_TX error: notice with reason",
            env.names("mc5:notice") == [{"what": "key", "reason": "timeout"}],
        )
    )
    # replace: the revocation goes out, the new key is refused
    real = env.svc._send_frame

    async def refuse_second(frame: bytes) -> bool:
        await real(frame)
        if frame[2] == link.Op.KEY_TX and revoked_seen:
            await env.svc.on_node_bytes(
                _err(link.Op.KEY_TX, int.from_bytes(frame[3:5], "little"), link.Reason.TOO_OFTEN)
            )
        elif frame[2] == link.Op.KEY_TX:
            revoked_seen.append(1)
        return True

    revoked_seen: list[int] = []
    env.svc._send_frame = refuse_second
    got = await env.svc.own_key(replace=True)
    out.append(
        (
            "revoked, new key refused: new key is own, sent false, no error",
            got.get("sent") is False
            and got["fingerprint"] != first["fingerprint"]
            and env.svc.keys()["own"]["fingerprint"] == got["fingerprint"],
        )
    )
    stored = await env.svc._keys.load_own()
    out.append(
        (
            "... and stored",
            stored is not None and proof.fingerprint(stored[0].public_key) == got["fingerprint"],
        )
    )
    env.svc._send_frame = real
    keys_out = len(env.node.ops(link.Op.KEY_TX))
    await env.svc.send_own_key()
    out.append(
        (
            "new key refused: it can be sent at once, not an hour later",
            len(env.node.ops(link.Op.KEY_TX)) == keys_out + 1,
        )
    )
    out += await _replace_cases(env)
    return out


def _revoked(frame: bytes) -> bool:
    return proof.parse_key_body(frame[5:]).revoked


async def _replace_cases(env: Env) -> Cases:
    out: Cases = []
    real = env.node.send_frame
    # lost link when the new key goes out
    seen = {"n": 0}

    async def lose_second(frame: bytes) -> bool:
        if frame[2] == link.Op.KEY_TX:
            seen["n"] += 1
            if seen["n"] == 2:
                return False
        return await real(frame)

    env.advance(7200)
    env.svc._send_frame = lose_second
    got = await env.svc.own_key(replace=True)
    out.append(("link lost for the new key: it is own, sent false", got.get("sent") is False))
    env.svc._send_frame = real
    keys_out = len(env.node.ops(link.Op.KEY_TX))
    await env.svc.send_own_key()
    out.append(("... and can be sent at once", len(env.node.ops(link.Op.KEY_TX)) == keys_out + 1))
    # ERROR of the new key after the call returned
    env.advance(7200)
    got = await env.svc.own_key(replace=True)
    ref = int.from_bytes(env.node.ops(link.Op.KEY_TX)[-1][3:5], "little")
    await env.svc.on_node_bytes(_err(link.Op.KEY_TX, ref, link.Reason.TOO_OFTEN))
    keys_out = len(env.node.ops(link.Op.KEY_TX))
    await env.svc.send_own_key()
    out.append(
        (
            "late ERROR for the new key: sendable at once",
            got.get("sent") is not False and len(env.node.ops(link.Op.KEY_TX)) == keys_out + 1,
        )
    )
    # the new pair is stored before the revocation goes out
    env.advance(7200)
    during: list[bool] = []

    async def peek(frame: bytes) -> bool:
        if frame[2] == link.Op.KEY_TX and _revoked(frame):
            stored = await env.svc._keys.load_own()
            own = env.svc.keys()["own"]
            during.append(
                stored is not None
                and own is not None
                and proof.fingerprint(stored[0].public_key) == own["fingerprint"]
            )
        return await real(frame)

    env.svc._send_frame = peek
    before = env.svc.keys()["own"]["fingerprint"]
    await env.svc.own_key(replace=True)
    out.append(
        (
            "replace: the new pair is stored first, then the old one is revoked",
            during == [True] and env.svc.keys()["own"]["fingerprint"] != before,
        )
    )
    # the node refuses the revocation: the old key comes back
    env.advance(7200)

    async def refuse_revocation(frame: bytes) -> bool:
        taken = await real(frame)
        if frame[2] == link.Op.KEY_TX:
            ref = int.from_bytes(frame[3:5], "little")
            await env.svc.on_node_bytes(_err(link.Op.KEY_TX, ref, link.Reason.TOO_OFTEN))
        return taken

    env.svc._send_frame = refuse_revocation
    kept = env.svc.keys()["own"]["fingerprint"]
    refused = await _refused(env.svc.own_key(replace=True), 429)
    stored = await env.svc._keys.load_own()
    out.append(
        (
            "revocation refused: old key is own again, in memory and stored",
            refused
            and env.svc.keys()["own"]["fingerprint"] == kept
            and stored is not None
            and proof.fingerprint(stored[0].public_key) == kept,
        )
    )
    # two replaces at once
    env.advance(7200)
    env.svc._send_frame = real
    revocations = sum(1 for f in env.node.ops(link.Op.KEY_TX) if _revoked(f))
    one, two = await asyncio.gather(env.svc.own_key(replace=True), env.svc.own_key(replace=True))
    now_revoked = sum(1 for f in env.node.ops(link.Op.KEY_TX) if _revoked(f))
    out.append(
        (
            "two replaces at once: one new key, one revocation",
            one["fingerprint"] == two["fingerprint"]
            and one["fingerprint"] != kept
            and now_revoked == revocations + 1,
        )
    )
    return out


async def _limit_cases(tmp: Path) -> Cases:
    out: Cases = []
    env = await Env(tmp, "lim.db").open()
    await env.online()
    old = await env.svc.send_text_tracked("9999", "n0", 0, sign=False)
    await env.svc.on_node_bytes(_err(link.Op.SEND_TEXT, old["ref"], link.Reason.TOO_BIG))
    for i in range(TEXTS_MAX - 1):
        await env.svc.send_text_tracked("9999", f"s{i}", 0, sign=False)
        await env.node.pump(env.svc)
        env.advance(1)
    await env.svc.send_text_tracked("9999", "one more", 0, sign=False)
    out.append(
        (
            "at the limit the oldest SENT entry goes first, an older failed one stays",
            len(env.svc._out) == TEXTS_MAX
            and old["id"] in env.svc._out
            and not any(e.text == "s0" for e in env.svc._out.values()),
        )
    )
    gone = [p for p in env.names("mc5:text") if p["state"] == "dismissed"]
    out.append(("an evicted entry sends a dismissed event", len(gone) == 1))
    full = await Env(tmp, "full.db").open()
    await full.online()
    full.node.lose_sent = 10**6
    for i in range(TEXTS_MAX):
        await full.svc.send_text_tracked("9999", f"w{i}", 0, sign=False)
    out.append(
        (
            "waiting entries are never thrown out: the next POST is 429, no entry",
            await _refused(full.svc.send_text_tracked("9999", "x", 0, sign=False), 429)
            and len(full.svc._out) == TEXTS_MAX
            and all(e.state == "waiting" for e in full.svc._out.values()),
        )
    )
    refs = {(await Env(tmp, f"ref{i}.db").open()).svc._ref for i in range(3)}
    out.append(("the reference counter starts at a random value", refs != {0}))
    return out


async def _client_cases(tmp: Path) -> Cases:
    out: Cases = []
    env = await Env(tmp, "cl.db").open()
    await env.online()
    first = await env.svc.send_text_tracked("9999", "once", 0, sign=False, client="page-1")
    frames = len(env.node.ops(link.Op.SEND_TEXT))
    again = await env.svc.send_text_tracked("9999", "once", 0, sign=False, client="page-1")
    out.append(
        (
            "same client id again: nothing sent, the first {ref, id} comes back",
            again == first and len(env.node.ops(link.Op.SEND_TEXT)) == frames,
        )
    )
    shown = [t for t in env.svc.state()["texts"] if t["id"] == first["id"]]
    out.append(("the text carries the client id", bool(shown) and shown[0]["client"] == "page-1"))
    # two calls at once, the first still sending
    real = env.node.send_frame

    async def yielding(frame: bytes) -> bool:
        await asyncio.sleep(0)
        return await real(frame)

    env.svc._send_frame = yielding
    await env.node.pump(env.svc)
    one, two = await asyncio.gather(
        env.svc.send_text_tracked("9999", "x" * 500, 0, sign=False, client="page-2"),
        env.svc.send_text_tracked("9999", "x" * 500, 0, sign=False, client="page-2"),
    )
    refs = {f[3:5] for f in env.node.ops(link.Op.SEND_TEXT)} - {
        int(first["ref"]).to_bytes(2, "little")
    }
    out.append(
        ("two calls at once with one id: one text on its way", one == two and len(refs) == 1)
    )
    # the first call is refused: the second one is refused the same way
    env.svc._send_frame = real
    await env.node.pump(env.svc)
    await env.node.pump(env.svc)
    env.node.up = False
    results = await asyncio.gather(
        env.svc.send_text_tracked("9999", "none", 0, sign=False, client="page-3"),
        env.svc.send_text_tracked("9999", "none", 0, sign=False, client="page-3"),
        return_exceptions=True,
    )
    out.append(
        (
            "first call refused: the same id is refused too, no entry",
            all(isinstance(r, Mc5Error) and r.status == 409 for r in results)
            and not any(e.client == "page-3" for e in env.svc._out.values()),
        )
    )
    env.node.up = True
    bad = ["", "x" * 65, "é", "a\tb"]
    refused = [await _refused(_post(env, b), 422) for b in bad]
    out.append(("bad client id (empty, 65 chars, non-ASCII, control): 422", all(refused)))
    out.append(("64 printable ASCII characters are fine", bool(await _post(env, "k" * 64))))
    # dismiss and eviction tell the other pages
    dismissed = await env.svc.send_text_tracked("9999", "gone", 0, sign=False, client="page-4")
    await env.svc.dismiss_text(dismissed["id"])
    ev = [p for p in env.names("mc5:text") if p["state"] == "dismissed" and p["client"] == "page-4"]
    out.append(
        (
            "dismiss: event with the entry and state dismissed",
            len(ev) == 1 and ev[0]["id"] == dismissed["id"] and ev[0]["client"] == "page-4",
        )
    )
    return out


def _post(env: Env, client: str) -> Any:
    return env.svc.send_text_tracked("9999", "t", 0, sign=False, client=client)


async def _forget_cases(tmp: Path) -> Cases:
    out: Cases = []
    env = await Env(tmp, "fg.db").open()
    await env.online()
    await env.svc.own_key(replace=False)
    env.node.lose_sent = 1
    t = await env.svc.send_text_tracked("9999", "refused", 1, sign=True)
    await env.node.pump(env.svc)
    await env.svc.on_node_bytes(_err(link.Op.SEND_TEXT, t["ref"], link.Reason.NOT_LISTENING_MC5))
    await env.svc.on_node_bytes(f_sent(t["ref"], 1, 0x0A0000F0))
    await env.svc.on_mesh_message(
        {"data": msg_dict("DK5EN-1", "9999", "[EMCOM] refused", 0x0A0000F0)}
    )
    env.advance(61)
    await env.svc.tick()
    out.append(
        (
            "ERROR for a signed text forgets it: a stray SENT and echo make no signature",
            _states(env, t["id"])[-1] == "not_sent" and not env.node.ops(link.Op.PROOF_TX),
        )
    )
    await env.svc.on_node_bytes(_err(link.Op.PROOF_TX, 0xFFFF, link.Reason.TIMEOUT))
    out.append(("ERROR for an unknown proof: no notice", env.names("mc5:notice") == []))
    return out


async def _blocked_cases(tmp: Path) -> Cases:
    env = await Env(tmp, "bl.db").open()
    out: Cases = []
    await env.online()
    pair = proof.make_key_pair()
    body = proof.build_key_body(pair, PEER, int(env.t[0]))
    env.svc._is_blocked = lambda call: call == PEER
    await env.svc.on_node_bytes(f_key(PEER, body))
    out.append(("key of a blocked station is ignored", env.svc.keys()["known"] == []))
    await env.svc.on_node_bytes(f_proof(PEER, b"junk"))
    out.append(("proof of a blocked station is ignored", env.names("mc5:proof") == []))
    env.svc._is_blocked = lambda _call: False
    await env.svc.on_node_bytes(f_key(PEER, body))
    out.append(("same key from a free station is kept", len(env.svc.keys()["known"]) == 1))
    store = env.svc._store
    meta = ObjectMeta(3, 0, 3, 100, "a.bin")
    oid = store._store_object("in", (PEER, 3, b"\x01" * 8), meta, b"abc")
    own = store.add_own(PEER, meta, b"abc")
    env.svc._is_blocked = lambda call: call == PEER
    out.append(
        (
            "blocked incoming object hidden, own sent object stays",
            [o["id"] for o in env.svc.objects()] == [own],
        )
    )
    out.append(
        ("content of a blocked object is 404", await _refused(env.svc.object_content(oid), 404))
    )
    out.append(
        ("delete of a blocked object is 404", await _refused(env.svc.delete_object(oid), 404))
    )
    await env.svc._emit_object(oid)
    out.append(("no mc5:object for it", env.names("mc5:object") == []))
    env.svc._is_blocked = lambda _call: False
    out.append(("visible again when unblocked", len(env.svc.objects()) == 2))
    return out


async def run_mc5_send_tests() -> bool:
    """Return True iff every send, notice and blocklist guard passes."""
    results: Cases = []
    with tempfile.TemporaryDirectory() as raw:
        for i, case in enumerate(
            (
                _state_cases,
                _early_answer_cases,
                _repeat_cases,
                _link_cases,
                _key_cases,
                _limit_cases,
                _forget_cases,
                _client_cases,
                _blocked_cases,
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
    print(f"mc5 send: {passed}/{len(results)} tests passed")
    return passed == len(results)

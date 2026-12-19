"""Suite for the MeshCom 5 service (`mc5/service.py`, routes `sse_routes/mc5.py`, doc/mc5.md).

Offline: a fake node plays the radio side with real 0x4D frames, a temp database, a temp object
store, a manual clock. Every case drives the service through `on_node_bytes`, `on_mesh_message`,
`tick` and the real routes. The signature is checked against `proof.py` and an independent hash.
"""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path

from .mc5 import link, proof
from .mc5_service_fake import (
    JPEG,
    MARKER_TEXT,
    PEER,
    T0,
    Cases,
    Env,
    _nf,
    _proof_items,
    _refused,
    digest8,
    f_key,
    f_proof,
    f_rx_data,
    f_rx_offer,
    f_state,
    f_tx_state,
    msg_dict,
    oracle_hash,
)
from .sse_routes.mc5 import _filename

# ---------------------------------------------------------------- cases


async def _link_cases(tmp: Path) -> Cases:
    env = await Env(tmp, "link.db").open()
    out: Cases = []
    env.node.up = True
    for _ in range(5):  # nobody answers: three QUERY frames, then not available
        await env.svc.tick()
        env.advance(3.0)
    out.append(
        (
            "no answer 3 times: exactly 3 QUERY, not available",
            len(env.node.ops(1)) == 3 and not env.svc.state()["available"],
        )
    )
    out.append(
        ("not available state has every feature off", not any(env.svc.state()["features"].values()))
    )
    await env.svc.listen(5)
    await env.svc.tick()
    out.append(
        (
            "listen 5 is the text command --listen 5 and asks again",
            env.node.commands == ["--listen 5"] and len(env.node.ops(1)) == 4,
        )
    )
    await env.node.pump(env.svc)
    st = env.svc.state()
    out.append(
        (
            "answer: available, listen 5, features, limits",
            st["available"]
            and st["listen"] == 5
            and st["features"]["image"]
            and st["limits"]["image"] == 25000
            and st["call"] == "DK5EN-1",
        )
    )
    out.append(
        (
            "state event sent",
            bool(env.names("mc5:state")) and env.names("mc5:state")[-1]["available"],
        )
    )
    await env.svc.on_node_bytes(f_state(listen=4, feats=0))
    out.append(
        (
            "mode 4: available, listen 4, features off",
            env.svc.state()["listen"] == 4 and not env.svc.state()["features"]["prio"],
        )
    )
    out.append(
        (
            "mode 4 refuses text and transfers with 409",
            await _refused(env.svc.send_text("9999", "x", 0, sign=False), 409)
            and await _refused(env.svc.start_transfer(PEER, "image", 1, "a.jpg", JPEG), 409),
        )
    )
    before = len(env.node.ops(1))
    await env.svc.on_node_bytes(f_state(listen=5))
    out.append(
        ("STATE change to mode 5 gives one QUERY, no loop", len(env.node.ops(1)) == before + 1)
    )
    await env.node.pump(env.svc)
    out.append(("... and the answer does not ask again", len(env.node.ops(1)) == before + 1))
    out.append(
        ("listen 7 is 422, listen without a link is 409", await _refused(env.svc.listen(7), 422))
    )
    env.node.up = False
    out.append(("listen with the link down is 409", await _refused(env.svc.listen(4), 409)))
    env.node.up = True
    # switch while a transfer runs
    xid = await env.svc.start_transfer(PEER, "image", 1, "a.jpg", JPEG)
    await env.node.pump(env.svc)
    await env.svc.on_node_bytes(f_state(listen=4, feats=0))
    row = next(t for t in env.svc.state()["transfers"] if t["xid"] == xid)
    out.append(
        (
            "mode switched to 4 while sending: transfer failed, reason named",
            row["state"] == "failed" and row["reason"] == "not_listening_mc5",
        )
    )
    # junk never raises
    for junk in (
        b"",
        b"\x4d",
        b"\x4d\x09\x81",
        b"\x4d\x03\xee",
        bytes([0x4D, 5, 0x82, 1, 2]),
        b"@junk",
    ):
        await env.svc.on_node_bytes(junk)
    out.append(("damaged and unknown frames are ignored", True))
    return out


async def _sign_cases(tmp: Path) -> Cases:
    env = await Env(tmp, "sign.db").open()
    out: Cases = []
    await env.online()
    out.append(
        (
            "sign without an own key is 409",
            await _refused(env.svc.send_text("9999", "hi", 1, sign=True), 409),
        )
    )
    own = await env.svc.own_key(replace=False)
    pub = env.svc._own[0].public_key  # type: ignore[index]  # key was just created
    out.append(
        (
            "own key created, call of the node",
            own["call"] == "DK5EN-1" and own["fingerprint"] == proof.fingerprint(pub),
        )
    )
    await env.svc.send_text("9999", MARKER_TEXT, 1, sign=True)
    await env.node.pump(env.svc)
    out.append(
        (
            "signed text: SEND_TEXT sent, no proof yet",
            len(env.node.ops(2)) == 1 and not env.node.ops(8),
        )
    )
    env.advance(59)
    await env.svc.tick()
    out.append(("no proof after 59 s", not env.node.ops(8)))
    env.advance(2)
    await env.svc.tick()
    frames = env.node.ops(8)
    p, body = _proof_items(frames[0]) if frames else (None, b"")
    sent = env.node.texts[0]
    ok = (
        p is not None
        and len(p.items) == 1
        and p.items[0].message_hash == oracle_hash("DK5EN-1", sent["id"], 1, "9999", MARKER_TEXT)
    )
    out.append(("proof after 60 s carries the independent message hash", ok))
    out.append(
        (
            "... and verifies with proof.py",
            p is not None and proof.verify_proof("DK5EN-1", p, pub) and len(body) == 73 + 12,
        )
    )
    out.append(
        (
            "own signed message: shown as confirmed once the proof is out",
            env.last_proof_state("DK5EN-1", sent["id"]) == "confirmed",
        )
    )
    await env.svc.send_text("9999", "now", 2, sign=True)
    await env.node.pump(env.svc)
    last = _proof_items(env.node.ops(8)[-1])[0] if len(env.node.ops(8)) == 2 else None
    out.append(
        (
            "urgent text: proof at once, no waiting",
            last is not None
            and len(last.items) == 1
            and last.items[0].message_hash
            == oracle_hash("DK5EN-1", env.node.texts[1]["id"], 2, "9999", "now"),
        )
    )
    for i in range(10):
        await env.svc.send_text("9999", f"m{i}", 1, sign=True)
        await env.node.pump(env.svc)
    ten = _proof_items(env.node.ops(8)[-1])[0] if len(env.node.ops(8)) == 3 else None
    out.append(
        (
            "ten texts: one proof for ten, sent at once",
            ten is not None and len(ten.items) == 10 and proof.verify_proof("DK5EN-1", ten, pub),
        )
    )
    await env.svc.send_text("9999", "plain", 1, sign=False)
    await env.node.pump(env.svc)
    env.advance(120)
    await env.svc.tick()
    out.append(("unsigned text makes no proof", len(env.node.ops(8)) == 3))
    covered = [i.msg_id for i in ten.items] if ten is not None else []
    for _ in range(4):  # the node drops every one: no gap on the channel
        ref = env.node.ops(8)[-1][3:5]
        await env.svc.on_node_bytes(_nf(0x8A, b"\x08" + ref + b"\x06"))
    again = _proof_items(env.node.ops(8)[-1])[0]
    out.append(
        (
            "a proof the node dropped is sent again, three times at most",
            len(env.node.ops(8)) == 5
            and [i.msg_id for i in again.items] == covered
            and proof.verify_proof("DK5EN-1", again, pub),
        )
    )
    out.append(
        (
            "own message whose proof never got out: not signed",
            env.last_proof_state("DK5EN-1", covered[0]) == "not_signed",
        )
    )
    ref = env.node.ops(8)[-1][3:5]
    await env.svc.on_node_bytes(_nf(0x8A, b"\x08" + ref + b"\x0c"))
    await env.svc.on_node_bytes(_nf(0x8A, b"\x08\xff\xff\x06"))
    out.append(("too often, or an unknown reference: not sent again", len(env.node.ops(8)) == 5))
    out.append(
        (
            "refused: bad destination, empty text, priority 3, too long",
            await _refused(env.svc.send_text("", "x", 0, sign=False), 422)
            and await _refused(env.svc.send_text("9999", "", 0, sign=False), 422)
            and await _refused(env.svc.send_text("9999", "x", 3, sign=False), 422)
            and await _refused(env.svc.send_text("9999", "x" * 2401, 0, sign=False), 413),
        )
    )
    return out


async def _long_cases(tmp: Path) -> Cases:
    out: Cases = []
    for label, order, sent_last in (
        ("echoes 3,1,2 and SENT last", [2, 0, 1], True),
        ("echoes 2,3,1 and SENT first", [1, 2, 0], False),
    ):
        env = await Env(tmp, f"long{len(out)}.db").open()
        env.node.echo_order, env.node.sent_last = order, sent_last
        await env.online()
        await env.svc.own_key(replace=False)
        text = "".join(chr(0x41 + i % 26) for i in range(100)) + "ü" * 100 + "z" * 50
        await env.svc.send_text(PEER, text, 1, sign=True)
        await env.node.pump(env.svc)
        env.advance(61)
        await env.svc.tick()
        frames = env.node.ops(8)
        sent = env.node.texts[0]
        p = _proof_items(frames[0])[0] if frames else None
        want = oracle_hash("DK5EN-1", sent["id"], 1, PEER, text)
        out.append(
            (
                f"long text in 3 parts, {label}: one hash over the joined text",
                p is not None
                and len(env.node.ops(2)) >= 1
                and len(p.items) == 1
                and p.items[0].message_hash == want
                and p.items[0].msg_id == proof.mask_id(sent["id"]),
            )
        )
    return out


async def _receive_cases(tmp: Path) -> Cases:
    env = await Env(tmp, "rx.db").open()
    out: Cases = []
    await env.online()
    pair = proof.make_key_pair()
    key = proof.build_key_body(pair, PEER, int(T0))

    def proof_for(
        msg_id: int, text: str, prio: int = 1, dst: str = "9999", utc: float = T0
    ) -> bytes:
        item = proof.ProofItem(
            proof.mask_id(msg_id), proof.message_hash(PEER, msg_id, prio, dst, text)
        )
        return proof.build_proof_body(pair, PEER, int(utc), [item])

    # message, then key, then proof
    await env.svc.on_mesh_message({"data": msg_dict(PEER, "9999", "[EMCOM] one", 0x0B000001)})
    out.append(
        (
            "received message alone: no event, nothing shown",
            env.last_proof_state(PEER, 0x0B000001) is None,
        )
    )
    await env.svc.on_node_bytes(f_proof(PEER, proof_for(0x0B000001, "one")))
    await env.svc.on_node_bytes(f_key(PEER, key))
    out.append(
        (
            "message, proof, then key: signed, unknown",
            env.last_proof_state(PEER, 0x0B000001) == "signed_unknown",
        )
    )
    # proof first, then message
    await env.svc.on_node_bytes(f_proof(PEER, proof_for(0x0B000002, "two")))
    await env.svc.on_mesh_message({"data": msg_dict(PEER, "9999", "[EMCOM] two", 0x0B000002)})
    out.append(
        (
            "proof, then message: signed, unknown",
            env.last_proof_state(PEER, 0x0B000002) == "signed_unknown",
        )
    )
    # a proof that does not verify is dropped without a trace
    bad = bytearray(proof_for(0x0B000003, "three"))
    bad[-1] ^= 1
    await env.svc.on_mesh_message({"data": msg_dict(PEER, "9999", "[EMCOM!] three", 0x0B000003)})
    await env.svc.on_node_bytes(f_proof(PEER, bytes(bad)))
    out.append(
        (
            "a proof with a wrong signature does not mark the message",
            env.last_proof_state(PEER, 0x0B000003) is None,
        )
    )
    # priority 2 marker and ACK request of a personal message are not part of the text
    await env.svc.on_mesh_message(
        {"data": msg_dict(PEER, "DK5EN-1", "[EMCOM!] four{077", 0x0B000004)}
    )
    await env.svc.on_node_bytes(f_proof(PEER, proof_for(0x0B000004, "four", 2, "DK5EN-1")))
    out.append(
        (
            "marker and ACK request taken off before the hash",
            env.last_proof_state(PEER, 0x0B000004) == "signed_unknown",
        )
    )
    # two parts in the wrong order
    long_text = "a" * 100 + "b" * 30
    await env.svc.on_mesh_message(
        {"data": msg_dict(PEER, "9999", "[EMCOM] (2/2) " + "b" * 30, 0x0B000011)}
    )
    await env.svc.on_mesh_message(
        {"data": msg_dict(PEER, "9999", "[EMCOM] (1/2) " + "a" * 100, 0x0B000010)}
    )
    await env.svc.on_node_bytes(f_proof(PEER, proof_for(0x0B000010, long_text)))
    out.append(
        (
            "two parts received 2,1: one message, id of part 1",
            env.last_proof_state(PEER, 0x0B000010) == "signed_unknown",
        )
    )
    # an old proof is shown as old, never confirmed
    await env.svc.on_mesh_message({"data": msg_dict(PEER, "9999", "[EMCOM] five", 0x0B000005)})
    await env.svc.on_node_bytes(f_proof(PEER, proof_for(0x0B000005, "five", utc=T0 - 4000)))
    last = [p for p in env.names("mc5:proof") if p["msg_id"] == proof.mask_id(0x0B000005)]
    out.append(
        (
            "proof 4000 s old: shown as old",
            bool(last) and last[-1]["old"] and last[-1]["state"] != "confirmed",
        )
    )
    # junk messages
    for junk in (
        {"type": "msg", "src": 5, "dst": "x", "msg": "y", "msg_id": "1"},
        {"type": "msg", "src": PEER, "dst": "9999", "msg": "[EMCOM] z", "msg_id": "zz"},
        {"type": "pos"},
        {},
    ):
        await env.svc.on_mesh_message({"data": junk})
    await env.svc.on_mesh_message({"data": "not a dict"})
    out.append(("junk from the router is ignored", True))
    return out


async def _key_cases(tmp: Path) -> tuple[Cases, Env]:
    env = await Env(tmp, "keys.db").open()
    out: Cases = []
    await env.online()
    k1, k2 = proof.make_key_pair(), proof.make_key_pair()
    b1, b2 = proof.build_key_body(k1, PEER, int(T0)), proof.build_key_body(k2, PEER, int(T0) + 5)

    async def signed(pair: proof.KeyPair, msg_id: int) -> str | None:
        await env.svc.on_mesh_message({"data": msg_dict(PEER, "9999", "[EMCOM] k", msg_id)})
        item = proof.ProofItem(
            proof.mask_id(msg_id), proof.message_hash(PEER, msg_id, 1, "9999", "k")
        )
        await env.svc.on_node_bytes(
            f_proof(PEER, proof.build_proof_body(pair, PEER, int(env.t[0]), [item]))
        )
        return env.last_proof_state(PEER, msg_id)

    await env.svc.on_node_bytes(f_key(PEER, b1))
    await env.svc.on_node_bytes(f_key(PEER, b1))
    known = env.svc.keys()["known"]
    out.append(
        (
            "key heard once: listed, not confirmed, one event",
            len(known) == 1 and not known[0]["confirmed"] and len(env.names("mc5:key")) == 1,
        )
    )
    fp1, fp2 = proof.fingerprint(k1.public_key), proof.fingerprint(k2.public_key)
    out.append(
        (
            "confirm: unknown call and unknown fingerprint are 404",
            await _refused(env.svc.confirm_key("NOBODY", fp1), 404)
            and await _refused(env.svc.confirm_key(PEER, fp2), 404),
        )
    )
    done = await env.svc.confirm_key(PEER, fp1.replace(" ", "").upper())
    out.append(
        (
            "key confirmed by its fingerprint",
            done["confirmed"] and await signed(k1, 0x0C000001) == "confirmed",
        )
    )
    await env.svc.on_node_bytes(f_key(PEER, b2))
    out.append(
        (
            "second key does not replace the confirmed one",
            [k["confirmed"] for k in env.svc.keys()["known"]].count(True) == 1
            and await signed(k2, 0x0C000002) == "wrong_key",
        )
    )
    await env.svc.on_node_bytes(f_key(PEER, proof.build_key_body(k1, PEER, int(T0), revoked=True)))
    keys = {k["fingerprint"]: k for k in env.svc.keys()["known"]}
    out.append(
        (
            "revoked key: revoked, no longer confirmed",
            keys[fp1]["revoked"] and not keys[fp1]["confirmed"],
        )
    )
    out.append(
        (
            "a message signed by the revoked key is wrong key",
            await signed(k1, 0x0C000003) == "wrong_key",
        )
    )
    out.append(
        (
            "next key of the callsign is only signed, unknown",
            await signed(k2, 0x0C000004) == "signed_unknown",
        )
    )
    out.append(
        (
            "revoked key cannot be confirmed (409), the next one can",
            await _refused(env.svc.confirm_key(PEER, fp1), 409)
            and (await env.svc.confirm_key(PEER, fp2))["confirmed"],
        )
    )
    out.append(
        (
            "after confirming the next key it is confirmed",
            await signed(k2, 0x0C000005) == "confirmed",
        )
    )
    for _ in range(6):
        await env.svc.on_node_bytes(
            f_key(PEER, proof.build_key_body(proof.make_key_pair(), PEER, int(T0)))
        )
    out.append(
        (
            "a flood of keys for one callsign is capped",
            len(list(env.svc.keys()["known"])) == 4,
        )
    )
    forged = bytearray(proof.build_key_body(proof.make_key_pair(), "X", int(T0)))
    forged[-1] ^= 1
    await env.svc.on_node_bytes(f_key("X", bytes(forged)))
    out.append(("key with a bad signature is ignored", len(env.svc.keys()["known"]) == 4))
    return out, env


async def _restart_cases(tmp: Path, first: Env) -> Cases:
    out: Cases = []
    own = await first.svc.own_key(replace=False)
    env = await Env(tmp, "keys.db", clock_start=first.t[0] + 5).open()
    await env.online()
    known = {k["fingerprint"]: k for k in env.svc.keys()["known"]}
    before = {k["fingerprint"]: k for k in first.svc.keys()["known"]}
    out.append(
        (
            "restart: known keys, revocations and confirmation come back",
            known == before and sum(k["confirmed"] for k in known.values()) == 1,
        )
    )
    out.append(
        ("restart: own key is the same", env.svc.keys()["own"]["fingerprint"] == own["fingerprint"])
    )
    confirmed = next(fp for fp, k in known.items() if k["confirmed"])
    out.append(("restart: the confirmed key is still confirmed", confirmed in before))
    import sqlite3

    with sqlite3.connect(env.storage.db_path) as conn:
        enc = conn.execute("SELECT private_enc FROM mc5_own_key").fetchone()[0]
    seed = proof.export_private_key(env.svc._own[0]).hex()  # type: ignore[index]  # key exists
    rows = await env.svc.proofs(0)
    out.append(
        (
            "restart: stored proof states answer GET proofs (number ids, at, newest first)",
            len(rows) >= 5
            and all(isinstance(r["msg_id"], int) and r["at"] >= int(T0) for r in rows)
            and [r["at"] for r in rows] == sorted((r["at"] for r in rows), reverse=True)
            and await env.svc.proofs(int(env.t[0]) + 10_000) == [],
        )
    )
    out.append(("own private key is stored encrypted", enc.startswith("v1:") and seed not in enc))
    return out


async def _transfer_cases(tmp: Path) -> Cases:
    env = await Env(tmp, "tf.db").open()
    out: Cases = []
    await env.online()
    xid = await env.svc.start_transfer(PEER, "image", 1, "a.jpg", JPEG)
    out.append(
        (
            "second outgoing transfer while one runs is 409",
            await _refused(env.svc.start_transfer(PEER, "file", 0, "b.bin", b"x"), 409),
        )
    )
    await env.node.pump(env.svc)
    blocks = env.node.got[xid]
    out.append(
        (
            "outgoing: TX_DATA blocks give the object back",
            b"".join(blocks[i] for i in sorted(blocks)) == JPEG,
        )
    )
    await env.svc.on_node_bytes(f_tx_state(xid, 3, 3, 3))
    states = [t["state"] for t in env.names("mc5:transfer") if t["xid"] == xid]
    out.append(
        (
            "outgoing: waiting, in_progress, done events",
            states[0] == "waiting" and "in_progress" in states and states[-1] == "done",
        )
    )
    objs = env.svc.objects()
    out.append(
        (
            "outgoing: the sent object is in the list",
            len(objs) == 1
            and objs[0]["direction"] == "out"
            and objs[0]["kind"] == "image"
            and bool(env.names("mc5:object")),
        )
    )
    out.append(
        (
            "too big is 413, empty is 422, bad kind is 422",
            await _refused(env.svc.start_transfer(PEER, "voice", 16, "v", b"x" * 9001), 413)
            and await _refused(env.svc.start_transfer(PEER, "file", 0, "f", b""), 422)
            and await _refused(env.svc.start_transfer(PEER, "movie", 0, "f", b"x"), 422),
        )
    )
    out.append(
        (
            "a group as destination is 422",
            await _refused(env.svc.start_transfer("9999", "file", 0, "f", b"x"), 422),
        )
    )
    # incoming
    await env.svc.on_node_bytes(f_rx_offer(9, len(JPEG), digest8(JPEG)))
    out.append(("incoming offer is answered with RX_HAVE", len(env.node.ops(0x0A)) == 1))
    for i in range(3):
        await env.svc.on_node_bytes(f_rx_data(9, i, JPEG[i * 100 : (i + 1) * 100]))
    out.append(
        (
            "incoming: every block acknowledged, RX_DONE digest right",
            len(env.node.ops(6)) == 3 and env.node.ops(7)[-1][5] == 0,
        )
    )
    inbound = [o for o in env.svc.objects() if o["direction"] == "in"]
    out.append(
        (
            "incoming: object stored, event sent",
            len(inbound) == 1
            and any(p["direction"] == "in" for p in env.names("mc5:object"))
            and inbound[0]["peer"] == PEER,
        )
    )
    c = env.client()
    resp = await c.get(f"/api/mc5/objects/{inbound[0]['id']}/content")
    h = resp.headers
    out.append(
        (
            "content: attachment, nosniff, image type from the magic bytes",
            resp.content == JPEG
            and h["content-disposition"].startswith("attachment")
            and h["x-content-type-options"] == "nosniff"
            and h["content-type"] == "image/jpeg",
        )
    )
    bad = b"not an image at all" * 5
    await env.svc.on_node_bytes(f_rx_offer(10, len(bad), digest8(bad), "fake.jpg"))
    await env.svc.on_node_bytes(f_rx_data(10, 0, bad))
    fake = [o for o in env.svc.objects() if o["name"] == "fake.jpg"]
    r2 = await c.get(f"/api/mc5/objects/{fake[0]['id']}/content") if fake else None
    out.append(
        (
            "image without magic bytes: octet-stream, still attachment",
            r2 is not None
            and r2.headers["content-type"] == "application/octet-stream"
            and r2.headers["content-disposition"].startswith("attachment")
            and fake[0]["mime"] is None,
        )
    )
    wrong = JPEG[:-1] + b"\x00"
    await env.svc.on_node_bytes(f_rx_offer(11, len(wrong), digest8(JPEG), "wrong.jpg"))
    for i in range(3):
        await env.svc.on_node_bytes(f_rx_data(11, i, wrong[i * 100 : (i + 1) * 100]))
    out.append(
        (
            "wrong digest: RX_DONE says 1, no object",
            env.node.ops(7)[-1][5] == 1
            and not [o for o in env.svc.objects() if o["name"] == "wrong.jpg"],
        )
    )
    out.append(
        (
            "filename in the header is plain ASCII",
            '"' not in _filename('a"b\r\n.jpg')
            and "\n" not in _filename("x\ny")
            and _filename("../../etc") == ".._.._etc",
        )
    )
    return out


async def _lost_cases(tmp: Path) -> Cases:
    env = await Env(tmp, "lost.db").open()
    out: Cases = []
    await env.online()
    xid = await env.svc.start_transfer(PEER, "file", 0, "f.bin", b"y" * 150)
    await env.node.pump(env.svc)
    env.node.up, env.connected = False, False
    env.advance(500)
    await env.svc.tick()
    st = env.svc.state()
    row = [t for t in st["transfers"] if t["xid"] == xid]
    out.append(
        (
            "node lost: not available, transfer kept and waiting",
            not st["available"] and bool(row) and row[0]["state"] == "waiting",
        )
    )
    env.node.up, env.connected = True, True
    await env.svc.tick()
    await env.node.pump(env.svc)
    out.append(("node back: QUERY sent again", len(env.node.ops(1)) >= 2))
    await env.svc.on_node_bytes(f_state(tx=xid))
    row = [t for t in env.svc.state()["transfers"] if t["xid"] == xid]
    out.append(
        (
            "node knows the transfer: it goes on, not failed",
            bool(row) and row[0]["state"] != "failed",
        )
    )
    await env.svc.on_node_bytes(f_tx_state(xid, 3, 2, 2))
    out.append(
        (
            "... and finishes",
            next(t for t in env.svc.state()["transfers"] if t["xid"] == xid)["state"] == "done",
        )
    )
    return out


async def _key_send_cases(tmp: Path) -> Cases:
    env = await Env(tmp, "send.db").open()
    out: Cases = []
    await env.online()
    out.append(("send key without own key is 409", await _refused(env.svc.send_own_key(), 409)))
    first = await env.svc.own_key(replace=False)
    await env.svc.send_own_key()
    out.append(("own key sent once", len(env.node.ops(9)) == 1))
    out.append(
        (
            "second send within the hour is 429",
            await _refused(env.svc.send_own_key(), 429) and len(env.node.ops(9)) == 1,
        )
    )
    env.advance(3601)
    await env.svc.send_own_key()
    out.append(("after an hour it goes again", len(env.node.ops(9)) == 2))
    again = await env.svc.own_key(replace=False)
    out.append(
        (
            "create without replace returns the same key",
            again["fingerprint"] == first["fingerprint"],
        )
    )
    new = await env.svc.own_key(replace=True)
    frames = [f[5:] for f in env.node.ops(9)][-2:]
    kb = [proof.parse_key_body(b) for b in frames]
    out.append(("replace: two KEY_TX frames", len(frames) == 2 and len(env.node.ops(9)) == 4))
    out.append(
        (
            "... both self-signed, old revoked, new not",
            kb[0].revoked
            and not kb[1].revoked
            and proof.verify_key_body("DK5EN-1", kb[0])
            and proof.verify_key_body("DK5EN-1", kb[1])
            and proof.fingerprint(kb[1].public_key) == new["fingerprint"] != first["fingerprint"],
        )
    )
    env.node.up = False
    out.append(
        (
            "replace with the link down is 409 and changes nothing",
            await _refused(env.svc.own_key(replace=True), 409)
            and env.svc.keys()["own"]["fingerprint"] == new["fingerprint"],
        )
    )
    return out


async def _key_refused_cases(tmp: Path) -> Cases:
    """The node answers KEY_TX only when it refuses; nobody may then believe the key went out."""
    env = await Env(tmp, "refused.db").open()
    out: Cases = []
    await env.online()
    await env.svc.own_key(replace=False)
    reasons: list[int] = [link.Reason.TOO_OFTEN, link.Reason.BAD_FRAME]

    async def refusing(frame: bytes) -> bool:
        env.node.sent.append(frame)
        if frame[2] == link.Op.KEY_TX and reasons:
            body = bytes([link.Op.KEY_TX]) + frame[3:5] + bytes([reasons.pop(0)])
            await env.svc.on_node_bytes(_nf(link.Op.ERROR, body))
        return True

    env.svc._send_frame = refusing
    out.append(
        ("node refuses the key, too often: 429", await _refused(env.svc.send_own_key(), 429))
    )
    out.append(("another refusal is 409, not 'sent'", await _refused(env.svc.send_own_key(), 409)))
    await env.svc.send_own_key()
    out.append(("a refusal does not start the hour: sent now", len(env.node.ops(9)) == 3))
    out.append(("after a good one the hour counts", await _refused(env.svc.send_own_key(), 429)))
    late = bytes([link.Op.KEY_TX]) + env.node.ops(9)[-1][3:5] + bytes([link.Reason.TIMEOUT])
    await env.svc.on_node_bytes(_nf(link.Op.ERROR, late))
    await env.svc.send_own_key()
    out.append(("given up by the node after minutes: may go again", len(env.node.ops(9)) == 4))
    reasons.append(link.Reason.TOO_OFTEN)
    old = env.svc.keys()["own"]["fingerprint"]
    out.append(
        (
            "revocation refused: the old key stays the own key",
            await _refused(env.svc.own_key(replace=True), 429)
            and env.svc.keys()["own"]["fingerprint"] == old,
        )
    )
    return out


async def run_mc5_service_tests() -> bool:
    """Return True iff every MeshCom 5 service guard passes."""
    results: Cases = []
    log: list[str] = []

    class _Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            log.append(record.getMessage())

    capture = _Capture(logging.DEBUG)
    root = logging.getLogger()
    old_level = root.level
    root.addHandler(capture)
    root.setLevel(logging.DEBUG)
    try:
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            for i, case in enumerate(
                (
                    _link_cases,
                    _sign_cases,
                    _long_cases,
                    _receive_cases,
                    _transfer_cases,
                    _lost_cases,
                    _key_send_cases,
                    _key_refused_cases,
                )
            ):
                sub = tmp / f"s{i}"
                sub.mkdir()
                results += await case(sub)
            sub = tmp / "keys"
            sub.mkdir()
            key_results, env = await _key_cases(sub)
            results += key_results + await _restart_cases(sub, env)
    finally:
        root.removeHandler(capture)
        root.setLevel(old_level)
    results.append(
        (
            "nothing from the radio or the keys is in any log line",
            not any(MARKER_TEXT in line or "ü" in line for line in log),
        )
    )
    for label, ok in results:
        print(f"{'PASS' if ok else 'FAIL'} | {label}")
    passed = sum(1 for _, ok in results if ok)
    print(f"mc5 service: {passed}/{len(results)} tests passed")
    return passed == len(results)

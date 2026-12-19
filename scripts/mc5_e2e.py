#!/usr/bin/env python3
"""End-to-end check of the MeshCom 5 routes of McApp against the fake node (loopback only).

    uv run python scripts/mc5_e2e.py [--keep]

Starts the fake node (`scripts/mc5_fake_node.py`, in this process) and the real backend (through
`scripts/mc5_demo.sh backend`, in a fresh /tmp directory, port 2981) and drives the HTTP routes of
`doc/mc5.md`: state in both modes, text with priority and signature, image out and back byte for
byte, incoming objects, proofs and key confirmation, 409 in mode 4, delete, refused and failed
transfers, a switch to MeshCom 4 in the middle of a transfer and a restart of the backend in the
middle of an incoming transfer. Waits are event driven (the SSE stream `/events`, a hook of the
node); exit 0 only if every check passed.
"""

# ruff: noqa: PLR2004 - checks compare literal HTTP statuses and counts; the number is the point

from __future__ import annotations

import argparse
import asyncio
import shutil
import socket
import sys
import tempfile
from pathlib import Path

from mc5_e2e_more import MORE_SECTIONS
from mc5_e2e_rig import Checks, Rig
from mc5_fake_scenarios import OWN, PEERS, make_png, play, sample_object

from mcapp.mc5 import link, proof

# ---------------------------------------------------------------- sections


async def section_state(r: Rig, check: Checks) -> None:
    st = await r.state()
    check(
        "state mode 5: available, call, features, limits",
        st["available"]
        and st["listen"] == 5
        and st["call"] == OWN
        and all(st["features"].values())
        and st["limits"] == {"text": 2400, "image": 25000, "voice": 9000, "file": 25000},
        st,
    )
    sim = await r.http.get(f"http://127.0.0.1:{r.port}/sim/state")
    check(
        "fake node control endpoint answers", sim.status_code == 200 and sim.json()["listen"] == 5
    )
    await r.listen(4)
    st = await r.state()
    check(
        "state mode 4: features all off", st["listen"] == 4 and not any(st["features"].values()), st
    )
    text = await r.post("/api/mc5/text", dst=PEERS[0], text="hi", priority=0, sign=False)
    check("mode 4: text is 409", text.status_code == 409, text.text)
    obj = await r.send_object("file", 0, "a.txt", b"abc")
    check("mode 4: transfer is 409", obj.status_code == 409, obj.text)
    await r.listen(5)
    check("back in mode 5", (await r.state())["features"]["image"] is True)


async def section_text(r: Rig, check: Checks) -> None:
    key = (await r.post("/api/mc5/keys/own")).json()
    keys = (await r.http.get("/api/mc5/keys")).json()
    check("own key created and listed", keys["own"] == key and key["call"] == OWN, keys)
    sent = await r.post("/api/mc5/keys/own/send")
    check("own key sent by radio", sent.status_code == 200, sent.text)
    again = await r.post("/api/mc5/keys/own/send")
    check("own key sent twice in an hour is 429", again.status_code == 429, again.text)
    body = next(bytes.fromhex(f["hex"]) for f in r.node.log if f["op"] == "KEY_TX")
    key_body = proof.parse_key_body(body[5 : body[0]])
    check(
        "KEY_TX body: self signature, fingerprint of the own key",
        proof.verify_key_body(OWN, key_body)
        and proof.fingerprint(key_body.public_key) == key["fingerprint"],
    )

    long_text = "Lagebericht " + "x" * 280  # three parts on air
    umlauts = "Äußerst dringend: Ölleck, Größe 10 µm € " * 12  # frames are cut inside characters
    plan = ((1, "Strom aus in Nord"), (0, umlauts), (0, "normaler Text, signiert"), (2, long_text))
    for prio, text in plan:  # the urgent one sends the proof of all three at once
        before = len(r.node.texts)
        res = await r.post("/api/mc5/text", dst=PEERS[0], text=text, priority=prio, sign=True)
        ok = res.status_code == 200 and await r.hub.until(lambda b=before: len(r.node.texts) > b)
        check(
            f"text prio {prio}, signed, {len(text)} chars: SEND_TEXT arrives, priority, whole text",
            ok and r.node.texts[-1]["prio"] == prio and r.node.texts[-1]["text"] == text,
            res.text,
        )
    check("long text went out in three parts", r.node.texts[-1]["parts"] == 3, r.node.texts[-1])
    found = await r.hub.until(lambda: any(f["op"] == "PROOF_TX" for f in r.node.log))
    frame = next((bytes.fromhex(f["hex"]) for f in r.node.log if f["op"] == "PROOF_TX"), b"")
    parsed = proof.parse_proof_body(frame[5 : frame[0]]) if found else None
    want = {
        proof.mask_id(t["id"]): proof.message_hash(OWN, t["id"], t["prio"], t["dest"], t["text"])
        for t in r.node.texts
    }
    got = {i.msg_id: i.message_hash for i in parsed.items} if parsed else {}
    check(
        "one PROOF_TX covers id and hash of all four texts (umlauts, long)",
        got == want,
        got,
    )
    check(
        "the proof verifies with the own key",
        parsed is not None and proof.verify_proof(OWN, parsed, key_body.public_key),
    )
    proofs_sent = sum(f["op"] == "PROOF_TX" for f in r.node.log)
    before = len(r.node.texts)
    await r.post("/api/mc5/text", dst=PEERS[0], text="unsigned", priority=0, sign=False)
    await r.hub.until(lambda: len(r.node.texts) > before)
    await asyncio.sleep(1.5)  # negative check: the time a proof would need (the tick is 1 s)
    check(
        "unsigned text: no further PROOF_TX",
        sum(f["op"] == "PROOF_TX" for f in r.node.log) == proofs_sent,
    )

    bad = await r.post("/api/mc5/text", dst=PEERS[0], text="x", priority=7)
    check("bad priority is 422", bad.status_code == 422, bad.text)
    big = await r.post("/api/mc5/text", dst=PEERS[0], text="x" * 2401, priority=0)
    check("text over the limit is 413", big.status_code == 413, big.text)
    huge = await r.send_object("voice", 16, "v.c2", bytes(9001))
    check("voice over the limit is 413", huge.status_code == 413, huge.text)


async def section_image(r: Rig, check: Checks) -> None:
    png = make_png()
    res = await r.send_object("image", 4, "out.png", png)
    xid = res.json().get("xid", 0)
    done = await r.hub.until(lambda: r.hub.transfer(xid, "done") is not None)
    check("image out: transfer done", res.status_code == 200 and done, res.text)
    check(
        "image out: the node got the same bytes",
        r.node.last_out is not None and r.node.last_out[3] == png,
    )
    start = len(r.hub.events)
    kind, fmt, name, data = r.node.last_out or (0, 0, "", b"")
    r.node.offer(PEERS[0], kind, fmt, name, data)  # the partner sends the picture back
    got = await r.hub.until(
        lambda: any(
            o["direction"] == "in" and o["name"] == "out.png"
            for o in r.hub.named("mc5:object", start)
        )
    )
    objs = (await r.http.get("/api/mc5/objects")).json()
    mine = r.objects_by(objs, direction="in", name="out.png")
    content = await r.http.get(f"/api/mc5/objects/{mine[0]['id']}/content") if mine else None
    check(
        "image back: stored, readable, byte for byte",
        got and content is not None and content.content == png,
        mine,
    )
    check(
        "image back: attachment, nosniff, mime from the magic bytes",
        content is not None
        and content.headers["content-type"] == "image/png"
        and content.headers["content-disposition"].startswith("attachment")
        and content.headers["x-content-type-options"] == "nosniff",
        content and content.headers,
    )
    check(
        "image out is listed as own object",
        len(r.objects_by(objs, direction="out", kind="image")) == 1,
        objs,
    )
    if mine:
        gone = await r.http.delete(f"/api/mc5/objects/{mine[0]['id']}")
        after = await r.http.get(f"/api/mc5/objects/{mine[0]['id']}/content")
        twice = await r.http.delete(f"/api/mc5/objects/{mine[0]['id']}")
        check(
            "delete: 200, then content 404, second delete 404",
            (gone.status_code, after.status_code, twice.status_code) == (200, 404, 404),
        )


async def section_objects(r: Rig, check: Checks) -> None:
    start = len(r.hub.events)
    r.node.arm_out = []
    play(r.node, "objects")
    await r.hub.until(
        lambda: len([o for o in r.hub.named("mc5:object", start) if o["direction"] == "in"]) == 3
    )
    objs = (await r.http.get("/api/mc5/objects")).json()
    for what, peer in (("image", PEERS[0]), ("voice", PEERS[0]), ("file", PEERS[1])):
        kind, fmt, name, data = sample_object(what)
        found = r.objects_by(objs, direction="in", name=name, peer=peer)
        content = await r.http.get(f"/api/mc5/objects/{found[0]['id']}/content") if found else None
        mime = {"image": "image/png"}.get(what, "application/octet-stream")
        check(
            f"incoming {what}: stored from {peer}, bytes equal, kind and format",
            content is not None
            and content.content == data
            and found[0]["kind"] == what
            and found[0]["format"] == fmt
            and content.headers["content-type"] == mime,
            found,
        )
        del kind


async def section_proofs(r: Rig, check: Checks) -> None:
    start = len(r.hub.events)
    info = play(r.node, "emcom")
    rows = {m["msg_id"]: m for m in info["messages"]}

    def states(now: str) -> dict[int, tuple[str, bool]]:
        seen: dict[int, tuple[str, bool]] = {}
        for p in r.hub.named("mc5:proof", start):
            if p["call"] in PEERS:
                seen[p["msg_id"]] = (p["state"], p["old"])
        return {k: v for k, v in seen.items() if rows[k][now] != "not_signed"}

    def reached(now: str) -> bool:
        want = {k: (m[now], m.get("old", False)) for k, m in rows.items() if m[now] != "not_signed"}
        return states(now) == want

    ok = await r.hub.until(lambda: reached("before"))
    stored = (await r.http.get("/api/mc5/proofs")).json()
    check("EMCOM before confirm: signed unknown, wrong key (revoked), old", ok, states("before"))
    check(
        "EMCOM: the unsigned message has no proof row",
        not any(p["msg_id"] == info["messages"][0]["msg_id"] for p in stored),
        stored,
    )
    keys = (await r.http.get("/api/mc5/keys")).json()["known"]
    check(
        "EMCOM keys heard by radio are listed, none confirmed",
        len(keys) == 4 and not any(k["confirmed"] for k in keys),
        keys,
    )
    fp = info["fingerprints"]["DK5EN-98/a"].replace(" ", "")
    res = await r.post(f"/api/mc5/keys/{PEERS[0]}/{fp}/confirm")
    ok = res.status_code == 200 and await r.hub.until(lambda: reached("after"))
    check("EMCOM after confirm: confirmed, and wrong key for the other key", ok, states("after"))
    stored = {p["msg_id"]: p["state"] for p in (await r.http.get("/api/mc5/proofs")).json()}
    check(
        "EMCOM stored states follow the confirmation",
        all(stored.get(k) == m["after"] for k, m in rows.items() if m["after"] != "not_signed"),
        stored,
    )
    nope = await r.post(f"/api/mc5/keys/{PEERS[0]}/0000000000000000/confirm")
    rev = info["fingerprints"]["DK5EN-99/revoked"].replace(" ", "")
    revoked = await r.post(f"/api/mc5/keys/{PEERS[1]}/{rev}/confirm")
    check(
        "confirm of an unknown key is 404, of a revoked key 409",
        (nope.status_code, revoked.status_code) == (404, 409),
        (nope.text, revoked.text),
    )


async def section_failures(r: Rig, check: Checks) -> None:
    play(r.node, "refuse_fail")
    for want, reason in (
        ("refused", link.Reason.NO_APP_AT_RECEIVER),
        ("failed", link.Reason.NO_WAY_FOUND),
    ):
        res = await r.send_object("file", 0, f"{want}.txt", b"x" * 1500)
        xid = res.json().get("xid", 0)
        ok = await r.hub.until(lambda x=xid, w=want: r.hub.transfer(x, w) is not None)
        final = r.hub.transfer(xid, want)
        check(
            f"outgoing transfer {want} with reason {reason.name.lower()}",
            ok and final is not None and final["reason"] == reason.name.lower(),
            final,
        )
    st = await r.state()
    check(
        "no transfer is left running after refused and failed",
        not [t for t in st["transfers"] if t["state"] in ("waiting", "accepted", "in_progress")],
        st,
    )


async def section_cancel(r: Rig, check: Checks) -> None:
    r.node.speed = 3000.0
    res = await r.send_object("image", 4, "slow.png", make_png())
    xid = res.json().get("xid", 0)
    await r.hub.until(
        lambda: any(
            t["xid"] == xid and t["state"] == "in_progress" for t in r.hub.named("mc5:transfer")
        )
    )
    second = await r.send_object("file", 0, "second.txt", b"x")
    check(
        "a second outgoing transfer is 409 while one runs", second.status_code == 409, second.text
    )
    gone = await r.http.delete(f"/api/mc5/transfers/out/{xid}")
    ok = await r.hub.until(lambda: r.hub.transfer(xid, "cancelled") is not None)
    unknown = await r.http.delete("/api/mc5/transfers/out/4242")
    check(
        "cancel an outgoing transfer: 200, state cancelled, unknown is 404",
        (gone.status_code, unknown.status_code) == (200, 404) and ok,
        (gone.text, unknown.text),
    )
    r.node.speed = 200_000.0


async def section_mc4(r: Rig, check: Checks) -> None:
    start = len(r.hub.events)
    xid = play(r.node, "mc4_midway")["xid"]
    ok = await r.hub.until(lambda: r.hub.transfer(xid, "failed", start) is not None)
    failed = r.hub.transfer(xid, "failed", start)
    st = await r.state()
    check(
        "switch to MeshCom 4 in a transfer: failed with reason 9, state mode 4",
        ok
        and failed is not None
        and failed["reason"] == "not_listening_mc5"
        and st["listen"] == 4
        and failed["done"] < failed["total"],
        (failed, st),
    )
    res = await r.post("/api/mc5/text", dst=PEERS[0], text="x", priority=0)
    check("after the switch: text is 409", res.status_code == 409, res.text)
    await r.listen(5)
    check("back to mode 5, features on", (await r.state())["features"]["file"] is True)
    r.node.mc4_after = r.node.blocks_moved + 40  # now the same while the app sends
    res = await r.send_object("image", 4, "mc4.png", make_png())
    xid = res.json().get("xid", 0)
    ok = await r.hub.until(lambda: r.hub.transfer(xid, "failed", start) is not None)
    failed = r.hub.transfer(xid, "failed", start)
    check(
        "switch to MeshCom 4 while the app sends: failed with reason 9",
        ok and failed is not None and failed["reason"] == "not_listening_mc5",
        failed,
    )
    await r.listen(5)
    res = await r.send_object("file", 0, "after.txt", b"after the switch")
    xid = res.json().get("xid", 0)
    ok = await r.hub.until(lambda: r.hub.transfer(xid, "done", start) is not None)
    check(
        "a new transfer starts and finishes after the failed one",
        res.status_code == 200 and ok,
        res.text,
    )


async def section_restart(r: Rig, check: Checks) -> None:
    r.node.speed = 3000.0
    start = len(r.hub.events)
    xid = r.node.offer(PEERS[0], *sample_object("image"))
    await r.hub.until(
        lambda: any(t["xid"] == xid and t["done"] >= 30 for t in r.hub.named("mc5:transfer", start))
    )
    done0 = max(t["done"] for t in r.hub.named("mc5:transfer", start) if t["xid"] == xid)
    moved0 = r.node.blocks_moved
    await r.stop_backend()
    mark = len(r.hub.events)
    r.node.speed = 200_000.0
    await r.start_backend()
    ok = await r.hub.until(lambda: r.hub.transfer(xid, "done", mark) is not None, 60)
    first = next((t for t in r.hub.named("mc5:transfer", mark) if t["xid"] == xid), {})
    total = first.get("total", 0)
    objs = (await r.http.get("/api/mc5/objects")).json()
    found = r.objects_by(objs, direction="in", name="picture.png", peer=PEERS[0])
    data = (
        (
            await r.http.get(f"/api/mc5/objects/{max(found, key=lambda o: o['id'])['id']}/content")
        ).content
        if found
        else b""
    )
    check(
        "restart in a running incoming transfer: finishes, object byte for byte",
        ok and data == sample_object("image")[3],
        (first, len(data)),
    )
    check(
        "restart: the blocks on disk were kept (resumed, not started again)",
        first.get("done", 0) >= done0 and r.node.blocks_moved - moved0 < total - done0 + 40,
        (done0, first, r.node.blocks_moved - moved0),
    )
    keys = (await r.http.get("/api/mc5/keys")).json()
    check(
        "restart: own key, known keys and confirmation are back",
        keys["own"] is not None and any(k["confirmed"] for k in keys["known"]),
        keys,
    )


async def section_keys(r: Rig, check: Checks) -> None:
    old = (await r.http.get("/api/mc5/keys")).json()["own"]
    await r.listen(4)
    res = await r.post("/api/mc5/keys/own", replace=True)
    check("replace the own key in mode 4 is 409", res.status_code == 409, res.text)
    await r.listen(5)
    sent = sum(f["op"] == "KEY_TX" for f in r.node.log)
    new = (await r.post("/api/mc5/keys/own", replace=True)).json()
    frames = [bytes.fromhex(f["hex"]) for f in r.node.log if f["op"] == "KEY_TX"][sent:]
    bodies = [proof.parse_key_body(f[5 : f[0]]) for f in frames]
    check(
        "replace: the old key goes out revoked, then the new one",
        len(bodies) == 2
        and bodies[0].revoked
        and proof.fingerprint(bodies[0].public_key) == old["fingerprint"]
        and not bodies[1].revoked
        and proof.fingerprint(bodies[1].public_key) == new["fingerprint"] != old["fingerprint"],
        (old, new, len(bodies)),
    )
    again = await r.post("/api/mc5/keys/own/send")
    check("after replace the hourly send limit counts: 429", again.status_code == 429, again.text)


async def run(keep: bool) -> int:
    root = Path(tempfile.mkdtemp(prefix="mc5-e2e."))
    rig, check = Rig(root), Checks()
    try:
        if socket.socket().connect_ex(("127.0.0.1", 2981)) == 0:
            print("port 2981 is in use (a demo or McApp runs?)", file=sys.stderr)
            return 2
        await rig.start_node()
        await rig.start_backend()
        await rig.hub.until(lambda: rig.node.consumers > 0)
        for section in (
            section_state,
            section_text,
            section_image,
            section_objects,
            section_proofs,
            section_failures,
            section_cancel,
            section_mc4,
            section_keys,
            section_restart,
            *MORE_SECTIONS,
        ):
            await section(rig, check)
    finally:
        await rig.stop_all()
        if not keep:
            shutil.rmtree(root, ignore_errors=True)
    failed = [n for ok, n in check.results if not ok]
    print(
        f"\n{len(check.results) - len(failed)}/{len(check.results)} checks passed"
        + (f"; FAILED: {failed}" if failed else "")
        + (f"; kept {root}" if keep else "")
    )
    return 1 if failed else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--keep", action="store_true", help="keep the temporary directory and logs")
    return asyncio.run(run(ap.parse_args().keep))


if __name__ == "__main__":
    sys.exit(main())

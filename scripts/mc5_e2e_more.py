"""More sections of `scripts/mc5_e2e.py`: link loss, hostile input, proof order, limits.

Split out for the file-length ratchet; the rig and the checks are those of `mc5_e2e_rig.py`.
"""

# ruff: noqa: PLR2004 - checks compare literal HTTP statuses and counts; the number is the point

from __future__ import annotations

import time

from mc5_e2e_rig import Checks, Rig
from mc5_fake_scenarios import OWN, PEERS, key_pair, sample_object

from mcapp.mc5 import link, proof
from mcapp.mc5_service_tests import f_key, f_proof


async def section_limits(r: Rig, check: Checks) -> None:
    data = bytes(range(256)) * 97 + bytes(168)  # exactly 25,000 bytes
    res = await r.send_object("file", 0, "max.bin", data)
    xid = res.json().get("xid", 0)
    ok = await r.hub.until(lambda: r.hub.transfer(xid, "done") is not None)
    check(
        "a file of exactly 25,000 bytes goes out, 250 blocks",
        ok and r.node.last_out is not None and r.node.last_out[3] == data,
        res.text,
    )
    kind, fmt = int(link.Kind.FILE), int(link.Format.OTHER)
    outcome = ""
    for i in range(12):  # at most 10 objects per sender and day, the rest is refused
        xid = r.node.offer(PEERS[0], kind, fmt, f"n{i}.txt", f"note {i} ".encode() * 9)
        await r.hub.until(lambda x=xid: any(r.hub.transfer(x, st) for st in ("done", "refused")))
        outcome = "done" if r.hub.transfer(xid, "done") else "refused"
        if outcome == "refused":
            break
    refused = r.hub.transfer(xid, "refused")
    check(
        "per-sender limit: refused with reason sender_blocked",
        outcome == "refused" and refused is not None and refused["reason"] == "sender_blocked",
        (i, refused),
    )
    other = r.node.offer(PEERS[1], kind, fmt, "other.txt", b"other sender " * 9)
    ok = await r.hub.until(lambda: r.hub.transfer(other, "done") is not None)
    check("another sender is still accepted", ok)


async def section_hostile(r: Rig, check: Checks) -> None:
    kind, fmt = int(link.Kind.FILE), int(link.Format.OTHER)
    bad = r.node.offer(PEERS[1], kind, fmt, "bad.txt", b"content " * 20, digest=bytes(8))
    ok = await r.hub.until(lambda: r.hub.transfer(bad, "failed") is not None)
    failed = r.hub.transfer(bad, "failed")
    names = [o["name"] for o in (await r.http.get("/api/mc5/objects")).json()]
    check(
        "wrong digest: failed with reason digest_wrong, nothing stored",
        ok and failed is not None and failed["reason"] == "digest_wrong" and "bad.txt" not in names,
        (failed, names),
    )
    evil = r.node.offer(PEERS[1], kind, fmt, "../../etc/pa\x07ss\\wd.txt", b"evil name " * 9)
    ok = await r.hub.until(lambda: r.hub.transfer(evil, "done") is not None)
    objs = (await r.http.get("/api/mc5/objects")).json()
    found = [o for o in objs if "etc" in o["name"]]
    res = await r.http.get(f"/api/mc5/objects/{found[0]['id']}/content") if found else None
    disposition = res.headers["content-disposition"] if res is not None else ""
    check(
        "hostile name: no slash, backslash or control character, safe download name",
        ok
        and bool(found)
        and not any(c in found[0]["name"] for c in "/\\\x07")
        and "/" not in disposition.split("filename=")[-1],
        (found, disposition),
    )


async def section_link(r: Rig, check: Checks) -> None:
    r.node.speed = 3000.0
    start = len(r.hub.events)
    image = sample_object("image")
    xid = r.node.offer(PEERS[1], *image)
    await r.hub.until(
        lambda: any(t["xid"] == xid and t["done"] >= 30 for t in r.hub.named("mc5:transfer", start))
    )
    r.node.set_link(up=False)  # the Bluetooth link breaks in the middle of the transfer
    gone = await r.hub.until(
        lambda: any(not s["available"] for s in r.hub.named("mc5:state", start))
    )
    r.node.speed = 200_000.0
    mark = len(r.hub.events)
    r.node.set_link(up=True)
    ok = await r.hub.until(lambda: r.hub.transfer(xid, "done", mark) is not None, 60)
    objs = (await r.http.get("/api/mc5/objects")).json()
    found = r.objects_by(objs, direction="in", name="picture.png", peer=PEERS[1])
    res = await r.http.get(f"/api/mc5/objects/{found[0]['id']}/content") if found else None
    check(
        "link down and up in a transfer: state unavailable, then it finishes byte for byte",
        gone and ok and res is not None and res.content == image[3],
        (gone, ok),
    )


async def section_order(r: Rig, check: Checks) -> None:
    """A proof before its message and its key; a forged proof leaves no trace."""
    call, start = PEERS[1], len(r.hub.events)
    pair = key_pair("99order")
    now = int(time.time())

    def signed(mid: int, text: str, *, forge: bool = False) -> bytes:
        item = proof.ProofItem(proof.mask_id(mid), proof.message_hash(call, mid, 1, OWN, text))
        body = bytearray(proof.build_proof_body(pair, call, now, [item]))
        body[-1] ^= 1 if forge else 0  # one bit of the signature
        return f_proof(call, bytes(body))

    first, forged, sentinel = r.node.next_id(), r.node.next_id(), r.node.next_id()
    r.node.push(signed(first, "Proof kam zuerst"))  # no message, no key known yet
    r.node.chat(call, OWN, "[EMCOM] Proof kam zuerst", first)
    r.node.chat(call, OWN, "[EMCOM] gefaelscht", forged)
    r.node.push(signed(forged, "gefaelscht", forge=True))
    r.node.push(f_key(call, proof.build_key_body(pair, call, now)))  # the key comes last
    r.node.chat(call, OWN, "[EMCOM] Schlusspunkt", sentinel)
    r.node.push(signed(sentinel, "Schlusspunkt"))
    seen = {}

    def reached() -> bool:
        seen.update({p["msg_id"]: p["state"] for p in r.hub.named("mc5:proof", start)})
        return proof.mask_id(sentinel) in seen

    ok = await r.hub.until(reached)
    check(
        "proof before message and key: signed unknown once both are there",
        ok and seen.get(proof.mask_id(first)) == "signed_unknown",
        seen,
    )
    check(
        "a proof with one bit of the signature changed leaves no trace",
        proof.mask_id(forged) not in seen,
        seen,
    )


async def section_input(r: Rig, check: Checks) -> None:
    """The routes refuse what the contract forbids."""
    forbidden = {
        "to a group": ("9999", "a.txt"),
        "to everybody": ("*", "a.txt"),
        "a name with a slash": (PEERS[0], "a/b.txt"),
        "a name over 40 bytes": (PEERS[0], "n" * 41 + ".txt"),
    }
    for what, (dst, name) in forbidden.items():
        res = await r.http.post(
            "/api/mc5/transfers",
            json={"dst": dst, "kind": "file", "format": 0, "name": name, "data_base64": "YWJj"},
        )
        check(f"transfer {what} is 422", res.status_code == 422, res.text)
    res = await r.http.post(
        "/api/mc5/transfers",
        json={"dst": PEERS[0], "kind": "file", "format": 0, "name": "a", "data_base64": "***"},
    )
    check("transfer with bad base64 is 422", res.status_code == 422, res.text)
    res = await r.http.delete("/api/mc5/transfers/sideways/1")
    check("delete of a transfer in a bad direction is 422", res.status_code == 422, res.text)


async def section_cancel_in(r: Rig, check: Checks) -> None:
    r.node.speed = 3000.0
    start = len(r.hub.events)
    xid = r.node.offer(PEERS[1], *sample_object("image"))
    await r.hub.until(
        lambda: any(t["xid"] == xid and t["done"] >= 10 for t in r.hub.named("mc5:transfer", start))
    )
    res = await r.http.delete(f"/api/mc5/transfers/in/{xid}")
    ok = await r.hub.until(lambda: r.hub.transfer(xid, "cancelled", start) is not None)
    r.node.speed = 200_000.0
    check(
        "cancel an incoming transfer: 200, state cancelled", res.status_code == 200 and ok, res.text
    )
    kind, fmt = int(link.Kind.FILE), int(link.Format.OTHER)
    nxt = r.node.offer(PEERS[1], kind, fmt, "next.txt", b"after the cancel " * 4)
    ok = await r.hub.until(lambda: r.hub.transfer(nxt, "done", start) is not None)
    check("the next incoming transfer is accepted after the cancel", ok)


MORE_SECTIONS = (
    section_link,
    section_hostile,
    section_order,
    section_input,
    section_cancel_in,
    section_limits,
)

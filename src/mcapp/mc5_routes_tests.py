"""Routes, isolation and wiring of the MeshCom 5 service (`sse_routes/mc5.py`, doc/mc5.md).

Second suite of the pair, apart from `mc5_service_tests` (which holds the service cases; the fake
node is in `mc5_service_fake`): every route with its success and error cases, a proxy name on
every route and the JSON content type rule (ADR-0026), and the checks that a 0x4D frame never
becomes a chat message.
"""

from __future__ import annotations

import base64
import importlib
import json
import tempfile
from pathlib import Path
from typing import Any, cast

import httpx

from .ble_client import ConnectionState
from .ble_client_remote import BLEClientRemote
from .lan_origin import TrustedOriginCORSMiddleware
from .mc5 import proof
from .mc5.service_keys import prune_proof_states
from .mc5_service_fake import (
    JPEG,
    PEER,
    T0,
    Cases,
    Env,
    digest8,
    f_key,
    f_proof,
    f_rx_data,
    f_rx_offer,
    f_state,
    msg_dict,
)
from .sse_handler import SSEManager
from .sse_routes.mc5 import build_mc5_router
from .weblite import FastAPI


async def _route_cases(tmp: Path) -> Cases:
    env = await Env(tmp, "routes.db").open()
    out: Cases = []
    c = env.client({"content-type": "application/json"})
    out.append(
        (
            "GET state before any answer: not available",
            (await c.get("/api/mc5/state")).json()["available"] is False,
        )
    )
    out.append(
        (
            "listen: 422 for mode 3 and for a text",
            (await c.post("/api/mc5/listen", json={"mode": 3})).status_code == 422
            and (await c.post("/api/mc5/listen", json={"mode": "5"})).status_code == 422,
        )
    )
    await env.online()
    r = await c.post("/api/mc5/listen", json={"mode": 4})
    out.append(
        (
            "listen 4 sends --listen 4",
            r.status_code == 200 and env.node.commands[-1] == "--listen 4",
        )
    )
    out.append(
        (
            "text: 422 on bad json, bad type, 413 on a huge body",
            (
                await c.post(
                    "/api/mc5/text", content=b"{", headers={"content-type": "application/json"}
                )
            ).status_code
            == 422
            and (await c.post("/api/mc5/text", json={"dst": 1, "text": "x"})).status_code == 422
            and (
                await c.post(
                    "/api/mc5/text",
                    content=b"{" + b" " * 20000 + b"}",
                    headers={"content-type": "application/json"},
                )
            ).status_code
            == 413,
        )
    )
    r = await c.post(
        "/api/mc5/text", json={"dst": "9999", "text": "hi", "priority": 1, "sign": False}
    )
    out.append(("text: 200 gives a ref", r.status_code == 200 and isinstance(r.json()["ref"], int)))
    r = await c.post(
        "/api/mc5/text", json={"dst": "9999", "text": "hi", "priority": 1, "sign": True}
    )
    out.append(
        ("text with sign but no key: 409 detail", r.status_code == 409 and "detail" in r.json())
    )

    b64 = base64.b64encode(JPEG).decode()
    out.append(
        (
            "transfers: 422 bad base64, bad format, 413 too big",
            (
                await c.post(
                    "/api/mc5/transfers",
                    json={
                        "dst": PEER,
                        "kind": "image",
                        "format": 1,
                        "name": "a",
                        "data_base64": "!!",
                    },
                )
            ).status_code
            == 422
            and (
                await c.post(
                    "/api/mc5/transfers",
                    json={
                        "dst": PEER,
                        "kind": "image",
                        "format": 99,
                        "name": "a",
                        "data_base64": b64,
                    },
                )
            ).status_code
            == 422
            and (
                await c.post(
                    "/api/mc5/transfers",
                    json={
                        "dst": PEER,
                        "kind": "voice",
                        "format": 16,
                        "name": "a",
                        "data_base64": base64.b64encode(b"x" * 9001).decode(),
                    },
                )
            ).status_code
            == 413,
        )
    )
    r = await c.post(
        "/api/mc5/transfers",
        json={"dst": PEER, "kind": "image", "format": 1, "name": "a.jpg", "data_base64": b64},
    )
    xid = r.json().get("xid")
    out.append(("transfers: 200 gives the xid", r.status_code == 200 and xid == 7))
    out.append(
        (
            "transfers: a second one is 409",
            (
                await c.post(
                    "/api/mc5/transfers",
                    json={
                        "dst": PEER,
                        "kind": "image",
                        "format": 1,
                        "name": "a.jpg",
                        "data_base64": b64,
                    },
                )
            ).status_code
            == 409,
        )
    )
    out.append(
        (
            "DELETE transfer: bad direction 422, unknown 404, own 200",
            (await c.delete("/api/mc5/transfers/up/7")).status_code == 422
            and (await c.delete("/api/mc5/transfers/out/8")).status_code == 404
            and (await c.delete("/api/mc5/transfers/out/7")).status_code == 200,
        )
    )
    out.append(
        (
            "objects: list, content 404, delete 404",
            (await c.get("/api/mc5/objects")).json() == []
            and (await c.get("/api/mc5/objects/5/content")).status_code == 404
            and (await c.delete("/api/mc5/objects/5")).status_code == 404,
        )
    )
    await env.svc.on_node_bytes(f_rx_offer(12, len(JPEG), digest8(JPEG)))
    for i in range(3):
        await env.svc.on_node_bytes(f_rx_data(12, i, JPEG[i * 100 : (i + 1) * 100]))
    oid = (await c.get("/api/mc5/objects")).json()[0]["id"]
    out.append(
        (
            "objects: delete 200, then 404",
            (await c.delete(f"/api/mc5/objects/{oid}")).status_code == 200
            and (await c.get(f"/api/mc5/objects/{oid}/content")).status_code == 404,
        )
    )
    out.append(
        (
            "keys: empty at first",
            (await c.get("/api/mc5/keys")).json() == {"own": None, "known": []},
        )
    )
    r = await c.post("/api/mc5/keys/own")
    fp = r.json().get("fingerprint")
    out.append(
        (
            "keys/own: created, same again, bad replace 422",
            r.status_code == 200
            and (await c.post("/api/mc5/keys/own")).json()["fingerprint"] == fp
            and (await c.post("/api/mc5/keys/own", json={"replace": "yes"})).status_code == 422,
        )
    )
    r = await c.post("/api/mc5/keys/own", json={"replace": True})
    out.append(
        ("keys/own replace: a new key", r.status_code == 200 and r.json()["fingerprint"] != fp)
    )
    out.append(
        (
            "keys/own/send: 429 right after the replace sent it",
            (await c.post("/api/mc5/keys/own/send")).status_code == 429,
        )
    )
    env.advance(3601)
    out.append(
        (
            "keys/own/send: 200 an hour later, then 429",
            (await c.post("/api/mc5/keys/own/send")).status_code == 200
            and (await c.post("/api/mc5/keys/own/send")).status_code == 429,
        )
    )
    out.append(
        (
            "confirm: 404 for an unknown key",
            (await c.post(f"/api/mc5/keys/{PEER}/0000%200000%200000%200000/confirm")).status_code
            == 404,
        )
    )
    pair = proof.make_key_pair()
    await env.svc.on_node_bytes(f_key(PEER, proof.build_key_body(pair, PEER, int(T0))))
    spaced = proof.fingerprint(pair.public_key).replace(" ", "%20")
    r = await c.post(f"/api/mc5/keys/{PEER}/{spaced}/confirm")
    out.append(
        (
            "confirm: 200 with the fingerprint from the list",
            r.status_code == 200 and r.json()["confirmed"],
        )
    )
    # a proxy name works on every route, also when the proxy rewrites Host (ADR-0026)
    routes = [*_ROUTES, ("POST", f"/api/mc5/keys/{PEER}/x/confirm")]
    proxies = (
        env.client({"host": "mc.example.org", "origin": "https://mc.example.org"}),
        env.client({"host": "mcapp.local", "origin": "https://mc.example.org"}),
    )
    codes = [
        (await cl.request(m, p, json={})).status_code not in (403, 415)
        for cl in proxies
        for m, p in routes
    ]
    out.append(("every route works behind a proxy name (Host kept or rewritten)", all(codes)))
    return out


_ROUTES = [
    ("GET", "/api/mc5/state"),
    ("POST", "/api/mc5/listen"),
    ("POST", "/api/mc5/text"),
    ("DELETE", "/api/mc5/texts/t3"),
    ("POST", "/api/mc5/transfers"),
    ("DELETE", "/api/mc5/transfers/out/7"),
    ("GET", "/api/mc5/objects"),
    ("GET", "/api/mc5/objects/1/content"),
    ("DELETE", "/api/mc5/objects/1"),
    ("GET", "/api/mc5/keys"),
    ("POST", "/api/mc5/keys/own"),
    ("POST", "/api/mc5/keys/own/send"),
]


class _Stub:
    """Service stand-in: counts every call, answers the two text routes."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.client: Any = None

    def __getattr__(self, name: str) -> Any:
        async def call(*args: Any, **kw: Any) -> Any:
            self.calls.append(name)
            if name == "send_text_tracked":
                self.client = kw.get("client")
                return {"ref": 7, "id": "t9"}
            return {}

        return call


async def _content_type_cases() -> Cases:
    out: Cases = []
    stub = _Stub()
    app = FastAPI()
    app.include_router(build_mc5_router(cast(Any, stub)))
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
    posts = [(m, p) for m, p in _ROUTES if m == "POST"] + [
        ("POST", f"/api/mc5/keys/{PEER}/x/confirm")
    ]
    bad: list[dict[str, str]] = [
        {"content-type": "text/plain"},
        {"content-type": "application/x-www-form-urlencoded"},
        {"content-type": "multipart/form-data; boundary=x"},
        {},
    ]
    codes = []
    for h in bad:
        for m, p in posts:
            r = await http.request(m, p, content=b'{"mode": 4}', headers=h)
            codes.append(r.status_code == 415 and "detail" in r.json())
    out.append(("every POST without a JSON content type: 415 with detail", all(codes)))
    out.append(("... and the service is never called", stub.calls == []))
    ok = [
        (await http.post("/api/mc5/listen", content=b'{"mode": 4}', headers={"content-type": t}))
        for t in ("application/json", "Application/JSON; charset=utf-8", "APPLICATION/JSON ;x=y")
    ]
    out.append(
        ("JSON content type, parameters and case allowed", [r.status_code for r in ok] == [200] * 3)
    )
    r = await http.post("/api/mc5/keys/own/send", headers={"content-type": "application/json"})
    out.append(("body-less POST with JSON type passes", r.status_code == 200))
    r = await http.post(
        "/api/mc5/text",
        json={"dst": "9999", "text": "hi", "priority": 1, "sign": True},
    )
    out.append(("text returns ref and id of send_text_tracked", r.json() == {"ref": 7, "id": "t9"}))
    out.append(("text without a client id passes None", stub.client is None))
    body = {"dst": "9999", "text": "hi", "client": "abc-1"}
    r = await http.post("/api/mc5/text", json=body)
    out.append(("text passes the client id on", r.status_code == 200 and stub.client == "abc-1"))
    r = await http.post("/api/mc5/text", json={**body, "client": 5})
    out.append(("a client id that is no string is 422", r.status_code == 422))
    r = await http.delete("/api/mc5/texts/t9")
    out.append(
        (
            "DELETE texts/{id} needs no content type, calls dismiss_text",
            r.status_code == 200
            and r.json() == {"dismissed": True}
            and "dismiss_text" in stub.calls,
        )
    )
    # a foreign origin's preflight is not approved
    wrapped = TrustedOriginCORSMiddleware(app, public_name="mc.example.org")
    cors = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=wrapped), base_url="http://mcapp.local"
    )
    pre = []
    for method, path in (("POST", "/api/mc5/text"), ("DELETE", "/api/mc5/texts/t9")):
        r = await cors.options(
            path,
            headers={
                "origin": "https://evil.example.com",
                "access-control-request-method": method,
                "access-control-request-headers": "content-type",
            },
        )
        pre.append("access-control-allow-origin" not in r.headers and r.status_code != 200)
    out.append(("preflight of a foreign origin is not approved", all(pre)))
    return out


async def _isolation_cases(tmp: Path) -> Cases:
    out: Cases = []

    class _Router:
        my_callsign = "DK5EN-1"

        def __init__(self) -> None:
            self.published: list[Any] = []

        async def publish(self, *args: Any) -> None:
            self.published.append(args)

    router, got = _Router(), []

    async def handler(frame: bytes) -> None:
        got.append(frame)

    client = BLEClientRemote("http://x", message_router=router)
    client.mc5_handler = handler

    raw = f_state()
    await client._handle_notification(
        json.dumps({"format": "mc5", "raw_base64": base64.b64encode(raw).decode(), "timestamp": 1})
    )
    await client._handle_notification(
        json.dumps({"format": "mc5", "raw_base64": "%%%", "timestamp": 1})
    )
    out.append(
        (
            "remote client: format mc5 goes to the service as bytes, never to the router",
            got == [raw] and router.published == [],
        )
    )
    ble_main: Any = importlib.import_module("ble_service.src.main")  # not a mypy module here
    ble_main.state.notification_queue.clear()
    ble_main.notification_callback(raw)
    queued = ble_main.state.notification_queue[-1]
    ble_main.state.notification_queue.clear()
    out.append(
        (
            "ble_service: a frame starting with 0x4D is format mc5, raw_base64 kept",
            queued["format"] == "mc5" and base64.b64decode(queued["raw_base64"]) == raw,
        )
    )
    sent: list[Any] = []

    async def fake_request(
        self: Any, method: str, endpoint: str, data: Any = None, **kw: Any
    ) -> dict[str, Any]:
        sent.append((method, endpoint, data))
        return {"success": True}

    BLEClientRemote._request = fake_request  # type: ignore[method-assign]  # test seam
    client._status.state = ConnectionState.CONNECTED
    ok = await client.send_mc5_frame(b"\x02\x4d")
    out.append(
        (
            "send_mc5_frame: one POST /api/ble/send with data_base64 only",
            ok is True
            and sent
            == [("POST", "/api/ble/send", {"data_base64": base64.b64encode(b"\x02\x4d").decode()})],
        )
    )
    sse = SSEManager("127.0.0.1", 0, message_router=None)
    names: list[str] = []

    async def fake_broadcast(name: str, payload: dict[str, Any], **kw: Any) -> None:
        names.append(name)

    sse.broadcast_event = fake_broadcast  # type: ignore[method-assign,assignment]  # test seam
    await sse.emit_mc5("mc5:state", {})
    try:
        await sse.emit_mc5("mesh:message", {})
        refused = False
    except ValueError:
        refused = True
    out.append(("emit_mc5 sends mc5:* events only", names == ["mc5:state"] and refused))
    return out


async def _proof_store_cases(tmp: Path) -> Cases:
    env = await Env(tmp, "ps.db").open()
    out: Cases = []
    await env.online()
    k1, k2 = proof.make_key_pair(), proof.make_key_pair()
    for pair in (k1, k2):
        await env.svc.on_node_bytes(f_key(PEER, proof.build_key_body(pair, PEER, int(T0))))

    async def signed(pair: proof.KeyPair, msg_id: int) -> None:
        await env.svc.on_mesh_message({"data": msg_dict(PEER, "9999", "[EMCOM] p", msg_id)})
        item = proof.ProofItem(
            proof.mask_id(msg_id), proof.message_hash(PEER, msg_id, 1, "9999", "p")
        )
        body = proof.build_proof_body(pair, PEER, int(env.t[0]), [item])
        await env.svc.on_node_bytes(f_proof(PEER, body))

    async def states(svc: Any = None) -> dict[int, str]:
        return {r["msg_id"]: r["state"] for r in await (svc or env.svc).proofs(0)}

    await signed(k1, 0x0D000001)
    await signed(k2, 0x0D000002)
    c = env.client({"content-type": "application/json"})
    rows = (await c.get("/api/mc5/proofs?since=0")).json()
    out.append(
        (
            "GET proofs: both states, ids are numbers, `at` is the time of the change",
            sorted(r["msg_id"] for r in rows) == [0x0D000001, 0x0D000002]
            and all(r["state"] == "signed_unknown" and r["at"] == int(T0) for r in rows)
            and rows == await env.svc.proofs(0),
        )
    )
    out.append(
        (
            "GET proofs: since after the change gives nothing, bad since is 422",
            (await c.get(f"/api/mc5/proofs?since={int(T0) + 1}")).json() == []
            and (await c.get("/api/mc5/proofs?since=-1")).status_code == 422
            and (await c.get("/api/mc5/proofs?since=x")).status_code == 422,
        )
    )
    env.advance(3 * 3600)  # the proof book has forgotten both messages
    await env.svc.tick()
    n_events = len(env.names("mc5:proof"))
    await c.post(
        f"/api/mc5/keys/{PEER}/{proof.fingerprint(k1.public_key).replace(' ', '')}/confirm"
    )
    out.append(
        (
            "confirm after the book forgot: stored states follow by key number",
            await states() == {0x0D000001: "confirmed", 0x0D000002: "wrong_key"}
            and len(env.names("mc5:proof")) == n_events + 2
            and env.names("mc5:proof")[-1]["at"] == int(env.t[0]),
        )
    )
    await env.svc.on_node_bytes(f_key(PEER, proof.build_key_body(k1, PEER, int(T0), revoked=True)))
    out.append(
        (
            "revoked key: its messages are wrong key, the others only signed",
            await states() == {0x0D000001: "wrong_key", 0x0D000002: "signed_unknown"},
        )
    )
    again = await Env(tmp, "ps.db", clock_start=env.t[0] + 60).open()
    out.append(
        ("restart: the stored states are still there", await states(again.svc) == await states())
    )
    late = await Env(tmp, "ps.db", clock_start=env.t[0] + 31 * 86_400).open()
    out.append(("older than 30 days: not delivered", await late.svc.proofs(0) == []))
    gone = await prune_proof_states(env.storage, int(env.t[0]) + 1)
    out.append(("nightly prune removes them", gone == 2 and await env.svc._keys.proofs(0) == []))
    return out


async def run_mc5_routes_tests() -> bool:
    """Return True iff every MeshCom 5 route and isolation guard passes."""
    results: Cases = []
    original_request = BLEClientRemote._request
    try:
        with tempfile.TemporaryDirectory() as raw:
            for name, case in (
                ("routes", _route_cases),
                ("iso", _isolation_cases),
                ("ps", _proof_store_cases),
            ):
                sub = Path(raw) / name
                sub.mkdir()
                results += await case(sub)
    finally:
        BLEClientRemote._request = original_request  # type: ignore[method-assign]
    results += await _content_type_cases()
    for label, ok in results:
        print(f"{'PASS' if ok else 'FAIL'} | {label}")
    passed = sum(1 for _, ok in results if ok)
    print(f"mc5 routes: {passed}/{len(results)} tests passed")
    return passed == len(results)

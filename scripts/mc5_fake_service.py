"""The fake `ble_service` HTTP layer of the fake MeshCom 5 node (`scripts/mc5_fake_node.py`).

Routes and the SSE stream `ble_client_remote.py` uses, plus the `/sim/*` control routes. One
consumer of `/api/ble/notifications`, as the real service; nothing is queued while nobody listens.
"""

from __future__ import annotations

import asyncio
import base64
import json
from collections.abc import AsyncIterator, Callable
from typing import TYPE_CHECKING, Any

import uvicorn
from mc5_fake_scenarios import OWN, PEERS, REGISTERS, now_ms, play, sample_object
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

if TYPE_CHECKING:
    from mc5_fake_node import FakeNode

SSE_PING_S = 30.0
AUTOPLAY_DELAY_S = 3.0

Body = dict[str, Any]


class Conflict(Exception):  # noqa: N818  # an HTTP 409 of the fake service
    pass


def _send(node: FakeNode, body: Body) -> Body:
    if not node.link_up:
        raise Conflict
    if body.get("data_base64"):
        node.on_app_frame(base64.b64decode(body["data_base64"]))
    elif body.get("command"):
        node.on_command(str(body["command"]))
    elif body.get("message") is not None:
        node.on_message(str(body["message"]), str(body.get("group", "")))
    return {"success": True, "message": "sent"}


def _sim_offer(node: FakeNode, body: Body) -> Body:
    if body.get("what") == "last_out" and node.last_out is not None:
        kind, fmt, name, data = node.last_out
    else:
        kind, fmt, name, data = sample_object(str(body.get("what", "image")))
    return {"xid": node.offer(str(body.get("from", PEERS[0])), kind, fmt, name, data)}


def _sim_arm(node: FakeNode, body: Body) -> Body:
    node.arm_out = [str(m) for m in body.get("outgoing", node.arm_out)]
    if "mc4_after_blocks" in body:
        after = body["mc4_after_blocks"]
        node.mc4_after = None if after is None else node.blocks_moved + int(after)
    return {"armed": node.arm_out, "mc4_after": node.mc4_after}


def _sim_listen(node: FakeNode, body: Body) -> Body:
    node.set_listen(int(body["mode"]))
    return {"listen": node.listen}


def _sim_link(node: FakeNode, body: Body) -> Body:
    node.set_link(up=bool(body["up"]))
    return {"link_up": node.link_up}


def _sim_speed(node: FakeNode, body: Body) -> Body:
    node.speed = float(body["bytes_per_s"])
    return {"speed": node.speed}


def _sim_state(node: FakeNode, _body: Body) -> Body:
    return {
        "listen": node.listen,
        "speed": node.speed,
        "consumers": node.consumers,
        "out": node.out.xid if node.out else None,
        "inc": node.inc.xid if node.inc else None,
        "queued": len(node.offers),
        "blocks_moved": node.blocks_moved,
        "armed": node.arm_out,
        "texts": node.texts,
        "last_out": node.last_out[3].hex() if node.last_out else None,
    }


ROUTES: dict[tuple[str, str], Callable[[FakeNode, Body], Body]] = {
    ("POST", "/api/ble/send"): _send,
    ("POST", "/sim/offer"): _sim_offer,
    ("POST", "/sim/arm"): _sim_arm,
    ("POST", "/sim/listen"): _sim_listen,
    ("POST", "/sim/speed"): _sim_speed,
    ("POST", "/sim/link"): _sim_link,
    ("POST", "/sim/play"): lambda node, body: play(node, str(body["scenario"])),
    ("GET", "/sim/state"): _sim_state,
    ("GET", "/api/ble/status"): lambda node, _body: node.status(),
    ("GET", "/api/ble/registers"): lambda _n, _b: {"registers": REGISTERS, "count": len(REGISTERS)},
    ("GET", "/api/ble/activity"): lambda _n, _b: {"activity": []},
    ("GET", "/api/ble/devices"): lambda _n, _b: {"devices": [], "count": 0},
    ("POST", "/api/ble/connect"): lambda _n, _b: {"success": True, "message": "connected"},
    ("POST", "/api/ble/disconnect"): lambda _n, _b: {"success": True, "message": "ok"},
    ("POST", "/api/ble/cancel_reconnect"): lambda _n, _b: {"success": True, "message": "ok"},
    ("GET", "/health"): lambda _n, _b: {"status": "ok"},
}


async def _events(node: FakeNode) -> AsyncIterator[str]:
    """The SSE stream of `/api/ble/notifications`: one consumer, as ble_service."""
    node.consumers += 1
    node.queue = asyncio.Queue()
    node.connected.set()
    node.changed()
    node.pump_offers()  # offers queued while no app listened
    yield f"event: status\ndata: {json.dumps(node.status())}\n\n"
    try:
        while True:
            try:
                note = await asyncio.wait_for(node.queue.get(), SSE_PING_S)
            except TimeoutError:
                yield f"event: ping\ndata: {json.dumps({'timestamp': now_ms()})}\n\n"
                continue
            event = "status" if note.get("event_type") == "status" else "notification"
            yield f"event: {event}\ndata: {json.dumps(note)}\n\n"
    finally:
        node.consumers -= 1
        node.changed()


def build_app(node: FakeNode) -> Starlette:
    async def handle(request: Request) -> Response:
        path = request.url.path
        if (request.method, path) == ("GET", "/api/ble/notifications"):
            return StreamingResponse(_events(node), media_type="text/event-stream")
        if (request.method, path) == ("GET", "/sim/frames"):
            op = request.query_params.get("op")
            return JSONResponse({"frames": [f for f in node.log if op in (None, f["op"])]})
        route = ROUTES.get((request.method, path))
        if route is None:
            return JSONResponse({"detail": "not found"}, 404)
        try:
            raw = await request.body()
            body = json.loads(raw) if raw else {}
            return JSONResponse(route(node, body if isinstance(body, dict) else {}))
        except Conflict:
            return JSONResponse({"detail": "Not connected"}, 409)
        except (ValueError, KeyError) as exc:
            return JSONResponse({"detail": f"bad request: {type(exc).__name__}"}, 422)

    methods = ["GET", "POST", "PATCH", "DELETE"]
    return Starlette(routes=[Route("/{path:path}", handle, methods=methods)])


async def serve(node: FakeNode, port: int, autoplay: list[str]) -> None:
    server = uvicorn.Server(
        uvicorn.Config(build_app(node), host="127.0.0.1", port=port, log_level="warning")
    )
    task = asyncio.create_task(server.serve())

    async def play_when_connected() -> None:
        await node.connected.wait()
        await asyncio.sleep(AUTOPLAY_DELAY_S)  # the app asks for the registers first
        for name in autoplay:
            print(f"autoplay {name}: {json.dumps(play(node, name))}", flush=True)

    player = asyncio.create_task(play_when_connected()) if autoplay else None
    print(f"fake node {OWN} on http://127.0.0.1:{port} listen={node.listen}", flush=True)
    await task
    if player is not None:
        player.cancel()

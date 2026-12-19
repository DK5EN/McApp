"""MeshCom 5 routes: text with priority and signature, images, voice, files, keys (doc/mc5.md).

Reachable wherever McApp is (ADR-0026): no Host or Origin check. Every POST needs a JSON content
type, checked before the body is read, so a foreign page cannot post text/plain without a preflight.
Bodies are read with a size limit and parsed by hand, so a bad field gives 422 and a long body 413
without echoing the input. Errors are `{"detail": text}`: 404 no such object, key, text or
transfer, 409 the node does not listen for MeshCom 5 (or a transfer is running), 413 too big, 415
no JSON content type, 422 bad field, 429 key sent too often.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
from collections.abc import Awaitable
from typing import Any, TypeVar

from ..mc5.service import Mc5Service
from ..mc5.service_view import Mc5Error
from ..weblite import APIRouter, Depends, HTTPException, Query, Request, Response

T = TypeVar("T")
BODY_SMALL = 1024
BODY_TEXT = 16 * 1024
BODY_TRANSFER = 48 * 1024  # 25,000 bytes as base64 and the other fields
_NAME_SAFE = re.compile(r"[^A-Za-z0-9._-]")
_FILENAME_MAX = 40


async def _read_limited(request: Request, limit: int) -> bytes:
    """The request body, never more than `limit` bytes held (413 beyond)."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise HTTPException(status_code=413, detail="request body too big")
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > limit:
            raise HTTPException(status_code=413, detail="request body too big")
    return bytes(buf)


async def _json_body(request: Request, limit: int, *, optional: bool = False) -> dict[str, Any]:
    raw = await _read_limited(request, limit)
    if not raw.strip() and optional:
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        raise HTTPException(status_code=422, detail="body is not JSON") from None
    if not isinstance(data, dict):
        raise HTTPException(status_code=422, detail="body must be an object")
    return data


def _field(data: dict[str, Any], name: str, kind: type[T], default: T | None = None) -> T:
    value = data.get(name, default)
    if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
        raise HTTPException(status_code=422, detail=f"bad field: {name}")
    return value


async def _run(call: Awaitable[T]) -> T:
    try:
        return await call
    except Mc5Error as exc:
        raise HTTPException(status_code=exc.status, detail=exc.detail) from None


def _filename(name: str) -> str:
    return _NAME_SAFE.sub("_", name)[:_FILENAME_MAX] or "object"


async def _require_json(request: Request) -> None:
    """415 unless a POST carries a JSON content type (parameters and case allowed)."""
    if request.method != "POST":
        return
    media = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media != "application/json":
        raise HTTPException(status_code=415, detail="content type must be application/json")


def build_mc5_router(service: Mc5Service) -> APIRouter:
    router = APIRouter(dependencies=[Depends(_require_json)])

    @router.get("/api/mc5/state")
    async def get_state() -> dict[str, Any]:
        return service.state()

    @router.post("/api/mc5/listen")
    async def post_listen(request: Request) -> dict[str, int]:
        mode = _field(await _json_body(request, BODY_SMALL), "mode", int)
        await _run(service.listen(mode))
        return {"mode": mode}

    @router.post("/api/mc5/text")
    async def post_text(request: Request) -> dict[str, Any]:
        data = await _json_body(request, BODY_TEXT)
        return await _run(
            service.send_text_tracked(
                _field(data, "dst", str),
                _field(data, "text", str),
                _field(data, "priority", int, 0),
                sign=_field(data, "sign", bool, False),
                client=None if data.get("client") is None else _field(data, "client", str),
            )
        )

    @router.delete("/api/mc5/texts/{text_id}")
    async def delete_text(text_id: str) -> dict[str, bool]:
        await _run(service.dismiss_text(text_id))
        return {"dismissed": True}

    @router.post("/api/mc5/transfers")
    async def post_transfer(request: Request) -> dict[str, int]:
        data = await _json_body(request, BODY_TRANSFER)
        dst, kind, name = (
            _field(data, "dst", str),
            _field(data, "kind", str),
            _field(data, "name", str),
        )
        fmt = _field(data, "format", int)
        try:
            raw = base64.b64decode(_field(data, "data_base64", str), validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(status_code=422, detail="bad field: data_base64") from None
        return {"xid": await _run(service.start_transfer(dst, kind, fmt, name, raw))}

    @router.delete("/api/mc5/transfers/{direction}/{xid}")
    async def delete_transfer(direction: str, xid: int) -> dict[str, bool]:
        await _run(service.cancel_transfer(direction, xid))
        return {"cancelled": True}

    @router.get("/api/mc5/objects")
    async def get_objects() -> list[dict[str, Any]]:
        return service.objects()

    @router.get("/api/mc5/objects/{object_id}/content")
    async def get_content(object_id: int) -> Response:
        obj, data, mime = await _run(service.object_content(object_id))
        return Response(
            data,
            media_type=mime or "application/octet-stream",
            headers={
                "Content-Disposition": f'attachment; filename="{_filename(obj.name)}"',
                "X-Content-Type-Options": "nosniff",
            },
        )

    @router.delete("/api/mc5/objects/{object_id}")
    async def delete_object(object_id: int) -> dict[str, bool]:
        await _run(service.delete_object(object_id))
        return {"deleted": True}

    @router.get("/api/mc5/proofs")
    async def get_proofs(since: int = Query(default=0, ge=0)) -> list[dict[str, Any]]:
        return await service.proofs(since)

    @router.get("/api/mc5/keys")
    async def get_keys() -> dict[str, Any]:
        return service.keys()

    @router.post("/api/mc5/keys/own")
    async def post_own_key(request: Request) -> dict[str, Any]:
        data = await _json_body(request, BODY_SMALL, optional=True)
        return await _run(service.own_key(replace=_field(data, "replace", bool, False)))

    @router.post("/api/mc5/keys/own/send")
    async def post_send_own_key() -> dict[str, bool]:
        await _run(service.send_own_key())
        return {"sent": True}

    @router.post("/api/mc5/keys/{call}/{fingerprint}/confirm")
    async def post_confirm(call: str, fingerprint: str) -> dict[str, Any]:
        return await _run(service.confirm_key(call, fingerprint))

    return router


__all__ = ["build_mc5_router"]

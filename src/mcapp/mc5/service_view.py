"""JSON views and the error type of the MeshCom 5 service (contract: doc/mc5.md). No I/O."""

from __future__ import annotations

from typing import Any

from . import proof
from .link import Kind, Reason, State_
from .proof import State as ProofState
from .store import StoredObject
from .transfer import Progress

_KIND_NAMES = {int(Kind.IMAGE): "image", int(Kind.VOICE): "voice", int(Kind.FILE): "file"}
_PROOF_STATES = {
    ProofState.NOT_SIGNED: "not_signed",
    ProofState.SIGNED_UNKNOWN: "signed_unknown",
    ProofState.CONFIRMED: "confirmed",
    ProofState.WRONG_KEY: "wrong_key",
    ProofState.OLD: "signed_unknown",
}
# Every event the service may send to the browser (doc/mc5.md).
MC5_EVENTS = frozenset(
    {
        "mc5:state",
        "mc5:transfer",
        "mc5:object",
        "mc5:proof",
        "mc5:key",
        "mc5:text",
        "mc5:notice",
    }
)


class Mc5Error(Exception):
    """A refusal with the HTTP status the route sends (409, 413, 422, 429, 404)."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


def kind_name(kind: int) -> str:
    return _KIND_NAMES.get(int(kind), "file")


def reason_text(code: int) -> str | None:
    """None for 0, the lower case name of a known reason, `unknown` for any other number."""
    if code == Reason.NONE:
        return None
    try:
        return Reason(code).name.lower()
    except ValueError:
        return "unknown"


def transfer_json(p: Progress) -> dict[str, Any]:
    meta = p.meta
    return {
        "direction": "out" if int(p.direction) == 0 else "in",
        "xid": p.xid,
        "peer": p.peer,
        "kind": kind_name(meta.kind) if meta else "file",
        "name": meta.name if meta else "",
        "size": meta.size if meta else 0,
        "state": p.state,
        "reason": reason_text(p.reason),
        "done": p.done,
        "total": p.total,
    }


def object_json(o: StoredObject) -> dict[str, Any]:
    return {
        "id": o.id,
        "direction": o.direction,
        "peer": o.peer,
        "kind": kind_name(o.kind),
        "format": o.format,
        "name": o.name,
        "size": o.size,
        "received_at": o.received_at,
        "mime": o.mime,
    }


def key_json(
    call: str, public_key: bytes, created: int, *, confirmed: bool, revoked: bool
) -> dict[str, Any]:
    return {
        "call": call,
        "fingerprint": proof.fingerprint(public_key),
        "created": created,
        "confirmed": confirmed and not revoked,
        "revoked": revoked,
    }


def proof_json(call: str, msg_id: int, state: ProofState, at: int) -> dict[str, Any]:
    """`Proof`: the id with bits 10 and 11 cleared, as a number."""
    return {
        "call": call,
        "msg_id": proof.mask_id(msg_id),
        "at": at,
        "state": _PROOF_STATES[state],
        "old": state is ProofState.OLD,
    }


def state_json(
    node: State_ | None,
    *,
    available: bool,
    transfers: list[dict[str, Any]],
    texts: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """`State` of doc/mc5.md; features and limits are 0 while the node did not answer."""
    on = node is not None and available
    feats = int(node.features) if node is not None and available else 0
    return {
        "available": on,
        "listen": int(node.listen_mode) if node is not None and available else 4,
        "features": {
            "prio": bool(feats & 1),
            "proof": bool(feats & 2),
            "image": bool(feats & 4),
            "voice": bool(feats & 8),
            "file": bool(feats & 16),
        },
        "limits": {
            "text": node.text_max if on and node else 0,
            "image": node.image_limit if on and node else 0,
            "voice": node.voice_limit if on and node else 0,
            "file": node.file_limit if on and node else 0,
        },
        "call": node.callsign if node is not None else "",
        "transfers": transfers,
        "texts": texts or [],
    }

"""The raw text of a `@:` radio frame for the MeshCom 5 service (docs/mc5-app-api.md, signature).

The hash of a signed message covers the text exactly as the sender wrote it. `ble_protocol` cleans
the text for display (control characters, CP1252, `.strip()`), which also removes the space the
firmware leaves at the end of a part cut at a space. So the service gets its own copy of the
frame's text: strict UTF-8, only the ':' separator off. Never stored, shown or logged.
"""

from __future__ import annotations

from struct import unpack
from typing import Any

from ..ble_protocol import (
    _FOOTER_LEN,
    _HEADER_FORMAT,
    _HEADER_LEN,
    _TELE_DEST,
    _TELE_TEXT_PREFIX_RE,
    PAYLOAD_TYPE_MSG,
    hex_msg_id,
    split_path,
)

__all__ = ["raw_text_message"]

_MIN_FRAME = 1 + _HEADER_LEN + _FOOTER_LEN


def raw_text_message(frame: bytes) -> dict[str, Any] | None:
    """`@:` frame bytes -> the message dict of `Mc5Service.on_mesh_message`, else None."""
    try:
        return _parse(frame)
    except Exception:  # never raises: a frame that does not parse is not ours
        return None


def _parse(frame: bytes) -> dict[str, Any] | None:
    if len(frame) < _MIN_FRAME or frame[:2] != b"@:":
        return None
    payload_type, msg_id, _hop = unpack(_HEADER_FORMAT, frame[1 : 1 + _HEADER_LEN])
    if payload_type != PAYLOAD_TYPE_MSG:
        return None
    rest = frame[1 + _HEADER_LEN :].rstrip(b"\x00")  # as ble_protocol does
    end = rest.find(b"\x00")
    arrow = rest.find(b">")
    if end == -1 or arrow == -1:
        return None
    path = rest[: arrow + 1].decode("utf-8", errors="ignore")
    rest = rest[arrow + 1 : end]
    colon = rest.find(b":")
    if colon == -1:
        return None
    dest = rest[:colon].decode("utf-8", errors="ignore")
    text = rest[colon:].decode("utf-8")  # strict; the leading ':' stays for the tele test
    if dest == _TELE_DEST and _TELE_TEXT_PREFIX_RE.match(text):
        return None
    return {
        "type": "msg",
        "src": split_path(path)[0],
        "dst": dest,
        "msg": text[1:],
        "msg_id": hex_msg_id(msg_id),
    }

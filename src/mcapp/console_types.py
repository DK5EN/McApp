"""Shape of `frame.parsed` for one node console line, shared by both log formats.

Contract: webapp `docs/rf-monitor-plan.md` ("Parsed console lines", "New log format").
Old lines come from `console_parse`, lines with the `~1` marker from `console_parse_v1`.
"""

from __future__ import annotations

from typing import NotRequired, TypedDict

from .frame_decode import DecodedFrame

FieldValue = str | int | float | bool | list[int] | None


class PacketLine(TypedDict):
    tag: str
    len: int
    type: str
    msg_id: str
    hops: int
    server: bool | None
    track: bool | None
    mesh: bool | None
    path: list[str]
    dest: str | None
    payload: str | None
    hw: int | None
    mod_country: int | None
    mod: int | None
    fcs: str | None
    fw: int | None
    fw_sub: str | None
    lh_hw: int | None
    acked_id: str | None
    rssi: float | None
    snr: float | None
    dup: bool | None
    own_echo: bool | None
    t_ms: int | None


class ConsoleParsed(TypedDict):
    family: str
    kind: str | None
    node_time: str | None
    noise: bool
    severity: str
    fields: dict[str, FieldValue]
    packet: NotRequired[PacketLine]
    # Old lines: mc-test RX_FRAME / TX_FRAME (attached by node_console). New: instr.frame.
    frame: NotRequired[DecodedFrame]
    # New log format only (`~1`, console_parse_v1). Absent on old lines, so those
    # serialise exactly as before. `format` is the marker's number; anything but 1 is
    # an unknown version that nobody interprets.
    format: NotRequired[int]
    level: NotRequired[str]
    uptime: NotRequired[float]
    number: NotRequired[int]
    broken: NotRequired[bool]

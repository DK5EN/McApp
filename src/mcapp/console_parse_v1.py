"""Stateless parser for one node console line in the new log format (`~1`).

`~1 <uptime> <number> <level> <area>.<name> name=value ...`. The contract for the returned dict is
"New log format" in the webapp repo (`docs/rf-monitor-plan.md`); the grammar is the firmware's
`docs/log-format.md`. One line in, one dict out, no state: gaps, reboots and `node_time` belong to
the console session. Never raises.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from .console_events_v1 import FLOAT_NAMES, INT_NAMES
from .console_types import ConsoleParsed, FieldValue, PacketLine
from .frame_decode import decode_frame

# STAMP, HEAD, PAIR and ESCAPE are the tested expressions of the firmware's minimal reader
# (docs/log-format.md 4.1); do not rework them here.
_STAMP = (
    r"(?:(?:\d{1,12}\.\d{1,9} [SR]|[0-9 \t:.,+\-/TZ\[\]]{0,47}|\[\d+\.\d+h\.\d+m\.\d+s\.\d+\])"
    r"[ \t])?"
)
_START_RE = re.compile(_STAMP + r"~(\d{1,3})(?= |$)", re.ASCII)
_HEAD_RE = re.compile(
    r"~1 (\d{1,12}\.\d{3}) (\d{1,5}) ([EWID]) ([a-z0-9_]{1,32}\.[a-z0-9_]{1,32})(?= |$)", re.ASCII
)
_PAIR_RE = re.compile(
    r' ([A-Za-z0-9_]{1,40})=(?:"((?:[^"\\]|\\.)*)"[ \t]*$|([^" ][^ ]*|(?![^ ])))', re.ASCII
)
_ESCAPE_RE = re.compile(r"((?:\\x[0-9A-Fa-f]{2})+)|\\(.)")

# Bounded on purpose: int() refuses huge digit strings, and it would take "1_000" or other
# scripts' digits, which the node never writes.
_INT_RE = re.compile(r"-?[0-9]{1,18}")
_FLOAT_RE = re.compile(r"-?[0-9]{1,18}(?:\.[0-9]{1,18})?")
_MSG_ID_RE = re.compile(r"[0-9A-Fa-f]{1,8}")
_BYTE_RE = re.compile(r"[0-9A-Fa-f]{1,2}")
_MOD_RE = re.compile(r"([0-9A-Fa-f]{1,2})/([0-9]{1,3})")

_VERSION = 1
_MAX_NUMBER = 65535
_LH_MASK = 0x7F
_HOPS_MASK = 0x0F
_DROP_FIELDS = ("d1", "d2", "d3", "d4", "d5")
_USER_PRIO = (1, 2)
_UTIL_WARN = 70
_BOOT_ALARM_CAUSES = frozenset({"PANIC", "INT_WDT", "TASK_WDT", "BROWNOUT"})
_SEV_ORDER = {"info": 0, "warn": 1, "alarm": 2}
_LEVEL_SEV = {"E": "alarm", "W": "warn", "I": "info", "D": "info"}

_Fields = dict[str, FieldValue]


# ── severity ───────────────────────────────────────────────────────────────
# One rule per event; each returns what the values alone say. The level of the line is the
# floor, so a rule can only raise (the one exception is `rx.done slow=1`, see `_severity`).


def _positive(fields: _Fields, name: str) -> bool:
    value = fields.get(name)
    return isinstance(value, int) and value > 0


def _failed(fields: _Fields) -> bool:
    """A radio result code that is not 0. Missing or unreadable is not an alarm."""
    rc = fields.get("rc")
    return isinstance(rc, int) and rc != 0


def _sev_rc(fields: _Fields) -> str:
    return "alarm" if _failed(fields) else "info"


def _sev_tx_debug(fields: _Fields) -> str:
    return _sev_rc(fields) if fields.get("what") == "done" else "info"


def _sev_radio_cad(fields: _Fields) -> str:
    # Without a transition, rc is a scan result (-15, -702) and normal.
    if "from" not in fields or "to" not in fields or not _failed(fields):
        return "info"
    backoff = (fields["from"], fields["to"], fields["rc"]) == ("TX_PREPARE", "IDLE", -1)
    return "info" if backoff else "alarm"


def _sev_ring_drop(fields: _Fields) -> str:
    why = fields.get("why")
    lost_own = why == "full" and (fields.get("prio") in _USER_PRIO or "buf" in fields)
    return "alarm" if lost_own or why == "bad_len" else "info"


def _sev_ring_stop(fields: _Fields) -> str:
    if fields.get("why") != "giveup":
        return "info"
    return "alarm" if fields.get("what") == "dm" else "warn"


def _sev_ring_stat(fields: _Fields) -> str:
    if any(_positive(fields, n) for n in ("txfail", *_DROP_FIELDS[:2])):
        return "alarm"
    return "warn" if any(_positive(fields, n) for n in _DROP_FIELDS[2:]) else "info"


def _sev_sys_boot(fields: _Fields) -> str:
    return "alarm" if fields.get("cause") in _BOOT_ALARM_CAUSES else "info"


def _sev_rx_drop(fields: _Fields) -> str:
    return "warn" if fields.get("why") in ("crc", "error") else "info"


def _sev_relay_queue(fields: _Fields) -> str:
    return "warn" if fields.get("res") == "full" else "info"


def _sev_radio_util(fields: _Fields) -> str:
    util = fields.get("util")
    return "warn" if isinstance(util, int) and util >= _UTIL_WARN else "info"


def _sev_instr_frame(fields: _Fields) -> str:
    return "warn" if fields.get("why") == "dropped" else "info"


_SEVERITY_RULES: dict[str, Callable[[_Fields], str]] = {
    "radio.state": _sev_rc,
    "rx.state": _sev_rc,
    "tx.gate": _sev_rc,
    "tx.done": _sev_rc,
    "tx.debug": _sev_tx_debug,
    "radio.cad": _sev_radio_cad,
    "ring.drop": _sev_ring_drop,
    "ring.stop": _sev_ring_stop,
    "ring.stat": _sev_ring_stat,
    "sys.boot": _sev_sys_boot,
    "rx.drop": _sev_rx_drop,
    "relay.queue": _sev_relay_queue,
    "radio.util": _sev_radio_util,
    "instr.frame": _sev_instr_frame,
}


def _severity(event: str, level: str, fields: _Fields) -> str:
    # `slow` is a word, not a number. Gateways write it all the time.
    if event == "rx.done" and fields.get("slow") == "1":
        return "info"
    base = _LEVEL_SEV[level]
    rule = _SEVERITY_RULES.get(event)
    return max(base, rule(fields), key=_SEV_ORDER.__getitem__) if rule else base


def _is_noise(event: str, fields: _Fields) -> bool:
    if event in ("radio.state", "rx.state", "tx.gate"):
        return True
    if event == "tx.debug":
        return fields.get("what") in ("queue", "radio_tx")
    return event == "radio.cad" and fields.get("res") == "free"


# ── values ─────────────────────────────────────────────────────────────────


def _unescaped(found: re.Match[str]) -> str:
    run, char = found.groups()
    if run is None:
        return str(char)
    return bytes.fromhex(run.replace("\\x", "")).decode("utf-8", "replace")


def _typed(name: str, raw: str) -> FieldValue:
    if name in INT_NAMES and _INT_RE.fullmatch(raw):
        return int(raw)
    if name in FLOAT_NAMES and _FLOAT_RE.fullmatch(raw):
        return float(raw)
    return raw


def _values(text: str, pos: int) -> tuple[_Fields, bool]:
    """The `name=value` pairs from `pos` on, and whether something unreadable is left."""
    fields: _Fields = {}
    while pair := _PAIR_RE.match(text, pos):
        name, quoted, bare = pair.groups()
        raw = bare if quoted is None else _ESCAPE_RE.sub(_unescaped, quoted)
        fields[name] = _typed(name, raw)
        pos = pair.end()
    return fields, text[pos:] not in ("", " ")


# ── packet ─────────────────────────────────────────────────────────────────


def _str(fields: _Fields, name: str) -> str | None:
    value = fields.get(name)
    return value if isinstance(value, str) and value else None


def _int(fields: _Fields, name: str) -> int | None:
    value = fields.get(name)
    return value if isinstance(value, int) else None


def _number(fields: _Fields, name: str) -> float | None:
    value = fields.get(name)
    return value if isinstance(value, int | float) else None


def _match(fields: _Fields, name: str, pattern: re.Pattern[str]) -> re.Match[str] | None:
    value = _str(fields, name)
    return pattern.fullmatch(value) if value else None


def _calls(fields: _Fields) -> list[str]:
    """`src` first: unlike the old lines, `path` does not hold the sender."""
    calls = [_str(fields, "src") or "", *(_str(fields, "path") or "").split(",")]
    return [c for c in calls if c]


def _packet(tag: str, fields: _Fields, uptime: float) -> PacketLine | None:
    """None unless `len`, `type`, `msg` and `hop` are all there and readable."""
    length, ptype = _int(fields, "len"), _str(fields, "type")
    msg, hop = _match(fields, "msg", _MSG_ID_RE), _match(fields, "hop", _BYTE_RE)
    if length is None or length < 0 or ptype is None or msg is None or hop is None:
        return None
    srv, track = _int(fields, "srv"), _int(fields, "track")
    mesh, lh = _match(fields, "mesh", _BYTE_RE), _match(fields, "lh", _BYTE_RE)
    mod, acked = _match(fields, "mod", _MOD_RE), _match(fields, "ack", _MSG_ID_RE)
    dup, own = _str(fields, "dupflag"), _str(fields, "own")
    hops = int(hop.group(), 16)
    return {
        "tag": tag,
        "len": length,
        "type": ptype,
        "msg_id": msg.group().upper(),
        "hops": hops if ptype == "A" else hops & _HOPS_MASK,
        "server": None if srv is None else srv != 0,
        "track": None if track is None else track != 0,
        "mesh": None if mesh is None else int(mesh.group(), 16) != 0,
        "path": _calls(fields),
        "dest": _str(fields, "dst"),
        "payload": _str(fields, "text"),
        "hw": _int(fields, "hw"),
        "mod_country": None if mod is None else int(mod.group(1), 16),
        "mod": None if mod is None else int(mod.group(2)),
        "fcs": _str(fields, "fcs"),
        "fw": _int(fields, "fw"),
        "fw_sub": _str(fields, "fwsub"),
        "lh_hw": None if lh is None else int(lh.group(), 16) & _LH_MASK,
        "acked_id": None if acked is None else acked.group().upper(),
        "rssi": _number(fields, "rssi"),
        "snr": _number(fields, "snr"),
        "dup": None if dup is None else dup == "d",
        "own_echo": None if own is None else own == "e",
        "t_ms": round(uptime * 1000),
    }


# ── lines ──────────────────────────────────────────────────────────────────


def _uninterpreted(version: int, *, broken: bool) -> ConsoleParsed:
    out: ConsoleParsed = {
        "family": "other",
        "kind": None,
        "node_time": None,
        "noise": False,
        "severity": "info",
        "fields": {},
        "format": version,
    }
    if broken:
        out["broken"] = True
    return out


def _parse(text: str, start: re.Match[str]) -> ConsoleParsed:
    version = int(start.group(1))
    if version != _VERSION:
        return _uninterpreted(version, broken=False)
    head = _HEAD_RE.match(text, start.start(1) - 1)
    if not head or int(head.group(2)) > _MAX_NUMBER:
        return _uninterpreted(_VERSION, broken=True)

    uptime, level, event = float(head.group(1)), head.group(3), head.group(4)
    family, _, kind = event.partition(".")
    fields, broken = _values(text, head.end())
    if event == "ring.stat" and fields.get("kind") == "stat":
        drops = [n for name in _DROP_FIELDS if (n := _int(fields, name)) is not None]
        if len(drops) == len(_DROP_FIELDS):
            fields["drop_by_prio"] = drops

    out: ConsoleParsed = {
        "family": family,
        "kind": kind,
        "node_time": None,
        # a cut line stays visible, whatever event it is
        "noise": not broken and _is_noise(event, fields),
        "severity": _severity(event, level, fields),
        "fields": fields,
        "format": _VERSION,
        "level": level,
        "uptime": uptime,
        "number": int(head.group(2)),
    }
    if broken:
        out["broken"] = True
    elif event in ("rx.pkt", "tx.pkt"):
        via = _str(fields, "via")
        tag = f"{family.upper()} {via}" if via else family.upper()
        packet = _packet(tag, fields, uptime)
        if packet is not None:
            out["packet"] = packet
    if event == "instr.frame" and (hex_str := _str(fields, "hex")):
        out["frame"] = decode_frame(hex_str, _number(fields, "rssi"), _number(fields, "snr"))
    return out


def parse_v1_line(text: str) -> ConsoleParsed | None:
    """Parse one line. None when it carries no `~<n>` marker (then it is an old line)."""
    try:
        line = text.rstrip("\r\n")
        start = _START_RE.match(line)
    except Exception:  # never-raise contract (a non-str argument)
        return None
    if start is None:
        return None
    try:
        return _parse(line, start)
    except Exception:  # never-raise contract: any parse bug degrades to a broken line
        return _uninterpreted(_VERSION, broken=True)

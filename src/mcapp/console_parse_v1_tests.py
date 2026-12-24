"""Regression suite for `console_parse_v1.py` (new node log format, `~1`).

Pure-function suite. `log_format_v1_vectors.json` holds the firmware repo's example lines: every
`new` line must give the firmware's expected event and values, every `old` line must parse exactly
as before this format existed. The other cases pin the contract in the webapp repo
(`docs/rf-monitor-plan.md`, "New log format"): severity, noise, packets, never-raise, speed.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

from .commands.constants import has_console
from .console_parse import parse_console_line
from .console_parse_v1 import parse_v1_line

Recorder = Callable[[str, bool], None]

_VECTORS = Path(__file__).with_name("log_format_v1_vectors.json")
_HEAD = "~1 3812.407 137"
_POS_TEXT = "4800.00N/01100.00E-Test"


def _p(line: str) -> dict[str, Any]:
    r = parse_v1_line(line)
    assert r is not None
    return dict(r)


def _ev(event: str, values: str = "", level: str = "I") -> dict[str, Any]:
    return _p(f"{_HEAD} {level} {event} {values}".rstrip())


def _run(label: str, record: Recorder, check: Callable[[], object]) -> None:
    try:
        ok = bool(check())
    except Exception:  # a failing assertion/exception is a FAIL of that case, not of the suite
        ok = False
    record(label, ok)


def _matches(row: dict[str, Any]) -> bool:
    exp = row["expected"]
    got = parse_v1_line(row["line"])
    if exp["format"] == "none":
        return got is None
    if got is None:
        return False
    family, _, kind = exp["event"].partition(".")
    values = {k: ",".join(v) if isinstance(v, list) else v for k, v in exp["values"].items()}
    version = exp.get("version", 1)
    return (
        got["family"] == (family or "other")
        and got["kind"] == (kind or None)
        and got["fields"] == values
        # an int must not come back as text, nor text as a number
        and all(isinstance(got["fields"][k], str) == isinstance(v, str) for k, v in values.items())
        and got.get("broken", False) == exp.get("broken", False)
        and got.get("format") == version
    )


def _unchanged(row: dict[str, Any]) -> bool:
    line = row["line"]
    return parse_v1_line(line) is None and parse_console_line(line) == row["old_parsed"]


def _test_vectors(record: Recorder) -> None:
    data = json.loads(_VECTORS.read_text(encoding="utf-8"))
    record("vectors: file holds new and old rows", bool(data["new"]) and bool(data["old"]))
    for i, row in enumerate(data["new"], 1):
        _run(f"vectors: new line {i} {row['expected']['event']}", record, partial(_matches, row))
    for i, row in enumerate(data["old"], 1):
        _run(f"vectors: old line {i} unchanged", record, partial(_unchanged, row))


# label, event, values of the line, its level, expected severity
_SEVERITY: tuple[tuple[str, str, str, str, str], ...] = (
    ("level E", "sys.newthing", "", "E", "alarm"),
    ("level W", "sys.newthing", "", "W", "warn"),
    ("level I", "sys.newthing", "", "I", "info"),
    ("level D", "sys.newthing", "", "D", "info"),
    ("drop full prio 1", "ring.drop", "why=full prio=1", "W", "alarm"),
    ("drop full prio 2", "ring.drop", "why=full prio=2", "W", "alarm"),
    ("drop full prio 3", "ring.drop", "why=full prio=3", "W", "warn"),
    ("drop full without prio", "ring.drop", "why=full", "W", "warn"),
    ("drop prio 1 other why", "ring.drop", "why=prio prio=1", "W", "warn"),
    ("drop full buf", "ring.drop", "why=full buf=udp", "W", "alarm"),
    ("drop bad_len", "ring.drop", "why=bad_len len=900", "W", "alarm"),
    ("drop stale", "ring.drop", "why=stale", "W", "warn"),
    ("giveup dm", "ring.stop", "why=giveup what=dm", "I", "alarm"),
    ("giveup", "ring.stop", "why=giveup", "I", "warn"),
    ("stop heard", "ring.stop", "why=heard what=dm", "I", "info"),
    ("radio.state rc", "radio.state", "to=RX_LISTEN rc=-2", "D", "alarm"),
    ("radio.state rc 0", "radio.state", "to=RX_LISTEN rc=0", "D", "info"),
    ("rx.state rc", "rx.state", "what=process rc=3", "D", "alarm"),
    ("tx.gate rc", "tx.gate", "rc=-1", "D", "alarm"),
    ("tx.done rc", "tx.done", "rc=-5", "D", "alarm"),
    ("tx.done no rc", "tx.done", "", "D", "info"),
    ("tx.done rc not a number", "tx.done", "rc=abc", "D", "info"),
    ("tx.debug done rc", "tx.debug", "what=done rc=1", "D", "alarm"),
    ("tx.debug other rc", "tx.debug", "what=queue rc=1", "D", "info"),
    ("cad transition rc", "radio.cad", "from=RX_LISTEN to=IDLE rc=-1", "D", "alarm"),
    ("cad back-off", "radio.cad", "from=TX_PREPARE to=IDLE rc=-1", "D", "info"),
    ("cad back-off other rc", "radio.cad", "from=TX_PREPARE to=IDLE rc=-2", "D", "alarm"),
    ("cad transition rc 0", "radio.cad", "from=TX_PREPARE to=IDLE rc=0", "D", "info"),
    ("cad scan rc -702", "radio.cad", "res=scan rc=-702", "D", "info"),
    ("cad scan rc -15", "radio.cad", "res=scan rc=-15", "D", "info"),
    ("cad only from", "radio.cad", "from=TX_PREPARE rc=-702", "D", "info"),
    ("stat txfail", "ring.stat", "kind=stat txfail=1", "D", "alarm"),
    ("stat d1", "ring.stat", "kind=stat d1=1", "D", "alarm"),
    ("stat d2", "ring.stat", "kind=stat d2=1", "D", "alarm"),
    ("stat d3", "ring.stat", "kind=stat d3=1", "D", "warn"),
    ("stat d4", "ring.stat", "kind=stat d4=1", "D", "warn"),
    ("stat d5", "ring.stat", "kind=stat d5=1", "D", "warn"),
    ("stat all 0", "ring.stat", "kind=stat txfail=0 d1=0 d2=0 d3=0 d4=0 d5=0", "D", "info"),
    ("boot PANIC", "sys.boot", "cause=PANIC", "I", "alarm"),
    ("boot INT_WDT", "sys.boot", "cause=INT_WDT", "I", "alarm"),
    ("boot TASK_WDT", "sys.boot", "cause=TASK_WDT", "I", "alarm"),
    ("boot BROWNOUT", "sys.boot", "cause=BROWNOUT", "I", "alarm"),
    ("boot POWERON", "sys.boot", "cause=POWERON", "I", "info"),
    ("rx.drop crc", "rx.drop", "why=crc", "D", "warn"),
    ("rx.drop error", "rx.drop", "why=error", "D", "warn"),
    ("rx.drop other", "rx.drop", "why=dup", "D", "info"),
    ("relay full", "relay.queue", "res=full", "D", "warn"),
    ("relay tx", "relay.queue", "res=tx", "D", "info"),
    ("util 70", "radio.util", "util=70", "D", "warn"),
    ("util 69", "radio.util", "util=69", "D", "info"),
    ("capture dropped", "instr.frame", "why=dropped dropped=3", "I", "warn"),
    ("watchdog", "tx.fail", "why=watchdog", "E", "alarm"),
    ("rx.done slow W stays info", "rx.done", "slow=1", "W", "info"),
    ("rx.done slow E stays info", "rx.done", "slow=1", "E", "info"),
    ("rx.done W not slow", "rx.done", "rssi=-99", "W", "warn"),
    ("rule never lowers the level", "radio.util", "util=80", "E", "alarm"),
)

# label, event, values of the line, expected noise mark
_NOISE: tuple[tuple[str, str, str, bool], ...] = (
    ("radio.state", "radio.state", "to=RX_LISTEN", True),
    ("rx.state", "rx.state", "what=process", True),
    ("tx.gate", "tx.gate", "why=rx_irq", True),
    ("tx.debug queue", "tx.debug", "what=queue", True),
    ("tx.debug radio_tx", "tx.debug", "what=radio_tx", True),
    ("tx.debug other", "tx.debug", "what=done", False),
    ("radio.cad free", "radio.cad", "res=free", True),
    ("radio.cad busy", "radio.cad", "res=busy", False),
    ("relay.queue level D", "relay.queue", "res=tx", False),
    ("tx.start", "tx.start", "", False),
    ("rx.drop", "rx.drop", "why=crc", False),
    ("ring.add", "ring.add", "slot=1", False),
)


def _has_severity(event: str, values: str, level: str, want: str) -> bool:
    return bool(_ev(event, values, level)["severity"] == want)


def _has_noise(event: str, values: str, want: bool) -> bool:
    return _ev(event, values, "D")["noise"] is want


def _test_severity(record: Recorder) -> None:
    for label, event, values, level, want in _SEVERITY:
        _run(
            f"severity: {label} -> {want}",
            record,
            partial(_has_severity, event, values, level, want),
        )
    for label, event, values, noise in _NOISE:
        _run(f"noise: {label} -> {noise}", record, partial(_has_noise, event, values, noise))

    def noisy_alarm() -> object:
        r = _ev("radio.state", "to=RX_LISTEN rc=-2", "D")
        return r["noise"] is True and r["severity"] == "alarm"

    _run("noise: an alarm on a noise event keeps both marks", record, noisy_alarm)

    def drop_by_prio() -> object:
        full = _ev("ring.stat", "kind=stat d1=0 d2=1 d3=2 d4=3 d5=4", "D")
        part = _ev("ring.stat", "kind=stat d1=0 d2=1", "D")
        text = _ev("ring.stat", "kind=stat d1=0 d2=1 d3=x d4=3 d5=4", "D")
        other = _ev("ring.stat", "kind=drop d1=0 d2=1 d3=2 d4=3 d5=4", "D")
        return full["fields"]["drop_by_prio"] == [0, 1, 2, 3, 4] and not any(
            "drop_by_prio" in r["fields"] for r in (part, text, other)
        )

    _run("ring.stat kind=stat adds drop_by_prio only when complete", record, drop_by_prio)


def _pkt_line(values: str, event: str = "rx.pkt") -> dict[str, Any]:
    return _ev(event, values)


def _has_packet(values: str, want: bool) -> bool:
    return ("packet" in _pkt_line(values)) is want


def _test_packets(record: Recorder) -> None:
    def position() -> object:
        r = _pkt_line(
            "via=log len=64 type=! msg=e9f11102 hop=12 srv=0 track=1 mesh=00 src=DK5EN-91 "
            "path=DK5EN-92,DK5EN-90 dst=* hw=43 mod=a/10 fcs=101D fw=40 fwsub=a lh=AB rssi=-112 "
            f'snr=-7 dupflag=n own=- text="{_POS_TEXT}"'
        )
        return r["packet"] == {
            "tag": "RX log",
            "len": 64,
            "type": "!",
            "msg_id": "E9F11102",
            "hops": 2,
            "server": False,
            "track": True,
            "mesh": False,
            "path": ["DK5EN-91", "DK5EN-92", "DK5EN-90"],
            "dest": "*",
            "payload": _POS_TEXT,
            "hw": 43,
            "mod_country": 10,
            "mod": 10,
            "fcs": "101D",
            "fw": 40,
            "fw_sub": "a",
            "lh_hw": 0x2B,
            "acked_id": None,
            "rssi": -112,
            "snr": -7,
            "dup": False,
            "own_echo": False,
            "t_ms": 3812407,
        }

    _run("packet: position, every field", record, position)

    def text_tx() -> object:
        p = _pkt_line(
            "via=new_txt len=40 type=: msg=00001234 hop=04 srv=1 track=0 mesh=01 src=DK5EN-90 "
            'path= dst=9999 dupflag=d own=e text="Hello group"',
            "tx.pkt",
        )["packet"]
        return (
            p["tag"] == "TX new_txt"
            and p["msg_id"] == "00001234"
            and p["path"] == ["DK5EN-90"]
            and p["server"] is True
            and p["mesh"] is True
            and p["payload"] == "Hello group"
            and p["dup"] is True
            and p["own_echo"] is True
            and p["rssi"] is None
        )

    _run("packet: text on tx, empty path=, numeric-looking msg stays text", record, text_tx)

    def missing() -> object:
        p = _pkt_line('len=10 type=: msg=E9F11102 hop=02 dst= text=""')["packet"]
        return (
            p["tag"] == "RX"
            and p["path"] == []
            and p["dest"] is None
            and p["payload"] is None
            and all(
                p[k] is None
                for k in ("server", "track", "mesh", "dup", "own_echo", "mod", "mod_country", "hw")
            )
        )

    _run("packet: missing values are null, empty text is null", record, missing)

    def bad_optional() -> object:
        p = _pkt_line(
            "via=rf len=10 type=: msg=E9F11102 hop=02 mesh=zz mod=88 lh=zz hw=x ack=zz srv=x"
        )["packet"]
        return all(p[k] is None for k in ("mesh", "mod", "lh_hw", "hw", "acked_id", "server"))

    _run("packet: unreadable optional values are null", record, bad_optional)

    def ack(values: str) -> dict[str, Any]:
        return dict(_pkt_line(values)["packet"])

    def ack7() -> object:
        p = ack("via=rf len=7 type=A msg=083dc0e9 hop=83")
        return (
            p["len"] == 7
            and p["hops"] == 0x83
            and p["acked_id"] is None
            and p["path"] == []
            and p["dest"] is None
            and p["payload"] is None
        )

    _run("packet: 7-byte ACK, hops is the whole byte, path []", record, ack7)

    def ack12() -> object:
        p = ack("via=rf len=12 type=A msg=083DC0E9 hop=83 ack=c05311b0 flags=01 flags2=00")
        return p["hops"] == 0x83 and p["acked_id"] == "C05311B0" and p["path"] == []

    _run("packet: 12-byte ACK with acked id", record, ack12)

    def escapes() -> object:
        p = ack(
            'via=rf len=58 type=: msg=E9F11106 hop=03 text="say \\"hi\\" \\\\ '
            '\\xc3\\xbc \\xe2\\x80\\xa8 end"'
        )
        return p["payload"] == 'say "hi" \\ \u00fc \u2028 end'

    _run('packet: text with \\", \\\\ and \\xNN as UTF-8', record, escapes)

    good = {"len": "len=10", "type": "type=:", "msg": "msg=E9F11102", "hop": "hop=02"}
    bad = {
        "len": ("", "len=x", "len=-1"),
        "type": ("", "type="),
        "msg": ("", "msg=", "msg=XYZ", "msg=123456789"),
        "hop": ("", "hop=", "hop=zz", "hop=100"),
    }
    _run(
        "packet: minimal line has one", record, partial(_has_packet, " ".join(good.values()), True)
    )
    for key, variants in bad.items():
        for variant in variants:
            line = " ".join({**good, key: variant}.values())
            label = f"packet: absent with {variant or 'no ' + key}"
            _run(label, record, partial(_has_packet, line, False))

    def broken() -> object:
        r = _pkt_line(" ".join(good.values()) + ' text="cut')
        return r["broken"] is True and "packet" not in r

    _run("packet: absent on a broken line", record, broken)

    def frame() -> object:
        hexa = "41E9C03D0883B01153C00100"
        r = _ev("instr.frame", f"dir=rx len=12 rssi=-112 snr=-7 hex={hexa}")
        bare = _ev("instr.frame", "why=dropped dropped=2")
        return (
            r["frame"]["msg_id"] == "083DC0E9"
            and r["frame"]["rssi"] == -112
            and r["frame"]["snr"] == -7
            and r["fields"]["hex"] == hexa
            and "frame" not in bare
        )

    _run("instr.frame with hex gets a decoded frame", record, frame)


def _test_robust(record: Recorder) -> None:
    def old_stays_old() -> object:
        lines = (
            "00:00:01 RX-LoRa2 020 : x1AE1E034 H02 S0 T0 M01 DK5EN-1>*:see ~1 1.000 1 I a.b",
            "[MC-DBG] CRC_PAYLOAD ~1 1.000 1 I a.b",
            "x ~1 1.000 1 I a.b",
            "~ 1",
            "",
        )
        return all(parse_v1_line(s) is None for s in lines)

    _run("~1 inside an old line does not make it new", record, old_stays_old)

    def stamp() -> object:
        r = _p("2026-12-23 12:00:08.114  ~1 86408.100 5 I gw.pkt dir=down\r\n")
        return r["kind"] == "pkt" and r["fields"] == {"dir": "down"} and "broken" not in r

    _run("recorder stamp and trailing CR LF", record, stamp)

    def head() -> object:
        r = _p(f"{_HEAD} W ring.drop why=full")
        return (
            r["format"] == 1
            and r["level"] == "W"
            and r["uptime"] == 3812.407
            and r["number"] == 137
            and r["node_time"] is None
            and "broken" not in r
        )

    _run("head: format, level, uptime, number, node_time null", record, head)

    def broken_head() -> object:
        keys = {"family", "kind", "node_time", "noise", "severity", "fields", "format", "broken"}
        lines = ("~1 86424.0", "~1", "~1 ", "~1 1.000 65536 I a.b", "~1 1.000 1 X a.b")
        return all(
            set(r) == keys and r["family"] == "other" and r["kind"] is None and r["broken"]
            for r in map(_p, lines)
        )

    _run("cut or bad head -> broken other, no level/uptime/number", record, broken_head)

    def open_quote() -> object:
        r = _ev("radio.state", 'rc=-2 text="cut off', "D")
        return (
            r["broken"] is True
            and r["fields"] == {"rc": -2}
            and r["severity"] == "alarm"
            # a cut line must not be hidden as background noise
            and r["noise"] is False
        )

    _run("open quote: head and values so far, broken, never noise", record, open_quote)

    def versions() -> object:
        ok = True
        for line, fmt in (("~2 1.000 1 I a.b x=1", 2), ("~10 1.000 1 I a.b", 10), ("~999", 999)):
            r = _p(line)
            ok = ok and r == {
                "family": "other",
                "kind": None,
                "node_time": None,
                "noise": False,
                "severity": "info",
                "fields": {},
                "format": fmt,
            }
        return ok

    _run("unknown version: not interpreted", record, versions)

    def unknown() -> object:
        r = _ev("zz.new", "answer=42 flag= list=a,b")
        return r["family"] == "zz" and r["fields"] == {"answer": "42", "flag": "", "list": "a,b"}

    _run("unknown event and values stay text", record, unknown)

    def odd_numbers() -> object:
        huge = "9" * 900
        for bad in ("1_000", "\u0661\u0662", "nan", "inf", "+5", "0x10", "1e5", huge, ""):
            f = _ev("rx.pkt", f"len={bad} rssi={bad}")["fields"]
            if f != {"len": bad, "rssi": bad}:
                return False
        f = _ev("rx.pkt", "len=-0007 rssi=-1.5 snr=4")["fields"]
        return f == {"len": -7, "rssi": -1.5, "snr": 4.0}

    _run("numbers: ASCII, bounded, else the string", record, odd_numbers)

    def never_raises() -> object:
        line = f'{_HEAD} I rx.pkt via=rf len=64 type=! msg=E9F11102 hop=02 text="a \\x41 b"'
        for i in range(len(line) + 1):
            parse_v1_line(line[:i])
        for junk in ("~1 \x00", "~1 1.000 1 I a.b =x", '~1 1.000 1 I a.b x="\\xZZ"', "~", "~x"):
            parse_v1_line(junk)
        return parse_v1_line("") is None

    _run("every prefix and junk never raise", record, never_raises)

    def non_str() -> object:
        return (
            parse_v1_line(None) is None  # type: ignore[arg-type]  # never-raise probe
            and parse_v1_line(b"~1") is None  # type: ignore[arg-type]  # never-raise probe
        )

    _run("non-str input does not raise", record, non_str)


def _timed(line: str) -> float:
    t0 = time.perf_counter()
    parse_v1_line(line)
    return time.perf_counter() - t0


def _is_fast(line: str) -> bool:
    return min(_timed(line) for _ in range(3)) < 0.005


def _test_speed(record: Recorder) -> None:
    head = f"{_HEAD} I rx.pkt "
    hostile = (
        " " * 1000,
        head + " " * 950,
        head + 'text="' + "\\" * 950,
        head + 'text="' + '\\"' * 470,
        head + 'text="' + '"' * 950,
        head + 'text="' + "\\x41" * 230 + "\\x4",
        head + "a= " * 320,
        head + "=" * 950,
        head + "len=" + "9" * 950,
        "1" * 1000,
        "1 " * 500,
        "~" + "1" * 999,
        "[1.1h." + "1" * 990,
        "~1 " + "1" * 997,
    )
    for i, line in enumerate(hostile, 1):
        _run(f"hostile 1000-char line {i} parses in < 5 ms", record, partial(_is_fast, line))


def run_console_parse_v1_tests() -> bool:
    """Return True iff every new-log-format parser case passes."""
    if has_console:
        print("\nTesting console_parse_v1 (new node log format ~1):")
        print("=" * 55)

    results: list[tuple[str, bool]] = []

    def _record(label: str, ok: bool) -> None:
        results.append((label, ok))
        if has_console:
            print(f"{'PASS' if ok else 'FAIL'} | {label}")

    _test_vectors(_record)
    _test_severity(_record)
    _test_packets(_record)
    _test_robust(_record)
    _test_speed(_record)

    passed = sum(1 for _, ok in results if ok)
    total = len(results)
    if has_console:
        print(f"\nconsole_parse_v1 Summary: {passed}/{total} tests passed")
        print("=" * 55)
    return passed == total


if __name__ == "__main__":
    raise SystemExit(0 if run_console_parse_v1_tests() else 1)

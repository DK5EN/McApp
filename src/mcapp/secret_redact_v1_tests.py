"""Secret masking on new-format (`~1`) console lines: nothing of a secret may
remain, and the quoted value keeps its closing quote so the line is not read as cut.
"""

from __future__ import annotations

import json
import logging
import time

from . import secret_redact
from .commands.constants import has_console
from .console_events_v1 import FLOAT_NAMES, INT_NAMES
from .secret_redact import redact_command_text, redact_console_line, redact_wire_payload

HEAD = "~1 9.500 3 D sys.cmd "
BS = "\\"
MAX_HOSTILE_S = 0.005


def _line(value: str, *, closed: bool = True) -> str:
    """A new line with `value` as the content of its quoted `text`, escaped as the node does."""
    escaped = value.replace(BS, BS * 2).replace('"', BS + '"')
    return f'{HEAD}text="{escaped}' + ('"' if closed else "")


def _masks(value: str, want: str, *, closed: bool = True) -> bool:
    return redact_console_line(_line(value, closed=closed)) == _line(want, closed=closed)


def _confirmed_cases() -> list[tuple[str, bool]]:
    echo = redact_console_line(_line("ONE:<--webpwd hunter2>"))
    reg = redact_console_line(_line('{"WSPWD":"hunter2","BPIN":123456}'))
    none = redact_console_line(_line("--webpwd none"))
    return [
        ("C1 echo keeps its closing quote", echo == _line("ONE:<--webpwd ***>")),
        ("C2 escaped JSON register masked", "hunter2" not in reg and "123456" not in reg),
        ("C3 'none' stays visible", none == _line("--webpwd none")),
    ]


def _secret_cases() -> list[tuple[str, bool]]:
    s = BS
    reg_want = '{"WSPWD":"***","BPIN":"***"}'
    nested = '{"msg":"{' + s + '"WSPWD' + s + '":' + s + '"hunter2' + s + '"}"}'
    cut_json = HEAD + 'text="{' + s + '"WSPWD' + s + '":' + s + '"hunt' + s
    cut_echo = HEAD + 'text="--webpwd hun' + s + "x0"
    bare = f"{HEAD}cmd=--webpwd_hunter2 n=1"
    several = redact_console_line(_line("ONE:<--webpwd aaa1 --btcode 222222> BTCODE 333333"))
    return [
        ("M1 escaped JSON keeps quoting", _masks('{"WSPWD":"hunter2","BPIN":1234}', reg_want)),
        ("M2 password with a quote", _masks('--webpwd hu"nter2', "--webpwd ***")),
        ("M3 password with backslashes", _masks(f"--webpwd hu{s}{s}nter2", "--webpwd ***")),
        ("M4 password ending in a backslash", _masks(f"--passwd hunter2{s}", "--passwd ***")),
        ("M5 password with spaces and '>'", _masks("--setpwd my >pass> x", "--setpwd ***")),
        ("M6 password ending in '>' without '<'", _masks("--webpwd hunter2>", "--webpwd ***")),
        ("M7 password '>' alone", _masks("--webpwd >", "--webpwd ***")),
        ("M8 '<' inside the password", _masks("--webpwd a<bc>", "--webpwd ***")),
        ("M9 open quote stays open", _masks('--webpwd hu"nter2', "--webpwd ***", closed=False)),
        (
            "M10 cut in an escape, JSON",
            "hunt" not in (out := redact_console_line(cut_json)) and not out.endswith(s),
        ),
        ("M11 cut in an escape, command", "hun" not in redact_console_line(cut_echo)),
        (
            "M12 several secrets on one line",
            not any(x in several for x in ("aaa1", "222222", "333333")),
        ),
        ("M13 --aprsis pass", _masks("--aprsis pass 12345", "--aprsis pass ***")),
        ("M14 BTCODE <n>", _masks("Info: BTCODE 123456", "Info: BTCODE ***")),
        ("M15 BTCODE: <n>", _masks("BTCODE: 123456", "BTCODE: ***")),
        (
            "M16 PassKeyRequest, both forms",
            _masks("PassKeyRequest <654321>", "PassKeyRequest <***>")
            and _masks("PassKeyRequest 654321", "PassKeyRequest ***"),
        ),
        ("M17 unset PIN stays", _masks("BTCODE 0", "BTCODE 0")),
        ("M18 JSON inside a JSON string", "hunter2" not in redact_console_line(_line(nested))),
        (
            "M19 JSON password with a quote",
            "nter2" not in redact_console_line(_line('{"WSPWD":"hu' + s + '"nter2"}')),
        ),
        (
            "M20 command in an unquoted value",
            "hunter2" not in (got := redact_console_line(bare)) and got.endswith("n=1"),
        ),
        (
            "M21 command in the head swallowing the quoted value",
            "hunter2" not in redact_console_line(f'{HEAD}a=--webpwd text="hunter2"'),
        ),
        (
            "M22 control character escape survives",
            redact_console_line(f'{HEAD}text="a{s}x09--webpwd hunter2{s}x0a --save"')
            == f'{HEAD}text="a{s}x09--webpwd ***{s}x0a --save"',
        ),
        (
            "M23 other version masked too",
            "hunter2" not in redact_console_line('~2 9 sys.cmd text="--webpwd hunter2"'),
        ),
    ]


def _unchanged_cases() -> list[tuple[str, bool]]:
    clean = f'{HEAD}text="say {BS}"hi{BS}" {BS}{BS} tab{BS}x09 {BS}q"'
    return [
        ("U1 clean new line untouched", redact_console_line(clean) == clean),
        (
            "U2 old line keeps today's result",
            redact_console_line("x --webpwd a") == "x --webpwd ***",
        ),
    ]


def _survives(line: str) -> str | None:
    """The masked line, or None when the masking raised."""
    try:
        return redact_console_line(line)
    except Exception:
        return None


class _Records(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.text: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.text.append(self.format(record))


def _catch_all_case() -> tuple[str, bool]:
    def _boom(text: str) -> str:
        raise RuntimeError(text)

    log, records = logging.getLogger("mcapp.secret_redact"), _Records()
    real = vars(secret_redact)["_mask_log_text"]
    log.addHandler(records)
    setattr(secret_redact, "_mask_log_text", _boom)  # noqa: B010  # a private name, patched
    try:
        out = _survives("x --webpwd geheim77")
    finally:
        setattr(secret_redact, "_mask_log_text", real)  # noqa: B010
        log.removeHandler(records)
    logged = "".join(records.text)
    ok = out is not None and "geheim77" not in out and bool(logged) and "geheim77" not in logged
    return "R5 any failure: placeholder, logged without the line", ok


def _no_raise_cases() -> list[tuple[str, bool]]:
    s = BS
    reg = '{"a":"' + s + 'ud800","b":"--webpwd geheim77"}'
    deep = '{"a":' + "[" * 1200 + "]" * 1200 + ',"b":"--webpwd geheim77"}'
    cases = {
        "R1 lone surrogate, new line": _line(reg),
        "R2 lone surrogate, old line": reg,
        "R3 PIN of 5000 digits": "BTCODE " + "7" * 5000,
        "R4 JSON nested 1200 deep": deep,
    }
    out = []
    for label, line in cases.items():
        got = _survives(line)
        secret = "7777" if "BTCODE" in line else "geheim77"
        out.append((label, got is not None and secret not in got and "***" in got))
    for label, text in (("R6 wire, surrogate", reg), ("R7 wire, deep", deep)):
        try:
            ok = b"geheim77" not in redact_wire_payload(text.encode())
            ok = ok and "geheim77" not in redact_command_text(text)
        except Exception:
            ok = False
        out.append((label, ok))
    return [*out, _catch_all_case()]


def _marker_cases() -> list[tuple[str, bool]]:
    reg = _line('{"WSPWD":"geheim77"}')
    want = _line('{"WSPWD":"***"}')
    heads = (" ", "\t", "12:00:00 ", "123.456 S ", "[1.2h.3m.4s.5] ")
    out = [
        (f"H{i} stamped new line {head!r}", redact_console_line(head + reg) == head + want)
        for i, head in enumerate(heads)
    ]
    old = {
        "H5 command begun before the marker": "--webpwd ~1 geheim77",
        "H6 password around the marker": "ONE:<--setpwd ab ~1 geheim77>",
        "H7 register with the marker in a string": '[BLE] D{"M":"~1 ","WSPWD":"geheim77"}',
        "H8 escaped quote after the marker": (
            'D{"M":"~1 a=","WSPWD":"ab' + BS + '"geheim77","X":1}'
        ),
    }
    return out + [(k, "geheim77" not in redact_console_line(v)) for k, v in old.items()]


def _gap_cases() -> list[tuple[str, bool]]:
    leaks = {
        "G1 bare JSON, '_' for the space": 'x={"WSPWD":_"abc,geheim77"}',
        "G2 bare JSON, '_' before the colon": 'x={"WSPWD"_:"geheim77"}',
        "G3 '__' in --aprsis pass": "x=--aprsis__pass_geheim77",
        "G4 duplicate JSON key": _line('{"m":"--webpwd geheim77","m":"x"}')[len(HEAD) :],
        "G5 PW as a list": 'x={"PW":["geheim77"]}',
        "G6 PW as a list with two items": _line('{"PW":["a","geheim77"]}')[len(HEAD) :],
        "G7 secret value name": "wspwd=geheim77 n=1",
        "G8 secret value name, webpwd": "webpwd=geheim77",
        "G9 secret value name, btcode": "btcode=987654",
        "G10 secret value name, quoted": 'wspwd="ab geheim77"',
    }
    out = []
    for label, rest in leaks.items():
        got = redact_console_line(HEAD + rest)
        out.append((label, "geheim77" not in got and "987654" not in got and "***" in got))
    harmless = [f"{name}=7" for name in sorted(INT_NAMES | FLOAT_NAMES)]
    harmless += ["pw=1", "bpin=0", "btcode=0", 'wspwd=""', "webpwd=none", "wspwd= n=1"]
    harmless += ['x={"PW":1}', 'x={"WSPWD":""}', 'text="rx_pin=5 token=12"', 'text=""']
    changed = [h for h in harmless if redact_console_line(HEAD + h) != HEAD + h]
    register = json.dumps({"PW": 0, "ALPW": 1})
    flag_stays = redact_console_line(register) == register
    return [*out, ("G11 harmless values stay", not changed), ("G12 AL.PW flag stays", flag_stays)]


def _dash_cases() -> list[tuple[str, bool]]:
    """A password with `--` in it is one value; only a real second command ends it."""
    whole = ("abcd--geheim", "ab;--geheim", "a -- geheim", "a --9geheim", "--680 geheim")
    out = []
    for secret in whole:
        echo = f"ONE:<--webpwd {secret}>"
        for name, line in (("old", echo), ("new", HEAD + f'text="{echo}"')):
            shown = redact_console_line(line)
            out.append((f"D {name} {secret!r} masked whole", "geheim" not in shown))
    for after in ("--reboot", "--680 on"):
        shown = redact_console_line(f"ONE:<--setcall X --webpwd sec {after}>")
        out.append((f"D {after} stays", shown == f"ONE:<--setcall X --webpwd *** {after}>"))
    return out


def _mixed_json_cases() -> list[tuple[str, bool]]:
    """Command text and JSON on one line, and registers inside JSON strings."""
    nested = json.dumps({"msg": json.dumps({"WSPWD": "geheim"})})
    quoted = json.dumps({"msg": json.dumps({"WSPWD": '"geheim'})})
    plain = (
        "--webpwd geheim{}",
        "--webpwd {geheim}",
        '--webpwd geheim {"TYP":"I"}',
        "ONE:<--webpwd \u2014Geheim>",
        "--webpwd ab \u2014Geheim",
        nested,
        quoted,
    )
    out = []
    for text in plain:
        shown = (
            redact_console_line(text),
            redact_console_line(_line(text)),
            redact_wire_payload(text.encode()).decode(),
        )
        for name, line in zip(("old", "new", "wire"), shown, strict=True):
            out.append((f"J {name} {text!r}", "geheim" not in line.lower()))
    bare = redact_console_line(HEAD + 'text={"PW":_"' + BS + '"geheim"}')
    empty = json.dumps({"msg": json.dumps({"WSPWD": "", "BPIN": 0})})
    return [
        *out,
        ("J bare value that starts with a quote", "geheim" not in bare),
        ("J unset nested register stays", redact_console_line(empty) == empty),
    ]


def _timing_cases() -> list[tuple[str, bool]]:
    hostile = {
        "spaces": "--webpwd x" + " " * 930 + "y",
        "backslashes": "--webpwd " + BS * 480,
        "commands": "--webpwd " * 100,
        "quotes": '{"WSPWD":' + '"' * 480,
        "pins": "BTCODE" + " " * 990,
    }
    lines = {name: _line(value)[:1000] for name, value in hostile.items()}
    for name, run in (("backslash", BS), ("quote", '"'), ("dash", "-"), ("_", "_"), ("{", "{")):
        lines[f"raw {name} run"] = (HEAD + "x=" + run * 1000)[:1000]
        lines[f"quoted {name} run"] = (HEAD + 'text="' + run * 1000)[:1000]
    lines["key then '_' run"] = (HEAD + 'x={"WSPWD"' + "_" * 1000)[:1000]
    lines["keys"] = (HEAD + "x=" + '"a"_' * 250)[:1000]
    lines["secret names"] = (HEAD + "pwd=1 " * 170)[:1000]
    lines["containers"] = (HEAD + "x=" + '"a":[' * 200)[:1000]
    out = []
    for name, line in lines.items():
        best = float("inf")
        for _ in range(5):
            start = time.perf_counter()
            redact_console_line(line)
            best = min(best, time.perf_counter() - start)
        out.append((f"T {name} under 5 ms", best < MAX_HOSTILE_S))
    return out


def run_secret_redact_v1_tests() -> bool:
    """Return True iff masking on new-format lines holds."""
    if has_console:
        print("\nTesting secret masking on new-format console lines:")
    results = _confirmed_cases() + _secret_cases() + _unchanged_cases()
    results += (
        _no_raise_cases()
        + _marker_cases()
        + _gap_cases()
        + _dash_cases()
        + _mixed_json_cases()
        + _timing_cases()
    )
    for label, ok in results:
        if has_console:
            print(f"{'✅ PASS' if ok else '❌ FAIL'} | {label}")
    passed = sum(1 for _, ok in results if ok)
    if has_console:
        print(f"\nSecret masking (new format): {passed}/{len(results)} tests passed")
    return passed == len(results)

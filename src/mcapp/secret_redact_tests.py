"""Secret masking (gap plan P3, decision D2): BPIN/WSPWD never leave the
register ingest point in clear, and secret-carrying command text is masked in
the monitor, node replies, send_failed and stall records.
"""

from __future__ import annotations

import copy
import json
import logging
import tempfile
from pathlib import Path
from typing import Any

from .commands.constants import has_console
from .main import MessageRouter, _wire_ble_caches
from .node_console import NodeConsoleSession
from .secret_redact import redact_command_text, redact_register, redact_wire_payload
from .sqlite_storage import create_sqlite_storage
from .stalls import redact
from .wire_log import WireLog
from .wire_monitor import WireMonitor

OWN = "DK5EN-98"


def _unit_cases() -> list[tuple[str, bool]]:
    i_reg = {"TYP": "I", "CALL": OWN, "BPIN": 123456, "ALPW": 1}
    snapshot = copy.deepcopy(i_reg)
    masked = redact_register("I", i_reg)
    sn1 = redact_register("SN1", {"TYP": "SN1", "WSPWD": "hunter2", "VIA": True})
    cmd = redact_command_text
    return [
        ("S1 BPIN set -> ***, other keys kept", masked["BPIN"] == "***" and masked["CALL"] == OWN),
        ("S2 input never mutated", i_reg == snapshot),
        ("S3 BPIN unset (0) kept", redact_register("I", {"BPIN": 0})["BPIN"] == 0),
        ("S4 WSPWD set -> ***", sn1["WSPWD"] == "***" and sn1["VIA"] is True),
        ("S5 WSPWD unset ('') kept", redact_register("SN1", {"WSPWD": ""})["WSPWD"] == ""),
        (
            "S6b SW.PW set -> ***, unset kept, AL.PW flag kept",
            redact_register("SW", {"PW": "wlanpw"})["PW"] == "***"
            and redact_register("SW", {"PW": ""})["PW"] == ""
            and redact_register("AL", {"PW": 1})["PW"] == 1,
        ),
        (
            "S6c SW.PW masked on the wire, AL.PW flag kept",
            b"wlanpw" not in redact_wire_payload(b'D{"TYP":"SW","PW":"wlanpw","X":1}')
            and b'"PW":1' in redact_wire_payload(b'D{"TYP":"AL","PW":1}'),
        ),
        (
            "S6d AX1.PASS true/false is a flag: kept in the register and on the wire, text masked",
            redact_register("AX1", {"PASS": True})["PASS"] is True
            and redact_register("AX1", {"PASS": False})["PASS"] is False
            and redact_register("AX1", {"PASS": "12345"})["PASS"] == "***"
            and b'"PASS":true' in redact_wire_payload(b'D{"TYP":"AX1","PASS":true}')
            and b"12345" not in redact_wire_payload(b'D{"TYP":"AX1","PASS":12345}'),
        ),
        ("S6 ALPW flag is not a secret", masked["ALPW"] == 1),
        ("S7 generic *PWD key masked", redact_register("X", {"NEWPWD": "a"})["NEWPWD"] == "***"),
        ("T1 --passwd masked", cmd("--passwd secret") == "--passwd ***"),
        ("T2 case-insensitive", cmd("--WebPwd Secret1") == "--WebPwd ***"),
        (
            "T3 --btcode and --setpwd",
            cmd("--btcode 123456") == "--btcode ***" and cmd("--setpwd my pass") == "--setpwd ***",
        ),
        (
            "T4 every chained fragment",
            cmd("--passwd a;--btcode 123456; --setname Bob") == "--passwd *** --setname Bob",
        ),
        ("T5 'none' clear stays visible", cmd("--passwd none") == "--passwd none"),
        (
            "T6 mode words untouched",
            cmd("--setnet auto") == "--setnet auto" and cmd("hello") == "hello",
        ),
        ("T7 password with ';' fully masked", cmd("--passwd ab;cd") == "--passwd ***"),
        ("T8 next command keeps its space", cmd("--passwd abc --save") == "--passwd *** --save"),
        (
            "T9 only the secret argument is hidden",
            cmd("--setcall X --webpwd sec --reboot") == "--setcall X --webpwd *** --reboot",
        ),
        (
            "T10 '--' without a blank before it is part of the password",
            cmd("--webpwd ab;--info") == "--webpwd ***",
        ),
        (
            "T11 folded dashes (em dash) start and end a command",
            cmd("\u2014passwd abc \u2014save") == "\u2014passwd *** \u2014save",
        ),
        ("T12 a dash glued to a word is not folded", cmd("a\u2014passwd x") == "a\u2014passwd x"),
        ("T13 nothing to hide, nothing changed", cmd("--passwd --save") == "--passwd --save"),
        (
            "K1 stall redact masks command in a JSON body",
            redact({"msg": "--passwd secret"}) == {"msg": "--passwd ***"},
        ),
        (
            "K2 stall redact masks a raw (truncated) body",
            redact('{"msg": "--passwd secret') == '{"msg": "--passwd ***',
        ),
        *_wire_cases(),
    ]


def _wire_cases() -> list[tuple[str, bool]]:
    w = redact_wire_payload
    udp = json.dumps({"type": "msg", "dst": "*", "msg": "--webpwd hunter2"}).encode()
    reg = b'D{"TYP":"I","CALL":"DK5EN-98","BPIN":123456,"ALPW":1}'
    cut = b'D{"TYP":"SN1","WSPWD":"hunt'
    binary = b"\x40\x01--webpwd hunter2\x00tail"
    clean = b'{"type":"msg","msg":"hello"}'
    udp_out = w(udp)
    return [
        (
            "W1 UDP JSON command masked, still JSON",
            b"hunter2" not in udp_out and json.loads(udp_out)["msg"] == "--webpwd ***",
        ),
        (
            "W2 BLE register BPIN masked, ALPW kept",
            b"123456" not in w(reg) and b'"ALPW":1' in w(reg) and w(reg).startswith(b"D{"),
        ),
        ("W3 cut register value masked", b"hunt" not in w(cut)),
        (
            "W4 binary frame: command masked, tail kept",
            w(binary) == b"\x40\x01--webpwd ***\x00tail",
        ),
        ("W5 clean payload returned untouched", w(clean) is clean),
        (
            "W6 unset BPIN/WSPWD kept",
            w(b'D{"BPIN":0,"WSPWD":""}') == b'D{"BPIN":0,"WSPWD":""}',
        ),
    ]


async def _router_cases(tmp: Path) -> list[tuple[str, bool]]:
    storage = await create_sqlite_storage(tmp / "sr.db")
    router = MessageRouter(storage)
    router.set_callsign(OWN)
    monitor = WireMonitor()
    monitor.router = router
    router.wire_monitor = monitor
    router.subscribe("mesh_message", monitor.on_mesh_message)
    router.subscribe("ble_notification", monitor.on_ble_notification)
    _wire_ble_caches(router)
    live: list[dict[str, Any]] = []

    async def _live(routed: dict[str, Any]) -> None:  # stands in for the SSE broadcaster
        live.append(copy.deepcopy(routed["data"]))

    router.subscribe("ble_notification", _live)
    router.subscribe("mesh_message", _live)

    await router.publish("ble", "ble_notification", {"TYP": "I", "CALL": OWN, "BPIN": 654321})
    await router.publish("ble", "ble_notification", {"TYP": "SN1", "WSPWD": "hunter2", "VIA": True})
    await router.publish(
        "udp",
        "mesh_message",
        {"src": "response", "dst": "*", "msg": "--passwd secret", "type": "response"},
    )
    cached = json.dumps(router.cached_ble_registers)
    seen = json.dumps(live)
    ring = json.dumps(list(monitor._ring))
    blob = cached + seen + ring
    out = [
        (
            "G1 BPIN/WSPWD absent from the register cache",
            "654321" not in cached and "hunter2" not in cached,
        ),
        ("G2 absent from the live/replay payload", "654321" not in seen and "hunter2" not in seen),
        ("G3 absent from the monitor ring", "654321" not in ring and "hunter2" not in ring),
        ("G4 cache holds the *** marker", router.cached_ble_registers["I"]["BPIN"] == "***"),
        (
            "G5 node echo of --passwd masked everywhere",
            "secret" not in seen and "secret" not in ring,
        ),
        (
            "G6 non-secret register keys intact",
            router.cached_ble_registers["I"]["CALL"] == OWN and "VIA" in blob,
        ),
    ]
    # Outbound command text: monitor TX capture and the send_failed payload.
    status: list[dict[str, Any]] = []

    async def _status(routed: dict[str, Any]) -> None:
        status.append(routed["data"])

    router.subscribe("msg_status", _status)
    await router._publish_send_failed({"src": OWN, "dst": "*", "msg": "--passwd secret"}, "x")
    out.append(("G7 send_failed text masked", bool(status) and "secret" not in json.dumps(status)))
    await storage.close()
    return out


class _Capture(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(record.getMessage())


def _client_debug_log() -> str:
    """B3: the DEBUG lines of the BLE remote client for a register and a command echo."""
    from . import ble_client_remote as bcr

    client = bcr.BLEClientRemote("http://127.0.0.1:9", message_router=None)
    log_capture = _Capture()
    bcr_logger = vars(bcr)["logger"]
    old_level = bcr_logger.level
    bcr_logger.addHandler(log_capture)
    bcr_logger.setLevel(logging.DEBUG)
    try:
        client._transform_notification(
            {
                "format": "json",
                "parsed": {"TYP": "I", "CALL": OWN, "BPIN": 777888, "WSPWD": "wlanx1"},
                "timestamp": 1,
            }
        )
        client._decode_binary_frame = lambda _raw: (  # type: ignore[method-assign, assignment]  # fixed frame
            {"payload_type": 58, "msg": "--webpwd echo99", "path": OWN, "dest": OWN},
            None,
        )
        client._transform_notification({"format": "binary", "raw_base64": "QA==", "timestamp": 1})
    finally:
        bcr_logger.removeHandler(log_capture)
        bcr_logger.setLevel(old_level)
    return "\n".join(log_capture.lines)


async def _leak_cases(tmp: Path) -> list[tuple[str, bool]]:
    """Echoes, TX monitor, logs, toasts, the self-DM path, DBG console, wire log."""
    storage = await create_sqlite_storage(tmp / "leak.db")
    router = MessageRouter(storage)
    router.set_callsign(OWN)
    monitor = WireMonitor()
    monitor.router = router
    router.wire_monitor = monitor
    router.subscribe("ble_notification", monitor.on_ble_notification)
    seen: list[dict[str, Any]] = []
    toasts: list[dict[str, Any]] = []

    async def _seen(routed: dict[str, Any]) -> None:
        seen.append(copy.deepcopy(routed["data"]))

    async def _toast(routed: dict[str, Any]) -> None:
        toasts.append(routed["data"])

    router.subscribe("ble_notification", _seen)
    router.subscribe("websocket_message", _toast)

    await router.publish(
        "ble",
        "ble_notification",
        {
            "type": "msg",
            "src": "response",
            "dst": "*",
            "msg": "--webpwd hunter2",
            "src_type": "ble",
        },
    )
    ble_echo = json.dumps(seen) + json.dumps(list(monitor._ring))
    seen.clear()

    async def _send(_data: dict[str, Any]) -> str | None:
        return None

    await router._handle_outbound(
        {"data": {"dst": "DL1ABC-1", "msg": "--webpwd hunter2", "type": "msg"}}, "ble", _send
    )
    tx_ring = json.dumps(list(monitor._ring))
    await router._handle_outbound(
        {"data": {"dst": OWN, "msg": "--passwd hunter2", "type": "msg"}}, "ble", _send
    )
    self_dm = json.dumps(seen)

    capture = _Capture()
    router._logger.addHandler(capture)
    router._logger.setLevel(logging.DEBUG)

    async def _boom(_command: str) -> None:
        raise RuntimeError("boom --webpwd hunter2")

    router._handle_device_a0_command = _boom  # type: ignore[method-assign, assignment]  # force the failure path
    await router.route_command("--webpwd hunter2", websocket=object())
    router._logger.removeHandler(capture)

    console = NodeConsoleSession(monitor, "127.0.0.1", 1, "pw", 60)
    await console._emit_line("[MC-DBG] ONE:<--webpwd hunter2>")
    await console._emit_line("[MC-DBG] MORE:<--btcode 123456>")
    await console._emit_line("Info: BTCODE 123456")
    await console._emit_line("Server PassKeyRequest <654321>")
    await console._emit_line(
        '[BLE] <9> D{"TYP":"I","BPIN":424242,"WSPWD":"s3cretpw","PW":"wlanpass","ALPW":1}'
    )
    console_ring = json.dumps(list(monitor._console_ring))
    console_ok = (
        all(x not in console_ring for x in ("654321", "424242", "s3cretpw", "wlanpass"))
        and "PassKeyRequest" in console_ring
        and '\\"ALPW\\":1' in console_ring
    )

    bcr_log = _client_debug_log()

    wire = tmp / "wire"
    wl = WireLog(wire, node_provider=lambda: "mcproxy-test")
    wl.log("rx", "udp1799", json.dumps({"type": "msg", "msg": "--webpwd hunter2"}).encode())
    wl.log("rx", "ble", b'D{"TYP":"I","BPIN":123456}')
    wl.flush()
    wl.close()
    wire_files = "".join(f.read_text() for f in wire.glob("*.jsonl"))
    wire_bytes = b"".join(
        bytes.fromhex(json.loads(line)["hex"]) for line in wire_files.splitlines()
    )
    await storage.close()
    return [
        ("L1 node echo as BLE ble_notification masked (live + monitor)", "hunter2" not in ble_echo),
        ("L2 TX monitor capture of --webpwd masked", "hunter2" not in tx_ring),
        ("L3 self-DM path (synthetic frame) masked", bool(self_dm) and "hunter2" not in self_dm),
        (
            "L4 failing --webpwd: log lines masked",
            bool(capture.lines) and not any("hunter2" in line for line in capture.lines),
        ),
        (
            "L5 failing --webpwd: error toast masked",
            bool(toasts) and "hunter2" not in json.dumps(toasts),
        ),
        (
            "L6 DBG console lines masked in the monitor",
            "hunter2" not in console_ring
            and "123456" not in console_ring
            and "ONE:<" in console_ring,
        ),
        ("L8 console PIN / PassKeyRequest / D{...} secrets masked, flags kept", console_ok),
        (
            "L9 BLE client DEBUG logs mask registers and --webpwd echo",
            "777888" not in bcr_log
            and "wlanx1" not in bcr_log
            and "echo99" not in bcr_log
            and "BLE JSON TYP=I" in bcr_log,
        ),
        (
            "L7 wire log holds no secret",
            bool(wire_bytes) and b"hunter2" not in wire_bytes and b"123456" not in wire_bytes,
        ),
    ]


def _round2_cases() -> list[tuple[str, bool]]:
    """Advisor round 2: PIN in stall bodies, DBG '>' kept, --aprsis pass masked."""
    body = redact({"pin": 123456, "BLE_Pin": "654321", "msg": "hi"})
    return [
        (
            "P1 stall body: pin / BLE_Pin values redacted",
            "123456" not in str(body) and "654321" not in str(body) and body["msg"] == "hi",
        ),
        (
            "P2 DBG echo keeps its closing '>'",
            redact_command_text("ONE:<--webpwd abc>") == "ONE:<--webpwd ***>",
        ),
        (
            "P3 --aprsis pass <n> masked",
            redact_command_text("--aprsis pass 12345") == "--aprsis pass ***",
        ),
    ]


async def run_secret_redact_tests() -> bool:
    """Return True iff every secret-masking guard passes."""
    if has_console:
        print("\n🧪 Testing secret masking (registers + command text):")
        print("=" * 55)
    results = _unit_cases() + _round2_cases()
    with tempfile.TemporaryDirectory() as tmp:
        results += await _router_cases(Path(tmp))
        results += await _leak_cases(Path(tmp))
    for label, ok in results:
        if has_console:
            print(f"{'✅ PASS' if ok else '❌ FAIL'} | {label}")
    passed = sum(1 for _, ok in results if ok)
    if has_console:
        print(f"\n🧪 Secret masking Summary: {passed}/{len(results)} tests passed")
    return passed == len(results)

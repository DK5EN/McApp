"""Browser setup: the station service, GET/PUT /api/station and running without a callsign.

Plan: doc/plans/2026-12-19_2000-browser-setup-plan.md. Fully offline: the runtime overlay lives
in a temp directory, the node, the wire monitor and the SSE manager are fakes, and no socket is
ever opened (the UDP handler is built but never started).
"""

from __future__ import annotations

import asyncio
import json
import tempfile
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

from . import config_loader
from . import main as main_module
from .commands.handler import create_command_handler
from .config_loader import Config
from .internet_feed import IdentityInputs
from .internet_feed_tests import Env, _to_ble, _with_env
from .main import MessageRouter, _wire_ble_caches
from .runtime_state import load_runtime_state, save_runtime_state
from .sse_routes.monitor import build_monitor_router
from .station_service import StationError, StationService, parse_body
from .udp_handler import UDPHandler

if TYPE_CHECKING:
    from .sse_handler import SSEManager

Record = Callable[[str, bool], None]

_PLACEHOLDER_TARGET = "DX0XXX-99"
_LAT = 48.402
_LON = 11.749
_NAME = 'My "Node" München'
_INFO = 'Grüße "Freising"'
_REFUSED = 422
_CONFLICT = 409
_SERVER_ERROR = 500
_DEFAULT_INFO_TAIL = "Node | No additional info configured"


class _Sse:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []

    async def broadcast_event(self, event: str, payload: dict[str, Any]) -> None:
        self.events.append((event, payload))


class _Monitor:
    def __init__(self) -> None:
        self.captured: list[tuple[str, str | None]] = []

    async def capture(
        self, link: str, direction: str, verdict: str, reason: str | None, frame: dict[str, Any]
    ) -> None:
        del link, direction, frame
        self.captured.append((verdict, reason))


class _Wire:
    """Stands in for the UDP handler's and the BLE client's send side."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_message(self, data: dict[str, Any]) -> None:
        self.sent.append(data)

    async def send_text(self, data: dict[str, Any]) -> None:
        self.sent.append(data)


class _Rig:
    """A router with a command handler, a real (never started) UDP handler and a station."""

    def __init__(
        self,
        call: str,
        *,
        persist_result: bool | None = True,
        target: str = _PLACEHOLDER_TARGET,
        info: str | None = None,
    ) -> None:
        self.persisted: list[dict[str, Any]] = []
        self.persist_result = persist_result
        self.router = MessageRouter(None)
        self.sse = _Sse()
        self.router.register_protocol("sse", self.sse)
        self.station = StationService(
            self.router, self._persist, lat=None, lon=None, user_info_text=info or ""
        )
        self.router.station_service = self.station
        self.cmd = create_command_handler(self.router, None, call, user_info_text=info)
        self.router.register_protocol("commands", self.cmd)
        self.udp = UDPHandler(1799, target, 1799, message_router=self.router)
        self.router.register_protocol("udp", self.udp)
        if call:
            self.router.set_callsign(call)

    def _persist(self, updates: dict[str, Any]) -> bool | None:
        if self.persist_result is not False:
            self.persisted.append(dict(updates))
        return self.persist_result

    def close(self) -> None:
        self.udp.send_socket.close()


async def _refused(rig: _Rig, body: bytes | dict[str, Any]) -> tuple[int, str]:
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    try:
        await rig.station.put(parse_body(raw))
    except StationError as exc:
        return exc.status, str(exc.detail["field"])
    return 0, ""


async def _case_get(record: Record) -> None:
    rig = _Rig("")
    state = rig.station.state()
    record(
        "GET unconfigured: empty call, configured false, no position",
        state["configured"] is False
        and state["call_sign"] == ""
        and state["node_call_sign"] is None
        and state["lat"] is None
        and state["position_source"] == "none",
    )
    rig.close()
    rig = _Rig("DK5EN-98")
    state = rig.station.state()
    record(
        "GET configured: the callsign is returned",
        state["configured"] is True and state["call_sign"] == "DK5EN-98",
    )
    rig.router.my_callsign = "XX0XXX-00"
    record(
        "GET a placeholder callsign counts as not configured", not rig.station.state()["configured"]
    )
    rig.close()


async def _case_validation(record: Record) -> None:
    rig = _Rig("")
    big = b'{"station_name": "' + b"a" * 5000 + b'"}'
    cases: list[tuple[str, bytes | dict[str, Any], int, str]] = [
        ("empty call", {"call_sign": ""}, _REFUSED, "call_sign"),
        ("null call", {"call_sign": None}, _REFUSED, "call_sign"),
        ("number call", {"call_sign": 7}, _REFUSED, "call_sign"),
        ("not a callsign", {"call_sign": "HELLO"}, _REFUSED, "call_sign"),
        ("placeholder call", {"call_sign": "XX0XXX-00"}, _REFUSED, "call_sign"),
        ("lat alone", {"lat": 48.4}, _REFUSED, "lon"),
        ("lon alone", {"lon": 11.7}, _REFUSED, "lat"),
        ("lat string", {"lat": "48.4", "lon": 11.7}, _REFUSED, "lat"),
        ("lat bool", {"lat": True, "lon": 11.7}, _REFUSED, "lat"),
        ("lon bool", {"lat": 48.4, "lon": False}, _REFUSED, "lon"),
        ("lat NaN", b'{"lat": NaN, "lon": 11.7}', _REFUSED, "lat"),
        ("lon inf", b'{"lat": 48.4, "lon": Infinity}', _REFUSED, "lon"),
        ("huge int", b'{"lat": 1' + b"0" * 400 + b', "lon": 1}', _REFUSED, "lat"),
        ("lat range", {"lat": 91, "lon": 11.7}, _REFUSED, "lat"),
        ("lon range", {"lat": 48.4, "lon": 181}, _REFUSED, "lon"),
        ("null island", {"lat": 0, "lon": 0}, _REFUSED, "lat"),
        ("one null", {"lat": None, "lon": 11.7}, _REFUSED, "lat"),
        ("name too long", {"station_name": "a" * 41}, _REFUSED, "station_name"),
        ("name bytes not chars", {"station_name": "ü" * 21}, _REFUSED, "station_name"),
        ("name newline", {"station_name": "a\nb"}, _REFUSED, "station_name"),
        ("name number", {"station_name": 5}, _REFUSED, "station_name"),
        ("info too long", {"user_info_text": "a" * 121}, _REFUSED, "user_info_text"),
        ("info control char", {"user_info_text": "a\x07b"}, _REFUSED, "user_info_text"),
        ("not json", b"{nope", _REFUSED, "body"),
        ("json list", b"[1]", _REFUSED, "body"),
        ("too large", big, _REFUSED, "body"),
    ]
    for label, body, status, field in cases:
        record(
            f"PUT refuses {label} with {status} on {field}",
            await _refused(rig, body) == (status, field),
        )
    # Everything valid next to one invalid field must not be stored.
    got = await _refused(rig, {"call_sign": "DK5EN-98", "station_name": "a" * 41})
    record(
        "PUT stores nothing when any field is invalid",
        got[0] == _REFUSED and rig.persisted == [] and rig.router.my_callsign is None,
    )
    ok = await rig.station.put({"call_sign": " dk5en-98 "})
    record("PUT trims and upper-cases the callsign", ok["call_sign"] == "DK5EN-98")
    # The node firmware's own rule (checkRegexCall): several digits are fine, four letters not.
    for call in ("S51ABC-1", "9A1ABC", "E71AB", "2E0ABC", "F4ABC", "DL50ABC", "OE100XA-12"):
        got_call = (await rig.station.put({"call_sign": call}))["call_sign"]
        record(f"PUT accepts {call}", got_call == call)
    for call in ("DL0ABCD", "123ABC", "DK5EN-100", "DK5EN\n-1", "DKEN", "5EN"):
        record(
            f"PUT refuses {call!r}",
            await _refused(rig, {"call_sign": call}) == (_REFUSED, "call_sign"),
        )
    rig.close()


async def _case_console_host(record: Record) -> None:
    """The DBG console connects to the current node address, not the one from boot."""

    class _Console:
        def __init__(self, state: str) -> None:
            self.state, self.host = state, "DX0XXX-99"

        async def start(self) -> dict[str, Any]:
            return {"host": self.host}

    rig = _Rig("")
    await rig.station.put({"call_sign": "DK5EN-98"})
    for state, want in (
        ("idle", "DK5EN-98.local"),
        ("error", "DK5EN-98.local"),
        ("active", "DX0XXX-99"),
    ):
        manager = SimpleNamespace(
            message_router=rig.router, node_console=_Console(state), wire_monitor=None
        )
        routes = build_monitor_router(cast("SSEManager", manager)).routes
        start: Any = next(r for r in routes if getattr(r, "path", "").endswith("/console/start"))
        got = await start.endpoint()
        record(f"console start from {state} uses {want}", got["host"] == want)
    rig.close()


async def _case_round_trip(record: Record) -> None:
    with tempfile.TemporaryDirectory() as raw:
        runtime = Path(raw) / "runtime.json"
        cfg_path = Path(raw) / "config.json"
        cfg_path.write_text("{}", encoding="utf-8")
        rig = _Rig("")
        rig.station.persist = lambda updates: save_runtime_state(updates, path=runtime)
        body = {
            "call_sign": "DK5EN-98",
            "lat": _LAT,
            "lon": _LON,
            "station_name": _NAME,
            "user_info_text": _INFO,
        }
        state = await rig.station.put(body)
        record(
            "PUT answers the new state",
            state["configured"] is True
            and state["lat"] == _LAT
            and state["position_source"] == "user"
            and state["station_name"] == _NAME,
        )
        original = config_loader.load_runtime_state

        def from_temp(path: Path = runtime) -> dict[str, Any]:
            return load_runtime_state(path)

        config_loader.load_runtime_state = from_temp
        try:
            cfg = Config.load(cfg_path)
        finally:
            config_loader.load_runtime_state = original
        record(
            "quotes and umlauts survive a restart (Config.load)",
            cfg.call_sign == "DK5EN-98"
            and cfg.location.station_name == _NAME
            and cfg.user_info_text == _INFO
            and cfg.location.latitude == _LAT
            and cfg.location.longitude == _LON,
        )
        record(
            "PUT reaches the command handler and the target follows the call",
            rig.cmd.stat_name == _NAME
            and rig.cmd.user_info_text == _INFO
            and rig.cmd.lat == _LAT
            and rig.udp.target_address[0] == "DK5EN-98.local",
        )
        record(
            "PUT broadcasts identity_changed in the old payload shape",
            rig.sse.events
            == [
                (
                    "proxy:identity_changed",
                    {"type": "response", "msg": "identity_changed", "call_sign": "DK5EN-98"},
                )
            ],
        )
        cleared = await rig.station.put({"lat": None, "lon": None, "user_info_text": ""})
        record(
            "PUT null position and empty text clear them (tombstones on disk)",
            cleared["lat"] is None
            and cleared["position_source"] == "none"
            and load_runtime_state(runtime)["LAT"] is None
            and load_runtime_state(runtime)["USER_INFO_TEXT"] == ""
            and rig.cmd.user_info_text == f"DK5EN-98 {_DEFAULT_INFO_TAIL}",
        )
        rig.close()


async def _case_node_wins(record: Record) -> None:
    rig = _Rig("")
    rig.router.cached_ble_registers["I"] = {"TYP": "I", "CALL": "DL1ABC-1"}
    got = await _refused(rig, {"call_sign": "DK5EN-98"})
    record("PUT a call different from the node's: 409", got == (_CONFLICT, "call_sign"))
    record("the node's call is reported", rig.station.state()["node_call_sign"] == "DL1ABC-1")
    ok = await rig.station.put({"call_sign": "dl1abc-1"})
    record("PUT the node's own call is accepted", ok["call_sign"] == "DL1ABC-1")
    rig.router.cached_gps = {"lat": 50.0, "lon": 8.0}
    got = await _refused(rig, {"lat": _LAT, "lon": _LON})
    state = rig.station.state()
    record(
        "node GPS wins: PUT of a position is 409, source is node",
        got == (_CONFLICT, "lat") and state["position_source"] == "node" and state["lat"] == 50.0,
    )
    # The node goes away: its fix no longer blocks a typed position.
    _wire_ble_caches(rig.router)
    await rig.router.publish("ble", "ble_status", {"command": "disconnect BLE", "result": "ok"})
    after = await rig.station.put({"lat": _LAT, "lon": _LON})
    record(
        "after a disconnect a typed position is accepted",
        after["position_source"] == "user" and after["lat"] == _LAT,
    )
    for call in ("3DA0AB", "3DA0RU-1", "DL50ABC"):
        rig.router.cached_ble_registers["I"] = {"TYP": "I", "CALL": call}
        record(f"the node's call {call} is recognised", rig.station.node_call() == call)
    rig.close()


async def _case_failed_write(record: Record) -> None:
    rig = _Rig("DK5EN-98", persist_result=False, info="Operator text")
    before = rig.station.state()
    got = await _refused(
        rig, {"call_sign": "DL1ABC-1", "station_name": "x", "lat": 1.5, "lon": 2.5}
    )
    record(
        "failed disk write: 500 and memory keeps the old values",
        got[0] == _SERVER_ERROR
        and rig.station.state() == before
        and rig.router.my_callsign == "DK5EN-98"
        and rig.cmd.stat_name == ""
        and rig.cmd.user_info_text == "Operator text"
        and rig.udp.target_address[0] == _PLACEHOLDER_TARGET
        and rig.sse.events == [],
    )
    rig.close()


async def _case_register_path(record: Record) -> None:
    saved: list[dict[str, Any]] = []
    original = main_module.save_runtime_state

    def recorder(updates: dict[str, Any], path: Path = Path("unused")) -> bool:
        del path
        saved.append(dict(updates))
        return True

    main_module.save_runtime_state = recorder
    try:
        rig = _Rig("")
        rig.router.station_service = None  # the wiring builds its own, as in a bare router
        _wire_ble_caches(rig.router)
        notify = rig.router._subscribers["ble_notification"]

        async def frame(call: str) -> None:
            for handler in notify:
                await handler({"type": "ble_notification", "data": {"TYP": "I", "CALL": call}})

        await frame("DK5EN-98")
        record(
            "the I register alone configures the station and moves the placeholder target",
            rig.router.my_callsign == "DK5EN-98"
            and rig.udp.target_address[0] == "DK5EN-98.local"
            and rig.cmd.user_info_text == f"DK5EN-98 {_DEFAULT_INFO_TAIL}"
            and saved[0]["CALL_SIGN"] == "DK5EN-98"
            and rig.sse.events[0][1]["call_sign"] == "DK5EN-98",
        )
        await frame("DK5EM-98")
        record(
            "a typo corrected later moves the target again",
            rig.udp.target_address[0] == "DK5EM-98.local",
        )
        await frame("DL50ABC-1")
        record(
            "a special-event call from the node is adopted", rig.router.my_callsign == "DL50ABC-1"
        )
        rig.udp._target_kind = "identified"
        rig.udp.target_address = ("192.168.1.50", 1799)
        await frame("DL1ABC-1")
        record(
            "a learned target is never touched",
            rig.udp.target_address[0] == "192.168.1.50" and rig.router.my_callsign == "DL1ABC-1",
        )
        rig.close()
    finally:
        main_module.save_runtime_state = original


async def _case_no_callsign(record: Record) -> None:
    rig = _Rig("")
    monitor = _Monitor()
    rig.router.wire_monitor = monitor  # type: ignore[assignment]  # fake with the one method used
    failed: list[dict[str, Any]] = []

    async def on_status(routed: dict[str, Any]) -> None:
        failed.append(routed["data"])

    rig.router.subscribe("msg_status", on_status)
    wire = _Wire()
    rig.router.register_protocol("udp", wire)
    rig.router.register_protocol("ble_client", wire)
    message = {"dst": "DK5EN", "msg": "hello", "type": "msg"}
    await rig.router._udp_message_handler({"data": dict(message)})
    await rig.router._ble_message_handler({"data": dict(message)})
    record(
        "no callsign: UDP and BLE sends are refused with send_failed and nothing is sent",
        wire.sent == []
        and len(failed) == 2
        and all(f["send_failed"] and "callsign" in f["reason"] for f in failed),
    )
    record(
        "no callsign: one failed RF monitor envelope per attempt",
        [v for v, _ in monitor.captured] == ["failed", "failed"],
    )
    # Inbound frames with nobody to answer as must not raise or execute anything.
    sent: list[dict[str, Any]] = []

    async def on_out(routed: dict[str, Any]) -> None:
        sent.append(routed["data"])

    rig.router.subscribe("udp_message", on_out)
    rig.router.subscribe("ble_message", on_out)
    frames: list[dict[str, Any]] = [
        {"type": "msg", "src": "", "dst": "", "msg": "!time", "src_type": "lora"},
        {"type": "msg", "src": "OE1ABC-1", "dst": "", "msg": "!time", "src_type": "lora"},
        {"type": "msg", "src": "OE1ABC-1", "dst": "*", "msg": "hello", "src_type": "lora"},
        {"type": "pos", "src": "OE1ABC-1", "lat": 48.1, "long": 11.5, "src_type": "lora"},
    ]
    raised = False
    try:
        for data in frames:
            await rig.cmd._message_handler({"source": "udp", "type": "mesh_message", "data": data})
            await rig.router.publish("udp", "mesh_message", dict(data))
            await rig.router.publish("ble", "ble_notification", dict(data))
    except Exception:
        raised = True
    record(
        "no callsign: inbound frames process without exception or reply", not raised and sent == []
    )
    rig.close()


async def _case_userinfo_default(record: Record) -> None:
    router = MessageRouter(None)
    cmd = create_command_handler(router, None, "")
    router.register_protocol("commands", cmd)
    record(
        "user info with no callsign is not ' Node | ...'",
        cmd.user_info_text == _DEFAULT_INFO_TAIL,
    )
    router.apply_callsign("dk5en-98")
    record(
        "user info becomes the normal default once the callsign is known",
        cmd.user_info_text == f"DK5EN-98 {_DEFAULT_INFO_TAIL}",
    )
    router2 = MessageRouter(None)
    cmd2 = create_command_handler(router2, None, "", user_info_text="73 from the hill")
    router2.register_protocol("commands", cmd2)
    router2.apply_callsign("DK5EN-98")
    record(
        "an operator text survives the first callsign", cmd2.user_info_text == "73 from the hill"
    )


async def _case_existing_box(record: Record) -> None:
    rig = _Rig("DK5EN-98", target="meshcom-node.local", info="Hello")
    rig.station.follow_udp_target(None)
    record(
        "an existing box: a custom target and its info text stay, nothing is persisted",
        rig.udp.target_address[0] == "meshcom-node.local"
        and rig.cmd.user_info_text == "Hello"
        and rig.persisted == []
        and rig.station.state()["configured"] is True,
    )
    rig.close()
    rig = _Rig("DK5EN-98")
    rig.station.follow_udp_target(None)
    record(
        "boot with a call and the placeholder target: follows to <call>.local",
        rig.udp.target_address[0] == "DK5EN-98.local" and rig.persisted == [],
    )
    rig.close()
    rig = _Rig("DK5EN-99", target="DK5EN-14.local")
    rig.station.follow_udp_target("DK5EN-14")
    record(
        "boot with a newer call than config.json: the target follows",
        rig.udp.target_address[0] == "DK5EN-99.local",
    )
    rig.close()


async def _case_gps_debounce(record: Record) -> None:
    rig = _Rig("DK5EN-98")
    rig.station.last_persisted_gps = {"lat": 48.4, "lon": 11.7}
    await rig.station.put({"lat": 50.0, "lon": 8.0})
    record(
        "PUT of a position resets the GPS persist debounce", rig.station.last_persisted_gps is None
    )
    rig.close()


async def _case_feed_placeholder(record: Record) -> None:
    inputs = IdentityInputs()
    _to_ble(inputs, call="XX0XXX-00")

    async def case(env: Env) -> None:
        env.script("register", env.contract_register)
        await env.configure(enabled=True)
        env.start()
        for _ in range(40):
            await asyncio.sleep(0.005)
        record("the internet feed never registers a placeholder", env.calls("/register") == [])

    await _with_env(case, lambda: inputs)


async def run_station_tests() -> bool:
    results: list[tuple[str, bool]] = []

    def record(name: str, ok: bool) -> None:
        results.append((name, ok))

    for case in (
        _case_get,
        _case_validation,
        _case_console_host,
        _case_round_trip,
        _case_node_wins,
        _case_failed_write,
        _case_register_path,
        _case_no_callsign,
        _case_userinfo_default,
        _case_existing_box,
        _case_gps_debounce,
        _case_feed_placeholder,
    ):
        try:
            await case(record)
        except Exception as exc:  # a crashing case is a failure, not a skipped suite
            record(f"{case.__name__} raised {exc!r}", False)
    failed = [name for name, ok in results if not ok]
    for name in failed:
        print("FAIL: " + name)
    print(f"station: {len(results) - len(failed)}/{len(results)} passed")
    return not failed

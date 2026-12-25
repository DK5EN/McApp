"""Offline tests for the shared register-type table (`register_types.py`).

The table has two byte-identical copies (`src/mcapp/` and `ble_service/src/`,
because ble_service cannot import mcapp). The suite pins that, and drives the
newest registers (IS2, SN2, AL; firmware 4.41a, spec Part B sections 3, 10,
15.3) through every place that used to gate them with a private list:
`ble_protocol.dispatcher`, ble_service's register cache and mcapp's
`cached_ble_registers` (the set the SSE reconnect replays).
"""

from __future__ import annotations

import asyncio
import logging
import pathlib
import sys
from collections.abc import Callable

_REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from ble_service.src import main as ble_main  # noqa: E402  # needs the sys.path bootstrap above
from mcapp import main as main_module  # noqa: E402  # same
from mcapp import register_types  # noqa: E402  # same
from mcapp.ble_protocol import dispatcher  # noqa: E402  # same
from mcapp.sse_handler import SSEManager, is_auto_command_echo  # noqa: E402  # same

_RecordFn = Callable[[str, bool], None]

# Frame shapes from the phone-interface spec (Part B).
IS2 = {"TYP": "IS2", "CHG": "charging", "CHGMA": 120}
SN2 = {"TYP": "SN2", "GWS": 1, "BLED": 1, "CHGLED": 0, "BEEP": 1}
AL = {"TYP": "AL", "ON": 1, "IP": "192.168.1.50", "PORT": 8002, "PW": 1, "SES": 0}
NEW_FRAMES = (IS2, SN2, AL)

# `--getset` answers (firmware docs/app-registers.md): one per topic packet.
TOPIC_FRAMES: tuple[dict[str, object], ...] = (
    {"TYP": "SY", "WIFI": True, "BLE": True, "RM": True, "RMS": False},
    {"TYP": "TL1", "PTIME": 15, "PARM": "temp,hum", "UNIT": "C,%", "VALUES": "temp,hum"},
    {"TYP": "TL2", "FORMAT": "none", "EQNS": "none"},
    {"TYP": "ST", "MODE": "list", "HOLD": 24, "SLOTS": 50, "USED": 3, "NOTE": True},
    {"TYP": "STL", "CALLS": "OE1KBC-4,DK5EN-14"},
    {"TYP": "UP", "MODE": 1, "CHAN": 0, "DAY": 0, "DELAY": 3, "TIME": 180},
    {"TYP": "BP", "ON": True, "ALARM": False, "TIME": 60},
    {"TYP": "PF", "VALS": "press,hum,temp", "PTIME": 0},
    {"TYP": "AX1", "ON": False, "SRV": "euro.aprs2.net", "PORT": 14580, "PASS": True},
    {"TYP": "AX2", "FLD": "wind,gust,t:main,hum,b:qnh"},
    {"TYP": "BC", "CALLS": "DL1ABC,DL2XYZ-12"},
    {"TYP": "INA", "N": ["Relay 1", "", "", "", "", "", "", ""]},
    {"TYP": "INB", "N": ["", "", "", "", "", "", "", ""]},
    {"TYP": "DP", "CONTR": 255},
)


def _copies_identical() -> bool:
    """ble_service cannot import mcapp, so it carries a copy; drift would split behaviour."""
    mcapp_copy = pathlib.Path(register_types.__file__).resolve()
    ble_copy = _REPO_ROOT / "ble_service" / "src" / "register_types.py"
    return mcapp_copy.read_bytes() == ble_copy.read_bytes()


class _WarningCounter(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.count = 0

    def emit(self, record: logging.LogRecord) -> None:
        self.count += 1


def _test_table(record: _RecordFn) -> None:
    record("the two register_types.py copies are byte-identical", _copies_identical())
    record(
        "REQUIRED is unchanged (I, SN, G, SA) and excludes the newer registers",
        frozenset({"I", "SN", "G", "SA"}) == register_types.REQUIRED_REGISTER_TYPES
        and frozenset({"I", "SN", "G", "SA"}) == main_module.REQUIRED_BLE_REGISTER_TYPES
        and not {"IS1", "SN1", "IS2", "SN2", "AL"} & main_module.REQUIRED_BLE_REGISTER_TYPES,
    )
    record(
        "MH and CONFFIN are not registers (MH has its own transform, CONFFIN is the terminator)",
        "MH" not in register_types.REGISTER_TYPES
        and "CONFFIN" not in register_types.REGISTER_TYPES,
    )
    record(
        "every command in COMMAND_REGISTERS answers with registers from the sweep table, "
        "and together they cover it",
        {t for ts in register_types.COMMAND_REGISTERS.values() for t in ts}
        == set(register_types.SWEPT_REGISTER_TYPES),
    )
    topics = [t for ts in register_types.TOPIC_REGISTERS.values() for t in ts]
    record(
        "the --getset registers are cached (REGISTER_TYPES), never swept, never required",
        set(topics) == {f["TYP"] for f in TOPIC_FRAMES}
        and set(topics) <= set(register_types.REGISTER_TYPES)
        and not set(topics) & set(register_types.SWEPT_REGISTER_TYPES)
        and not set(topics) & register_types.REQUIRED_REGISTER_TYPES
        and len(set(register_types.REGISTER_TYPES)) == len(register_types.REGISTER_TYPES)
        and not any("getset" in cmd for cmd in register_types.COMMAND_REGISTERS),
    )


def _test_dispatch(record: _RecordFn) -> None:
    counter = _WarningCounter()
    logger = logging.getLogger("mcapp.ble_protocol")
    logger.addHandler(counter)
    try:
        outputs = [dispatcher(dict(frame), "DK5EN") for frame in NEW_FRAMES]
        topics = [dispatcher(dict(frame), "DK5EN") for frame in TOPIC_FRAMES]
    finally:
        logger.removeHandler(counter)
    record(
        "dispatcher accepts IS2, SN2, AL and the --getset packets without a WARNING",
        counter.count == 0 and all(o is not None for o in [*outputs, *topics]),
    )
    record(
        "dispatcher keeps the register keys (CHG, BEEP, IP)",
        outputs[0] is not None
        and outputs[0].get("CHG") == "charging"
        and outputs[1] is not None
        and outputs[1].get("BEEP") == 1
        and outputs[2] is not None
        and outputs[2].get("IP") == "192.168.1.50",
    )


def _test_ble_service_cache(record: _RecordFn) -> None:
    cache = ble_main.state.register_cache
    saved = dict(cache)
    try:
        cache.clear()
        for frame in NEW_FRAMES:
            ble_main._cache_register_if_applicable(dict(frame))
        record(
            "ble_service register cache stores IS2, SN2 and AL",
            all(cache.get(f["TYP"]) == f for f in NEW_FRAMES),
        )
        cache.clear()
        for topic_frame in TOPIC_FRAMES:
            ble_main._cache_register_if_applicable(dict(topic_frame))
        record(
            "ble_service register cache stores every --getset packet",
            all(cache.get(str(f["TYP"])) == f for f in TOPIC_FRAMES),
        )
        cache.clear()
        for typ in ("CONFFIN", "MH"):
            ble_main._cache_register_if_applicable({"TYP": typ})
        record("ble_service register cache still excludes CONFFIN and MH", not cache)
    finally:
        cache.clear()
        cache.update(saved)


async def _test_mcapp_cache_and_replay(record: _RecordFn) -> None:
    router = main_module.MessageRouter(None)
    main_module._wire_ble_caches(router)
    for frame in NEW_FRAMES:
        await router.publish("ble_client", "ble_notification", dict(frame))
    record(
        "mcapp cached_ble_registers keeps IS2, SN2 and AL (the set an SSE reconnect replays)",
        all(router.cached_ble_registers.get(f["TYP"]) == f for f in NEW_FRAMES),
    )
    for topic_frame in TOPIC_FRAMES:
        await router.publish("ble_client", "ble_notification", dict(topic_frame))
    record(
        "mcapp caches every --getset packet unchanged (AX1.PASS stays a true/false flag)",
        all(router.cached_ble_registers.get(str(f["TYP"])) == f for f in TOPIC_FRAMES),
    )
    # The replay loop in SSEManager maps each cached frame to an event by
    # `_get_event_type`; a live BLE frame carries src_type "ble_remote".
    live = {**AL, "src_type": "ble_remote"}
    record(
        "a cached AL frame replays as a ble:status event like every other register",
        SSEManager._get_event_type(live) == "ble:status",
    )


def _test_applink_wrong_command_echo(record: Callable[[str, bool], None]) -> None:
    """The sweep's bare --applink: firmware without App Link answers `--wrong command --applink`.

    That reply must be dropped like the --ackinfo echoes, or every connect puts a bubble in the
    spam group. An operator's other command replies must stay visible.
    """
    reply = {"src": "response", "dst": "*", "msg": "--wrong command --applink"}
    record(
        "old firmware's '--wrong command --applink' is an auto-command echo",
        is_auto_command_echo(reply),
    )
    other = {"src": "response", "dst": "*", "msg": "--wrong command --foo"}
    record("an unrelated '--wrong command' reply is not swallowed", not is_auto_command_echo(other))


async def run_register_types_tests_async() -> bool:
    results: list[tuple[str, bool]] = []

    def record(name: str, ok: bool) -> None:
        results.append((name, ok))
        print(f"  {'PASS' if ok else 'FAIL'}: {name}")

    _test_table(record)
    _test_applink_wrong_command_echo(record)
    _test_dispatch(record)
    _test_ble_service_cache(record)
    await _test_mcapp_cache_and_replay(record)
    failed = [n for n, ok in results if not ok]
    print(f"register_types: {len(results) - len(failed)}/{len(results)} passed")
    return not failed


def run_register_types_tests() -> bool:
    return asyncio.run(run_register_types_tests_async())


if __name__ == "__main__":
    sys.exit(0 if run_register_types_tests() else 1)

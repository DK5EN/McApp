"""MH register (`TYP: "MH"`) transform, firmware 4.41a (20 members).

Vectors follow the spec's MH builder table (doc/reference/2026-12-11_2330-
meshcom-phone-interface-spec.md, section 16). Covers: full and trimmed frames,
the new neighbour-matrix `GW` (decision D1), observation time from `AGE` vs the
DATE/TIME fallback (identical in any Pi time zone), a frame without `CALL`, the
pass-through members (decision D3: live only, nothing persisted) and the quiet
drop of a HEY (`@@`) binary frame.
"""

from __future__ import annotations

import asyncio
import base64
import copy
import logging
import os
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

from . import ble_protocol, mh_register
from .ble_client_remote import BLEClientRemote
from .ble_undecodable import undecodable_notification_counts
from .commands.constants import has_console

Record = Callable[[str, bool], None]

# One full frame as `mhJsonBuild()` emits it (all 19 members besides TYP).
FULL: dict[str, Any] = {
    "TYP": "MH",
    "CALL": "OE1ABC-12",
    "DATE": "2026-12-11",
    "TIME": "12:30:00",
    "PLT": 58,
    "HW": 43,
    "MOD": 0xF3,
    "RSSI": -101,
    "SNR": 7,
    "DIST": 12.3,
    "PL": 1,
    "MESH": 1,
    "NCNT": 4,
    "AGE": 5,
    "HM": 6,
    "ROLE": "S",
    "EX": 3,
    "NB": 9,
    "GW": 1,
    "VIA": 1,
}
# The node trims whole trailing members at 244 chars: only the first 12 survive.
TRIMMED: dict[str, Any] = {
    k: FULL[k]
    for k in (
        "TYP",
        "CALL",
        "DATE",
        "TIME",
        "PLT",
        "HW",
        "MOD",
        "RSSI",
        "SNR",
        "DIST",
        "PL",
        "MESH",
        "NCNT",
    )
}
PLT_HEY = 0x40
PLT_TEXT = 0x3A
MIN_MS = 60_000
FIXED_NOW = 1_800_000_000_000  # arrival time injected for the AGE tests


@contextmanager
def _tz(name: str) -> Iterator[None]:
    old = os.environ.get("TZ")
    os.environ["TZ"] = name
    time.tzset()
    try:
        yield
    finally:
        if old is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old
        time.tzset()


def _with(base: dict[str, Any], **kw: Any) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for key, value in kw.items():
        if value is _DROP:
            out.pop(key, None)
        else:
            out[key] = value
    return out


_DROP = object()


def _mh(frame: dict[str, Any]) -> dict[str, Any] | None:
    return ble_protocol.transform_mh(frame)  # type: ignore[no-any-return]


def _test_full_frame(rec: Record) -> None:
    out = _mh(FULL)
    ok = out is not None
    rec("full frame transforms", ok)
    if out is None:
        return
    rec(
        "full: src is CALL, type pos, src_type ble",
        out["src"] == "OE1ABC-12" and out["type"] == "pos",
    )
    rec(
        "full: rssi/snr/hw/mesh/path_len/ncnt/dist pass through",
        (
            out["rssi"] == -101
            and out["snr"] == 7
            and out["hw_id"] == 43
            and out["mesh"] == 1
            and out["mh_path_len"] == 1
            and out["mh_ncnt"] == 4
            and out["mh_dist"] == 12.3
        ),
    )
    rec("full: lora_mod masked to the modulation nibble", out["lora_mod"] == 3)
    rec(
        "full: HM/ROLE/EX/NB/VIA ride along under snake_case keys",
        (
            out.get("mh_hm"),
            out.get("mh_role"),
            out.get("mh_ex"),
            out.get("mh_nb"),
            out.get("mh_via"),
        )
        == (6, "S", 3, 9, 1),
    )
    rec("full: SRC/PP stay inert", out["mh_origin"] is None and out["hey_chain"] is None)


def _test_trimmed_frame(rec: Record) -> None:
    out = _mh(TRIMMED)
    rec("trimmed frame (no AGE..VIA) does not raise", out is not None)
    if out is None:
        return
    rec(
        "trimmed: absent members are None, gw None",
        all(out.get(k) is None for k in ("mh_hm", "mh_role", "mh_ex", "mh_nb", "mh_via", "gw")),
    )
    only_call = _mh({"TYP": "MH", "CALL": "OE1ABC-12"})
    rec(
        "only TYP+CALL: no subscript error, src kept",
        only_call is not None and only_call["src"] == "OE1ABC-12",
    )
    rec(
        "only TYP+CALL: timestamp is arrival time (not 1970)",
        only_call is not None and abs(only_call["timestamp"] - int(time.time() * 1000)) < 5_000,
    )


def _test_gw(rec: Record) -> None:
    for plt in (PLT_HEY, PLT_TEXT):
        rec(
            f"GW=1 with PLT {plt:#x} -> gw 1 (any payload type)",
            (_mh(_with(FULL, PLT=plt, GW=1)) or {}).get("gw") == 1,
        )
        rec(
            f"GW=0 with PLT {plt:#x} -> gw None (never clears)",
            (_mh(_with(FULL, PLT=plt, GW=0)) or {}).get("gw", 0) is None,
        )
        rec(
            f"GW absent with PLT {plt:#x} -> gw None",
            (_mh(_with(FULL, PLT=plt, GW=_DROP)) or {}).get("gw", 0) is None,
        )
    rec("GW=1 with PLT absent -> gw 1", (_mh(_with(FULL, PLT=_DROP, GW=1)) or {}).get("gw") == 1)


def _test_timestamp(rec: Record) -> None:
    real_now = vars(mh_register)["now_ms"]
    arrival = FIXED_NOW
    try:
        vars(mh_register)["now_ms"] = lambda: arrival
        stamps = []
        for tz in ("UTC", "Pacific/Auckland", "America/Los_Angeles"):
            with _tz(tz):
                out = _mh(_with(FULL, AGE=5)) or {}
                stamps.append(out.get("timestamp"))
        rec("AGE=5: timestamp == arrival - 5 min", stamps[0] == arrival - 5 * MIN_MS)
        rec("AGE present: identical in three Pi time zones", len(set(stamps)) == 1)
        rec("AGE=0 -> arrival", (_mh(_with(FULL, AGE=0)) or {}).get("timestamp") == arrival)
        rec(
            "AGE=720 -> arrival - 12 h",
            (_mh(_with(FULL, AGE=720)) or {}).get("timestamp") == arrival - 720 * MIN_MS,
        )
        rec(
            "AGE=5000 clamped to 720",
            (_mh(_with(FULL, AGE=5000)) or {}).get("timestamp") == arrival - 720 * MIN_MS,
        )
        rec("AGE=-3 clamped to 0", (_mh(_with(FULL, AGE=-3)) or {}).get("timestamp") == arrival)
        for label, delta in (("ahead", 3_600_000), ("behind", -3_600_000)):
            node_clock = datetime.fromtimestamp((arrival + delta) / 1000, tz=UTC)
            skewed = _with(
                FULL,
                AGE=_DROP,
                DATE=node_clock.strftime("%Y-%m-%d"),
                TIME=node_clock.strftime("%H:%M:%S"),
            )
            with _tz("UTC"):
                stamp = (_mh(skewed) or {}).get("timestamp")
            rec(f"no AGE + node DATE/TIME 1 h {label} -> arrival", stamp == arrival)
        zero = _mh(_with(FULL, AGE=_DROP, DATE="0000-00-00", TIME="00:00:00")) or {}
        rec("no AGE + zeroed DATE/TIME -> arrival, never 1970", zero.get("timestamp") == arrival)
        junk = _mh(_with(FULL, AGE="soon", DATE="", TIME="")) or {}
        rec("junk AGE and empty DATE/TIME -> arrival", junk.get("timestamp") == arrival)
    finally:
        vars(mh_register)["now_ms"] = real_now


def _test_missing_call(rec: Record) -> None:
    class _Grab(logging.Handler):
        def __init__(self) -> None:
            super().__init__(logging.DEBUG)
            self.records: list[logging.LogRecord] = []

        def emit(self, record: logging.LogRecord) -> None:
            self.records.append(record)

    grab = _Grab()
    logger = logging.getLogger("mcapp.mh_register")
    old = logger.level
    logger.addHandler(grab)
    logger.setLevel(logging.DEBUG)
    try:
        out = _mh(_with(FULL, CALL=_DROP))
        blank = _mh(_with(FULL, CALL="  "))
    finally:
        logger.removeHandler(grab)
        logger.setLevel(old)
    rec("missing CALL -> frame dropped (None)", out is None and blank is None)
    rec(
        "missing CALL -> DEBUG line only",
        bool(grab.records) and all(r.levelno == logging.DEBUG for r in grab.records),
    )


def _test_dispatch_and_hey(rec: Record) -> None:
    rec(
        "dispatcher routes TYP MH through the transform",
        (ble_protocol.dispatcher(copy.deepcopy(FULL)) or {}).get("src") == "OE1ABC-12",
    )
    rec(
        "dispatcher drops an MH without CALL",
        ble_protocol.dispatcher(_with(FULL, CALL=_DROP)) is None,
    )

    class _Grab(logging.Handler):
        def __init__(self) -> None:
            super().__init__(logging.DEBUG)
            self.levels: list[int] = []

        def emit(self, record: logging.LogRecord) -> None:
            self.levels.append(record.levelno)

    grab = _Grab()
    logger = logging.getLogger("mcapp.ble_protocol")
    old = logger.level
    logger.addHandler(grab)
    logger.setLevel(logging.DEBUG)
    try:
        # prefix '@' + 0x40 payload type = HEY ("@@"): 1 byte '@', payload type, msg_id(4), hop...
        frame = b"@@" + bytes([0x00]) * 12 + b"DK5EN-1>*:hey"
        result = ble_protocol.decode_binary_message(frame)
        hey_levels = list(grab.levels)
        alien = ble_protocol.decode_binary_message(b"@Z" + bytes(12) + b"x")
    finally:
        logger.removeHandler(grab)
        logger.setLevel(old)
    rec("HEY frame (@@) decodes to None", result is None)
    rec("HEY frame logs nothing above DEBUG", bool(hey_levels) and max(hey_levels) == logging.DEBUG)
    rec("an unknown prefix still warns", alien is None and logging.WARNING in grab.levels)


def _remote_transform(frame: dict[str, Any], arrival: int) -> dict[str, Any] | None:
    """Run a frame through the real `BLEClientRemote._transform_notification`
    (dispatcher + `_finalize_transformed_output`), as a live notification does."""
    client = BLEClientRemote("http://127.0.0.1:9", message_router=None)
    return client._transform_notification(
        {"format": "json", "parsed": copy.deepcopy(frame), "timestamp": arrival}
    )


def _test_remote_path_timestamp(rec: Record) -> None:
    """Regression: `_finalize_transformed_output` used to overwrite the AGE-based
    time with ble_service's arrival for every frame without a node-clock trailer,
    so the node's 12 h replay stamped every station with the reconnect second."""
    arrival = FIXED_NOW
    out = _remote_transform(_with(FULL, AGE=5), arrival) or {}
    rec(
        "remote path: AGE=5 -> timestamp == notification arrival - 5 min",
        out.get("timestamp") == arrival - 5 * MIN_MS,
    )
    rec(
        "remote path: node_timestamp follows the same AGE time",
        out.get("node_timestamp") == arrival - 5 * MIN_MS,
    )
    replay = _remote_transform(_with(FULL, AGE=700), arrival) or {}
    rec(
        "remote path: replayed AGE=700 keeps its own time",
        replay.get("timestamp") == arrival - 700 * MIN_MS,
    )
    with _tz("UTC"):
        dated = _remote_transform(_with(FULL, AGE=_DROP), arrival) or {}
    rec("remote path: no AGE -> arrival survives finalize", dated.get("timestamp") == arrival)
    zero = _remote_transform(_with(FULL, AGE=_DROP, DATE="0000-00-00", TIME="00:00:00"), arrival)
    rec(
        "remote path: no AGE + zeroed DATE/TIME -> notification arrival",
        (zero or {}).get("timestamp") == arrival,
    )
    chat = _remote_transform(_with(FULL, AGE=5, DATE=_DROP, TIME=_DROP), arrival) or {}
    rec("remote path: src_type stays ble (not ble_remote)", chat.get("src_type") == "ble")


def _test_remote_path_missing_call_quiet(rec: Record) -> None:
    """An MH without CALL is dropped at DEBUG, not as an undecodable WARNING."""
    levels: list[int] = []

    class _Grab(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            levels.append(record.levelno)

    grab = _Grab(logging.DEBUG)
    names = ("mcapp.ble_client_remote", "mcapp.ble_undecodable", "mcapp.mh_register")
    saved = [(n, logging.getLogger(n).level) for n in names]
    for name in names:
        logging.getLogger(name).addHandler(grab)
        logging.getLogger(name).setLevel(logging.DEBUG)
    before = sum(undecodable_notification_counts.values())
    try:
        out = _remote_transform(_with(FULL, CALL=_DROP), FIXED_NOW)
        hey = b"@@" + bytes(12) + b"DK5EN-1>*:hey"
        hey_out = BLEClientRemote(
            "http://127.0.0.1:9", message_router=None
        )._transform_notification(
            {"format": "binary", "raw_base64": base64.b64encode(hey).decode(), "timestamp": 1}
        )
    finally:
        for name, level in saved:
            logging.getLogger(name).removeHandler(grab)
            logging.getLogger(name).setLevel(level)
    rec("remote path: MH without CALL -> None", out is None)
    rec(
        "remote path: MH without CALL logs nothing above DEBUG",
        bool(levels) and max(levels) == logging.DEBUG,
    )
    rec(
        "remote path: a HEY frame is dropped quietly, not counted as undecodable",
        hey_out is None and sum(undecodable_notification_counts.values()) == before,
    )


async def run_mh_register_tests() -> bool:
    """Run the MH register suite; True when every check passed."""
    if has_console:
        print("\n🧪 Testing MH register transform (firmware 4.41a):")
        print("=" * 55)
    results: list[tuple[str, bool]] = []

    def _record(label: str, ok: bool) -> None:
        results.append((label, ok))
        if has_console:
            print(f"{'✅ PASS' if ok else '❌ FAIL'} | {label}")

    await asyncio.sleep(0)
    for step in (
        _test_full_frame,
        _test_trimmed_frame,
        _test_gw,
        _test_timestamp,
        _test_missing_call,
        _test_dispatch_and_hey,
        _test_remote_path_timestamp,
        _test_remote_path_missing_call_quiet,
    ):
        try:
            step(_record)
        except Exception as exc:
            _record(f"{step.__name__} raised {type(exc).__name__}: {exc}", False)
    passed = sum(1 for _, ok in results if ok)
    if has_console:
        print(f"\n🧪 MH register Summary: {passed}/{len(results)} tests passed")
        print("=" * 55)
    return passed == len(results)

"""Ingest of the 4.41a MH register: `GW` on CALL, replayed readings, thin frames.

Firmware 4.41a replays the node's 12 h heard list on every connect, so an MH
frame can carry an observation hours older than a row already stored, and a
frame may lack the detail slot (no RSSI/SNR). Decision D1: `GW=1` marks CALL (the
frame's `src`) a gateway; `GW=0`/absent never clears a stored `1`.

Drives the real `store_message` against a temp SQLite DB. All timestamps are
milliseconds.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from ..sqlite_storage import create_sqlite_storage
from .constants import MHEARD_THROTTLE_MS

_T0 = 1_780_000_000_000
_HOUR = 3_600_000


def _mh(src: str, ts: int, **kw: Any) -> dict[str, Any]:
    """An MH frame as `transform_mh` emits it (`gw` already coerced: 1 or None)."""
    msg: dict[str, Any] = {
        "msg_id": None,
        "dst": "*",
        "msg": "",
        "type": "pos",
        "src_type": "ble",
        "src": src,
        "timestamp": ts,
        "rssi": -90,
        "snr": 3.0,
        "gw": None,
    }
    msg.update(kw)
    return msg


async def _case_replay_history(storage: Any, put: Any) -> tuple[str, bool]:
    """The connect-time list replays receptions already ingested live.

    AGE is whole minutes, so the replay is stamped up to 60 s AFTER the live copy
    and passes the signal_ts guard; it must add no signal_log row and no bucket
    sample (a sample in an old bucket re-flushes it with one value). A new live
    reading (AGE 0) still counts.
    """

    async def history(call: str) -> tuple[int, int]:
        rows = await storage._query(
            "SELECT COUNT(*) AS n FROM signal_log WHERE callsign = ?", (call,)
        )
        acc = storage._bucket_accumulators
        samples = sum(len(v["rssi"]) for k, v in acc.items() if k[0] == call)
        return int(rows[0]["n"]), samples

    await put(_mh("OE7LIVE-1", _T0, rssi=-88, mh_age=0))
    await put(_mh("OE7LIVE-1", _T0 + 30_000, rssi=-88, mh_age=1))
    await put(_mh("OE7LIVE-1", _T0 - 3 * _HOUR, rssi=-99, mh_age=180))
    replayed = await history("OE7LIVE-1")
    await put(_mh("OE7LIVE-1", _T0 + 45_000, rssi=-86, mh_age=0))
    return (
        "replayed MH reception adds no signal_log row or bucket sample; a live one counts",
        replayed == (1, 1) and await history("OE7LIVE-1") == (2, 2),
    )


async def _case_older_reading_age_zero(storage: Any, put: Any) -> tuple[str, bool]:
    """An older reading with AGE 0 is still a replay: only the `ts < stored`
    branch of `_is_mh_replay` catches it (the AGE branch needs AGE > 0)."""
    await put(_mh("OE7OLD-1", _T0, rssi=-80, mh_age=0))
    await put(_mh("OE7OLD-1", _T0 - 10 * 60_000, rssi=-95, mh_age=0))
    rows = await storage._query(
        "SELECT COUNT(*) AS n FROM signal_log WHERE callsign = ?", ("OE7OLD-1",)
    )
    return (
        "an older MH reading with AGE 0 adds no second signal_log row",
        int(rows[0]["n"]) == 1,
    )


async def run_mh_ingest_tests() -> bool:
    """True iff every case passes."""
    results: list[tuple[str, bool]] = []
    with tempfile.TemporaryDirectory() as tmp_dir:
        storage = await create_sqlite_storage(Path(tmp_dir) / "mh_ingest_test.db")
        try:

            async def put(msg: dict[str, Any]) -> None:
                await storage.store_message(msg, json.dumps(msg))

            async def station(call: str) -> dict[str, Any]:
                rows = await storage._query(
                    "SELECT * FROM station_positions WHERE callsign = ?", (call,)
                )
                return rows[0] if rows else {}

            async def mrow(call: str) -> dict[str, Any]:
                rows = await storage._query(
                    "SELECT * FROM messages WHERE src = ? AND src_type = 'ble'"
                    " ORDER BY id DESC LIMIT 1",
                    (call,),
                )
                return rows[0] if rows else {}

            # 1. GW=1 reaches CALL's row; GW=0 (None) and absent never clear it.
            await put(_mh("OE1GW-1", _T0, gw=1))
            await put(_mh("OE1PLAIN-1", _T0))
            results.append(
                (
                    "GW=1 stored on CALL's station row; a non-gateway is never marked 1",
                    (await station("OE1GW-1")).get("gw") == 1
                    and (await station("OE1PLAIN-1")).get("gw") in (None, 0),
                )
            )
            later = _T0 + 10 * MHEARD_THROTTLE_MS
            await put(_mh("OE1GW-1", later, gw=None))
            absent = _mh("OE1GW-1", later + 10 * MHEARD_THROTTLE_MS)
            absent.pop("gw")
            await put(absent)
            results.append(
                (
                    "a later GW=0 (None) and a frame without GW keep the stored 1",
                    (await station("OE1GW-1")).get("gw") == 1,
                )
            )

            # 2. GW on a THROTTLED frame and on a frame without the detail slot.
            await put(_mh("OE2THR-1", _T0))
            await put(_mh("OE2THR-1", _T0 + 1000, gw=1))
            results.append(
                (
                    "GW=1 on a throttled frame is stored (before _store_mheard's early return)",
                    (await station("OE2THR-1")).get("gw") == 1,
                )
            )
            await put(_mh("OE2THIN-1", _T0, rssi=None, snr=None, gw=1))
            results.append(
                (
                    "GW=1 on a frame without RSSI/SNR (no detail slot) is stored",
                    (await station("OE2THIN-1")).get("gw") == 1,
                )
            )

            # 3. SRC (inert) keeps liveness only: gw describes CALL, never SRC.
            await put(_mh("OE3CALL-1", _T0, gw=1, mh_origin="DL3SRC-1"))
            src_row = await station("DL3SRC-1")
            results.append(
                (
                    "gw never lands on the originator's row; CALL carries it",
                    bool(src_row)
                    and src_row.get("gw") != 1
                    and (await station("OE3CALL-1")).get("gw") == 1,
                )
            )

            # 4. A replayed older reading must not overwrite a fresher one.
            await put(_mh("OE4REP-1", _T0 + 5 * _HOUR, rssi=-80, snr=6.0))
            await put(_mh("OE4REP-1", _T0 + 2 * _HOUR, rssi=-120, snr=-9.0))
            rep = await station("OE4REP-1")
            results.append(
                (
                    "older replayed reading keeps rssi/snr/signal_ts of the fresher one",
                    rep.get("rssi") == -80
                    and rep.get("snr") == 6.0
                    and rep.get("signal_ts") == _T0 + 5 * _HOUR
                    and rep.get("last_seen") == _T0 + 5 * _HOUR,
                )
            )

            # 5. The MHeard throttle never moves a row's timestamp backwards.
            await put(_mh("OE5THR-1", _T0, rssi=-70))
            await put(_mh("OE5THR-1", _T0 - 5000, rssi=-125))
            row5 = await mrow("OE5THR-1")
            results.append(
                (
                    "throttle UPDATE with an older timestamp keeps the newer timestamp",
                    row5.get("timestamp") == _T0,
                )
            )

            # 6. A thin frame (no RSSI) must not null a stored messages.rssi.
            await put(_mh("OE6THIN-1", _T0, rssi=-77, snr=2.0))
            await put(_mh("OE6THIN-1", _T0 + 1000, rssi=None, snr=None))
            row6 = await mrow("OE6THIN-1")
            results.append(
                (
                    "frame without RSSI/SNR keeps the stored messages.rssi/snr",
                    row6.get("rssi") == -77 and row6.get("snr") == 2.0,
                )
            )

            results.append(await _case_replay_history(storage, put))
            results.append(await _case_older_reading_age_zero(storage, put))
        finally:
            await storage.close()

    for label, ok in results:
        print(f"    {'✅ PASS' if ok else '❌ FAIL'} | {label}")
    all_ok = all(ok for _, ok in results)
    print(f"    mh_ingest: {'PASS' if all_ok else 'FAIL'}")
    return all_ok

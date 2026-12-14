"""Regression suite: a relayed frame's rssi/snr belong to the LAST HOP only (schema v48).

Covers the four ingest/migration claims: a relayed chat frame writes signal_log and the
station_positions signal columns for the last hop and creates no originator row; a relayed
pos keeps its coordinates on the originator and moves only the signal; a direct frame is
unchanged; migration 48 repairs a seeded v47 DB (moves the signal_log row, clears the
misattributed signal, deletes the emptied originator row, keeps one that has coordinates).

Ephemeral tempfile SQLite DB per run. All timestamps are milliseconds.
"""

import asyncio
import json
import sqlite3
import tempfile
from pathlib import Path
from typing import Any

from ..logging_setup import get_logger
from ..sqlite_storage import create_sqlite_storage
from ..util import now_ms
from .constants import LATEST_SCHEMA_VERSION, db_write
from .signal_attribution import migrate_relayed_signal

logger = get_logger(__name__)

_TS = 1_770_200_000_000


async def _row(storage: Any, call: str) -> dict[str, Any] | None:
    rows = await storage._query("SELECT * FROM station_positions WHERE callsign = ?", (call,))
    return rows[0] if rows else None


async def _log(storage: Any, call: str) -> int:
    rows = await storage._query("SELECT COUNT(*) AS c FROM signal_log WHERE callsign = ?", (call,))
    return int(rows[0]["c"])


async def _ingest_cases(results: list[tuple[str, bool]]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        storage = await create_sqlite_storage(Path(tmp) / "relayed_signal.db")
        try:
            msg = {
                "msg_id": "RELSIG01",
                "src": "OE5XBC-12,DH6MAV-12,DL2JA-2",
                "via": "DH6MAV-12,DL2JA-2",
                "dst": "*",
                "msg": "hello",
                "type": "msg",
                "src_type": "lora",
                "timestamp": _TS,
                "rssi": -103,
                "snr": 4,
                "hw_id": 43,
            }
            await storage.store_message(msg, json.dumps(msg))
            hop = await _row(storage, "DL2JA-2")
            results.append(
                (
                    "relayed msg: last hop has signal_log row and station_positions signal",
                    await _log(storage, "DL2JA-2") == 1
                    and hop is not None
                    and hop["rssi"] == -103
                    and hop["snr"] == 4
                    and hop["hw_id"] is None,
                )
            )
            results.append(
                (
                    "relayed msg: originator gets no signal_log row and NO station_positions row",
                    await _log(storage, "OE5XBC-12") == 0
                    and await _row(storage, "OE5XBC-12") is None,
                )
            )

            pos = {
                "msg_id": "RELSIG02",
                "src": "DL5RAS-1,DK2WV-3",
                "via": "DK2WV-3",
                "dst": "*",
                "msg": "",
                "type": "pos",
                "src_type": "lora",
                "timestamp": _TS + 1000,
                "rssi": -110,
                "snr": 2,
                "lat": 48.1,
                "lon": 11.5,
                "lat_dir": "N",
                "lon_dir": "E",
            }
            await storage.store_message(pos, json.dumps(pos))
            origin = await _row(storage, "DL5RAS-1")
            via = await _row(storage, "DK2WV-3")
            results.append(
                (
                    "relayed pos: originator keeps coordinates, carries no signal",
                    origin is not None
                    and origin["lat"] is not None
                    and origin["rssi"] is None
                    and origin["signal_ts"] is None
                    and await _log(storage, "DL5RAS-1") == 0,
                )
            )
            results.append(
                (
                    "relayed pos: last hop carries the signal and no coordinates",
                    via is not None
                    and via["rssi"] == -110
                    and via["signal_via"] == "DK2WV-3"
                    and via["lat"] is None
                    and await _log(storage, "DK2WV-3") == 1,
                )
            )

            direct = {
                "msg_id": "RELSIG03",
                "src": "DB0ED-99",
                "dst": "*",
                "msg": "x",
                "type": "msg",
                "src_type": "lora",
                "timestamp": _TS + 2000,
                "rssi": -90,
                "snr": 5,
            }
            await storage.store_message(direct, json.dumps(direct))
            drow = await _row(storage, "DB0ED-99")
            results.append(
                (
                    "direct msg: signal stays on the sender",
                    drow is not None
                    and drow["rssi"] == -90
                    and drow["signal_via"] == "DB0ED-99"
                    and await _log(storage, "DB0ED-99") == 1,
                )
            )
        finally:
            await storage.close()


async def _migration_case(results: list[tuple[str, bool]]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "relayed_signal_v48.db"
        storage = await create_sqlite_storage(db_path)
        await storage.close()

        def _seed() -> None:
            with db_write(db_path) as conn:
                conn.execute(
                    "INSERT INTO messages (msg_id, src, dst, msg, type, timestamp, rssi, snr,"
                    " src_type, via) VALUES ('M1', 'OE5XBC-12,DH6MAV-12,DL2JA-2', '*', 'hi',"
                    " 'msg', ?, -103, 4, 'lora', 'DH6MAV-12,DL2JA-2')",
                    (_TS,),
                )
                for call, ts in (("OE5XBC-12", _TS), ("OE5XBC-12", _TS + 5), ("DB0ED-99", _TS)):
                    conn.execute(
                        "INSERT INTO signal_log (callsign, timestamp, rssi, snr, source)"
                        " VALUES (?, ?, -103, 4, 'lora')",
                        (call, ts),
                    )
                conn.execute(
                    "INSERT INTO station_positions (callsign, rssi, snr, signal_ts, signal_via,"
                    " last_seen) VALUES ('OE5XBC-12', -103, 4, ?, 'DL2JA-2', ?)",
                    (_TS, _TS),
                )
                conn.execute(
                    "INSERT INTO station_positions (callsign, lat, lon, rssi, snr, signal_ts,"
                    " signal_via, last_seen) VALUES ('DL5RAS-1', 48.1, 11.5, -110, 2, ?,"
                    " 'DK2WV-3', ?)",
                    (_TS, _TS),
                )
                conn.execute(
                    "INSERT INTO station_positions (callsign, rssi, snr, signal_ts, signal_via,"
                    " last_seen) VALUES ('DB0ED-99', -90, 5, ?, 'DB0ED-99', ?)",
                    (_TS, _TS),
                )
                conn.execute("UPDATE schema_version SET version = 47")
                conn.commit()

        await asyncio.to_thread(_seed)
        storage = await create_sqlite_storage(db_path)
        try:
            ver = await storage._query("SELECT version FROM schema_version")
            moved = await storage._query(
                "SELECT callsign FROM signal_log WHERE timestamp = ? ORDER BY callsign", (_TS,)
            )
            keep = await _row(storage, "DL5RAS-1")
            direct = await _row(storage, "DB0ED-99")
            results.append(
                (
                    "v48: marker reaches HEAD",
                    ver[0]["version"] == LATEST_SCHEMA_VERSION >= 48,
                )
            )
            results.append(
                (
                    "v48: matched signal_log row moves to the last hop, unmatched stays",
                    [r["callsign"] for r in moved] == ["DB0ED-99", "DL2JA-2"]
                    and await _log(storage, "OE5XBC-12") == 1,
                )
            )
            results.append(
                (
                    "v48: emptied originator row deleted, row with coordinates kept and cleared",
                    await _row(storage, "OE5XBC-12") is None
                    and keep is not None
                    and keep["lat"] == 48.1
                    and keep["rssi"] is None
                    and keep["signal_via"] == "",
                )
            )
            results.append(
                (
                    "v48: a direct station's signal is untouched",
                    direct is not None and direct["rssi"] == -90,
                )
            )
        finally:
            await storage.close()


async def _relay_follow_up_cases(results: list[tuple[str, bool]]) -> None:
    """Own-echo gate on the last hop, last_seen bump, hardware on a relayed pos, backfill."""
    with tempfile.TemporaryDirectory() as tmp:
        storage = await create_sqlite_storage(Path(tmp) / "relayed_follow_up.db")
        try:
            storage.set_own_callsign("DK5EN-98")

            def _frame(mid: str, src: str, ts: int, **extra: Any) -> dict[str, Any]:
                via = ",".join(src.split(",")[1:])
                base = {
                    "msg_id": mid,
                    "src": src,
                    "via": via,
                    "dst": "*",
                    "msg": "x",
                    "type": "msg",
                    "src_type": "lora",
                    "timestamp": ts,
                    "rssi": -100,
                    "snr": 3,
                }
                base.update(extra)
                return base

            bucket_ms = 300_000
            # 1. Our own call is the LAST hop of someone else's frame: nothing of it is ours.
            m = _frame("RELSIG10", "OE5XBC-12,DK5EN-98", _TS)
            await storage.store_message(m, json.dumps(m))
            own_keys = [k for k in storage._bucket_accumulators if k[0] == "DK5EN-98"]
            results.append(
                (
                    "last hop is our own call: no signal_log, station row or bucket for it",
                    await _log(storage, "DK5EN-98") == 0
                    and await _row(storage, "DK5EN-98") is None
                    and await _row(storage, "OE5XBC-12") is None
                    and not own_keys,
                )
            )
            # 2. Our own frame relayed by DL2JA-2 is a genuine reading of DL2JA-2.
            m = _frame("RELSIG11", "DK5EN-98,DL2JA-2", _TS + 1000)
            await storage.store_message(m, json.dumps(m))
            hop = await _row(storage, "DL2JA-2")
            results.append(
                (
                    "own frame relayed by B: B's reading is written (log, row, bucket)",
                    await _log(storage, "DL2JA-2") == 1
                    and hop is not None
                    and hop["rssi"] == -100
                    and ("DL2JA-2", ((_TS + 1000) // bucket_ms) * bucket_ms)
                    in storage._bucket_accumulators
                    and await _row(storage, "DK5EN-98") is None
                    and await _log(storage, "DK5EN-98") == 0,
                )
            )

            # 3. A relayed chat bumps last_seen of an EXISTING originator row, creates none.
            seed = _frame(
                "RELSIG12", "DB0ED-99", _TS + 2000, type="pos", lat=48.1, lon=11.5, lat_dir="N"
            )
            seed.update(lon_dir="E", rssi=-80)
            await storage.store_message(seed, json.dumps(seed))
            m = _frame("RELSIG13", "DB0ED-99,DL2JA-2", _TS + 90_000)
            await storage.store_message(m, json.dumps(m))
            origin = await _row(storage, "DB0ED-99")
            results.append(
                (
                    "relayed chat: existing originator row's last_seen advances",
                    origin is not None and origin["last_seen"] == _TS + 90_000,
                )
            )

            # 4. A relayed pos creates the originator row AFTER the signal step: the
            #    frame's lora_mod/mesh (the originator's) must still land on it.
            m = _frame(
                "RELSIG14",
                "DL5RAS-7,DK2WV-3",
                _TS + 100_000,
                type="pos",
                lat=48.2,
                lon=11.6,
                lat_dir="N",
                lon_dir="E",
                lora_mod=3,
                mesh=1,
            )
            await storage.store_message(m, json.dumps(m))
            origin = await _row(storage, "DL5RAS-7")
            hop = await _row(storage, "DK2WV-3")
            results.append(
                (
                    "relayed pos: new originator row carries lora_mod/mesh, last hop does not",
                    origin is not None
                    and origin["lora_mod"] == 3
                    and origin["mesh"] == 1
                    and hop is not None
                    and hop["lora_mod"] is None
                    and hop["mesh"] is None,
                )
            )

            # 5. Backfill keys by the last hop, like live ingest.
            await storage._mutate(
                "INSERT INTO messages (msg_id, src, dst, msg, type, timestamp, rssi, snr,"
                " src_type, via) VALUES ('BF1', 'OE1BF-1,DH6BF-2', '*', 'b', 'msg', ?, -95, 4,"
                " 'lora', 'DH6BF-2')",
                (now_ms(),),
            )
            await storage.backfill_signal_log()
            results.append(
                (
                    "backfill: relayed row lands under the last hop, none for the originator",
                    await _log(storage, "DH6BF-2") == 1 and await _log(storage, "OE1BF-1") == 0,
                )
            )
        finally:
            await storage.close()


# One row per field the v48 DELETE must treat as data. Each is seeded with a foreign
# signal_via so step 2 clears the signal and step 3 considers the row.
_KEEP_FIELDS: dict[str, Any] = {
    "lat": 48.1,
    "lon": 11.5,
    "position_ts": _TS,
    "telemetry_ts": _TS,
    "alt": 500,
    "firmware": "4.35",
    "fw_sub": "a",
    "batt": 80,
    "aprs_symbol": "#",
    "aprs_symbol_group": "/",
    "via_paths": '[{"path": "X", "last_seen": 1}]',
    "via_shortest": "X",
    "lat_dir": "N",
    "lon_dir": "E",
    "gw": 1,
    "temp1": 20.5,
    "temp2": 19.5,
    "hum": 40.0,
    "hum2": 41.0,
    "qfe": 950.0,
    "qnh": 1013.0,
    "gas": 7,
    "co2": 400,
    "extras": '{"a": 1}',
}
# Rows that hold nothing after step 2: all of these must go.
_EMPTY_ROWS: dict[str, dict[str, Any]] = {
    "EMPTY-1": {},
    "EMPTY-2": {"via_paths": "[]", "gw": 0},
    "EMPTY-3": {"via_paths": ""},
    "EMPTY-4": {"via_paths": None, "gw": None, "extras": ""},
    # Hardware written by relayed chat frames alone keeps no coordinate-less row.
    "EMPTY-HW": {"hw_id": 43, "lora_mod": 3, "mesh": 1},
}


def _seed_guard_db(db_path: Path) -> None:
    with db_write(db_path) as conn:
        for col, val in _KEEP_FIELDS.items():
            conn.execute(
                f"INSERT INTO station_positions (callsign, rssi, snr, signal_ts, signal_via,"  # noqa: S608
                f" last_seen, {col}) VALUES (?, -103, 4, ?, 'DL2JA-2', ?, ?)",
                (f"KEEP-{col}", _TS, _TS, val),
            )
        for call, fields in _EMPTY_ROWS.items():
            conn.execute(
                "INSERT INTO station_positions (callsign, rssi, snr, signal_ts, signal_via,"
                " last_seen) VALUES (?, -103, 4, ?, 'DL2JA-2', ?)",
                (call, _TS, _TS),
            )
            for col, val in fields.items():
                conn.execute(
                    f"UPDATE station_positions SET {col} = ? WHERE callsign = ?",  # noqa: S608
                    (val, call),
                )
        # A BLE MHeard heard row: no data columns at all, but the station was heard on BLE.
        conn.execute(
            "INSERT INTO station_positions (callsign, rssi, snr, signal_ts, signal_via,"
            " last_seen) VALUES ('HEARD-BLE', -103, 4, ?, 'DL2JA-2', ?)",
            (_TS, _TS),
        )
        conn.execute(
            "INSERT INTO messages (msg_id, src, dst, msg, type, timestamp, rssi, snr, src_type)"
            " VALUES (NULL, 'HEARD-BLE', '*', '', 'pos', ?, -90, 3, 'ble')",
            (_TS,),
        )
        conn.execute(
            "INSERT INTO station_positions (callsign, rssi, snr, signal_ts, signal_via,"
            " last_seen) VALUES ('HEARD-LOG', -103, 4, ?, 'DL2JA-2', ?)",
            (_TS, _TS),
        )
        conn.execute(
            "INSERT INTO signal_log (callsign, timestamp, rssi, snr, source)"
            " VALUES ('HEARD-LOG', ?, -90, 3, 'mheard')",
            (_TS,),
        )
        # signal_log: same originator + timestamp, two readings; only the matching one moves.
        conn.execute(
            "INSERT INTO messages (msg_id, src, dst, msg, type, timestamp, rssi, snr,"
            " src_type, via) VALUES ('G1', 'OE5XBC-12,DL2JA-2', '*', 'hi', 'msg', ?, -103, 4,"
            " 'lora', 'DL2JA-2')",
            (_TS,),
        )
        for rssi in (-103, -80):
            conn.execute(
                "INSERT INTO signal_log (callsign, timestamp, rssi, snr, source)"
                " VALUES ('OE5XBC-12', ?, ?, 4, 'lora')",
                (_TS, rssi),
            )
        conn.execute("UPDATE schema_version SET version = 47")
        conn.commit()


def _dump(db_path: Path) -> list[Any]:
    conn = sqlite3.connect(db_path)
    try:
        return [
            conn.execute("SELECT * FROM station_positions ORDER BY callsign").fetchall(),
            conn.execute("SELECT * FROM signal_log ORDER BY id").fetchall(),
        ]
    finally:
        conn.close()


async def _migration_guard_cases(results: list[tuple[str, bool]]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "relayed_signal_guard.db"
        storage = await create_sqlite_storage(db_path)
        await storage.close()
        await asyncio.to_thread(_seed_guard_db, db_path)
        storage = await create_sqlite_storage(db_path)
        try:
            lost = [col for col in _KEEP_FIELDS if await _row(storage, f"KEEP-{col}") is None]
            results.append(("v48: no row holding any data field is deleted", not lost))
            if lost:
                logger.error("v48 deleted rows with data in: %s", lost)
            kept_rows = [await _row(storage, f"KEEP-{col}") for col in _KEEP_FIELDS]
            kept_cleared = all(
                r is not None and r["rssi"] is None and r["signal_via"] == "" for r in kept_rows
            )
            results.append(("v48: kept rows still lose the misattributed signal", kept_cleared))
            gone = [c for c in _EMPTY_ROWS if await _row(storage, c) is not None]
            results.append(("v48: rows left with no data at all are deleted", not gone))
            results.append(
                (
                    "v48: BLE MHeard heard rows (messages ble pos / signal_log mheard) are kept",
                    await _row(storage, "HEARD-BLE") is not None
                    and await _row(storage, "HEARD-LOG") is not None,
                )
            )
            rows = await storage._query(
                "SELECT callsign, rssi FROM signal_log WHERE timestamp = ?"
                " AND callsign IN ('OE5XBC-12', 'DL2JA-2') ORDER BY callsign, rssi",
                (_TS,),
            )
            results.append(
                (
                    "v48: same originator + timestamp, other rssi: only the exact reading moves",
                    [(r["callsign"], r["rssi"]) for r in rows]
                    == [("DL2JA-2", -103), ("OE5XBC-12", -80)],
                )
            )
        finally:
            await storage.close()

        before = await asyncio.to_thread(_dump, db_path)

        def _again() -> tuple[int, int, int]:
            with db_write(db_path) as conn:
                out = migrate_relayed_signal(conn)
                conn.commit()
                return out

        again = await asyncio.to_thread(_again)
        results.append(
            (
                "v48: a second run returns (0, 0, 0) and changes nothing",
                again == (0, 0, 0) and await asyncio.to_thread(_dump, db_path) == before,
            )
        )


async def run_relayed_signal_tests() -> bool:
    results: list[tuple[str, bool]] = []
    await _ingest_cases(results)
    await _migration_case(results)
    await _migration_guard_cases(results)
    await _relay_follow_up_cases(results)
    for label, ok in results:
        print(f"    {'✅ PASS' if ok else '❌ FAIL'} | {label}")
    all_ok = all(ok for _, ok in results)
    print(f"    relayed_signal: {'PASS' if all_ok else 'FAIL'}")
    return all_ok

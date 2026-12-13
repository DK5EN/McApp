"""Attribution of a relayed frame's signal measurement (schema v48).

A relayed Extern-UDP frame (`src = "ORIGIN,RELAY1,...,LASTHOP"`) carries
rssi/snr measured on the LAST HOP's transmission, so the measurement belongs to
the last hop only: its `signal_log` row and its `station_positions` signal
columns. The originator gets neither, and no `station_positions` row is ever
created for it by a chat frame. The frame's hw_id/lora_mod/mesh describe the
ORIGINATOR's hardware: they must not land on the last hop's row, and reach the
originator's row only when that row already exists.
"""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING, Any

from ..util import now_ms

if TYPE_CHECKING:
    from .ingest import IngestMixin

_HARDWARE_KEYS = ("hw_id", "lora_mod", "mesh")


def last_hop_of(src: str | None, via: str | None) -> tuple[str, str]:
    """Return (originator, last hop) of a frame; the last hop is the originator when direct.

    The one rule for whose transmission delivered a frame's rssi/snr, shared by live ingest's
    caller, the signal_log backfill and migration 48: `via` (else the tail of `src`) names the
    relay path and its last element is the station that transmitted last.
    """
    parts = [p.strip() for p in (src or "").split(",")]
    origin = parts[0]
    msg_via = (via or "").strip() or ",".join(parts[1:])
    last_hop = msg_via.rsplit(",", maxsplit=1)[-1].strip() if msg_via else origin
    return origin, last_hop or origin


async def record_signal(  # noqa: PLR0913 - keyword-only args mirror _ingest_signal's locals
    storage: IngestMixin,
    callsign: str,
    signal_via: str,
    message: dict[str, Any],
    *,
    timestamp: int,
    rssi: int,
    snr: int,
    source: str,
) -> None:
    """Write one validated reading: signal_log, signal_buckets and the station row of `signal_via`.

    Own echo: when OUR OWN call is the last hop (`signal_via`), the frame is someone else's
    that we heard from ourselves, or our own direct reception: the rssi/snr describe no link
    to a station and there is no "reading" of ourselves to record. Nothing is written, and
    the bucket accumulation is skipped too so the chart agrees with signal_log. A frame WE
    originated that a relay (DL2JA-2) repeated back is a genuine reading of that relay and
    is written under it. (History: station_positions for DK5EN-98 once carried
    rssi=-118/snr=-8/signal_via='DL2JA-2', a measurement of DL2JA-2 shown on our own
    station.) Exact match only, case-insensitive, NOT base-callsign: DK5EN-1/-2/-90 are
    separate real nodes of the same operator. An empty `_own_callsign` (not yet wired) gates
    nothing.
    """
    if storage._own_callsign and signal_via.strip().upper() == storage._own_callsign:  # noqa: SLF001
        return
    await storage._mutate(  # noqa: SLF001 - storage-internal helper
        "INSERT INTO signal_log (callsign, timestamp, rssi, snr, source) VALUES (?, ?, ?, ?, ?)",
        (signal_via, timestamp, rssi, snr, source),
    )
    # Bucket keyed by signal_via, the same key as the signal_log row above.
    completed = storage._accumulate_signal(signal_via, timestamp, rssi, snr)  # noqa: SLF001
    await storage._flush_completed_buckets(completed)  # noqa: SLF001
    await write_signal_position(storage, callsign, signal_via, message)


async def write_signal_position(
    storage: IngestMixin, callsign: str, signal_via: str, message: dict[str, Any]
) -> None:
    """Write the signal columns to the last hop's row (the originator's when direct)."""
    relayed = signal_via.upper() != callsign.upper()
    data = message
    if relayed:
        data = {k: v for k, v in message.items() if k not in _HARDWARE_KEYS}
    await storage._upsert_station_position(  # noqa: SLF001 - storage-internal helper
        signal_via, data, "signal", signal_via=signal_via
    )
    if relayed:
        await _update_originator_hardware(storage, callsign, message)


async def fold_position_hardware(
    storage: IngestMixin, callsign: str, signal_via: str, message: dict[str, Any]
) -> None:
    """Re-run the originator hardware fold after a relayed pos created its row.

    The signal step runs before `_store_position`, so for a first-seen originator the row did
    not exist yet and lora_mod/mesh (which the position upsert does not write) were lost.
    """
    if signal_via != callsign:
        await _update_originator_hardware(storage, callsign, message)


async def _update_originator_hardware(
    storage: IngestMixin, callsign: str, message: dict[str, Any]
) -> None:
    """Fold a relayed frame into an EXISTING originator row, never create one.

    Hardware fields describe the originator. `last_seen` advances too, so a station that
    only chats through relays (and so gets no signal write of its own) is not pruned.
    """
    ts = message.get("timestamp")
    if ts is None:
        ts = now_ms()
    await storage._mutate(  # noqa: SLF001 - storage-internal helper
        "UPDATE station_positions SET hw_id = COALESCE(?, hw_id),"
        " lora_mod = COALESCE(?, lora_mod), mesh = COALESCE(?, mesh),"
        " last_seen = MAX(COALESCE(last_seen, 0), ?) WHERE callsign = ?",
        (*(message.get(k) for k in _HARDWARE_KEYS), ts, callsign),
    )


# Step 3 of the migration: a row may go only when it holds no data at all. When in doubt it
# stays. `signal_ts` is always NULL here (step 2 cleared it on every candidate); it stays as
# the explicit statement of the rule. The two NOT EXISTS clauses keep stations heard over BLE
# MHeard (their signal_via is their own call, but an old relayed write can have left a foreign
# one on the same row).
_DELETE_EMPTY = (
    "DELETE FROM station_positions WHERE callsign = ?"
    " AND lat IS NULL AND lon IS NULL AND position_ts IS NULL AND telemetry_ts IS NULL"
    " AND signal_ts IS NULL AND alt IS NULL AND COALESCE(firmware, '') = ''"
    " AND COALESCE(fw_sub, '') = '' AND batt IS NULL AND COALESCE(aprs_symbol, '') = ''"
    " AND COALESCE(aprs_symbol_group, '') = '' AND COALESCE(lat_dir, '') = ''"
    " AND COALESCE(lon_dir, '') = '' AND COALESCE(via_shortest, '') = ''"
    " AND COALESCE(via_paths, '') IN ('', '[]') AND COALESCE(gw, 0) != 1"
    " AND temp1 IS NULL AND temp2 IS NULL AND hum IS NULL AND hum2 IS NULL"
    " AND qfe IS NULL AND qnh IS NULL AND gas IS NULL AND co2 IS NULL"
    " AND COALESCE(extras, '') = ''"
    " AND NOT EXISTS (SELECT 1 FROM signal_log WHERE callsign = ? AND source = 'mheard')"
    " AND NOT EXISTS (SELECT 1 FROM messages WHERE src = ? AND src_type = 'ble'"
    " AND type = 'pos' AND msg_id IS NULL)"
)


def migrate_relayed_signal(conn: sqlite3.Connection) -> tuple[int, int, int]:
    """Schema v48: move a relayed frame's signal from the originator to the last hop.

    Returns (signal_log rows moved, station_positions signal sets cleared, empty rows deleted).
    Idempotent: a second run finds nothing to move, clear or delete.

    1. `signal_log` rows written under the originator by a relayed lora frame get the last
       hop's callsign. The match is exact: same originator, same timestamp (store_message
       hands `_ingest_signal` the very timestamp it stores in `messages`), source 'lora',
       same rssi. A row with no match (e.g. a duplicate-enrich ingest) is left alone.
    2. `station_positions` signal columns whose `signal_via` is another station are cleared.
    3. Of those rows, the ones left holding no data at all go (`_DELETE_EMPTY`: no position,
       telemetry, firmware, symbol, via path, gateway flag or BLE MHeard history). Hardware
       fields alone (hw_id, lora_mod, mesh) keep nothing: a relayed chat frame wrote them.
       `mheard_sidebar` is an operator preference list (order/hidden), not derived data.

    Accepted gaps: a frame whose BLE copy won the duplicate race (different src_type or
    timestamp than the lora `messages` row) and a frame ingest filtered (a relayed `{CET}`)
    have no exactly matching `messages` row, so their signal_log row stays under the
    originator.
    """
    moved = 0
    cols = {r[1] for r in conn.execute("PRAGMA table_info(messages)")}
    via_col = "via" if "via" in cols else "NULL"
    rows = conn.execute(
        f"SELECT src, {via_col}, timestamp, rssi FROM messages"  # noqa: S608 - literal column name
        " WHERE src_type = 'lora' AND type IN ('msg', 'pos') AND rssi IS NOT NULL"
    ).fetchall()
    for src, via, ts, rssi in rows:
        origin, last_hop = last_hop_of(src, via)
        if not origin or last_hop == origin:
            continue
        cur = conn.execute(
            "UPDATE signal_log SET callsign = ? WHERE callsign = ? AND timestamp = ?"
            " AND source = 'lora' AND rssi = ?",
            (last_hop, origin, ts, rssi),
        )
        moved += cur.rowcount

    foreign = "signal_via IS NOT NULL AND signal_via != '' AND signal_via != callsign"
    affected = [
        r[0]
        for r in conn.execute(f"SELECT callsign FROM station_positions WHERE {foreign}")  # noqa: S608 - literal predicate
    ]
    conn.execute(
        "UPDATE station_positions SET rssi = NULL, snr = NULL, signal_ts = NULL,"  # noqa: S608 - literal predicate
        f" signal_via = '' WHERE {foreign}"
    )
    deleted = 0
    for call in affected:
        cur = conn.execute(_DELETE_EMPTY, (call, call, call))
        deleted += cur.rowcount
    return moved, len(affected), deleted

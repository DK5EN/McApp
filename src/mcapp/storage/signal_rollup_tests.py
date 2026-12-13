"""Regression suite for P-05 / P-19: prune_messages rolls up signal buckets itself.

  1. `prune_messages` ALONE (the startup path) keeps nine-day-old 5-minute
     history as hourly rows instead of deleting it unrolled.
  2. With a short `prune_hours_pos` no 5-minute bucket younger than the
     rollup cutoff is deleted.
  3. The rollup cutoff is hour-floored, so a partial hour is never rolled up
     (INSERT OR REPLACE would overwrite it with an incomplete sum).

Ephemeral tempfile SQLite DB; all timestamps are milliseconds.
"""

import tempfile
from pathlib import Path
from typing import Any

from ..logging_setup import get_logger
from ..sqlite_storage import create_sqlite_storage
from ..util import now_ms
from .constants import BUCKET_SECONDS, EIGHT_DAYS_MS, HOURLY_BUCKET_MS

logger = get_logger(__name__)

_FIVE_MIN_MS = BUCKET_SECONDS * 1000


async def run_signal_rollup_tests() -> bool:
    results: list[tuple[str, bool]] = []
    with tempfile.TemporaryDirectory() as tmp_dir:
        storage = await create_sqlite_storage(Path(tmp_dir) / "signal_rollup_test.db")
        try:

            async def _seed(callsign: str, ts: int, count: int) -> None:
                await storage._mutate(
                    "INSERT OR REPLACE INTO signal_buckets"
                    " (callsign, bucket_ts, bucket_size, rssi_avg, rssi_min, rssi_max,"
                    "  snr_avg, snr_min, snr_max, count)"
                    " VALUES (?, ?, ?, -90, -95, -85, 5, 4, 6, ?)",
                    (callsign, ts, _FIVE_MIN_MS, count),
                )

            async def _rows(callsign: str, size: int) -> list[dict[str, Any]]:
                return await storage._query(
                    "SELECT * FROM signal_buckets WHERE callsign = ? AND bucket_size = ?"
                    " ORDER BY bucket_ts",
                    (callsign, size),
                )

            now = now_ms()
            old_hour = (now - 9 * 24 * 3600 * 1000) // HOURLY_BUCKET_MS * HOURLY_BUCKET_MS

            # 1. prune alone keeps the rolled-up history
            for i, cnt in enumerate((2, 3, 5)):
                await _seed("OLD", old_hour + i * _FIVE_MIN_MS, cnt)
            await storage.prune_messages(prune_hours=720, block_list=[])
            hourly = await _rows("OLD", HOURLY_BUCKET_MS)
            results.append(
                (
                    "prune alone: nine-day-old buckets survive as one hourly row (count 10)",
                    len(hourly) == 1 and hourly[0]["count"] == 10,
                )
            )
            results.append(
                ("prune alone: source 5-min buckets consumed", not await _rows("OLD", _FIVE_MIN_MS))
            )

            # 2. short prune_hours_pos must not delete buckets younger than the rollup cutoff
            five_days = now - 5 * 24 * 3600 * 1000
            await _seed("YOUNG", five_days, 4)
            await storage.prune_messages(prune_hours=720, block_list=[], prune_hours_pos=100)
            results.append(
                (
                    "prune_hours_pos=100: 5-day-old 5-min bucket is kept",
                    len(await _rows("YOUNG", _FIVE_MIN_MS)) == 1,
                )
            )

            # 3. cutoff is hour-floored: the straddling hour is left alone
            floored = (now - EIGHT_DAYS_MS) // HOURLY_BUCKET_MS * HOURLY_BUCKET_MS
            await _seed("EDGE", floored, 7)  # at the floored cutoff, inside the partial hour
            await _seed("EDGE", floored - _FIVE_MIN_MS, 1)  # strictly older: rolled up
            await storage.prune_messages(prune_hours=720, block_list=[])
            edge5 = await _rows("EDGE", _FIVE_MIN_MS)
            edge1h = await _rows("EDGE", HOURLY_BUCKET_MS)
            results.append(
                (
                    "floored cutoff: partial hour stays 5-min, no hourly row for it",
                    [r["bucket_ts"] for r in edge5] == [floored]
                    and [r["bucket_ts"] for r in edge1h] == [floored - HOURLY_BUCKET_MS],
                )
            )
        finally:
            await storage.close()

    ok = True
    for name, passed in results:
        (logger.info if passed else logger.error)(
            "signal_rollup %s: %s", "PASS" if passed else "FAIL", name
        )
        ok = ok and passed
    return ok

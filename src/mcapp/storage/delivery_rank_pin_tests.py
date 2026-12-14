"""Regression pin: a late `0x03 failed` frame must not downgrade an `acked` DM.

`_DELIVERY_STATUS_RANK` (ingest.py) is a monotone rank enforced in the UPDATE's
own WHERE clause (`sent/node/gateway = 1 < held = 2 < failed = 3 < acked = 4`).
No other suite pinned "failed must not replace acked": a probe that let only
`failed` overwrite `acked` kept all five ack suites green (review T-01).

Drives the REAL `store_message` path on a tempfile DB, with the recording
router and base timestamp from `ack_status_tests`. Millisecond timestamps.
"""

import tempfile
from pathlib import Path
from typing import Any

from ..sqlite_storage import create_sqlite_storage
from .ack_status_tests import _BASE_TS, _RecordingRouter


async def run_delivery_rank_pin_tests() -> bool:
    """Run the delivery-rank pin suite. Returns True iff all cases pass."""
    results: list[tuple[str, bool]] = []
    with tempfile.TemporaryDirectory() as tmp_dir:
        storage = await create_sqlite_storage(Path(tmp_dir) / "delivery_rank_pin.db")
        router = _RecordingRouter()
        storage.set_message_router(router)
        try:

            async def _send(msg_id: str, ts: int) -> None:
                await storage.store_message(
                    {
                        "msg_id": msg_id,
                        "src": "DK5EN-98",
                        "dst": "DL3NCU-1",
                        "msg": "hello",
                        "type": "msg",
                        "src_type": "ble",
                        "timestamp": ts,
                    },
                    "{}",
                )

            async def _ack(msg_id: str, ack_type: int, ts: int) -> None:
                await storage.store_message(
                    {"type": "ack", "msg_id": msg_id, "ack_type": ack_type, "timestamp": ts},
                    "{}",
                )

            async def _row(msg_id: str) -> dict[str, Any]:
                rows = await storage._query(
                    "SELECT * FROM messages WHERE msg_id = ? AND type = 'msg'", (msg_id,)
                )
                return rows[0]

            def _events() -> list[dict[str, Any]]:
                return [d for _, topic, d in router.published if topic == "msg_status"]

            # 1. acked (binary 0x02), then failed (0x03): stays acked.
            await _send("RANK0001", _BASE_TS + 1)
            await _ack("RANK0001", 0x02, _BASE_TS + 2)
            router.published.clear()
            await _ack("RANK0001", 0x03, _BASE_TS + 3)
            row = await _row("RANK0001")
            results.append(
                (
                    "acked then failed: delivery_status stays 'acked', acked stays 1",
                    row["delivery_status"] == "acked" and row["acked"] == 1,
                )
            )
            results.append(
                (
                    # Pins today's payload exactly: the late 0x03 still publishes the
                    # compat-floor `failed` event; the webapp's rank absorbs it.
                    # Gating that publish on the rank write is backlog.
                    "acked then failed: only the compat-floor failed event is published",
                    _events()
                    == [
                        {"msg_id": "RANK0001", "acked": False, "failed": True, "ack_kind": "failed"}
                    ],
                )
            )

            # 2. Control: held then failed -> failed wins (rank 3 > 2).
            await _send("RANK0002", _BASE_TS + 10)
            await _ack("RANK0002", 0x04, _BASE_TS + 11)
            await _ack("RANK0002", 0x03, _BASE_TS + 12)
            results.append(
                (
                    "control: held then failed -> 'failed'",
                    (await _row("RANK0002"))["delivery_status"] == "failed",
                )
            )

            # 3. Control: failed then acked -> acked wins (rank 4 > 3).
            await _ack("RANK0002", 0x02, _BASE_TS + 13)
            results.append(
                (
                    "control: failed then acked -> 'acked'",
                    (await _row("RANK0002"))["delivery_status"] == "acked",
                )
            )
        finally:
            await storage.close()

    for label, passed in results:
        print(f"    {'✅ PASS' if passed else '❌ FAIL'} | {label}")
    all_passed = all(p for _, p in results)
    print(f"delivery_rank_pin: {'PASS' if all_passed else 'FAIL'}")
    return all_passed

"""Regression suite: a duplicate transport copy fills a missing `echo_id`.

A personal message reaches the proxy twice: the BLE copy, whose text has lost
the trailing `{NNN` ack-request counter, and the Extern-UDP copy, which still
carries it. With the BLE copy first, the stored row kept `echo_id` NULL forever
and clients never learned the counter. The duplicate now fills it (NULL-only),
and `_build_message_dict` emits it when the stored text does not carry it.

Cases:
  a. BLE copy first, UDP copy second -> one row, echo_id filled, text unchanged,
     emitted.
  b. Reverse order -> echo_id stored, NOT emitted (the text carries it).
  c. Concurrent pair (`asyncio.gather`), BLE first -> filled.
  d. A stored echo_id is never overwritten by a later copy.
  e. A filled echo_id on a RECEIVED DM never takes the `:ackNNN` / `:stoNNN`
     answering our OWN message with the same counter.
  f. A group message without suffix -> echo_id NULL, no key.

Ephemeral tempfile SQLite DB per case; drives the REAL `store_message`.
All timestamps are milliseconds (project-wide DB convention).
"""

import asyncio
import tempfile
from pathlib import Path
from typing import Any

from ..logging_setup import get_logger
from ..sqlite_storage import create_sqlite_storage

logger = get_logger(__name__)

_T0 = 1_790_000_000_000
_GAP_MS = 107  # the measured udp -> ble_remote gap of the production pair
_OWN = "DK5EN-98"
_PEER = "DK1TCP-77"
_TEXT = "see you on the hill"


def _chat(msg_id: str, ts: int, src_type: str, msg: str, **extra: str) -> dict[str, Any]:
    """A DM from the peer to us; `extra` overrides `src` / `dst`."""
    return {
        "src": _PEER,
        "dst": _OWN,
        "msg": msg,
        "type": "msg",
        "msg_id": msg_id,
        "timestamp": ts,
        "src_type": src_type,
        **extra,
    }


async def _rows(storage: Any, msg_id: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = await storage._query(
        "SELECT * FROM messages WHERE msg_id = ?", (msg_id,)
    )
    return rows


async def _with_storage(name: str) -> tuple[Any, tempfile.TemporaryDirectory[str]]:
    tmp = tempfile.TemporaryDirectory()
    storage = await create_sqlite_storage(Path(tmp.name) / f"{name}.db")
    return storage, tmp


async def _test_ble_then_udp(results: list[tuple[str, bool]]) -> None:
    storage, tmp = await _with_storage("echo_ble_first")
    try:
        await storage.store_message(_chat("A0000001", _T0, "ble_remote", _TEXT), "")
        await storage.store_message(_chat("A0000001", _T0 + _GAP_MS, "udp", _TEXT + "{212"), "")
        rows = await _rows(storage, "A0000001")
        results.append(
            (
                "a: BLE then UDP -> one row, echo_id filled, stored text unchanged",
                len(rows) == 1 and rows[0]["echo_id"] == "212" and rows[0]["msg"] == _TEXT,
            )
        )
        data = storage._build_message_dict(rows[0])
        results.append(("a: the emitted dict carries echo_id", data.get("echo_id") == "212"))
    finally:
        await storage.close()
        tmp.cleanup()


async def _test_udp_then_ble(results: list[tuple[str, bool]]) -> None:
    storage, tmp = await _with_storage("echo_udp_first")
    try:
        await storage.store_message(_chat("A0000002", _T0, "udp", _TEXT + "{212"), "")
        await storage.store_message(_chat("A0000002", _T0 + _GAP_MS, "ble_remote", _TEXT), "")
        rows = await _rows(storage, "A0000002")
        results.append(
            (
                "b: UDP then BLE -> one row, echo_id stored",
                len(rows) == 1 and rows[0]["echo_id"] == "212",
            )
        )
        results.append(
            (
                "b: no echo_id key when the text carries the suffix",
                "echo_id" not in storage._build_message_dict(rows[0]),
            )
        )
    finally:
        await storage.close()
        tmp.cleanup()


async def _test_concurrent_pair(results: list[tuple[str, bool]]) -> None:
    storage, tmp = await _with_storage("echo_concurrent")
    try:
        await asyncio.gather(
            storage.store_message(_chat("A0000003", _T0, "ble_remote", _TEXT), ""),
            storage.store_message(_chat("A0000003", _T0 + _GAP_MS, "udp", _TEXT + "{212"), ""),
        )
        rows = await _rows(storage, "A0000003")
        results.append(
            (
                "c: concurrent pair, BLE first -> one row, echo_id filled",
                len(rows) == 1 and rows[0]["echo_id"] == "212" and rows[0]["msg"] == _TEXT,
            )
        )
    finally:
        await storage.close()
        tmp.cleanup()


async def _test_never_overwritten(results: list[tuple[str, bool]]) -> None:
    storage, tmp = await _with_storage("echo_keep")
    try:
        await storage.store_message(_chat("A0000004", _T0, "ble_remote", _TEXT), "")
        await storage.store_message(_chat("A0000004", _T0 + _GAP_MS, "udp", _TEXT + "{212"), "")
        await storage.store_message(_chat("A0000004", _T0 + 500, "udp", _TEXT + "{999"), "")
        rows = await _rows(storage, "A0000004")
        results.append(
            (
                "d: a stored echo_id is never overwritten by another counter",
                len(rows) == 1 and rows[0]["echo_id"] == "212",
            )
        )
    finally:
        await storage.close()
        tmp.cleanup()


async def _test_received_row_takes_no_own_answer(results: list[tuple[str, bool]]) -> None:
    storage, tmp = await _with_storage("echo_ack")
    try:
        own = _chat("A0000005", _T0, "udp", _TEXT + "{212", src=_OWN, dst=_PEER)
        await storage.store_message(own, "")
        # Newer than the own message, so it heads the candidate list.
        await storage.store_message(_chat("A0000006", _T0 + 60_000, "ble_remote", _TEXT), "")
        await storage.store_message(
            _chat("A0000006", _T0 + 60_000 + _GAP_MS, "udp", _TEXT + "{212"), ""
        )
        await storage.store_message(_chat("A0000007", _T0 + 120_000, "udp", f"{_OWN} :ack212"), "")
        await storage.store_message(
            _chat("A0000008", _T0 + 130_000, "udp", f"{_OWN} :sto212", src="DB0AAT-3"), ""
        )
        sent = (await _rows(storage, "A0000005"))[0]
        received = (await _rows(storage, "A0000006"))[0]
        results.append(("e: received DM has the filled echo_id", received["echo_id"] == "212"))
        results.append(
            (
                "e: :ack212 sets acked on the own message only",
                sent["acked"] == 1 and not received["acked"],
            )
        )
        results.append(
            (
                "e: :sto212 never marks the received message",
                received["delivery_status"] is None and sent["delivery_status"] == "acked",
            )
        )
    finally:
        await storage.close()
        tmp.cleanup()


async def _test_group_without_suffix(results: list[tuple[str, bool]]) -> None:
    storage, tmp = await _with_storage("echo_group")
    try:
        await storage.store_message(_chat("A0000009", _T0, "ble_remote", _TEXT, dst="262"), "")
        await storage.store_message(_chat("A0000009", _T0 + _GAP_MS, "udp", _TEXT, dst="262"), "")
        rows = await _rows(storage, "A0000009")
        results.append(
            (
                "f: group message without suffix -> echo_id NULL, no key",
                len(rows) == 1
                and rows[0]["echo_id"] is None
                and "echo_id" not in storage._build_message_dict(rows[0]),
            )
        )
    finally:
        await storage.close()
        tmp.cleanup()


async def run_echo_id_fill_tests() -> bool:
    """Run the echo_id fill regression suite. Returns True iff every case passes."""
    results: list[tuple[str, bool]] = []
    await _test_ble_then_udp(results)
    await _test_udp_then_ble(results)
    await _test_concurrent_pair(results)
    await _test_never_overwritten(results)
    await _test_received_row_takes_no_own_answer(results)
    await _test_group_without_suffix(results)

    for label, ok in results:
        logger.info("    %s | %s", "✅ PASS" if ok else "❌ FAIL", label)
    passed = all(ok for _, ok in results)
    logger.info(
        "  echo_id_fill: %s (%d/%d)",
        "PASS" if passed else "FAIL",
        sum(ok for _, ok in results),
        len(results),
    )
    return passed

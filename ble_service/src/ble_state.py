"""Persistent BLE state file (last device, PIN) for the BLE service.

Moved verbatim out of main.py. Must not import main: functions that need
service state take it as a parameter. Tests repoint `BLE_STATE_FILE` on THIS
module.
"""

import json
import logging
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

# Same logger name as main.py's, so the log lines are unchanged by the move.
logger = logging.getLogger("ble_service.src.main")

_DEFAULT_STATE_FILE = (
    str(Path.home() / "Library" / "Application Support" / "mcapp-ble" / "ble_state.json")
    if sys.platform == "darwin"
    else "/var/lib/mcapp/ble_state.json"
)
BLE_STATE_FILE = Path(os.getenv("BLE_STATE_FILE", _DEFAULT_STATE_FILE))


def _save_ble_state(mac: str, name: str | None = None) -> None:
    """Persist last-connected device to disk for restart recovery."""
    try:
        # Preserve ble_pin if already stored
        existing_pin = _load_ble_pin()
        saved_state = {
            "device_mac": mac,
            "device_name": name,
            "connected_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "ble_pin": existing_pin,
        }
        # The macOS default lives under ~/Library/Application Support/, which
        # has no mcapp-ble/ on a fresh host (CT4a, 2026-10-31).
        BLE_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = BLE_STATE_FILE.with_name(BLE_STATE_FILE.name + ".tmp")
        with tmp.open("w") as f:
            json.dump(saved_state, f)
        tmp.replace(BLE_STATE_FILE)
        logger.info("Saved BLE state: %s (%s)", mac, name or "no name")
    except Exception as e:
        logger.warning("Failed to save BLE state: %s", e)


def _read_ble_state_file() -> dict[str, Any]:
    """The persisted state as a dict, or `{}` if it is missing or unusable.

    Must never raise, and "never" is load-bearing rather than aspirational:
    `_load_ble_pin()` calls this from inside `lifespan()` BEFORE the yield, so
    anything escaping here stops the whole BLE service from starting. A state
    file the service itself wrote, then corrupted by a power cut or a stray
    edit, must degrade to "no saved state", never to a dead service. Same
    never-raise posture as mcapp's `runtime_state.load_runtime_state`.

    The failure modes are wider than they look, which is why this catches
    `Exception` rather than an enumerated tuple:
      - `json.JSONDecodeError` — a truncated/garbled write.
      - valid JSON that is not an object (`null`, `[...]`, `"str"`, bare
        numbers) parses fine, then blows up on `.get()` with `AttributeError`.
      - a file that is not valid UTF-8 (raw block garbage after a power cut)
        raises `UnicodeDecodeError` from `json.load`'s read — a `ValueError`
        subclass, but NOT a `JSONDecodeError`.
      - deeply nested JSON raises `RecursionError`, which is not even under
        `ValueError`/`OSError`.
    An enumerated tuple has been wrong twice already; the whole point of this
    helper is that its callers never have to think about the list.
    """
    try:
        with BLE_STATE_FILE.open() as f:
            loaded = json.load(f)
    except FileNotFoundError:
        return {}  # nothing persisted yet — the normal first-boot case, not worth a warning
    except Exception as e:
        logger.warning("BLE state file %s is unreadable (%s); ignoring it", BLE_STATE_FILE, e)
        return {}
    if not isinstance(loaded, dict):
        logger.warning("BLE state file %s is not a JSON object; ignoring it", BLE_STATE_FILE)
        return {}
    return loaded


_UUID_RE = re.compile(r"^[0-9A-Fa-f]{8}(-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}$")


def _address_kind_of(address: str) -> str:
    """`uuid` for a CoreBluetooth peripheral UUID, else `mac` (the only two kinds)."""
    return "uuid" if _UUID_RE.match(address) else "mac"


def _load_ble_state(adapter: Any | None = None) -> str | None:
    """Load last-connected MAC from disk. Returns None if no state.

    `adapter` is the active BLE adapter (`state.ble_adapter` in main.py), used
    only to reject a saved address of the wrong kind for this backend.
    """
    saved_state = _read_ble_state_file()
    mac = saved_state.get("device_mac")
    if not isinstance(mac, str) or not mac:
        return None
    if adapter is not None and _address_kind_of(mac) != adapter.address_kind:
        logger.info(
            "Ignoring saved BLE address %s: it is a %s, this backend (%s) uses %s addresses",
            mac,
            _address_kind_of(mac),
            adapter.name,
            adapter.address_kind,
        )
        return None
    logger.info("Loaded BLE state: %s (%s)", mac, saved_state.get("device_name", "no name"))
    return mac


def _clear_ble_state() -> None:
    """Remove state file (called on explicit user disconnect)."""
    try:
        BLE_STATE_FILE.unlink()
        logger.info("Cleared BLE state file")
    except FileNotFoundError:
        pass
    except OSError as e:
        # Both callers (/api/ble/disconnect, /api/ble/cancel_reconnect) run
        # this BEFORE cancelling the reconnect tasks and outside their own
        # try/except, so an unlink error used to abort the handler: 500 to the
        # webapp AND the auto-reconnect loop left running, still hammering the
        # device the user just asked to drop. A Raspberry Pi remounting its SD
        # card read-only after an I/O error is the everyday way to get here.
        logger.warning("Could not clear BLE state file %s: %s", BLE_STATE_FILE, e)


def _load_ble_pin() -> int:
    """Load persisted BLE PIN from state file. Returns 0 if not set.

    Never raises: this runs from `lifespan()` before the yield, so anything
    escaping here takes the whole BLE service down at startup.
    """
    try:
        return int(_read_ble_state_file().get("ble_pin", 0))
    except (TypeError, ValueError, OverflowError):
        # Exhaustive over what `int()` can raise for a JSON scalar: TypeError
        # for null/list/object, ValueError for a non-numeric string and for
        # NaN, OverflowError for +/-Infinity — which `json.load` accepts by
        # default, so `{"ble_pin": Infinity}` is a reachable file shape and
        # used to raise straight out of ASGI startup.
        logger.warning("BLE state file %s has an unusable ble_pin; using 0", BLE_STATE_FILE)
        return 0


def _save_ble_pin(pin: int) -> None:
    """Persist BLE PIN to state file (atomic write, preserves other fields)."""
    try:
        # Read via `_read_ble_state_file()`, not raw: the inline read this
        # replaced caught only (FileNotFoundError, JSONDecodeError), so a
        # valid-JSON-but-non-dict file (`null`, `[...]`) left `saved_state` a
        # non-dict and `saved_state["ble_pin"] = pin` raised TypeError into
        # the outer `except Exception` below. The PIN write was then silently
        # dropped, the corrupt file stayed corrupt forever, and
        # `PATCH /api/ble/pin` still answered `{"ok": true}`. Starting from
        # `{}` makes the write self-heal, exactly as it already did for a
        # garbled-JSON file.
        saved_state = _read_ble_state_file()
        saved_state["ble_pin"] = pin
        # The macOS default lives under ~/Library/Application Support/, which
        # has no mcapp-ble/ on a fresh host (CT4a, 2026-10-31).
        BLE_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = BLE_STATE_FILE.with_name(BLE_STATE_FILE.name + ".tmp")
        with tmp.open("w") as f:
            json.dump(saved_state, f)
        tmp.replace(BLE_STATE_FILE)
        logger.info("Saved BLE PIN: %s", "disabled" if pin == 0 else "set")
    except Exception as e:
        logger.warning("Failed to save BLE PIN: %s", e)

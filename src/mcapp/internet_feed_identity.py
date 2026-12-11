"""Meshmap identity MAC choice across node transports (App Link plan decision Q4).

`IdentityInputs.ble_mac` must be truthy for a BLE identity; a value that is not a MAC (a macOS
UUID, or `NO_MAC`) is omitted from the key, giving `CALL|BLE|`.
"""

from pathlib import Path
from typing import Any

from .internet_feed import _MAC_RE
from .runtime_state import load_runtime_state, save_runtime_state

NO_MAC = "applink"  # truthy, not a MAC: build_identity omits it
BLE_IDENTITY_KEY = "BLE_IDENTITY"  # runtime.json: {"call": <full call>, "mac": <MAC>}


def ble_expected(ble_mode_enabled: bool, ble_client: Any) -> bool:
    """A node link is expected: BLE mode on, or App Link is the client's transport."""
    transport = getattr(getattr(ble_client, "status", None), "transport", "ble")
    return ble_mode_enabled or transport == "applink"


def choose_identity_mac(
    transport: str, peer: str | None, node_call: str | None, stored: Any
) -> str | None:
    """Which MAC the meshmap identity carries (App Link plan decision Q4). Pure.

    BLE: the connected address (build_identity drops a macOS UUID). App Link: the
    persisted MAC only if its call is the same full callsign (SSID included, case
    folded) as the current node call, else NO_MAC (key `CALL|BLE|`).
    """
    if transport != "applink":
        return peer
    if not isinstance(stored, dict) or not node_call:
        return NO_MAC
    mac, call = stored.get("mac"), stored.get("call")
    if not (isinstance(mac, str) and isinstance(call, str) and _MAC_RE.fullmatch(mac)):
        return NO_MAC
    return mac if call.strip().upper() == node_call.strip().upper() else NO_MAC


def remember_ble_identity(
    transport: str, peer: str | None, node_call: str | None, path: Path | None = None
) -> None:
    """Persist (full call, MAC) while connected over BLE with a real MAC. Never raises on I/O."""
    if transport != "ble" or not node_call or not peer or not _MAC_RE.fullmatch(peer.strip()):
        return
    entry = {"call": node_call.strip().upper(), "mac": peer.strip().upper()}
    if path is None:
        if load_runtime_state().get(BLE_IDENTITY_KEY) != entry:
            save_runtime_state({BLE_IDENTITY_KEY: entry})
    elif load_runtime_state(path).get(BLE_IDENTITY_KEY) != entry:
        save_runtime_state({BLE_IDENTITY_KEY: entry}, path)


def node_call_from_registers(registers: dict[str, Any]) -> str | None:
    reg_i = registers.get("I")
    call = reg_i.get("CALL") if isinstance(reg_i, dict) else None
    return call if isinstance(call, str) and call else None


def stored_ble_identity(path: Path | None = None) -> Any:
    state = load_runtime_state() if path is None else load_runtime_state(path)
    return state.get(BLE_IDENTITY_KEY)

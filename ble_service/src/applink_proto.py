"""App Link wire protocol: pure helpers, no I/O (firmware docs/applink-api-contract.md)."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .ble_types import DISCONNECT_LOST, DisconnectInfo

APPLINK_PORT = 8002
APPLINK_PATH = "/applink"
SUBPROTOCOL = "meshcom-applink.1"
LOGIN_TIMEOUT_S = 10.0
SILENCE_S = 45.0
MAX_IN = 300
MAX_OUT = 257
PASSWORD_MAX = 14

_MAC_PREFIX = b"MCAPPLINK1"
_NONCE_HEX_LEN = 32
_HEX = frozenset("0123456789abcdefABCDEF")
_LOST_CODES = frozenset({1000, 1001, 1006, 1009, 4408})
_LOCKOUT_RETRY_S = 60.0
_BACK_MAX_S = 3600
_PRINTABLE_LO = 0x20
_PRINTABLE_HI = 0x7E
_CLOSE_AUTH = 4401
_CLOSE_OFF = 4403
_CLOSE_TAKEN = 4409
_CLOSE_LOCKED = 4429
_ALLOWED_NETS = tuple(
    ipaddress.IPv4Network(n)
    for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16")
)


def normalize_password(password: str) -> str:
    """Strip trailing spaces only; ValueError unless 1..14 printable-ASCII characters."""
    result = password.rstrip(" ")
    if not result or len(result) > PASSWORD_MAX:
        raise ValueError("password must be 1..14 characters")
    if not all(_PRINTABLE_LO <= ord(ch) <= _PRINTABLE_HI for ch in result):
        raise ValueError("password must be printable ASCII (0x20..0x7E)")
    return result


def compute_mac(password: str, nonce_hex: str) -> str:
    """HMAC-SHA256(password, b"MCAPPLINK1" + nonce) as lower-case hex."""
    key = normalize_password(password)
    if len(nonce_hex) != _NONCE_HEX_LEN or not set(nonce_hex) <= _HEX:
        raise ValueError("nonce must be 32 hex characters")
    msg = _MAC_PREFIX + bytes.fromhex(nonce_hex)
    return hmac.new(key.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def parse_control(text: str) -> dict[str, Any] | None:
    """Return the JSON object if it has a str `t`, else None. Never raises."""
    try:
        obj = json.loads(text)
    except (ValueError, TypeError, RecursionError):
        return None
    if isinstance(obj, dict) and isinstance(obj.get("t"), str):
        return obj
    return None


@dataclass(frozen=True)
class Challenge:
    nonce: str
    version: int
    call: str | None
    fw: str | None
    hw: str | None


@dataclass(frozen=True)
class LoginOk:
    mtu: int
    caps: frozenset[str]
    boot: int | None


def _opt_str(msg: Mapping[str, Any], key: str) -> str | None:
    value = msg.get(key)
    return value if isinstance(value, str) else None


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def parse_challenge(msg: Mapping[str, Any]) -> Challenge:
    """Validate a `chal` message; ValueError if malformed."""
    if msg.get("t") != "chal":
        raise ValueError("not a chal message")
    nonce = msg.get("nonce")
    if not isinstance(nonce, str) or len(nonce) != _NONCE_HEX_LEN or not set(nonce) <= _HEX:
        raise ValueError("bad nonce")
    version = msg.get("v", 1)
    if not _is_int(version) or version < 1:
        raise ValueError("bad version")
    return Challenge(
        nonce=nonce,
        version=version,
        call=_opt_str(msg, "call"),
        fw=_opt_str(msg, "fw"),
        hw=_opt_str(msg, "hw"),
    )


def parse_ok(msg: Mapping[str, Any]) -> LoginOk:
    """Validate an `ok` message; caps/boot are optional (firmware v1.0)."""
    if msg.get("t") != "ok":
        raise ValueError("not an ok message")
    mtu = msg.get("mtu", 257)
    if not _is_int(mtu) or not 1 <= mtu <= MAX_IN:
        raise ValueError("bad mtu")
    caps = msg.get("caps", [])
    if not isinstance(caps, list) or not all(isinstance(c, str) for c in caps):
        raise ValueError("bad caps")
    boot = msg.get("boot")
    if boot is not None and not _is_int(boot):
        raise ValueError("bad boot")
    return LoginOk(mtu=mtu, caps=frozenset(caps), boot=boot)


def build_auth(mac_hex: str) -> str:
    """The login answer frame."""
    return json.dumps({"t": "auth", "mac": mac_hex}, separators=(",", ":"))


def build_hb() -> str:
    """The heartbeat frame."""
    return '{"t":"hb"}'


def _is_ipv4(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        ipaddress.IPv4Address(value)
    except ValueError:
        return False
    return True


def _back_ok(back: int) -> bool:
    return not isinstance(back, bool) and 0 <= back <= _BACK_MAX_S


def _lost(bye: Mapping[str, Any] | None) -> DisconnectInfo:
    if not bye:
        return DISCONNECT_LOST
    reason = bye.get("reason")
    back = bye.get("back")
    retry = float(back) if isinstance(back, int) and _back_ok(back) else None
    return DisconnectInfo(
        code="lost",
        stop=False,
        retry_after_s=retry,
        detail=reason if isinstance(reason, str) else None,
    )


def close_decision(code: int | None, bye: Mapping[str, Any] | None) -> DisconnectInfo:
    """Map a WebSocket close code (plus optional `bye` message) to a disconnect."""
    if code is None or code in _LOST_CODES:
        return _lost(bye)
    if code == _CLOSE_AUTH:
        return DisconnectInfo(code="auth_failed", stop=True)
    if code == _CLOSE_OFF:
        return DisconnectInfo(code="applink_off", stop=True)
    if code == _CLOSE_TAKEN:
        detail: str | None = None
        if bye:
            by = bye.get("by")
            ip = bye.get("ip")
            if by == "ble":
                detail = "ble"
            elif by == "lan":
                detail = f"lan {ip}" if _is_ipv4(ip) else "lan"
        return DisconnectInfo(code="taken_over", stop=True, detail=detail)
    if code == _CLOSE_LOCKED:
        return DisconnectInfo(code="locked_out", stop=False, retry_after_s=_LOCKOUT_RETRY_S)
    return _lost(bye)


def is_allowed_host(host: str) -> bool:
    """True only for a literal private or link-local IPv4 address. Never raises."""
    try:
        addr = ipaddress.IPv4Address(host)
    except ValueError:
        return False
    return any(addr in net for net in _ALLOWED_NETS)

"""Secret masking for the phone-link registers and for command text.

Decision D2 (phone-interface gap plan): mcapp never reveals a node secret to
the webapp, so there is no reveal route. The node sends two secrets in clear
text on the phone link (spec 0.8): `I.BPIN` and `SN1.WSPWD`. They are masked
at the one place registers enter mcapp (`MessageRouter.publish`, see
`inbound_gate.py`), before the register cache, the SSE replay, the live SSE
stream and the RF monitor see them. Nothing in mcapp needs the clear value
(grep BPIN/WSPWD: no production reader).

Secret keys and their "unset" forms (kept as is, so the webapp can tell
"set" from "not set"; a set secret becomes the literal string "***"):

    BPIN    int, 0 = not set (`bt_code`, spec section 1)
    WSPWD   string, "" = none (spec section 3, SN1)

Any other register key whose name contains PWD, PASS, SECRET, TOKEN, HMAC or
CRED is treated the same way (a subset of the firmware's `extRegKeyIsSecret`
denylist, `ext_reg.h`); its unset forms are "", 0, None and False. `ALPW`
(AL.PW and I.ALPW are 0/1 "a password is set" flags) are NOT secrets and
pass untouched.

`redact_command_text` masks the argument of the commands that carry a
secret: `--webpwd`, `--passwd`, `--btcode`, `--setpwd` (WLAN password). The
`--setnet`/`--sethamnet`/`--setinet` family takes only a mode word and is not
masked. The argument `none` (clears the secret) stays visible. The node echoes
a `--webpwd` line back IN CLEAR (spec Part B), so the same masking runs on
inbound `response` frames and on the node's DBG console lines.

The argument ends where the NODE ends the command: the firmware splits a line
at every `--` (command_functions.cpp:1023, `;` is plain text), after folding
look-alike dashes (`src/command_dash.h`: 1-2 dash-like characters, at least
one non-ASCII, at the line start or after a space/tab, followed by a-z; the
webapp mirrors it in `foldDashes`). So `--webpwd ab;cd --reboot` masks `ab;cd`
and shows `--reboot`; a password that itself contains `--` is cut there by the
node as well, and the part after it stays visible.

`redact_wire_payload` does the same for the raw bytes of the wire log (JSON
registers, Extern-UDP JSON, binary BLE frames).
"""

from __future__ import annotations

import json
import re
from typing import Any

MASK = "***"

_UNSET: dict[str, tuple[Any, ...]] = {
    "BPIN": (0, None, "", False),
    "WSPWD": ("", None, 0, False),
}
_SECRET_NAME_PARTS = ("PWD", "PASS", "SECRET", "TOKEN", "HMAC", "CRED")
# `PW` is a flag in AL (0/1) but SW.PW is the WLAN password string on firmware before
# 5531e0e3: it is masked by value type (a set string), see `_is_set_pw`.
_NOT_SECRET = frozenset({"ALPW", "PW"})
_GENERIC_UNSET: tuple[Any, ...] = ("", 0, None, False)

# Dash folding of command_dash.h: ASCII '-', U+2010..U+2015, U+2212, U+FE63, U+FF0D.
_DASH = "\\-\u2010-\u2015\u2212\ufe63\uff0d"
_DASH_UNI = "\u2010-\u2015\u2212\ufe63\uff0d"
_FOLDED = (
    rf"(?<![^ \t])(?:[{_DASH_UNI}][{_DASH}]?|[{_DASH}][{_DASH_UNI}])(?=[a-z])"  # folds to `--`
)
_COMMAND_NAMES = ("webpwd", "passwd", "btcode", "setpwd", "aprsis")
_COMMAND_SECRET_RE = re.compile(
    rf"(?P<cmd>(?:--|{_FOLDED})(?:webpwd|passwd|btcode|setpwd|aprsis\s+pass))(?P<sep>\s+)"
    rf"(?P<arg>.*?)(?P<tail>\s*)(?=--|{_FOLDED}|>?\Z)",  # DBG echoes end in '>'
    re.IGNORECASE | re.DOTALL,
)


def _is_secret_key(key: str) -> bool:
    upper = key.upper()
    if upper in _NOT_SECRET:
        return False
    return upper in _UNSET or any(part in upper for part in _SECRET_NAME_PARTS)


def _is_set_pw(key: str, value: Any) -> bool:
    return key.upper() == "PW" and isinstance(value, str) and value != ""


def _is_unset(key: str, value: Any) -> bool:
    forms = _UNSET.get(key.upper(), _GENERIC_UNSET)
    # `0 == False` and `"" == 0` are handled by identity of type below.
    return any(value == form and type(value) is type(form) for form in forms)


def redact_register(typ: str, data: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of register `data` with set secrets replaced by "***".

    Never mutates `data`. `typ` is accepted for future per-register rules;
    masking is by key name, which also covers a secret that moves register.
    """
    del typ
    out = dict(data)
    for key, value in data.items():
        if not isinstance(key, str):
            continue
        if _is_set_pw(key, value) or (_is_secret_key(key) and not _is_unset(key, value)):
            out[key] = MASK
    return out


def redact_command_text(text: str) -> str:
    """Mask the argument of every secret-carrying command in `text`."""
    lowered = text.lower()
    if not any(name in lowered for name in _COMMAND_NAMES):
        return text

    def _mask(match: re.Match[str]) -> str:
        arg = match.group("arg")
        if not arg or arg.strip().lower() == "none":
            return match.group(0)
        return f"{match.group('cmd')}{match.group('sep')}{MASK}{match.group('tail')}"

    return _COMMAND_SECRET_RE.sub(_mask, text)


def redact_frame_text(frame: dict[str, Any]) -> dict[str, Any]:
    """Copy of a chat/command frame whose `msg` has its secrets masked."""
    out = dict(frame)
    msg = out.get("msg")
    if isinstance(msg, str):
        out["msg"] = redact_command_text(msg)
    return out


def redact_rm1_tag(msg: Any) -> Any:
    """Drop the trailing HMAC tag from an RM1 frame before it is logged or broadcast.

    Node Admin frames are signed commands: the tag of a frame that may never
    have gone on air must not leak into the journal or the `send_failed` SSE
    event (a collected valid frame could be replayed). Anything else passes through.
    """
    if isinstance(msg, str) and msg.startswith("RM1 ") and " " in msg[4:]:
        return msg.rsplit(" ", 1)[0]
    return msg


def redact_outbound_text(msg: Any) -> Any:
    """RM1 tag strip plus secret-command masking, for log lines and `send_failed`."""
    msg = redact_rm1_tag(msg)
    return redact_command_text(msg) if isinstance(msg, str) else msg


_WIRE_KEY_RE = re.compile(rb'"([A-Za-z0-9_]{1,24})"(\s*:\s*)("(?:[^"\\]|\\.)*"?|[^,}\s]+)')


def _mask_wire_key(match: re.Match[bytes]) -> bytes:
    key = match.group(1).decode("ascii")
    is_pw = key.upper() == "PW"
    if not is_pw and not _is_secret_key(key):
        return match.group(0)
    try:
        value: Any = json.loads(match.group(3))
    except ValueError:  # a cut register: the value is unterminated, mask it
        value = match.group(3)
    if is_pw:
        if not _is_set_pw(key, value) and not (isinstance(value, bytes) and value[:1] == b'"'):
            return match.group(0)
    elif _is_unset(key, value):
        return match.group(0)
    return b'"' + match.group(1) + b'"' + match.group(2) + b'"' + MASK.encode() + b'"'


def _mask_json_strings(value: Any) -> Any:
    if isinstance(value, str):
        return redact_command_text(value)
    if isinstance(value, list):
        return [_mask_json_strings(item) for item in value]
    if isinstance(value, dict):
        return {key: _mask_json_strings(item) for key, item in value.items()}
    return value


def _mask_wire_commands(payload: bytes) -> bytes:
    """Mask command text: inside a JSON document string by string, else per NUL segment."""
    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    if text is not None and "{" in text:
        start = text.index("{")
        try:
            document = json.loads(text[start:])
        except ValueError:
            document = None
        if isinstance(document, dict):
            masked = _mask_json_strings(document)
            if masked == document:
                return payload
            dumped = json.dumps(masked, separators=(",", ":"), ensure_ascii=False)
            return text[:start].encode("utf-8") + dumped.encode("utf-8")
    parts = []
    for part in payload.split(b"\x00"):
        try:
            parts.append(redact_command_text(part.decode("utf-8")).encode("utf-8"))
        except UnicodeDecodeError:
            parts.append(redact_command_text(part.decode("latin-1")).encode("latin-1"))
    return b"\x00".join(parts)


def redact_wire_payload(payload: bytes) -> bytes:
    """Wire-log bytes with register secrets ("***") and secret command arguments masked.

    Unchanged payloads come back as the same object. Never raises on bad input.
    """
    masked = _mask_wire_commands(_WIRE_KEY_RE.sub(_mask_wire_key, payload))
    return payload if masked == payload else masked


_CONSOLE_PIN_RE = re.compile(r"(?P<head>BTCODE\s+|PassKeyRequest\s*<)(?P<pin>\d+)", re.IGNORECASE)


def _mask_console_pin(match: re.Match[str]) -> str:
    if int(match.group("pin")) == 0:  # 0 = no PIN set, kept so "unset" stays visible
        return match.group(0)
    return f"{match.group('head')}{MASK}"


def redact_console_line(text: str) -> str:
    """Mask secrets on one DBG console line.

    Command arguments (`redact_command_text`), the 6-digit PIN the node prints as
    `BTCODE <n>` (`--info` reply) and `PassKeyRequest <n>`, and BPIN/WSPWD/PW values
    inside any JSON register text (`--bledebug on` prints whole `D{...}` frames).
    """
    masked = redact_wire_payload(text.encode("utf-8")).decode("utf-8", errors="replace")
    return _CONSOLE_PIN_RE.sub(_mask_console_pin, masked)

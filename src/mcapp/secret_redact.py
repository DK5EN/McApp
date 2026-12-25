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
denylist, `ext_reg.h`); its unset forms are "", 0, None. A true/false value is
never masked: it only says whether a secret is set (`AX1.PASS`). `ALPW`
(AL.PW and I.ALPW are 0/1 "a password is set" flags) are NOT secrets and
pass untouched.

`redact_command_text` masks the argument of the commands that carry a
secret: `--webpwd`, `--passwd`, `--btcode`, `--setpwd` (WLAN password). The
`--setnet`/`--sethamnet`/`--setinet` family takes only a mode word and is not
masked. The argument `none` (clears the secret) stays visible. The node echoes
a `--webpwd` line back IN CLEAR (spec Part B), so the same masking runs on
inbound `response` frames and on the node's DBG console lines.

The argument ends only where CURRENT firmware starts a second command
(`commandStartsAt`, CMD-SPLIT-01): a blank, `--` and a command name, after folding
look-alike dashes (`src/command_dash.h`: 1-2 dash-like characters, at least
one non-ASCII, at the line start or after a space/tab, followed by a-z; the
webapp mirrors it in `foldDashes`). So `--webpwd ab;cd --reboot` masks `ab;cd`
and shows `--reboot`, and a password that contains `--` is masked as a whole.
Older firmware splits at every `--`; there this only hides more of the echo.

`redact_wire_payload` does the same for the raw bytes of the wire log (JSON
registers, Extern-UDP JSON, binary BLE frames).

`redact_console_line` masks one DBG console line and never raises. Lines of the
new log format (`~<n> ` marker) are handled by `secret_redact_v1`.
"""

from __future__ import annotations

import json
import re
from typing import Any

from .console_parse_v1 import _START_RE
from .logging_setup import get_logger
from .secret_redact_v1 import FOLDED, MASK, redact_new_line

logger = get_logger(__name__)

_UNSET: dict[str, tuple[Any, ...]] = {
    "BPIN": (0, None, "", False),
    "WSPWD": ("", None, 0, False),
}
_SECRET_NAME_PARTS = ("PWD", "PASS", "SECRET", "TOKEN", "HMAC", "CRED")
# `PW` is a flag in AL (0/1) but SW.PW is the WLAN password string on firmware before
# 5531e0e3: it is masked by value type (a set string), see `_is_set_pw`.
_NOT_SECRET = frozenset({"ALPW", "PW"})
_GENERIC_UNSET: tuple[Any, ...] = ("", 0, None, False)

_COMMAND_NAMES = ("webpwd", "passwd", "btcode", "setpwd", "aprsis")
NEXT_COMMAND = rf"(?<=[ \t])--(?=[a-z]|(?:680|811|390) o)|(?-i:{FOLDED})"
_COMMAND_SECRET_RE = re.compile(
    rf"(?P<cmd>(?:--|{FOLDED})(?:webpwd|passwd|btcode|setpwd|aprsis\s+pass))(?P<sep>\s+)"
    rf"(?P<arg>.*?)(?={NEXT_COMMAND}|>?\Z)",  # DBG echoes end in '>'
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
    if isinstance(value, bool):
        return True  # a flag ("a passcode is stored", `AX1.PASS`) reveals no secret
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
        # The trailing blanks are split off here: in the pattern they cost quadratic time.
        arg = match.group("arg")
        secret = arg.rstrip()
        if not secret or secret.lower() == "none":
            return match.group(0)
        return f"{match.group('cmd')}{match.group('sep')}{MASK}{arg[len(secret) :]}"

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
    except (ValueError, RecursionError):  # a cut register: the value is unterminated, mask it
        value = match.group(3)
    if is_pw:
        if not _is_set_pw(key, value) and not (isinstance(value, bytes) and value[:1] == b'"'):
            return match.group(0)
    elif _is_unset(key, value):
        return match.group(0)
    return b'"' + match.group(1) + b'"' + match.group(2) + b'"' + MASK.encode() + b'"'


def _mask_json_strings(value: Any) -> Any:
    if isinstance(value, str):
        if '"' not in value:
            return redact_command_text(value)
        # A register can sit in a string of another document.
        raw = redact_wire_payload(value.encode("utf-8", errors="surrogatepass"))
        return raw.decode("utf-8", errors="surrogatepass")
    if isinstance(value, list):
        return [_mask_json_strings(item) for item in value]
    if isinstance(value, dict):
        return {key: _mask_json_strings(item) for key, item in value.items()}
    return value


_WIRE_CONTAINER_RE = re.compile(rb'"([A-Za-z0-9_]{1,24})"\s*:\s*(?=[\[{])')


def _cut_at_secret_container(payload: bytes) -> bytes:
    """A secret key that holds a list or an object: everything from there on goes,
    because a cut register does not say where the value ends."""
    for match in _WIRE_CONTAINER_RE.finditer(payload):
        key = match.group(1).decode("ascii")
        if key.upper() == "PW" or _is_secret_key(key):
            return payload[: match.end()] + f'"{MASK}"'.encode()
    return payload


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    # json.loads keeps the last of two equal keys: the dropped one would stay unmasked.
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ValueError("duplicate key")
    return out


def _mask_json_document(payload: bytes) -> bytes | None:
    """Mask the JSON document in `payload` string by string; None if there is none to read."""
    try:
        text = payload.decode("utf-8")
        start = text.index("{")
        if _COMMAND_SECRET_RE.search(text[:start]):
            return None  # the brace is part of the secret, not the start of a document
        document = json.loads(text[start:], object_pairs_hook=_unique_keys)
        if not isinstance(document, dict):
            return None
        masked = _mask_json_strings(document)
        if masked == document:
            return payload
        dumped = json.dumps(masked, separators=(",", ":"), ensure_ascii=False)
    except (ValueError, RecursionError):
        return None
    # A lone surrogate cannot be encoded; written as `\udXXX` it stays the same JSON.
    return (text[:start] + dumped).encode("utf-8", errors="backslashreplace")


def _mask_wire_commands(payload: bytes) -> bytes:
    """Mask command text: inside a JSON document string by string, else per NUL segment."""
    document = _mask_json_document(payload)
    if document is not None:
        return document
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
    registers = _WIRE_KEY_RE.sub(_mask_wire_key, _cut_at_secret_container(payload))
    masked = _mask_wire_commands(registers)
    return payload if masked == payload else masked


_CONSOLE_PIN_RE = re.compile(r"(?P<head>BTCODE\s+|PassKeyRequest\s*<)(?P<pin>\d+)", re.IGNORECASE)


def _mask_console_pin(match: re.Match[str]) -> str:
    # 0 = no PIN set, kept so "unset" stays visible. No int(): it refuses very long numbers.
    if not match.group("pin").strip("0"):
        return match.group(0)
    return f"{match.group('head')}{MASK}"


def _mask_log_text(text: str) -> str:
    masked = redact_wire_payload(text.encode("utf-8")).decode("utf-8", errors="replace")
    return _CONSOLE_PIN_RE.sub(_mask_console_pin, masked)


_NEW_MARKER_RE = re.compile(r"(?<![^ \t])~\d{1,3} ")
# Looser than the old PIN rule: any punctuation may stand between label and digits.
_NEW_PIN_RE = re.compile(r"(?P<head>(?:BTCODE|PassKeyRequest)[\W_]*)(?P<pin>\d+)", re.IGNORECASE)
_WITHHELD = "[line withheld: secret masking failed]"


def _mask_new_text(text: str) -> str:
    # A final `>` closes an echo `ONE:<...>`; without a `<` before the command it
    # is part of the password, so it is hidden from the rule that would spare it.
    probe = text
    if text.endswith(">"):
        command = _COMMAND_SECRET_RE.search(text)
        if command and "<" not in text[: command.start()]:
            probe = text[:-1] + "\x01"
    masked = _NEW_PIN_RE.sub(_mask_console_pin, _mask_log_text(probe))
    if probe != text and masked.endswith("\x01"):
        masked = masked[:-1] + ">"
    return masked


def _redact_line(text: str) -> str:
    marker = _NEW_MARKER_RE.search(text)
    if marker is None:
        return _mask_log_text(text)
    stamped = _START_RE.match(text)
    if stamped is None or stamped.start(1) - 1 != marker.start():
        # Likely an old line that only mentions the marker, maybe after the start of
        # a secret: the old rules go over all of it first, so nothing they hide is lost.
        text = _mask_log_text(text)
        marker = _NEW_MARKER_RE.search(text)
        if marker is None:
            return text
    # What is left before the marker is a time stamp or already masked.
    start = marker.start()
    return text[:start] + redact_new_line(text[start:], _mask_new_text, _is_secret_key)


def redact_console_line(text: str) -> str:
    """Mask secrets on one DBG console line. Never raises.

    Command arguments (`redact_command_text`), the 6-digit PIN the node prints as
    `BTCODE <n>` (`--info` reply) and `PassKeyRequest <n>`, and BPIN/WSPWD/PW values
    inside any JSON register text (`--bledebug on` prints whole `D{...}` frames).
    """
    try:
        return _redact_line(text)
    except Exception as exc:
        # Radio input must not end the console session, and an unmasked line must not
        # pass. The type only: a codec or int() message quotes the line.
        logger.warning("console line withheld, masking failed (%s)", type(exc).__name__)
        return _WITHHELD

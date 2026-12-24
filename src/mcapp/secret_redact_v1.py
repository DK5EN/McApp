"""Secret masking for console lines of the new log format (`~<n> ` marker).

Called only by `secret_redact`, which owns the rules for command text and
registers and passes them in, so this module does not import it back.

A new line escapes its one quoted value, so there the value is unescaped, masked
and escaped again: the closing quote survives (else the line reads as cut) and
JSON inside the text is found. An unquoted value holds no space: the node writes
`_` for it. This runs on the raw line, before any parser, so no secret reaches
its fields.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from functools import partial

MASK = "***"

# Dash folding of command_dash.h: ASCII '-', U+2010..U+2015, U+2212, U+FE63, U+FF0D.
_DASH = "\\-\u2010-\u2015\u2212\ufe63\uff0d"
_DASH_UNI = "\u2010-\u2015\u2212\ufe63\uff0d"
FOLDED = rf"(?<![^ \t])(?:[{_DASH_UNI}][{_DASH}]?|[{_DASH}][{_DASH_UNI}])(?=[a-z])"  # folds to `--`

# Only the last value of a line can be quoted, and a bare value holds no space.
_QUOTED_OPEN_RE = re.compile(r' (?P<name>[A-Za-z0-9_]{1,40})="')
_BARE_PAIR_RE = re.compile(r'(?<= )(?P<name>[A-Za-z0-9_]{1,40})=(?P<value>[^" ][^ ]*)')
_ESCAPE_RE = re.compile(r'((?:\\x[0-9A-Fa-f]{2})+)|\\(["\\])')
_CONTROL_RE = re.compile("[\x00-\x1f\x7f-\x9f\u2028\u2029]")
_CUT_ESCAPE_RE = re.compile(r"(?<!\\)((?:\\\\)*)\\(?:x[0-9A-Fa-f]?)?\Z")
# The lookbehind keeps a long run of backslashes linear.
_NESTED_KEY_RE = re.compile(r'(?<!\\)\\+"(?P<key>[A-Za-z0-9_]{1,24})\\+"\s*:\s*')
_BARE_KEY_RE = re.compile(r'"(?P<key>[A-Za-z0-9_]{1,24})"[_\s]*:[_\s]*')
# Both quotes carry the same escaping, else the second one belongs to the value.
_UNSET_RE = re.compile(r'(\\*)"\1"|0(?![0-9])')
_BARE_COMMAND_RE = re.compile(
    rf"(?P<cmd>(?:--|{FOLDED})(?:webpwd|passwd|btcode|setpwd|aprsis_+pass)_+)(?P<arg>[^ ]+)",
    re.IGNORECASE,
)

SecretKey = Callable[[str], bool]


def _unescape(text: str) -> str:
    def _plain(match: re.Match[str]) -> str:
        run, char = match.groups()
        if run is None:
            return str(char)
        return bytes.fromhex(run.replace("\\x", "")).decode("utf-8", errors="replace")

    return _ESCAPE_RE.sub(_plain, text)


def _escape(text: str) -> str:
    text = text.replace("\\", "\\\\").replace('"', '\\"')
    return _CONTROL_RE.sub(lambda m: "".join(f"\\x{b:02x}" for b in m[0].encode("utf-8")), text)


def _is_secret_value(name: str, value: str, is_secret_key: SecretKey) -> bool:
    """Whether the value called `name` on a line is a set secret."""
    upper = name.upper()
    if value in ("", "none"):
        return False
    if upper in ("BPIN", "BTCODE"):
        return value != "0"
    if upper == "PW":  # AL.PW is a 0/1 flag, SW.PW the WLAN password
        return value not in ("0", "1")
    if upper == "TOKEN" and value.isdigit():  # `tx.ext` counts with it
        return False
    return is_secret_key(name)


def _mask_keys(value: str, key_re: re.Pattern[str], is_secret_key: SecretKey) -> str:
    """JSON that no parser here reads: from a set secret on, mask everything."""
    for match in key_re.finditer(value):
        key = match.group("key")
        start = match.end()
        if key.upper() == "PW" and value[start : start + 1].isdigit():  # AL.PW is a flag
            continue
        if (key.upper() == "PW" or is_secret_key(key)) and not _UNSET_RE.match(value, start):
            return value[:start] + MASK
    return value


def _mask_pair(match: re.Match[str], is_secret_key: SecretKey) -> str:
    name, value = match.group("name", "value")
    if _is_secret_value(name, value, is_secret_key):
        return f"{name}={MASK}"
    value = _mask_keys(value, _NESTED_KEY_RE, is_secret_key)
    return f"{name}={_mask_keys(value, _BARE_KEY_RE, is_secret_key)}"


def _mask_bare_command(match: re.Match[str]) -> str:
    if match.group("arg").lower() == "none":
        return match.group(0)
    return f"{match.group('cmd')}{MASK}"


def redact_new_line(line: str, mask_text: Callable[[str], str], is_secret_key: SecretKey) -> str:
    """Mask one line that starts with the marker. `mask_text` holds the rules for plain text."""
    opened = _QUOTED_OPEN_RE.search(line)
    cut = opened.end() if opened else len(line)
    # Before `mask_text`: its register rule would take the first part of a bare JSON
    # value only, and the rest would then look handled.
    head = _BARE_PAIR_RE.sub(partial(_mask_pair, is_secret_key=is_secret_key), line[:cut])
    head = _BARE_COMMAND_RE.sub(_mask_bare_command, mask_text(head))
    # A command in the head that swallowed the opening quote takes the value with it.
    if not opened or not head.endswith('="'):
        return head
    body = line[cut:]
    content = body.rstrip(" \t")
    before = content[:-1]
    closed = content.endswith('"') and (len(before) - len(before.rstrip("\\"))) % 2 == 0
    content = before if closed else body
    tail = body[len(content) :]
    value = _unescape(content if closed else _CUT_ESCAPE_RE.sub(r"\1", content))
    if _is_secret_value(opened.group("name"), value, is_secret_key):
        return head + MASK + tail
    masked = _mask_keys(mask_text(value), _NESTED_KEY_RE, is_secret_key)
    return head + (body if masked == value else _escape(masked) + tail)

#!/usr/bin/env python3
"""Built-in test suite for the pure parsing helpers in ``udp_handler``.

Companion to ``udp_handler_tests.run_startup_tests()`` (which only covers the listen
loop's exception recovery and signal writing). This suite exercises the
standalone parsing helpers that had no coverage before:

* ``try_repair_json`` — bounded malformed-JSON repair (CO-08 cap).
* ``decode_and_filter`` (``mcapp.text_decode``) — the inbound charset policy:
  UTF-8 with a per-byte CP1252 fallback, then a narrow unsafe-codepoint filter.
* ``_normalize_altitude_to_meters`` — APRS feet → meters conversion.
* ``_undouble_aprs_symbol_escapes`` — the MeshCom firmware's double-escaped
  backslash on the alternate APRS symbol table (see ``aprs-escape-bug.md``),
  both as a unit and end-to-end through ``_process_received_message``.
* ``_unescape_firmware_msg_body`` — the SAME firmware double-escape, one field
  over: ``sendExtern()`` runs a text message's body through ``strEsc()`` before
  ArduinoJson escapes it again, so a user's quotes reached the UI with a stray
  backslash in front of each. Also covered as a unit and end-to-end. The two
  normalizers pull in opposite directions on the same character, which is why
  both carry ``type``-scoped cases: a ``pos`` payload's lone backslash is a real
  APRS table id and must survive the msg-body pass untouched.
* ``_strip_non_scalar_fields`` — the container-shaped-value guard that runs at
  the same ingress choke point, again both as a unit and end-to-end.
* The ``NODE-<octet>`` pseudo-callsign derivation inside
  ``UDPHandler._process_received_message``.

``*_tests.py`` now carries the same per-file ruff relief as ``tests.py`` and
``test_*.py`` (see ``[tool.ruff.lint.per-file-ignores]``). This suite predates that
and still avoids what the relief permits: no bare ``assert`` (booleans in a results
list instead, which is what the startup runner reports on) and named constants for
magic numbers. Keep it that way — the results-list style is what makes each case
print its own PASS/FAIL label.

All timestamps in the wire format are milliseconds.
"""

from __future__ import annotations

import json
import logging
import tempfile
from pathlib import Path
from typing import Any

from .schemas import SendMessageRequest
from .text_decode import decode_and_filter, filter_unsafe
from .udp_handler import (
    MAX_JSON_REPAIR_ATTEMPTS,
    UDPHandler,
    _normalize_altitude_to_meters,
    _strip_non_scalar_fields,
    _undouble_aprs_symbol_escapes,
    _unescape_firmware_msg_body,
    normalize_extudp_ack,
    try_repair_json,
)
from .udp_handler import (
    logger as _udp_handler_logger,
)

# 1000 ft rounds to 305 m (feet times FEET_TO_METERS, then rounded to an int).
EXPECTED_METERS_FROM_1000_FEET = 305
# 500 ft rounds to 152 m.
EXPECTED_METERS_FROM_500_FEET = 152

# More stray bytes than the repair cap can chew through in one datagram, so the
# helper must give up rather than loop; sized well past MAX_JSON_REPAIR_ATTEMPTS.
_JUNK_BEYOND_BOUND = MAX_JSON_REPAIR_ATTEMPTS * 2

# Extern-UDP listen port; only used to shape a realistic sender address tuple.
_SENDER_PORT = 1799

# --- send_message wire-frame guard (extudp_functions.cpp getExtern()'s 1..9
#     char dst / 1..150 byte msg acceptance range, and the node's
#     snprintf(val, 160, ":{%s}%s", dst, msg) clipping capacity) -----------
_MAX_DST_LEN = 9  # firmware getExtern() dst acceptance range is 1..9 chars
_MAX_MSG_BYTES = 150  # firmware getExtern() msg acceptance range is 1..150 bytes
# 3 literal ':'/'{'/'}' bytes + dst + msg must fit the node's 160-byte
# snprintf buffer minus its NUL terminator (159 content bytes).
_MAX_WIRE_FRAME_BYTES = 159
_WIRE_FRAME_OVERHEAD = 3

# --- APRS symbol double-escape (aprs-escape-bug.md) ------------------------
# Everything below is built from chr(92) rather than backslash literals on
# purpose: in Python source the wrong value is written "\\\\" and the right one
# "\\", which differ by two easily-miscounted characters. Spelling them as
# "one backslash" and "two backslashes" — and asserting on len() — lets a
# reviewer tell them apart without counting escapes.
_BACKSLASH = chr(92)
_ONE_CHAR = 1
_TWO_CHARS = 2
# What APRS defines and what the frontend can resolve: the alternate symbol table.
_APRS_ALTERNATE_TABLE = _BACKSLASH
# What sendExtern() actually puts on :1799 today — hand-escaped, then escaped
# again by ArduinoJson, so json.loads yields two characters.
_FIRMWARE_DOUBLED_BACKSLASH = _BACKSLASH * _TWO_CHARS

_SYMBOL_GROUP_FIELD = "aprs_symbol_group"
_SYMBOL_CODE_FIELD = "aprs_symbol"

# Values that must survive untouched.
_APRS_PRIMARY_TABLE = "/"
_APRS_OVERLAY_ID = "G"  # a legitimate single-char overlay, not corruption
_OEVSV_INTERNET_ALIAS = "KFR"  # the oevsv.at feed's alias; never reaches :1799
_APRS_SYMBOL_CODE_HOUSE = "-"  # DL2JA-2's symbol code in the capture below
# Attacker-shaped JSON off an unauthenticated socket: a number where the wire
# contract promises a string.
_NON_STRING_SYMBOL_VALUE = 7
# A longer string that merely CONTAINS two backslashes. Pins the exact-match
# choice: str.replace() would mangle this, the implemented equality check
# leaves it alone.
_TEXT_CONTAINING_DOUBLED_BACKSLASH = f"pre{_FIRMWARE_DOUBLED_BACKSLASH}post"

# Verbatim live capture, Extern-UDP :1799 from DK5EN-98 (192.168.68.57): a
# position beacon relayed via DM6CS-12,DF2SI-12,DL2JA-2, the station that
# renders as a grey "?" instead of the blue house. Written as a RAW bytes
# literal, so what stands here is byte-for-byte what the socket delivered —
# four 0x5C bytes for the symbol group, which json.loads collapses to the two
# characters the firmware wrongly emitted. `_test_aprs_escape_end_to_end`
# re-checks that decode, so a typo here fails loudly instead of quietly making
# the end-to-end case pass for the wrong reason.
_DOUBLED_POS_DATAGRAM = (
    rb'{"src_type":"lora","type":"pos","src":"DM6CS-12,DF2SI-12,DL2JA-2",'
    rb'"msg":"","lat":48.2454,"lat_dir":"N","long":11.3693,"long_dir":"E",'
    rb'"aprs_symbol":"-","aprs_symbol_group":"\\\\","hw_id":3,'
    rb'"msg_id":"46494345","alt":1621,"batt":83,"firmware":35,"fw_sub":"p",'
    rb'"rssi":-109,"snr":-4}'
)
# The capture's sender: a trusted private IPv4, so the outbound-target learning
# path runs — hence the temp `runtime_state_path` at the call site.
_CAPTURE_SENDER_IP = "192.168.68.57"
# `src` for the synthetic telemetry frame; telemetry never carries a symbol on
# the real wire, so this fixture exists only to prove the normalizer runs ABOVE
# the tele/msg branch rather than inside one of them.
_TELE_SRC_CALLSIGN = "DK5EN-98"

# --- non-scalar guard (`_strip_non_scalar_fields`) -------------------------
# Every top-level field of the Extern-UDP wire format is a JSON scalar, so
# json.loads can only produce a dict or a list on top of them — and both used to
# travel down into `store_message` and die on the SQLite bind AFTER
# `_ingest_signal` had already committed, leaving the station row
# HALF-POPULATED (rssi/snr, no coordinates, no symbol). The guard drops the
# offending FIELD, not the datagram, so a legitimate frame that picked up one
# junk key still delivers its position.
#
# Both container shapes need a fixture: a dict and a list fail differently in
# SQLite and an `isinstance` written against only one of them would pass here.
_CONTAINER_DICT_VALUE = {"nested": 1}
_CONTAINER_LIST_VALUE = [1, 2]
# `extras` is the ONE allowlisted container key — `storage/ingest.store_telemetry`
# merges it when it is a dict. Dropping it would turn this guard into silent
# telemetry loss the day a sender does send it.
_ALLOWLISTED_CONTAINER_FIELD = "extras"
_EXTRAS_VALUE = {"CO2": 412.0}
# JSON scalars, all of which must survive. `None` and `True` are the two that a
# naive `isinstance(value, (str, int, float))` check would silently drop.
_SCALAR_FIELD_VALUES: tuple[tuple[str, Any], ...] = (
    ("src", "DL2JA-2"),
    ("hw_id", 3),
    ("lat", 48.2454),
    ("gw", True),
    ("alt", None),
)


class _CaptureRouter:
    """Minimal stand-in for ``MessageRouter`` that records ``publish`` calls."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict[str, Any]]] = []

    async def publish(self, source: str, event: str, message: dict[str, Any]) -> None:
        self.calls.append((source, event, message))


def _test_try_repair_json() -> list[tuple[str, bool]]:
    results: list[tuple[str, bool]] = []

    # (a) A valid datagram passes through unchanged.
    expected_valid = {"a": 1}
    passthrough = try_repair_json('{"a": 1}')
    results.append(
        ("try_repair_json: valid datagram passes through unchanged", passthrough == expected_valid)
    )

    # (b) A datagram with a couple of stray trailing chars is repaired correctly.
    repaired = try_repair_json('{"type": "tele"}%%')
    results.append(("try_repair_json: few stray chars repaired", repaired == {"type": "tele"}))

    # (c) A datagram needing MORE removals than the cap is dropped, NOT looped
    #     forever. The helper strips exactly MAX_JSON_REPAIR_ATTEMPTS characters
    #     (each stray byte errors at the same position) then returns the failure
    #     sentinel with the residual text still present — asserting the residual
    #     length proves the bound was enforced.
    base = '{"a": 1}'
    junk_datagram = base + "X" * _JUNK_BEYOND_BOUND
    leftover = _JUNK_BEYOND_BOUND - MAX_JSON_REPAIR_ATTEMPTS
    expected_sentinel = {
        "raw_text": base + "X" * leftover,
        "error": "invalid_json_repair_failed",
    }
    dropped = try_repair_json(junk_datagram)
    results.append(
        (
            (
                "try_repair_json: >bound repairs dropped after exactly "
                "MAX_JSON_REPAIR_ATTEMPTS removals"
            ),
            dropped == expected_sentinel,
        )
    )

    # (d) REGRESSION: valid JSON that is not an object must NOT be returned as-is.
    #     try_repair_json is annotated `-> dict[str, Any]` and every caller relies on
    #     that, but json.loads happily returns a list/int/str. A bare `5` datagram to
    #     :1799 used to reach `message["timestamp"] = now_ms()` and raise TypeError on
    #     every packet — an unauthenticated remote log flood. Each of these must come
    #     back as the non-object sentinel dict instead.
    for label, wire in (("list", "[1, 2, 3]"), ("int", "5"), ("string", '"msg"')):
        non_object = try_repair_json(wire)
        results.append(
            (
                f"try_repair_json: bare JSON {label} returns the non-object sentinel dict",
                isinstance(non_object, dict)
                and non_object.get("error") == "invalid_json_not_an_object",
            )
        )
    return results


def _test_decode_and_filter() -> list[tuple[str, bool]]:
    """``decode_and_filter`` (``mcapp.text_decode``) is the CP1252-tolerant
    replacement for the old UTF-8-only, whitelist-filtered ``strip_invalid_utf8``.
    Some assertions below change BY DESIGN now that invalid UTF-8 is recovered
    as CP1252 instead of being dropped -- each says so at the point it differs.
    The rest are unchanged: they pin behaviour the new policy still needs
    (rejecting Cc/Cf/Cs/Co/Cn, keeping the emoji-sequence glue).
    """
    results: list[tuple[str, bool]] = []

    # Valid UTF-8 with real umlauts and ß survives intact -- untouched, not merely
    # whitelisted.
    kept = "Grüße äöüÄÖÜ ß"
    results.append(
        ("decode_and_filter: umlauts and ß kept", decode_and_filter(kept.encode()) == kept)
    )

    # A private-use codepoint decodes fine but is rejected (Co is a rejected category).
    results.append(
        (
            "decode_and_filter: private-use char dropped",
            decode_and_filter("AB".encode()) == "AB",
        )
    )

    # CHANGED BY DESIGN: bytes invalid as UTF-8 are no longer dropped -- each is
    # recovered per-byte as CP1252. 0xFF -> ÿ, 0xFE -> þ.
    results.append(
        (
            "decode_and_filter: invalid UTF-8 bytes recovered as CP1252, not dropped",
            decode_and_filter(b"ok\xff\xfe!") == "okÿþ!",
        )
    )

    # CHANGED BY DESIGN: a lone surrogate (encoded via surrogatepass) is still
    # rejected by UTF-8, but each of its 3 bytes is now re-read as CP1252
    # individually rather than deleted wholesale.
    surrogate_bytes = b"ok" + "\ud83d".encode("utf-8", "surrogatepass")
    results.append(
        (
            "decode_and_filter: undecodable surrogate bytes recovered per-byte as CP1252",
            decode_and_filter(surrogate_bytes) == "okí ½",
        )
    )

    # The emoji-sequence glue survives. Regression for 2026-08-30: only U+FE0F was
    # whitelisted, so the Extern-UDP copy of an outgoing 🙋‍♂️ arrived as
    # two separate glyphs while the BLE copy of the same msg_id -- which never passes
    # through this filter -- was intact. Each of these joins its neighbours into one
    # grapheme; dropping it splits a sequence rather than removing a character.
    glue_cases = [
        ("ZWJ sequence", "\U0001f64b\u200d\u2642\ufe0f Medium Rare"),
        ("keycap sequence", "1\ufe0f\u20e3"),
        ("text presentation selector", "\u2764\ufe0e"),
        (
            "subdivision flag tag sequence",
            "\U0001f3f4\U000e0067\U000e0062\U000e0073\U000e0063\U000e0074\U000e007f",
        ),
    ]
    for label, text in glue_cases:
        results.append(
            (
                f"decode_and_filter: {label} kept intact",
                decode_and_filter(text.encode()) == text,
            )
        )

    # An unrelated Cf format character is still dropped: the blacklist stays
    # narrow, not widened to every invisible codepoint.
    results.append(
        (
            "decode_and_filter: unrelated format char still dropped",
            decode_and_filter("a\u200bb".encode()) == "ab",
        )
    )

    # --- new coverage for the CP1252 fallback and the widened charset --------

    # NEW: single CP1252/Latin-1 bytes on the wire (PinPoint et al. send "über"
    # as b"\xfc") are recovered instead of being silently deleted.
    results.append(
        (
            "decode_and_filter: CP1252 single-byte umlauts recovered (Grüße)",
            decode_and_filter(b"Gr\xfc\xdfe") == "Grüße",
        )
    )

    # NEW: valid UTF-8 round-trips unchanged -- the CP1252 fallback only ever
    # fires on bytes UTF-8 itself rejects.
    results.append(
        (
            "decode_and_filter: valid UTF-8 round-trips untouched",
            decode_and_filter("Grüße".encode()) == "Grüße",
        )
    )

    # NEW: a mixed payload keeps BOTH halves -- a valid UTF-8 "ü" and a raw
    # CP1252 "ü" byte in the same datagram must both survive.
    results.append(
        (
            "decode_and_filter: mixed valid-UTF-8 + raw-CP1252 payload keeps both halves",
            decode_and_filter(b"\xc3\xbcber \xfcber") == "über über",
        )
    )

    # NEW: the five bytes undefined in CP1252 become U+FFFD (the registered
    # error handler's own "replace" fallback), never a silent deletion.
    results.extend(
        (
            (
                f"decode_and_filter: CP1252-undefined byte 0x{undefined_byte:02X} -> "
                "U+FFFD, not dropped"
            ),
            decode_and_filter(bytes([undefined_byte])) == "�",
        )
        for undefined_byte in (0x81, 0x8D, 0x8F, 0x90, 0x9D)
    )

    # NEW: characters the OLD whitelist silently deleted now survive -- it never
    # enumerated Ç/Ñ/ø/æ/þ/ý (Nordic/Icelandic/French letters), nor a combining
    # accent from a decomposed (NFD) string.
    kept_chars = "Ç Ñ ø æ þ ý"
    results.append(
        (
            "decode_and_filter: characters the old whitelist dropped now survive",
            decode_and_filter(kept_chars.encode()) == kept_chars,
        )
    )
    decomposed_u = "ü"  # "ü" as NFD: 'u' + COMBINING DIAERESIS
    results.append(
        (
            "decode_and_filter: a decomposed (NFD) combining accent survives",
            decode_and_filter(decomposed_u.encode()) == decomposed_u,
        )
    )

    # NEW: C0 control characters are still dropped (Cc is a rejected category).
    results.append(
        (
            "decode_and_filter: C0 control characters still dropped",
            decode_and_filter(b"a\x01\x02b") == "ab",
        )
    )
    return results


async def _drive_datagram(datagram: bytes) -> dict[str, Any]:
    """Push one raw datagram through ``UDPHandler._process_received_message``
    with a fake router and return the last published message (``{}`` if none)."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        router = _CaptureRouter()
        handler = UDPHandler(
            listen_port=0,
            target_host="127.0.0.1",
            target_port=0,
            message_router=router,
            runtime_state_path=Path(tmp_dir) / "runtime.json",
        )
        try:
            await handler._process_received_message(datagram, (_CAPTURE_SENDER_IP, _SENDER_PORT))
        finally:
            handler.send_socket.close()
    return router.calls[-1][2] if router.calls else {}


async def _test_hardware_fields_end_to_end() -> list[tuple[str, bool]]:
    """Firmware handover 2026-09-16: Extern-UDP TEXT frames now carry ``hw_id``,
    ``lora_mod`` and ``max_hop`` next to ``firmware``/``fw_sub``. Three shapes
    must all publish cleanly: the new frame (ints, ``lora_mod`` masked to its
    modulation nibble even if the firmware ships the packed byte), the OLD frame
    with none of the keys (nothing invented, nothing raised), and junk values
    (a string, a bool, an explicit null: key dropped, frame kept). Detection is
    by key presence — there is no protocol version field."""
    results: list[tuple[str, bool]] = []
    base = (
        b'{"src_type":"lora","type":"msg","src":"DL1UDO-12,DO8RE-12,DB0ED-99","dst":"26299",'
        b'"msg":"hw test","msg_id":"920550A2","firmware":35,"fw_sub":"t","rssi":-121,"snr":-10'
    )
    new_frame = base + b',"hw_id":43,"lora_mod":131,"max_hop":4}'
    old_frame = base + b"}"
    junk_frame = base + b',"hw_id":"x","lora_mod":true,"max_hop":null}'

    new = await _drive_datagram(new_frame)
    results.append(
        (
            "hw fields e2e: new text frame publishes hw_id/max_hop as ints and lora_mod masked",
            new.get("hw_id") == 43 and new.get("max_hop") == 4 and new.get("lora_mod") == 3,
        )
    )
    results.append(
        (
            "hw fields e2e: the frame's existing fields survive the normaliser",
            new.get("firmware") == 35 and new.get("rssi") == -121 and new.get("msg") == "hw test",
        )
    )
    old = await _drive_datagram(old_frame)
    results.append(
        (
            "hw fields e2e: old text frame without the keys publishes with none of them present",
            bool(old)
            and old.get("msg") == "hw test"
            and not ({"hw_id", "lora_mod", "max_hop"} & set(old)),
        )
    )
    junk = await _drive_datagram(junk_frame)
    results.append(
        (
            "hw fields e2e: junk hw values drop only the key, the frame still publishes",
            junk.get("msg") == "hw test" and not ({"hw_id", "lora_mod", "max_hop"} & set(junk)),
        )
    )
    return results


async def _test_decode_and_filter_end_to_end() -> list[tuple[str, bool]]:
    """Datagram-level regression: the helper-level cases above only prove
    ``decode_and_filter`` itself is correct, not that the wire path actually
    calls it. Drives raw bytes through ``UDPHandler._process_received_message``
    and asserts on what reached the fake router, mirroring
    ``_test_aprs_escape_end_to_end`` / ``_test_msg_escape_end_to_end``. A
    datagram whose ``msg`` value carries a raw CP1252 0xFC byte must arrive as
    "ü" in the published message.
    """
    results: list[tuple[str, bool]] = []

    # Built by hand (not json.dumps) because 0xFC is not valid UTF-8 on its own
    # and json.dumps can only emit valid UTF-8 -- this is exactly the byte
    # sequence a raw firmware datagram puts on the wire.
    datagram = b'{"src_type":"node","type":"msg","src":"DK5EN-98","dst":"20","msg":"Gr\xfc\xdfe"}'

    with tempfile.TemporaryDirectory() as tmp_dir:
        router = _CaptureRouter()
        handler = UDPHandler(
            listen_port=0,
            target_host="127.0.0.1",
            target_port=0,
            message_router=router,
            runtime_state_path=Path(tmp_dir) / "runtime.json",
        )
        try:
            await handler._process_received_message(datagram, (_CAPTURE_SENDER_IP, _SENDER_PORT))
        finally:
            handler.send_socket.close()

    published: dict[str, Any] = router.calls[-1][2] if router.calls else {}
    label = (
        "decode_and_filter e2e: a raw CP1252 byte in the wire datagram's msg field "
        "arrives as the recovered character, not deleted"
    )
    results.append((label, bool(router.calls) and published.get("msg") == "Grüße"))
    return results


def _test_normalize_altitude() -> list[tuple[str, bool]]:
    results: list[tuple[str, bool]] = []

    msg_1000 = {"alt": 1000}
    _normalize_altitude_to_meters(msg_1000)
    results.append(
        (
            "_normalize_altitude_to_meters: 1000 ft -> 305 m",
            msg_1000["alt"] == EXPECTED_METERS_FROM_1000_FEET,
        )
    )

    msg_500 = {"alt": 500}
    _normalize_altitude_to_meters(msg_500)
    results.append(
        (
            "_normalize_altitude_to_meters: 500 ft -> 152 m",
            msg_500["alt"] == EXPECTED_METERS_FROM_500_FEET,
        )
    )

    # alt == 0 is falsy, so the guard leaves it untouched (no 0 → 0 conversion).
    msg_zero = {"alt": 0}
    expected_zero = {"alt": 0}
    _normalize_altitude_to_meters(msg_zero)
    results.append(
        (
            "_normalize_altitude_to_meters: alt=0 left unchanged (falsy guard)",
            msg_zero == expected_zero,
        )
    )

    # No alt key: nothing added, message untouched.
    msg_missing = {"type": "tele"}
    _normalize_altitude_to_meters(msg_missing)
    results.append(
        ("_normalize_altitude_to_meters: missing alt untouched", "alt" not in msg_missing)
    )
    return results


async def _test_pseudo_callsign() -> list[tuple[str, bool]]:
    """`_process_received_message` also runs the outbound-target LEARNING path
    (`udp_handler._learn_target_from_source`), and `192.168.68.88` below is a
    trusted private IPv4 inside the operator's real subnet — so these two
    fixtures reach the code that persists `MESHCOM_IOT_TARGET`.

    `runtime_state_path` is therefore passed explicitly into a temp dir. It is
    belt-and-braces since `UDPHandler`'s default is now `None` = "never
    persist", but the seam is spelled out at the call site so the next reader
    does not have to know that to see this is safe: a test must never be able
    to write real production state (`/var/lib/mcapp/runtime.json`).
    """
    results: list[tuple[str, bool]] = []

    tele = json.dumps({"type": "tele", "value": 1}).encode()

    with tempfile.TemporaryDirectory() as tmp_dir:
        runtime_path = Path(tmp_dir) / "runtime.json"

        # IPv4 sender without src → NODE-<last octet>, telemetry published.
        ipv4_router = _CaptureRouter()
        handler4 = UDPHandler(
            listen_port=0,
            target_host="127.0.0.1",
            target_port=0,
            message_router=ipv4_router,
            runtime_state_path=runtime_path,
        )
        ipv4_addr = ("192.168.68.88", _SENDER_PORT)
        try:
            # White-box: drive the embedded NODE-<octet> derivation directly.
            await handler4._process_received_message(tele, ipv4_addr)
            derived_ok = (
                bool(ipv4_router.calls) and ipv4_router.calls[-1][2].get("src") == "NODE-88"
            )
        finally:
            handler4.send_socket.close()
        results.append(("pseudo-callsign: IPv4 sender without src -> NODE-<octet>", derived_ok))

        # IPv6 sender → no last octet, telemetry skipped (nothing published).
        ipv6_router = _CaptureRouter()
        handler6 = UDPHandler(
            listen_port=0,
            target_host="127.0.0.1",
            target_port=0,
            message_router=ipv6_router,
            runtime_state_path=runtime_path,
        )
        ipv6_addr = ("fe80::1", _SENDER_PORT)
        try:
            # White-box: drive the IPv6 skip path directly.
            await handler6._process_received_message(tele, ipv6_addr)
            skipped_ok = not ipv6_router.calls
        finally:
            handler6.send_socket.close()
        results.append(("pseudo-callsign: IPv6 sender skipped (no publish)", skipped_ok))
    return results


def _apply_undouble(message: dict[str, Any]) -> bool:
    """Run the normalizer and report whether it survived, instead of letting an
    exception abort the whole suite.

    The "absent field" and "non-string value" cases exist precisely because the
    payload is attacker-shaped JSON off an unauthenticated socket: a missing key
    or an int where a string is due must be a silent no-op, never a
    KeyError/TypeError. If it ever raises, that has to print as one labelled
    FAIL line like every other case here rather than as a traceback that hides
    the cases after it.
    """
    try:
        _undouble_aprs_symbol_escapes(message)
    except Exception:
        return False
    return True


def _test_undouble_aprs_symbol_escapes() -> list[tuple[str, bool]]:
    """Unit cases for the firmware double-escape fix (``aprs-escape-bug.md``).

    MeshCom's ``sendExtern()`` hand-escapes a backslash and then lets
    ArduinoJson escape it a second time, so the alternate APRS symbol table
    arrives on :1799 as TWO characters where ONE is meant. Only that exact
    two-character value is rewritten — see the "unchanged" cases below for the
    values that must survive verbatim.
    """
    results: list[tuple[str, bool]] = []

    # (0) Guard the fixtures before any case leans on them: should the "doubled"
    #     and "single" constants ever collapse to the same value, every case
    #     below would pass vacuously.
    results.append(
        (
            "undouble fixtures: doubled value is 2 chars, alternate table is 1 char",
            len(_FIRMWARE_DOUBLED_BACKSLASH) == _TWO_CHARS
            and len(_APRS_ALTERNATE_TABLE) == _ONE_CHAR,
        )
    )

    # (1) THE BUG: a doubled symbol group collapses to the single character.
    group_doubled: dict[str, Any] = {_SYMBOL_GROUP_FIELD: _FIRMWARE_DOUBLED_BACKSLASH}
    _undouble_aprs_symbol_escapes(group_doubled)
    results.append(
        (
            "undouble: doubled aprs_symbol_group -> 1-char alternate table",
            group_doubled == {_SYMBOL_GROUP_FIELD: _APRS_ALTERNATE_TABLE}
            and len(group_doubled[_SYMBOL_GROUP_FIELD]) == _ONE_CHAR,
        )
    )

    # (2) The symmetric field. `escape_symbol` (extudp_functions.cpp:379) carries
    #     the identical hand-escape, so a `\` SYMBOL CODE is structurally exposed
    #     to the same bug. No station transmits one today — this case is what
    #     stops the field being "simplified" away for lack of a failing sample.
    symbol_doubled: dict[str, Any] = {_SYMBOL_CODE_FIELD: _FIRMWARE_DOUBLED_BACKSLASH}
    _undouble_aprs_symbol_escapes(symbol_doubled)
    results.append(
        (
            "undouble: doubled aprs_symbol -> 1-char alternate table (symmetric field)",
            symbol_doubled == {_SYMBOL_CODE_FIELD: _APRS_ALTERNATE_TABLE}
            and len(symbol_doubled[_SYMBOL_CODE_FIELD]) == _ONE_CHAR,
        )
    )

    # (3) Idempotence: an already-correct single backslash survives repeated
    #     application. The BLE path yields exactly this value, and the backfill
    #     may re-run, so a second pass must never eat the character.
    already_single: dict[str, Any] = {_SYMBOL_GROUP_FIELD: _APRS_ALTERNATE_TABLE}
    _undouble_aprs_symbol_escapes(already_single)
    _undouble_aprs_symbol_escapes(already_single)
    results.append(
        (
            "undouble: already 1-char backslash unchanged under repeat application",
            already_single == {_SYMBOL_GROUP_FIELD: _APRS_ALTERNATE_TABLE}
            and len(already_single[_SYMBOL_GROUP_FIELD]) == _ONE_CHAR,
        )
    )

    # (4)-(6) plus one bonus: everything that must survive verbatim.
    #     `KFR` is the oevsv.at internet feed's alias for the same backslash; it
    #     never appears on :1799 and is the frontend's concern, so pinning it as
    #     "unchanged" keeps a dead `KFR` branch out of this path. The last row
    #     pins the exact-match choice: `str.replace()` would mangle a longer
    #     string that merely contains two backslashes.
    for label, value in (
        ("primary table '/'", _APRS_PRIMARY_TABLE),
        ("valid overlay id 'G'", _APRS_OVERLAY_ID),
        ("oevsv.at alias 'KFR'", _OEVSV_INTERNET_ALIAS),
        ("longer text merely containing two backslashes", _TEXT_CONTAINING_DOUBLED_BACKSLASH),
    ):
        untouched: dict[str, Any] = {_SYMBOL_GROUP_FIELD: value}
        _undouble_aprs_symbol_escapes(untouched)
        results.append(
            (
                f"undouble: {label} left unchanged",
                untouched == {_SYMBOL_GROUP_FIELD: value},
            )
        )

    # (7) Neither field present: no KeyError, and no field conjured into being.
    #     Most frames on :1799 (tele, ack, non-position msg) look like this.
    absent: dict[str, Any] = {"type": "msg", "src": _TELE_SRC_CALLSIGN}
    expected_absent = {"type": "msg", "src": _TELE_SRC_CALLSIGN}
    absent_ok = _apply_undouble(absent)
    results.append(
        (
            "undouble: symbol fields absent -> no KeyError, no field invented",
            absent_ok and absent == expected_absent,
        )
    )

    # (8) Non-string value: no exception, value untouched.
    non_string: dict[str, Any] = {_SYMBOL_GROUP_FIELD: _NON_STRING_SYMBOL_VALUE}
    expected_non_string = {_SYMBOL_GROUP_FIELD: _NON_STRING_SYMBOL_VALUE}
    non_string_ok = _apply_undouble(non_string)
    results.append(
        (
            "undouble: non-string aprs_symbol_group -> no exception, value untouched",
            non_string_ok and non_string == expected_non_string,
        )
    )
    return results


def _test_unescape_firmware_msg_body() -> list[tuple[str, bool]]:
    """Unit cases for inverting the firmware's ``strEsc()`` on a text-message body.

    ``sendExtern()`` runs the body through ``strEsc`` (``extudp_functions.cpp:504``,
    definition at ``:645``), which prepends a backslash to every quote and every
    backslash, then hands the result to ArduinoJson, which escapes it a second time.
    After json.loads undoes ArduinoJson's layer, strEsc's layer is still there — and
    reached the UI verbatim. Reported as: the quotes around a word rendered with a
    stray backslash in front of each one.

    Same ``chr(92)`` discipline as the APRS block above, for the same reason: the
    difference between right and wrong here is one backslash, and a literal spells
    that difference in a way no reviewer can count reliably. ``_ESC`` below is the
    firmware's own rule, applied in Python, so the fixtures cannot drift from the
    algorithm they pin.

    The dangerous direction is OVER-stripping: ``pos`` payloads carry a genuine
    one-character backslash as the APRS alternate symbol-table id, and removing it
    would reintroduce exactly the bug ``_undouble_aprs_symbol_escapes`` exists to
    fix. Hence cases (4) and (5).
    """
    results: list[tuple[str, bool]] = []

    def _str_esc(text: str) -> str:
        """The firmware's strEsc, in Python: one backslash before a quote or backslash."""
        return "".join((_BACKSLASH + c) if c in ('"', _BACKSLASH) else c for c in text)

    # (1) The reported bug, rebuilt through the firmware's own rule.
    original = 'kann gut sein, dass die alles "aufheizen".'
    reported: dict[str, Any] = {"type": "msg", "msg": _str_esc(original)}
    # Guard the fixture itself: the input must really differ from the expected
    # output, or this case would pass on a normalizer that does nothing.
    fixture_ok = reported["msg"] != original and _BACKSLASH in reported["msg"]
    changed = _unescape_firmware_msg_body(reported)
    results.append(
        (
            "msg body: strEsc'd quotes -> bare quotes",
            fixture_ok and changed and reported["msg"] == original,
        )
    )

    # (2) Exactly invertible, including for text that ALREADY contained a backslash
    #     (which strEsc doubles). A naive str.replace chain gets this one wrong.
    with_backslash = "path C:" + _BACKSLASH + 'dir and a "quoted" word'
    round_trip: dict[str, Any] = {"type": "msg", "msg": _str_esc(with_backslash)}
    _unescape_firmware_msg_body(round_trip)
    results.append(
        (
            "msg body: strEsc round-trip restores text containing a backslash",
            round_trip["msg"] == with_backslash,
        )
    )

    # (3) Idempotence. A second pass must NOT keep eating backslashes: after the
    #     first pass no surviving backslash is followed by a quote or backslash.
    once: dict[str, Any] = {"type": "msg", "msg": _str_esc('say "hi"')}
    _unescape_firmware_msg_body(once)
    after_first = once["msg"]
    second_changed = _unescape_firmware_msg_body(once)
    results.append(
        (
            "msg body: second pass is a no-op, not a second strip",
            after_first == 'say "hi"' and not second_changed and once["msg"] == 'say "hi"',
        )
    )

    # (4) A `pos` payload is never strEsc'd (`:408` sets msg to the empty string);
    #     its lone backslash IS the APRS alternate table id and must survive.
    beacon_text = "!4824.47N" + _BACKSLASH + "01144.28E-MeshCom Freising"
    position: dict[str, Any] = {"type": "pos", "msg": beacon_text}
    pos_changed = _unescape_firmware_msg_body(position)
    results.append(
        (
            "msg body: type=pos untouched (APRS table id is not an escape)",
            not pos_changed
            and position["msg"] == beacon_text
            and position["msg"].count(_BACKSLASH) == _ONE_CHAR,
        )
    )

    # (5) Even inside a `msg`, a backslash NOT followed by a quote or backslash is
    #     data — strEsc could never have produced it. Leave it alone.
    lone_text = "grid JN58" + _BACKSLASH + "12 ok"
    lone: dict[str, Any] = {"type": "msg", "msg": lone_text}
    lone_changed = _unescape_firmware_msg_body(lone)
    results.append(
        (
            "msg body: lone backslash before a non-escapable char is preserved",
            not lone_changed and lone["msg"] == lone_text,
        )
    )

    # (6) Absent / non-string / backslash-free bodies: no exception, no field
    #     invented. Port 1799 is unauthenticated, so the payload is attacker-shaped.
    absent: dict[str, Any] = {"type": "msg"}
    non_string: dict[str, Any] = {"type": "msg", "msg": _NON_STRING_SYMBOL_VALUE}
    clean: dict[str, Any] = {"type": "msg", "msg": "nothing to do here"}
    tolerant = (
        not _unescape_firmware_msg_body(absent)
        and absent == {"type": "msg"}
        and not _unescape_firmware_msg_body(non_string)
        and non_string["msg"] == _NON_STRING_SYMBOL_VALUE
        and not _unescape_firmware_msg_body(clean)
        and clean["msg"] == "nothing to do here"
    )
    results.append(("msg body: absent/non-string/clean -> no exception, untouched", tolerant))

    return results


def _test_strip_non_scalar_fields() -> list[tuple[str, bool]]:
    """Unit cases for the container-shaped-value guard at the :1799 ingress.

    Port 1799 is unauthenticated, so the parsed datagram is attacker-shaped. The
    guard must reject the SHAPE (drop the field, keep the frame) rather than
    raise, and it must not sweep up the scalars or the one allowlisted container.
    """
    results: list[tuple[str, bool]] = []

    # (1) A dict where the wire format promises a scalar: field dropped, its name
    #     reported, and the rest of the datagram intact.
    with_dict: dict[str, Any] = {
        "type": "pos",
        "src": _TELE_SRC_CALLSIGN,
        _SYMBOL_GROUP_FIELD: _CONTAINER_DICT_VALUE,
    }
    dropped_dict = _strip_non_scalar_fields(with_dict)
    results.append(
        (
            "non-scalar: dict-valued aprs_symbol_group dropped, rest of the frame kept",
            dropped_dict == [_SYMBOL_GROUP_FIELD]
            and _SYMBOL_GROUP_FIELD not in with_dict
            and with_dict == {"type": "pos", "src": _TELE_SRC_CALLSIGN},
        )
    )

    # (2) The other container shape.
    with_list: dict[str, Any] = {"type": "pos", _SYMBOL_CODE_FIELD: _CONTAINER_LIST_VALUE}
    dropped_list = _strip_non_scalar_fields(with_list)
    results.append(
        (
            "non-scalar: list-valued aprs_symbol dropped",
            dropped_list == [_SYMBOL_CODE_FIELD] and _SYMBOL_CODE_FIELD not in with_list,
        )
    )

    # (3) `extras` is allowlisted and its dict must survive.
    with_extras: dict[str, Any] = {
        "type": "tele",
        _ALLOWLISTED_CONTAINER_FIELD: _EXTRAS_VALUE,
        "junk": _CONTAINER_DICT_VALUE,
    }
    dropped_extras = _strip_non_scalar_fields(with_extras)
    results.append(
        (
            (
                "non-scalar: 'extras' is allowlisted — its dict survives while a sibling "
                "container is still dropped"
            ),
            dropped_extras == ["junk"]
            and with_extras.get(_ALLOWLISTED_CONTAINER_FIELD) == _EXTRAS_VALUE,
        )
    )

    # (4) Every JSON scalar survives, including None and True.
    for field, value in _SCALAR_FIELD_VALUES:
        scalar_msg: dict[str, Any] = {field: value}
        dropped_scalar = _strip_non_scalar_fields(scalar_msg)
        results.append(
            (
                f"non-scalar: scalar field {field!r} ({type(value).__name__}) survives",
                dropped_scalar == [] and field in scalar_msg and scalar_msg[field] == value,
            )
        )

    # (5) Nothing to drop: the helper reports an empty list, invents no field.
    clean: dict[str, Any] = {"type": "pos", "src": _TELE_SRC_CALLSIGN}
    expected_clean = {"type": "pos", "src": _TELE_SRC_CALLSIGN}
    results.append(
        (
            "non-scalar: an all-scalar datagram is untouched and reports no drops",
            _strip_non_scalar_fields(clean) == [] and clean == expected_clean,
        )
    )
    return results


def _test_normalize_extudp_ack() -> list[tuple[str, bool]]:
    """Unit cases for the proposed extUDP delivery-status datagram (firmware
    proposal docs/ack-wer-hat-quittiert.md §6.3). The output must be the ingest
    ACK shape `ble_protocol.transform_ack` produces, and attribution must never
    decide whether the ACK survives."""
    results: list[tuple[str, bool]] = []

    full = normalize_extudp_ack(
        {"type": "ack", "msg_id": "1a2b3c4d", "status": 1, "from": "oe1xyz-12", "via": "LoRa"}
    )
    results.append(
        (
            "extUDP ack: full datagram -> ingest shape (upper-cased id, kind, from, via)",
            full
            == {
                "type": "ack",
                "src_type": "udp",
                "msg_id": "1A2B3C4D",
                "ack_type": 1,
                "ack_type_text": "Gateway ACK",
                "ack_from": "OE1XYZ-12",
                "ack_via": "lora",
            },
        )
    )
    bare = normalize_extudp_ack({"type": "ack", "msg_id": "1A2B3C4D", "status": 0})
    results.append(
        (
            "extUDP ack: from/via absent -> keys absent, not None",
            bare is not None and "ack_from" not in bare and "ack_via" not in bare,
        )
    )
    bad_from = normalize_extudp_ack(
        {"type": "ack", "msg_id": "1A2B3C4D", "status": 2, "from": "not a call", "via": "carrier"}
    )
    results.append(
        (
            "extUDP ack: bad from/via drops the fields, keeps the ACK",
            bad_from is not None
            and bad_from["ack_type"] == 2
            and "ack_from" not in bad_from
            and "ack_via" not in bad_from,
        )
    )
    results.append(
        (
            "extUDP ack: unusable msg_id (not 8 hex) -> None",
            normalize_extudp_ack({"type": "ack", "msg_id": "12345", "status": 1}) is None
            and normalize_extudp_ack({"type": "ack", "msg_id": "GGGGGGGG", "status": 1}) is None
            and normalize_extudp_ack({"type": "ack", "msg_id": 0x1A2B3C4D, "status": 1}) is None,
        )
    )
    results.append(
        (
            "extUDP ack: status outside 0..2, bool, or absent -> None",
            normalize_extudp_ack({"type": "ack", "msg_id": "1A2B3C4D", "status": 7}) is None
            and normalize_extudp_ack({"type": "ack", "msg_id": "1A2B3C4D", "status": True}) is None
            and normalize_extudp_ack({"type": "ack", "msg_id": "1A2B3C4D"}) is None,
        )
    )
    # Store-and-forward statuses (firmware spec, sibling repo: MeshCom-Firmware-DEV-Main/
    # docs/client-integration-store-forward.md §2). Wave 1 widened
    # ble_protocol.ACK_KIND_BY_TYPE to include 0x03/0x04, which this function's gate
    # derives its accepted set from — these pin that the widening actually reached
    # the extUDP path, not just the BLE one.
    failed = normalize_extudp_ack(
        {"type": "ack", "msg_id": "1A2B3C4D", "status": 3, "from": "OE1XYZ-12"}
    )
    results.append(
        (
            "extUDP ack: status 3 (store-and-forward failed) -> Send Failed, attribution carried",
            failed is not None
            and failed["ack_type"] == 3
            and failed["ack_type_text"] == "Send Failed"
            and failed["ack_from"] == "OE1XYZ-12",
        )
    )
    held = normalize_extudp_ack(
        {"type": "ack", "msg_id": "1A2B3C4D", "status": 4, "from": "OE1XYZ-12"}
    )
    results.append(
        (
            "extUDP ack: status 4 (store-and-forward held) -> Store Held, attribution carried",
            held is not None
            and held["ack_type"] == 4
            and held["ack_type_text"] == "Store Held"
            and held["ack_from"] == "OE1XYZ-12",
        )
    )
    results.append(
        (
            "extUDP ack: status 5 (outside the widened map) is still rejected -> None",
            normalize_extudp_ack({"type": "ack", "msg_id": "1A2B3C4D", "status": 5}) is None,
        )
    )
    results.append(
        (
            "extUDP ack: bool status (True and False) still rejected -> None, not int 1/0",
            normalize_extudp_ack({"type": "ack", "msg_id": "1A2B3C4D", "status": True}) is None
            and normalize_extudp_ack({"type": "ack", "msg_id": "1A2B3C4D", "status": False})
            is None,
        )
    )
    return results


async def _test_extudp_ack_end_to_end() -> list[tuple[str, bool]]:
    """The datagram has no `msg`, so before the dedicated branch it fell into the
    DEBUG-only non-chat fallthrough and never reached the router. This drives
    the real ingress and asserts on what the router received."""
    results: list[tuple[str, bool]] = []
    datagram = json.dumps(
        {"type": "ack", "msg_id": "1A2B3C4D", "status": 1, "from": "OE1XYZ-12", "via": "lora"}
    ).encode()
    unusable = json.dumps({"type": "ack", "msg_id": "nope", "status": 1}).encode()

    with tempfile.TemporaryDirectory() as tmp_dir:
        router = _CaptureRouter()
        handler = UDPHandler(
            listen_port=0,
            target_host="127.0.0.1",
            target_port=0,
            message_router=router,
            runtime_state_path=Path(tmp_dir) / "runtime.json",
        )
        try:
            await handler._process_received_message(datagram, (_CAPTURE_SENDER_IP, _SENDER_PORT))
            published = router.calls[-1][2] if router.calls else {}
            n_before = len(router.calls)
            await handler._process_received_message(unusable, (_CAPTURE_SENDER_IP, _SENDER_PORT))
            n_after = len(router.calls)
        finally:
            handler.send_socket.close()

    results.append(
        (
            "extUDP ack e2e: reaches the router as a mesh_message of type ack with attribution",
            bool(router.calls)
            and router.calls[0][1] == "mesh_message"
            and published.get("type") == "ack"
            and published.get("msg_id") == "1A2B3C4D"
            and published.get("ack_type") == 1
            and published.get("ack_from") == "OE1XYZ-12"
            and published.get("ack_via") == "lora"
            and isinstance(published.get("timestamp"), int),
        )
    )
    results.append(("extUDP ack e2e: an unusable ack datagram is dropped", n_after == n_before))
    return results


async def _test_non_scalar_end_to_end() -> list[tuple[str, bool]]:
    """The guard must be CALLED at the ingress, above every publish branch.

    A correct helper with a missing call site is exactly the regression the unit
    cases above cannot see — and the failure mode it prevents is a half-written
    station row, not an exception, so nothing else would notice either.
    """
    results: list[tuple[str, bool]] = []
    datagram = json.dumps(
        {
            "src_type": "lora",
            "type": "pos",
            "src": _TELE_SRC_CALLSIGN,
            "msg": "",
            "lat": 48.2454,
            "lon": 11.3693,
            _SYMBOL_CODE_FIELD: _APRS_SYMBOL_CODE_HOUSE,
            _SYMBOL_GROUP_FIELD: _CONTAINER_DICT_VALUE,
        }
    ).encode()

    with tempfile.TemporaryDirectory() as tmp_dir:
        router = _CaptureRouter()
        handler = UDPHandler(
            listen_port=0,
            target_host="127.0.0.1",
            target_port=0,
            message_router=router,
            runtime_state_path=Path(tmp_dir) / "runtime.json",
        )
        try:
            # White-box: drive the real ingress path.
            await handler._process_received_message(datagram, (_CAPTURE_SENDER_IP, _SENDER_PORT))
        finally:
            handler.send_socket.close()

    published: dict[str, Any] = router.calls[-1][2] if router.calls else {}
    results.append(
        (
            "non-scalar e2e: the frame still reaches the router (field dropped, not datagram)",
            bool(router.calls) and published.get("lat") is not None,
        )
    )
    results.append(
        (
            "non-scalar e2e: the container-valued symbol group never reaches the router",
            _SYMBOL_GROUP_FIELD not in published
            and published.get(_SYMBOL_CODE_FIELD) == _APRS_SYMBOL_CODE_HOUSE,
        )
    )
    return results


async def _test_aprs_escape_end_to_end() -> list[tuple[str, bool]]:
    """End-to-end through ``UDPHandler._process_received_message``.

    These cases assert on what reached the ROUTER, not on what the helper
    returns. The normalizer is only worth anything if `_process_received_message`
    calls it, and calls it *above* both the `tele` and the `msg` branch — a
    correct helper paired with a missing or mis-placed call site is exactly the
    regression this covers, and no unit case can see it.

    `runtime_state_path` is pinned into a temp dir for the same reason as
    `_test_pseudo_callsign`: `_CAPTURE_SENDER_IP` is a trusted private IPv4, so
    the outbound-target learning path really runs, and a test must never be able
    to write production state (`/var/lib/mcapp/runtime.json`).
    """
    results: list[tuple[str, bool]] = []

    # Fixture guard: the raw capture must really decode to the two-character
    # form. A typo in the wire literal would otherwise let the case below pass
    # for the wrong reason (nothing to fix, so nothing to break).
    on_the_wire: dict[str, Any] = json.loads(_DOUBLED_POS_DATAGRAM)
    wire_group = on_the_wire[_SYMBOL_GROUP_FIELD]
    results.append(
        (
            "aprs escape e2e: live capture decodes to the 2-char doubled group",
            wire_group == _FIRMWARE_DOUBLED_BACKSLASH and len(wire_group) == _TWO_CHARS,
        )
    )

    # Telemetry carries no symbol on the real wire; this frame exists purely to
    # exercise the OTHER publish path out of `_process_received_message`.
    tele_datagram = json.dumps(
        {
            "type": "tele",
            "src": _TELE_SRC_CALLSIGN,
            _SYMBOL_GROUP_FIELD: _FIRMWARE_DOUBLED_BACKSLASH,
        }
    ).encode()

    with tempfile.TemporaryDirectory() as tmp_dir:
        runtime_path = Path(tmp_dir) / "runtime.json"
        sender = (_CAPTURE_SENDER_IP, _SENDER_PORT)

        pos_router = _CaptureRouter()
        pos_handler = UDPHandler(
            listen_port=0,
            target_host="127.0.0.1",
            target_port=0,
            message_router=pos_router,
            runtime_state_path=runtime_path,
        )
        try:
            # White-box: drive the real ingress path with the captured datagram.
            await pos_handler._process_received_message(_DOUBLED_POS_DATAGRAM, sender)
        finally:
            pos_handler.send_socket.close()

        tele_router = _CaptureRouter()
        tele_handler = UDPHandler(
            listen_port=0,
            target_host="127.0.0.1",
            target_port=0,
            message_router=tele_router,
            runtime_state_path=runtime_path,
        )
        try:
            await tele_handler._process_received_message(tele_datagram, sender)
        finally:
            tele_handler.send_socket.close()

    results.append(("aprs escape e2e: pos datagram reached the router", bool(pos_router.calls)))

    published_pos: dict[str, Any] = pos_router.calls[-1][2] if pos_router.calls else {}
    published_group = published_pos.get(_SYMBOL_GROUP_FIELD)
    results.append(
        (
            "aprs escape e2e: PUBLISHED aprs_symbol_group is the 1-char alternate table",
            isinstance(published_group, str)
            and published_group == _APRS_ALTERNATE_TABLE
            and len(published_group) == _ONE_CHAR,
        )
    )
    results.append(
        (
            "aprs escape e2e: PUBLISHED aprs_symbol (already correct) untouched",
            published_pos.get(_SYMBOL_CODE_FIELD) == _APRS_SYMBOL_CODE_HOUSE,
        )
    )

    published_tele: dict[str, Any] = tele_router.calls[-1][2] if tele_router.calls else {}
    tele_group = published_tele.get(_SYMBOL_GROUP_FIELD)
    results.append(
        (
            "aprs escape e2e: tele branch normalized too (call site above both branches)",
            bool(tele_router.calls)
            and isinstance(tele_group, str)
            and tele_group == _APRS_ALTERNATE_TABLE
            and len(tele_group) == _ONE_CHAR,
        )
    )
    return results


async def _test_msg_escape_end_to_end() -> list[tuple[str, bool]]:
    """End-to-end through ``UDPHandler._process_received_message`` for the msg body.

    Same reasoning as ``_test_aprs_escape_end_to_end``: a correct helper paired with
    a missing call site is the regression that matters, and no unit case can see it.
    Asserts on what reached the ROUTER.

    The datagram is built the way the firmware builds it — ``strEsc`` applied in
    Python, then ``json.dumps`` standing in for ArduinoJson's second escape — so the
    fixture pins the real double-escape rather than a guess at its wire form.
    """
    results: list[tuple[str, bool]] = []

    original_text = 'die alles "aufheizen".'
    str_esced = "".join((_BACKSLASH + c) if c in ('"', _BACKSLASH) else c for c in original_text)
    msg_datagram = json.dumps(
        {
            "src_type": "node",
            "type": "msg",
            "src": _TELE_SRC_CALLSIGN,
            "dst": "262",
            "msg": str_esced,
            "msg_id": "1AE1E0C4",
        }
    ).encode()

    # Fixture guard: what json.loads hands the ingress must really still carry
    # strEsc's layer, or the case below would pass for the wrong reason.
    decoded: dict[str, Any] = json.loads(msg_datagram)
    results.append(
        (
            "msg escape e2e: fixture decodes to the still-escaped body",
            decoded["msg"] == str_esced and _BACKSLASH in decoded["msg"],
        )
    )

    with tempfile.TemporaryDirectory() as tmp_dir:
        runtime_path = Path(tmp_dir) / "runtime.json"
        sender = (_CAPTURE_SENDER_IP, _SENDER_PORT)

        msg_router = _CaptureRouter()
        msg_handler = UDPHandler(
            listen_port=0,
            target_host="127.0.0.1",
            target_port=0,
            message_router=msg_router,
            runtime_state_path=runtime_path,
        )
        try:
            await msg_handler._process_received_message(msg_datagram, sender)
        finally:
            msg_handler.send_socket.close()

    results.append(("msg escape e2e: msg datagram reached the router", bool(msg_router.calls)))

    published: dict[str, Any] = msg_router.calls[-1][2] if msg_router.calls else {}
    published_body = published.get("msg")
    results.append(
        (
            "msg escape e2e: PUBLISHED body has no leftover strEsc backslash",
            isinstance(published_body, str)
            and published_body == original_text
            and _BACKSLASH not in published_body,
        )
    )
    return results


class _WireGuardLogCapture(logging.Handler):
    """Captures LogRecords emitted on `udp_handler`'s module logger, so the
    wire-frame-guard cases below can assert a WARNING actually named the
    violated limit — not just that nothing was sent."""

    def __init__(self) -> None:
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


class _RecordingSendSocket:
    """Duck-typed stand-in for the send-socket surface `send_message` touches
    (same pattern as `udp_handler._RaisingSendSocket`, reimplemented here
    rather than imported since that one always raises). Records every
    `sendto` call so a test can assert one did — or, for the wire-guard
    cases below, did NOT — happen.
    """

    def __init__(self) -> None:
        self.calls: list[tuple[bytes, tuple[str, int]]] = []

    def fileno(self) -> int:
        return 1  # anything != -1, so _ensure_send_socket won't replace us

    def sendto(self, data: bytes, addr: tuple[str, int]) -> int:
        self.calls.append((data, addr))
        return len(data)


async def _test_send_message_wire_frame_guard() -> list[tuple[str, bool]]:
    """`UDPHandler.send_message`'s transport-level guard (mirrors
    extudp_functions.cpp's getExtern() acceptance range and the node's
    snprintf(160) clipping capacity — see udp_handler.py's
    `_dst_msg_wire_violation`). Internal callers reach `send_message`
    directly, bypassing schemas.py's `SendMessageRequest` entirely, so this
    is their only guard against a dst/msg pair the node could never accept
    or would silently clip.

    Each over-limit case asserts ALL THREE of: nothing reached the fake
    socket's `sendto`, a WARNING was logged naming the violated limit, AND a
    `ValueError` was actually RAISED — not merely logged-and-returned. The
    raise is load-bearing: `MessageRouter._send_via_udp` (main.py
    ~:1465-1491) wraps this exact call in `try/except Exception` and, only on
    an actual exception, publishes the operator-visible `websocket_message`
    error event and the per-message `msg_status{send_failed: true}`. A guard
    that swallows the violation into a bare `return` produces neither: the
    caller sees nothing raised, `POST /api/send` still answers
    `{"status": "ok"}`, and the message silently vanishes.
    """
    results: list[tuple[str, bool]] = []

    async def _try_send(
        dst: str, msg: str
    ) -> tuple[list[tuple[bytes, tuple[str, int]]], str, bool]:
        """Returns (sendto calls, combined WARNING text, whether a ValueError
        was raised)."""
        handler = UDPHandler(listen_port=0, target_host="127.0.0.1", target_port=0)
        fake_socket = _RecordingSendSocket()
        handler.send_socket = fake_socket  # type: ignore[assignment]
        capture = _WireGuardLogCapture()
        _udp_handler_logger.addHandler(capture)
        raised = False
        try:
            await handler.send_message({"type": "msg", "dst": dst, "msg": msg})
        except ValueError:
            raised = True
        finally:
            _udp_handler_logger.removeHandler(capture)
        warning_text = " ".join(
            r.getMessage() for r in capture.records if r.levelno == logging.WARNING
        )
        return fake_socket.calls, warning_text, raised

    # (1) dst empty -> blocked: raises, nothing sent, warning names the dst limit.
    calls, warning, raised = await _try_send("", "hi")
    results.append(
        (
            "wire guard: empty dst raises ValueError (no sendto), warning names the dst limit",
            calls == [] and raised and "dst length" in warning,
        )
    )

    # (2) dst 10 chars (one over the firmware's 9-char cap) -> blocked.
    calls, warning, raised = await _try_send("A" * (_MAX_DST_LEN + 1), "hi")
    results.append(
        (
            "wire guard: dst one char over the 9-char cap raises, not clipped-and-swallowed",
            calls == [] and raised and "dst length" in warning,
        )
    )

    # (3) dst exactly at the 9-char cap, short msg -> passes through unchanged.
    dst_at_cap = "A" * _MAX_DST_LEN
    calls, _warning, raised = await _try_send(dst_at_cap, "hi")
    sent_ok = (
        len(calls) == 1
        and not raised
        and json.loads(calls[0][0].decode("utf-8"))["dst"] == dst_at_cap
    )
    results.append(("wire guard: dst exactly at the 9-char cap passes through", sent_ok))

    # (4) msg empty -> blocked, raises, warning names the msg limit.
    calls, warning, raised = await _try_send("20", "")
    results.append(
        (
            "wire guard: empty msg raises ValueError (no sendto), warning names the msg limit",
            calls == [] and raised and "msg is" in warning,
        )
    )

    # (5) msg one byte over the firmware's 150-byte acceptance range -> blocked.
    calls, warning, raised = await _try_send("20", "x" * (_MAX_MSG_BYTES + 1))
    results.append(
        (
            "wire guard: msg one byte over the 150-byte acceptance range raises",
            calls == [] and raised and "msg is" in warning,
        )
    )

    # (6) COMBINED cap: dst and msg each individually legal, but together they
    #     would overflow the node's snprintf(160) buffer and get silently
    #     CLIPPED — this must raise even though neither field alone tripped
    #     its own limit. dst=9 + msg=148 + 3 overhead = 160 > 159.
    combined_msg_bytes = _MAX_WIRE_FRAME_BYTES - _WIRE_FRAME_OVERHEAD - _MAX_DST_LEN + 1
    calls, warning, raised = await _try_send(dst_at_cap, "x" * combined_msg_bytes)
    combined_label = (
        "wire guard: combined dst+msg over the snprintf(160) capacity raises "
        "even though each field is individually within its own limit"
    )
    results.append((combined_label, calls == [] and raised and "wire frame" in warning))

    # (7) Same combined budget, one byte under: passes through unchanged.
    calls, _warning, raised = await _try_send(dst_at_cap, "x" * (combined_msg_bytes - 1))
    sent_ok = len(calls) == 1 and not raised
    results.append(
        (
            "wire guard: combined dst+msg one byte under the snprintf(160) capacity passes",
            sent_ok,
        )
    )

    # (8) Multi-byte UTF-8: BYTES are counted, not characters. 76 umlaut
    #     CHARACTERS is only 76 — well within the 150-char range a naive
    #     `len()` check would (wrongly) accept — but each umlaut is 2 bytes in
    #     UTF-8, so it is 152 BYTES: over the firmware's 150-byte range. A
    #     char-counting bug would let this one slip through the guard.
    umlaut_msg = "ü" * 76
    umlaut_fixture_label = (
        "wire guard fixture: 76 umlauts is 76 chars (would pass a char-count check) "
        "but 152 bytes (fails the real byte-count one)"
    )
    results.append(
        (
            umlaut_fixture_label,
            len(umlaut_msg) == 76 and len(umlaut_msg.encode("utf-8")) == 152,
        )
    )
    calls, warning, raised = await _try_send("20", umlaut_msg)
    umlaut_label = (
        "wire guard: a multi-byte UTF-8 msg is measured in BYTES, not characters "
        "(76 umlaut chars = 152 bytes, over the 150-byte msg range)"
    )
    results.append((umlaut_label, calls == [] and raised and "msg is 152 bytes" in warning))

    # (9) Multi-byte UTF-8 against the COMBINED frame cap specifically: case
    #     (8) trips the independent 150-byte msg cap before the frame total is
    #     ever computed, so it cannot catch a char-counting mutant of the
    #     FRAME arithmetic. Here msg = 74 umlauts = 148 bytes — under the msg
    #     cap in bytes AND chars — and only the byte-counted frame total
    #     crosses: 3 + 9 + 148 = 160 > 159 (a char count would see 86).
    calls, warning, raised = await _try_send(dst_at_cap, "ü" * 74)
    frame_bytes_label = (
        "wire guard: the combined frame total is byte-counted (74-umlaut msg passes "
        "the msg cap, its 160-byte frame total exceeds the snprintf capacity)"
    )
    results.append((frame_bytes_label, calls == [] and raised and "wire frame" in warning))

    return results


_BIDI_AND_ZERO_WIDTH = "\u200b\u200c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2060\u2064\ufeff"
_NATIONAL_TEXT = "Zażółć gęślą jaźń é ñ ã ü ß € 5° “Hallo” – ok"


def _test_inbound_whitespace_controls() -> list[tuple[str, bool]]:
    """CHARS-01: inbound \\n, \\r, \\t become ONE space (were deleted, gluing words)."""
    return [
        (
            "inbound: '\\n' becomes a space, not deleted ('Hi there', was 'Hithere')",
            decode_and_filter(b"Hi\nthere") == "Hi there",
        ),
        (
            "inbound: a run of \\r\\n\\t collapses to one space",
            decode_and_filter(b"a\r\n\t\nb") == "a b",
        ),
        (
            "inbound: whitespace run containing a control collapses with its spaces",
            decode_and_filter(b"Hi \n there") == "Hi there",
        ),
        (
            "inbound: plain space runs without a control char stay untouched",
            decode_and_filter(b"a   b") == "a   b",
        ),
        (
            "inbound: tab becomes a space",
            decode_and_filter(b"a\tb") == "a b",
        ),
        (
            "inbound: other controls still deleted (NUL, BEL)",
            decode_and_filter(b"a\x00b\x07c") == "abc",
        ),
    ]


def _test_chars01_rework() -> list[tuple[str, bool]]:
    """CHARS-01 rework: unassigned codepoints pass (emoji newer than the running
    Unicode table), only noncharacters go; strip happens before the whitespace
    collapse."""
    results: list[tuple[str, bool]] = []
    for label, cp in (
        ("U+1FAE9 (Unicode 16 emoji)", 0x1FAE9),
        ("U+1FA77 (Unicode 15 emoji)", 0x1FA77),
        ("U+0378 (unassigned, not a noncharacter)", 0x0378),
    ):
        text = f"x{chr(cp)}y"
        results.append((f"filter: {label} passes unchanged", filter_unsafe(text) == text))
    for label, cp in (
        ("U+FDD0 (noncharacter)", 0xFDD0),
        ("U+FDEF (noncharacter)", 0xFDEF),
        ("U+FFFE (noncharacter)", 0xFFFE),
        ("U+FFFF (noncharacter)", 0xFFFF),
        ("U+1FFFE (noncharacter, plane 1)", 0x1FFFE),
        ("U+10FFFF (noncharacter, last plane)", 0x10FFFF),
    ):
        results.append((f"filter: {label} stripped", filter_unsafe(f"x{chr(cp)}y") == "xy"))
    results.append(
        (
            "filter: a stripped control between newlines still collapses to 'a b'",
            filter_unsafe("a\n\x00\nb") == "a b",
        )
    )
    results.append(
        (
            "filter: a stripped zero-width char between newlines still collapses",
            filter_unsafe("a\n\u200b\nb") == "a b",
        )
    )
    results.append(
        (
            "filter: idempotent on controls, bidi and whitespace runs",
            filter_unsafe(filter_unsafe("a\u202eb\n\x00 c\t\u200bd"))
            == filter_unsafe("a\u202eb\n\x00 c\t\u200bd"),
        )
    )
    return results


async def _test_json_escaped_controls_end_to_end() -> list[tuple[str, bool]]:
    """JSON escapes (\\u202e, \\u0000, \\n) only turn into the real character
    in json.loads, i.e. AFTER the pre-parse filter: the parsed fields need
    their own pass."""
    datagram = (
        b'{"src_type":"node","type":"msg","src":"DK5EN-98","dst":"20",'
        b'"msg":"a\\u202eb\\nc\\u0000d\\u200be"}'
    )
    published = await _drive_datagram(datagram)
    return [
        (
            (
                "decode_and_filter e2e: JSON-escaped bidi/NUL/newline/zero-width in msg "
                "are filtered after parsing"
            ),
            published.get("msg") == "ab cde",
        )
    ]


async def _test_outbound_charset() -> list[tuple[str, bool]]:
    """CHARS-01: outbound text is filtered with the firmware's policy BEFORE the
    byte-length check, on the API model and on the transport (UDP) guard."""
    results: list[tuple[str, bool]] = []

    def _api(msg: str, msg_type: str = "msg") -> str | None:
        try:
            return SendMessageRequest(type=msg_type, dst="20", msg=msg).msg
        except ValueError:
            return None

    results.append(("outbound API: NUL stripped", _api("a\x00b") == "ab"))
    results.append(("outbound API: C0/DEL/C1 stripped", _api("a\x01\x7f\x85b") == "ab"))
    results.append(("outbound API: '\\n' -> space", _api("Hi\nthere") == "Hi there"))
    results.append(
        ("outbound API: '\\r\\n' and tab -> one space each run", _api("a\r\n\tb") == "a b")
    )
    results.append(
        (
            "outbound API: bidi (U+202E) and zero-width stripped",
            _api("a" + _BIDI_AND_ZERO_WIDTH + "b") == "ab",
        )
    )
    zwj = "\U0001f64b\u200d\u2642"
    results.append(("outbound API: ZWJ sequence kept", _api(zwj) == zwj))
    results.append(
        (
            "outbound API: national letters, euro, degree, quotes unchanged",
            _api(_NATIONAL_TEXT) == _NATIONAL_TEXT,
        )
    )
    results.append(
        ("outbound API: only-NUL message rejected (empty after filter)", _api("\x00\u202e") is None)
    )
    # 75 x 'ł' = 150 bytes (ok); 76 = 152 bytes (over). Padding of 10 NULs must not
    # count: the check measures what is sent.
    results.append(
        (
            "outbound API: byte check after filter (NUL padding not counted)",
            _api("\x00" * 10 + "ł" * 70) == "ł" * 70,
        )
    )
    results.append(
        ("outbound API: byte check still rejects 76 x 'ł' (152 B)", _api("ł" * 76) is None)
    )
    results.append(("outbound API: BLE path filtered too", _api("a\nb\x00", "BLE") == "a b"))

    handler = UDPHandler(listen_port=0, target_host="127.0.0.1", target_port=0)
    fake_socket = _RecordingSendSocket()
    handler.send_socket = fake_socket  # type: ignore[assignment]
    try:
        await handler.send_message({"type": "msg", "dst": "20", "msg": "Hi\nthe\x00re\u202e"})
    finally:
        handler.send_socket = None  # type: ignore[assignment]
    wire = json.loads(fake_socket.calls[0][0]) if fake_socket.calls else {}
    results.append(
        ("outbound UDP wire: NUL, U+202E removed and '\\n' -> space", wire.get("msg") == "Hi there")
    )
    return results


async def _test_outbound_json_roundtrip() -> list[tuple[str, bool]]:
    """Outbound UDP JSON is json.dumps(ensure_ascii=True): non-ASCII leaves as
    \\uXXXX escapes (ArduinoJson 7 decodes them). Must round-trip losslessly;
    the 150-byte check measures the decoded UTF-8, not the escaped JSON."""
    results: list[tuple[str, bool]] = []
    text = "Zażółć gęślą jaźń 🙋\u200d\u2642 € “x”"
    handler = UDPHandler(listen_port=0, target_host="127.0.0.1", target_port=0)
    fake_socket = _RecordingSendSocket()
    handler.send_socket = fake_socket  # type: ignore[assignment]
    await handler.send_message({"type": "msg", "dst": "20", "msg": text})
    raw = fake_socket.calls[0][0] if fake_socket.calls else b""
    results.append(
        ("outbound JSON: datagram is pure ASCII (\\u escapes)", raw.isascii() and b"\\u" in raw)
    )
    results.append(
        (
            "outbound JSON: Polish/emoji/ZWJ round-trips via json.loads",
            json.loads(raw).get("msg") == text,
        )
    )
    # 75 x 'ł' = 150 UTF-8 bytes passes although its escaped JSON is 450 bytes.
    handler.send_socket = _RecordingSendSocket()  # type: ignore[assignment]
    await handler.send_message({"type": "msg", "dst": "20", "msg": "ł" * 75})
    sent = handler.send_socket.calls[0][0] if handler.send_socket.calls else b""  # type: ignore[attr-defined]
    results.append(
        ("outbound JSON: 150-byte msg accepted though escaped JSON is longer", len(sent) > 150)
    )
    return results


async def _test_empty_msg_dropped_end_to_end() -> list[tuple[str, bool]]:
    """A `type == "msg"` datagram whose body is empty after the charset filter
    (zero-width / bidi / C0 only) must not be published; real text still is."""
    results: list[tuple[str, bool]] = []
    head = '{"src_type":"node","type":"msg","src":"DK5EN-98","dst":"20","msg":'
    stripped_only = "\\u200b\\u202e\\u0001"
    for label, body in (
        ("only stripped characters", f'"{stripped_only}"}}'),
        ("only stripped characters plus whitespace", f'" {stripped_only} \\n"}}'),
        ("empty string", '""}'),
    ):
        got = await _drive_datagram((head + body).encode())
        results.append((f"udp msg: {label} -> nothing published", got == {}))
    got = await _drive_datagram((head + '"\u200bHi"}').encode())
    results.append(("udp msg: control case with real text still published", got.get("msg") == "Hi"))
    return results


async def run_udp_parsing_tests() -> bool:
    """Run the pure-parsing helper tests; return True iff all pass."""
    results: list[tuple[str, bool]] = []
    results.extend(_test_try_repair_json())
    results.extend(_test_decode_and_filter())
    results.extend(await _test_decode_and_filter_end_to_end())
    results.extend(_test_normalize_altitude())
    results.extend(_test_undouble_aprs_symbol_escapes())
    results.extend(_test_unescape_firmware_msg_body())
    results.extend(await _test_aprs_escape_end_to_end())
    results.extend(await _test_msg_escape_end_to_end())
    results.extend(_test_strip_non_scalar_fields())
    results.extend(await _test_non_scalar_end_to_end())
    results.extend(await _test_hardware_fields_end_to_end())
    results.extend(_test_normalize_extudp_ack())
    results.extend(await _test_extudp_ack_end_to_end())
    results.extend(await _test_pseudo_callsign())
    results.extend(await _test_send_message_wire_frame_guard())
    results.extend(_test_inbound_whitespace_controls())
    results.extend(_test_chars01_rework())
    results.extend(await _test_json_escaped_controls_end_to_end())
    results.extend(await _test_outbound_charset())
    results.extend(await _test_outbound_json_roundtrip())
    results.extend(await _test_empty_msg_dropped_end_to_end())

    for label, passed in results:
        print(f"    {'✅ PASS' if passed else '❌ FAIL'} | {label}")

    all_passed = all(passed for _, passed in results)
    print(f"udp_parsing: {'PASS' if all_passed else 'FAIL'}")
    return all_passed

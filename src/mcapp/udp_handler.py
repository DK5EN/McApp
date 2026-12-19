#!/usr/bin/env python3
from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import json
import socket
import time
from pathlib import Path
from typing import Any, cast

from .ble_protocol import (
    ACK_KIND_BY_TYPE,
    ack_type_text,
    coerce_lora_mod,
    coerce_optional_int,
    normalise_ack_callsign,
)
from .commands.parsing import strip_relay_path
from .inbound_clamp import normalize_altitude_feet
from .logging_setup import get_logger
from .runtime_state import save_runtime_state
from .text_decode import decode_and_filter, filter_unsafe, sanitize_outbound
from .util import (
    now_ms,
    undouble_aprs_symbol_escapes,
    unescape_firmware_msg_body,
)
from .wire_log import WireLog

logger = get_logger(__name__)

UDP_RECV_BUFFER_BYTES = 1024
MAX_JSON_REPAIR_ATTEMPTS = 10  # CO-08: cap re-parses per malformed datagram

# Port 1799 is unauthenticated (see _is_trusted_node_source below) — an
# unbounded source-IP set would let a flood of spoofed/foreign datagrams grow
# memory (and warning-log noise) without limit. This deployment expects at
# most a handful of legitimate/misconfigured senders, so a small cap is
# generous while still bounding the worst case.
_MAX_TRACKED_SOURCE_IPS = 8

# Minimum wall time between two ACTUAL changes of the outbound target address.
#
# The "unidentified sender" flap is already impossible (an unidentified frame
# can never take a locked target). This bounds the case that guard does NOT
# cover: TWO senders that both positively identify as us — two nodes flashed
# with the same callsign, or one node answering from two interfaces. Each such
# frame used to move the target, INFO-log it, and schedule an atomic
# `runtime.json` rewrite, i.e. one SD-card write per inbound datagram, driven
# entirely by unauthenticated remote input.
#
# A cooldown rather than a hard freeze on purpose: a genuine address change
# (DHCP lease change, node swap) is a rare, isolated event that must still heal
# by itself — a permanent freeze would reintroduce, in a new shape, exactly the
# "outbound target is stale forever and only a restart fixes it" bug this wave
# exists to kill. 60 s is far below any legitimate change interval and far
# above the mesh's inbound frame rate.
_TARGET_CHANGE_COOLDOWN_S = 60.0

# Transport-level mirror of the firmware's own EXTUDP acceptance and its
# node-side snprintf capacity (extudp_functions.cpp ~:243-275 and ~:401-481).
# schemas.py enforces the same shape at the HTTP boundary (POST /api/send),
# but internal callers reach `send_message` directly through
# `MessageRouter._send_via_udp` without ever constructing a `SendMessageRequest`
# — this is the last line of defense for THOSE callers, not a duplicate of the
# schema check.
#
# getExtern() (~:243-275) accepts `dst` only in 1..9 chars and `msg` only in
# 1..150 bytes, silently dropping a datagram outside either range — so a
# proxy-originated frame outside these bounds would never even be accepted by
# the node it's sent to.
_UDP_MAX_DST_LEN = 9
_UDP_MAX_MSG_BYTES = 150

# The node then re-wraps the accepted dst/msg as
# `snprintf(val, 160, ":{%s}%s", dst, msg)` — 160 bytes of buffer, 1 reserved
# for the NUL terminator, 3 consumed by the literal ':', '{', '}' bytes. Beyond
# that the write is silently CLIPPED, possibly mid-UTF-8-sequence.
_UDP_WIRE_FRAME_OVERHEAD_BYTES = 3  # ':', '{', '}'
_UDP_MAX_WIRE_FRAME_BYTES = 159  # 160-byte snprintf buffer minus its NUL terminator


def _normalize_altitude_to_meters(message: dict[str, Any]) -> None:
    """Convert APRS altitude from feet to meters in-place."""
    normalize_altitude_feet(message)


# The APRS symbol normalizer has exactly ONE definition, in `util`, shared with the
# one-time repair job for rows already on disk
# (`storage/ingest.backfill_aprs_symbol_escapes`): both need the identical rule, and
# two copies of an escaping rule whose correctness rests on a one-character
# difference is how that bug class comes back. Why this ingress is the only LIVE
# caller is documented on the function itself.
#
# Re-bound to its historical private name because that is what this ingress has
# always called and what `udp_parsing_tests.py` imports from this module. An
# assignment, not `import ... as _name`: under `mypy --strict`
# (`no_implicit_reexport`) an aliased import is not an export, a module-level
# definition is.
_undouble_aprs_symbol_escapes = undouble_aprs_symbol_escapes

# Same rebinding rule as above, for the same reasons: `util` owns the single
# definition, this ingress is the only live caller, and the private name is what the
# parsing suite imports from this module.
_unescape_firmware_msg_body = unescape_firmware_msg_body

# Every top-level field of the Extern-UDP wire format is a JSON SCALAR. That is not
# an assumption: `sendExtern()` builds the `pos`, `msg` and `tele` documents key by
# key out of C strings and numbers (`extudp_functions.cpp:401-481`), and
# `doc/archive/UDP-2.0-impl.md` §2.1 enumerates the same flat field set. json.loads can only
# produce a dict or a list on top of those scalars, so anything non-scalar arriving
# here came from something that is not the firmware.
_JSON_SCALAR_TYPES = (str, int, float, bool, type(None))

# ...with exactly one exception, and it is not a firmware one: `extras` is the one
# key MCProxy itself reads as a container — `storage/ingest.store_telemetry` merges
# `data["extras"]` when it is a dict, filled by `ble_protocol.parse_aprs_position`'s
# `/KEY=VALUE` capture. No firmware datagram carries it today, and it is the only
# container-shaped read in the whole ingest path, but dropping a field the storage
# layer explicitly supports would turn this guard into silent data loss the day a
# sender does send it — so it is allowlisted here rather than rediscovered later
# from a missing telemetry column.
_NON_SCALAR_ALLOWED_FIELDS = frozenset({"extras"})

# Hardware fields the firmware serialises on Extern-UDP frames: `hw_id` on `pos`
# since forever, and `hw_id`/`lora_mod`/`max_hop` on `msg` (text) frames since the
# 2026-09-16 handover (`MeshCom-Firmware-DEV-Main/docs/2026-09-16_firmware-extudp-
# hw-id-on-text-frames.md`). There is no protocol version field, so presence is
# the only signal: an older node simply omits them and every consumer below
# reads them with `.get()`, so an absent key stores NULL and raises nothing.
# `lora_mod` is the firmware's PACKED byte (low nibble modulation, high nibble
# country) — the handover asks the firmware to mask it, but the mask here is
# idempotent and makes the proxy correct either way, exactly as the BLE path
# already is (`ble_protocol._coerce_lora_mod`).
_WIRE_INT_FIELDS = ("hw_id", "max_hop")


def _coerce_hardware_fields(message: dict[str, Any]) -> list[str]:
    """Normalise `hw_id`/`max_hop` to int and `lora_mod` to its modulation nibble,
    in place. Keys that are absent stay absent (presence is the version signal);
    a present key whose value does not coerce cleanly (a string, a bool, a float
    that is not integral) is REMOVED rather than passed to a SQLite bind, and its
    name returned for the caller's diagnostics. Port 1799 is unauthenticated, so
    a junk value must degrade to "unknown", never to a dropped frame."""
    dropped: list[str] = []
    for field in _WIRE_INT_FIELDS:
        if field in message:
            coerced = coerce_optional_int(message[field])
            if coerced is None:
                del message[field]
                dropped.append(field)
            else:
                message[field] = coerced
    if "lora_mod" in message:
        mod = coerce_lora_mod(message["lora_mod"])
        if mod is None:
            del message["lora_mod"]
            dropped.append("lora_mod")
        else:
            message["lora_mod"] = mod
    return dropped


def _strip_non_scalar_fields(message: dict[str, Any]) -> list[str]:
    """Remove top-level fields whose value is not a JSON scalar; return their names.

    Port 1799 is unauthenticated (see `_is_trusted_node_source`), so the parsed
    datagram is attacker-shaped, and a nested object where the wire format promises
    a scalar used to travel all the way down into `store_message`. Measured on a
    lora `pos` frame with one field replaced by `{}`, the damage varies by field
    and none of it is a clean rejection:

    * `firmware` / `fw_sub` / `batt` — the WORST case. `_ingest_signal` completes
      and COMMITs, then `_store_position`'s upsert dies on the bind, so the station
      row survives HALF-POPULATED (rssi/snr/last_seen present, no coordinates, no
      symbol) — worse than never having stored it.
    * `hw_id` — dies inside `_ingest_signal` itself, after its `signal_log` INSERT:
      an orphaned signal row, no station row.
    * `msg_id` — dies on the dedup SELECT's bind, before any write.
    * `rssi` / `snr` — `TypeError` from the range comparison; `src` — `AttributeError`
      from `src.split`. All three are raised BEFORE SQLite is reached, which is why
      widening a `try/except sqlite3.Error` around the DB calls would have closed
      only part of this. Rejecting the shape at the one ingress that can produce it
      covers every field at once.

    Severity is low and this is pre-existing (an attacker only corrupts the station
    row of the callsign in their OWN datagram, and `main.py` already prints a full
    traceback when it happens) — the point is the half-written row, not silence.

    Dropping the offending FIELD rather than the whole datagram is deliberate: a
    legitimate frame that picked up one junk key still delivers its position and
    signal, and every field that survives is one SQLite can actually bind.
    """
    dropped = [
        key
        for key, value in message.items()
        if key not in _NON_SCALAR_ALLOWED_FIELDS and not isinstance(value, _JSON_SCALAR_TYPES)
    ]
    for key in dropped:
        del message[key]
    return dropped


def _filter_parsed_text_fields(message: dict[str, Any]) -> None:
    """Run `filter_unsafe` over the top-level string values of a parsed datagram.

    The pre-parse pass cannot see JSON escapes (\\u202e, \\u0000, \\n): they only
    become the real character in json.loads. Idempotent, so filtering twice is
    harmless.
    """
    for key, value in message.items():
        if isinstance(value, str):
            message[key] = filter_unsafe(value)


def try_repair_json(text: str) -> dict[str, Any]:
    """Try to repair malformed JSON by removing invalid characters.

    CO-08: bounded to MAX_JSON_REPAIR_ATTEMPTS — an unbounded loop (one
    re-parse per character) could re-parse a malformed 1KB datagram up to
    ~1024 times on the event loop.
    """
    for i in range(min(len(text), MAX_JSON_REPAIR_ATTEMPTS)):
        try:
            parsed: Any = json.loads(text)
        except json.JSONDecodeError as e:
            pos = e.pos if hasattr(e, "pos") else i
            if pos >= len(text):
                break
            text = text[:pos] + text[pos + 1 :]
        else:
            if isinstance(parsed, dict):
                return cast("dict[str, Any]", parsed)
            # Valid JSON, but a bare list/number/string is not a MeshCom frame.
            # Returning it would make `"msg" not in message` do a membership test on
            # a list (or raise TypeError on an int) and then blow up on
            # `message["timestamp"] = ...` — an unauthenticated remote log flood via
            # a one-byte datagram to :1799. Treat it as unrepairable instead.
            logger.debug("Discarding non-object JSON datagram (%s)", type(parsed).__name__)
            return {"raw_text": text, "error": "invalid_json_not_an_object"}
    logger.debug("JSON repair gave up after %d attempts", MAX_JSON_REPAIR_ATTEMPTS)
    return {"raw_text": text, "error": "invalid_json_repair_failed"}


_EXTUDP_ACK_MSG_ID_LEN = 8  # firmware msg_id on the wire: 8 hex digits
_EXTUDP_ACK_VIA = frozenset({"lora", "udp"})


def normalize_extudp_ack(message: dict[str, Any]) -> dict[str, Any] | None:
    """Turn the proposed extUDP delivery-status datagram into the ingest ACK shape.

    Wire (firmware proposal `docs/ack-wer-hat-quittiert.md` §6.3):
    `{"type": "ack", "msg_id": "1A2B3C4D", "status": 1, "from": "OE1XYZ-12",
    "via": "lora"}` — `status` uses the firmware's BLE status byte values
    (0 Node ACK / heard, 1 Gateway ACK, 2 Peer ACK), `from`/`via` optional.

    The accepted status range is now 0x00-0x04: 0x03/0x04 are the
    store-and-forward additions (firmware spec, sibling repo:
    MeshCom-Firmware-DEV-Main/docs/client-integration-store-forward.md §2;
    fork-main 150b0a4a). 0x03 "failed" — all retries exhausted, nobody acked;
    attribution is the DESTINATION, not a relaying station. 0x04 "held" — a
    store-and-forward node is holding the DM for an absent destination;
    attribution is the HOLDER, and this is NOT a final state (a later `acked`
    still replaces it). The validity gate below deliberately checks membership
    in `ble_protocol.ACK_KIND_BY_TYPE` rather than listing accepted byte values
    itself, so this path and the BLE binary-frame path cannot drift on what
    counts as a valid status — widening the shared map (as it was for 0x03/0x04)
    widens both ingest paths at once, with no second gate to remember to update.

    Returns the SAME dict shape `ble_protocol.transform_ack` produces for the
    BLE binary frame (`type`, `msg_id`, `ack_type`, `ack_type_text`, optional
    `ack_from`/`ack_via`), so `storage/ingest.py::_handle_ack` has one input
    contract. `None` when `msg_id` or `status` is unusable — an ACK that cannot
    be correlated is noise, not data. A bad `from`/`via` only drops that field
    (attribution is extra, the ACK itself must survive — proposal §5.2).
    """
    msg_id = message.get("msg_id")
    if not isinstance(msg_id, str):
        return None
    msg_id = msg_id.strip().upper()
    if len(msg_id) != _EXTUDP_ACK_MSG_ID_LEN:
        return None
    try:
        int(msg_id, 16)
    except ValueError:
        return None
    status = message.get("status")
    if isinstance(status, bool) or not isinstance(status, int) or status not in ACK_KIND_BY_TYPE:
        return None
    result: dict[str, Any] = {
        "type": "ack",
        "src_type": "udp",
        "msg_id": msg_id,
        "ack_type": status,
        "ack_type_text": ack_type_text(status),
    }
    ack_from = normalise_ack_callsign(message.get("from"))
    if ack_from is not None:
        result["ack_from"] = ack_from
    via = message.get("via")
    if isinstance(via, str) and via.lower() in _EXTUDP_ACK_VIA:
        result["ack_via"] = via.lower()
    return result


def _log_non_chat_frame(message: dict[str, Any]) -> None:
    """Log a frame that carries no `msg` field.

    Keeps a DROPPED datagram (try_repair_json's error sentinel) distinguishable from a
    legitimate non-chat frame: both used to share one DEBUG line, which made lost
    frames invisible in production logs.
    """
    if message.get("error"):
        logger.warning(
            "Dropped malformed UDP datagram (%s): %.120s",
            message["error"],
            message.get("raw_text", ""),
        )
    else:
        logger.debug("Non-chat message without msg field: %s", message)


def _dst_msg_wire_violation(dst: Any, msg: Any) -> str | None:
    """Return a human-readable reason string if `dst`/`msg` would be rejected
    or silently CLIPPED by the node, else `None`.

    Mirrors `extudp_functions.cpp`'s `getExtern()` acceptance range (dst
    1..9 chars, msg 1..150 bytes, silently dropped outside it) and its
    node-side `snprintf(val, 160, ":{%s}%s", dst, msg)` wrap capacity
    (159 content bytes: 160 minus the NUL terminator, minus the 3 literal
    ':', '{', '}' bytes). Byte lengths, not `len()` character counts — the
    firmware measures bytes, and a multi-byte UTF-8 character would
    otherwise undercount.

    Non-string `dst`/`msg` (a caller bug, since every production caller
    reaches this via `MessageRouter._send_via_udp`'s normalized dict) is
    treated as empty rather than raising, so a malformed caller gets the
    same "blocked, not sent" outcome as an out-of-range one.
    """
    dst_str = dst if isinstance(dst, str) else ""
    msg_str = msg if isinstance(msg, str) else ""
    dst_len = len(dst_str)
    if dst_len == 0 or dst_len > _UDP_MAX_DST_LEN:
        return f"dst length {dst_len} outside the firmware's accepted 1..{_UDP_MAX_DST_LEN} range"

    msg_bytes = len(msg_str.encode("utf-8"))
    if msg_bytes == 0 or msg_bytes > _UDP_MAX_MSG_BYTES:
        return (
            f"msg is {msg_bytes} bytes, outside the firmware's accepted "
            f"1..{_UDP_MAX_MSG_BYTES}-byte range"
        )

    dst_bytes = len(dst_str.encode("utf-8"))
    frame_bytes = _UDP_WIRE_FRAME_OVERHEAD_BYTES + dst_bytes + msg_bytes
    if frame_bytes > _UDP_MAX_WIRE_FRAME_BYTES:
        return (
            f"dst+msg wire frame is {frame_bytes} bytes, exceeds the node's "
            f"{_UDP_MAX_WIRE_FRAME_BYTES}-byte snprintf capacity and would be clipped"
        )
    return None


def _is_trusted_node_source(ip_str: str) -> bool:
    """Decide whether an inbound datagram's source IP may be trusted at all
    for outbound-target learning — this gate applies uniformly to BOTH the
    "first seen" and "positively identified" adoption paths below, because
    `src` inside the JSON payload is attacker-controlled application data
    with zero authentication: a forged `src` matching our own callsign, sent
    from a WAN host, must not be able to bypass this gate.

    Port 1799 is bound to 0.0.0.0 and carries no authentication of its own —
    any host that can reach it can send a well-formed frame. In this
    deployment only the paired node(s) talk to this port, but blindly
    trusting ANY source would let a spoofed or LAN-adjacent packet redirect
    outbound mesh traffic (persisted to disk, surviving a restart) to an
    address of the sender's choosing. Trust is narrowed to IPv4 private
    address space (RFC1918 + link-local, excluding loopback): the real
    node(s) are always on the home LAN, so this blocks a WAN-sourced spoofed
    packet (e.g. if the port were ever exposed via port-forwarding) while
    adding no friction to the actual deployment. This is a deliberately
    simple filter, not a substitute for real authentication — the wire
    protocol has none to check against.
    """
    if "." not in ip_str:  # IPv4 only — mirrors the pseudo-callsign guard above
        return False
    try:
        ip = ipaddress.IPv4Address(ip_str)
    except ValueError:
        return False
    return ip.is_private and not ip.is_loopback


def _is_empty_text_msg(message: dict[str, Any]) -> bool:
    """True (and logged at DEBUG) for a `type == "msg"` datagram whose `msg` is
    empty once the charset filter has run (only zero-width/bidi/C0 characters
    sent) -- not a chat line. Other frame types are never affected."""
    if message.get("type") != "msg" or message["msg"].strip():
        return False
    logger.debug(
        "UDP: dropped text message with empty body after charset filter (src=%s dst=%s)",
        message.get("src"),
        message.get("dst"),
    )
    return True


class UDPHandler:
    def __init__(  # noqa: PLR0913, PLR0917 - wire_log is the only addition to a fixed signature
        self,
        listen_port: int,
        target_host: str,
        target_port: int,
        message_router: Any = None,
        runtime_state_path: Path | None = None,
        wire_log: WireLog | None = None,
    ) -> None:
        """`runtime_state_path=None` (the default) means DO NOT PERSIST a
        learned target — learning, anti-flap and `/api/status` reporting all
        behave identically, only the disk write is suppressed.

        The default is deliberately inert rather than `RUNTIME_PATH`. With a
        real path as the default, any caller that forgets the seam — every
        test fixture, every future harness — writes REAL production state:
        `udp_parsing_tests.py` did exactly that, feeding a datagram from
        `192.168.68.88` (a plausible address inside the operator's own
        subnet) into `/var/lib/mcapp/runtime.json`. Persistence is now
        opt-in, so forgetting is harmless and the ONE construction site that
        touches production state says so in its own source
        (`main.build_app`, `runtime_state_path=RUNTIME_PATH`).
        """
        self.wire_log = wire_log
        self.listen_port = listen_port
        self.target_host = target_host
        self.target_port = target_port
        self.target_address = (target_host, target_port)
        self.message_router = message_router

        self.listen_socket: socket.socket | None = None
        # CO-10: one long-lived send socket instead of a fresh socket() + executor
        # round-trip per outgoing datagram — UDP sendto() doesn't block on a
        # connectionless socket, so no executor hop is needed either.
        self.send_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._running = False
        self._listen_task: asyncio.Task[None] | None = None

        # --- Outbound-target learning from inbound traffic (DNS-drift fix) ---
        self._runtime_state_path = runtime_state_path
        # "config" = target_address is still whatever config.json / the runtime
        # overlay set it to; "first_seen" = adopted from the first trusted
        # inbound datagram with no positive identity; "identified" = adopted
        # (or confirmed) from a frame whose `src` matches our own LIVE
        # callsign — the strongest signal, and sticky against anything else.
        self._target_kind: str = "config"
        # Bounded, insertion-ordered set of every distinct trusted source IP
        # seen this process lifetime — also gates the "unexpected source"
        # WARNING below so it logs once per distinct IP, never per packet.
        self._known_source_ips: dict[str, None] = {}
        self._source_ip_cap_logged = False
        # Same shape, for sources REJECTED by `_is_trusted_node_source`: a
        # silent `return` there left an operator whose node is on a routed
        # address (or reaches us over IPv6) with a target that never learns
        # and nothing in the log saying why. Bounded identically — the port
        # is unauthenticated, so this must not become a log amplifier.
        self._untrusted_source_ips: dict[str, None] = {}
        self._untrusted_cap_logged = False
        # Same shape again, for sources that sent a field whose value is not a
        # JSON scalar (`_strip_non_scalar_fields`). Bounded for the same reason:
        # the port is unauthenticated, so a WARNING per malformed datagram would
        # be a remotely-triggerable log amplifier.
        self._non_scalar_source_ips: dict[str, None] = {}
        self._persist_disabled_logged = False
        # Anti-flap accounting for the identified-vs-identified case; see
        # `_TARGET_CHANGE_COOLDOWN_S`. `None` = no change has happened yet, so
        # the very first adoption is never delayed.
        self._last_target_change_s: float | None = None
        self._suppressed_target_changes = 0
        self._flap_warned = False

    def _ensure_send_socket(self) -> socket.socket:
        """Return a usable send socket, re-creating it if it was closed.

        CO-10 made `send_socket` long-lived (created in __init__) and
        `stop_listening()` closes it unconditionally — but nothing recreated it.
        The shutdown ladder stops UDP (step 3) while the SSE server keeps serving
        for up to SHUTDOWN_TIMEOUT_SSE_S (step 4), so a `POST /api/send` landing in
        that window used to `sendto()` on a closed fd, get its OSError swallowed by
        `send_message`'s handler, and silently drop the operator's message. A
        stop→start cycle of the same instance was permanently broken the same way.
        """
        if self.send_socket.fileno() == -1:
            logger.debug("send_socket was closed; re-creating")
            self.send_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        return self.send_socket

    async def start_listening(self) -> None:
        if self._running:
            logger.warning("UDP listener already running")
            return

        self.listen_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.listen_socket.bind(("", self.listen_port))
        self.listen_socket.setblocking(False)

        self._running = True
        self._listen_task = asyncio.create_task(self._listen_loop())

    async def stop_listening(self) -> None:
        if self._running:
            self._running = False
            if self._listen_task:
                self._listen_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await self._listen_task

            if self.listen_socket:
                self.listen_socket.close()
                self.listen_socket = None

            logger.info("UDP listener stopped")

        # Close unconditionally (CO-10): send_socket is created in __init__, not
        # start_listening(), so a handler that was constructed but never started
        # would otherwise leak it since the early-return above used to skip past
        # this entirely.
        self.send_socket.close()

    async def _listen_loop(self) -> None:
        loop = asyncio.get_running_loop()
        try:
            while self._running:
                if self.listen_socket is None:
                    raise RuntimeError("self.listen_socket is unexpectedly None")
                try:
                    data, addr = await loop.sock_recvfrom(self.listen_socket, UDP_RECV_BUFFER_BYTES)
                    await self._process_received_message(data, addr)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.exception("Error in UDP listener; continuing")
                    continue

        finally:
            if self.listen_socket:
                self.listen_socket.close()

    def _wire_log_rx(self, data: bytes, addr: tuple[str, int]) -> None:
        """Persist the raw datagram (Wire record v1) before any decoding."""
        if self.wire_log is not None:
            self.wire_log.log("rx", "udp1799", data, f"{addr[0]}:{addr[1]}")

    async def _process_received_message(self, data: bytes, addr: tuple[str, int]) -> None:
        self._wire_log_rx(data, addr)
        text = decode_and_filter(data)
        message: dict[str, Any] = try_repair_json(text)

        _filter_parsed_text_fields(message)

        await self._learn_target_from_source(addr, message.get("src") if message else None)

        if not message:
            return

        # Before ANY branch below, so every publish path out of this method is
        # covered: this is the one choke point where the firmware's raw
        # sendExtern() JSON enters MCProxy, and MessageRouter re-serializes the
        # routed dict, so normalizing here cleans live SSE frames,
        # messages.raw_json and station_positions in a single move. Must not be
        # pushed down into a branch, and must not move into MessageRouter.publish
        # or storage/ingest.py — those are shared with the BLE path, whose single
        # backslash is already canonical and would be corrupted by a second pass.
        _undouble_aprs_symbol_escapes(message)

        # Same choke point, same firmware bug, different field: `sendExtern()` runs
        # the text-message body through `strEsc()` before handing it to ArduinoJson,
        # so every `"` and `\` a user typed arrives here with a spurious backslash in
        # front of it. Gated to `type == "msg"` inside the helper — a `pos` payload's
        # backslash is a real APRS symbol table id, and the line above exists to
        # protect it.
        _unescape_firmware_msg_body(message)

        # Same choke point, same reason: every publish path below (and therefore
        # every SQLite bind derived from it) is covered exactly once.
        self._reject_non_scalar_fields(message, addr[0])

        # Same choke point: hardware fields (`hw_id`, `lora_mod`, `max_hop`) are
        # normalised once for every frame type, so `messages`, `station_positions`
        # and the live SSE payload all see the same masked ints the BLE copy
        # carries. Absent keys are left absent — see `_coerce_hardware_fields`.
        uncoercible = _coerce_hardware_fields(message)
        if uncoercible:
            logger.debug(
                "Dropped uncoercible hardware field(s) %s from :1799 datagram (src=%s)",
                uncoercible,
                message.get("src"),
            )

        if "msg" not in message:
            if message.get("type") == "tele":
                message["timestamp"] = now_ms()
                _normalize_altitude_to_meters(message)

                # Generate pseudo-callsign from sender IP if src is missing
                if not message.get("src"):
                    try:
                        # Extract last octet from IPv4 address (e.g., 192.168.68.88 → 88)
                        ip_str = addr[0]
                        if "." in ip_str:  # IPv4 only
                            last_octet = int(ip_str.split(".")[-1])
                            if 0 <= last_octet <= 255:  # noqa: PLR2004 - IPv4 octet bound
                                message["src"] = f"NODE-{last_octet}"
                                logger.debug(
                                    "Generated pseudo-callsign %s from IP %s",
                                    message["src"],
                                    ip_str,
                                )
                            else:
                                logger.warning(
                                    "Invalid IP octet %d from %s, skipping telemetry",
                                    last_octet,
                                    ip_str,
                                )
                                return
                        else:
                            # IPv6 or malformed IP - skip telemetry
                            logger.warning("Non-IPv4 address %s for telemetry, skipping", ip_str)
                            return
                    except (ValueError, IndexError, AttributeError):
                        logger.exception(
                            "Failed to parse IP %s for telemetry",
                            addr[0] if addr else "None",
                        )
                        return

                # Log final message with src field
                logger.debug("UDP telemetry (src=%s): %s", message.get("src", "UNKNOWN"), message)

                if self.message_router:
                    await self.message_router.publish("udp", "mesh_message", message)
                return
            await self._handle_non_chat_frame(message)
            return

        message["timestamp"] = now_ms()
        _normalize_altitude_to_meters(message)
        if (
            isinstance(message, dict)
            and isinstance(message.get("msg"), str)
            and not _is_empty_text_msg(message)
            and self.message_router
        ):
            await self.message_router.publish("udp", "mesh_message", message)
            logger.debug(
                "UDP→mesh_message: src=%s dst=%s src_type=%s keys=%s",
                message.get("src"),
                message.get("dst"),
                message.get("src_type", "<MISSING>"),
                list(message.keys()),
            )

    async def _handle_non_chat_frame(self, message: dict[str, Any]) -> None:
        """A datagram without `msg` that is not telemetry: either the delivery-
        status datagram (attribution proposal §6.3, `{"type": "ack", ...}`) or
        something to log and drop. The ack must be claimed here — before this
        branch existed every such frame fell into `_log_non_chat_frame`'s
        DEBUG line and vanished, which is exactly the hole the proposal's §6.2
        describes from the firmware side."""
        if message.get("type") != "ack":
            _log_non_chat_frame(message)
            return
        ack = normalize_extudp_ack(message)
        if ack is None:
            logger.debug("Dropped unusable extUDP ack datagram: %s", message)
            return
        ack["timestamp"] = now_ms()
        if self.message_router:
            await self.message_router.publish("udp", "mesh_message", ack)

    def _reject_non_scalar_fields(self, message: dict[str, Any], ip_str: str) -> None:
        """Apply `_strip_non_scalar_fields` and make the drop diagnosable.

        Two levels on purpose. The DEBUG line fires for EVERY drop, so an operator
        chasing a sender that keeps losing a field always has the full picture with
        `MCAPP_ENV=dev`. The WARNING — the one an untouched production log shows —
        fires once per distinct source address and is bounded at
        `_MAX_TRACKED_SOURCE_IPS`, matching `_note_untrusted_source`: :1799 is
        unauthenticated, so anything that logs once per inbound datagram is a
        remote-controlled log amplifier. Hitting the bound needs no notice of its
        own here (unlike the tracking caps above, which stop the ONLY report):
        the per-drop DEBUG line still covers every source.
        """
        dropped = _strip_non_scalar_fields(message)
        if not dropped:
            return

        logger.debug(
            "UDP: dropped non-scalar field(s) %s from a datagram sent by %s "
            "(the Extern-UDP wire format is flat scalars only)",
            dropped,
            ip_str,
        )
        if ip_str in self._non_scalar_source_ips:
            return
        if len(self._non_scalar_source_ips) >= _MAX_TRACKED_SOURCE_IPS:
            return
        self._non_scalar_source_ips[ip_str] = None
        logger.warning(
            "UDP: datagram from %s carried non-scalar value(s) for top-level field(s) %s; "
            "dropped those field(s) and kept the rest. The Extern-UDP wire format defines "
            "only flat scalar fields; a nested object/array reaches SQLite as a bind "
            "parameter and can leave that station's row half-written. Reported once per "
            "source address.",
            ip_str,
            dropped,
        )

    def _current_my_callsign(self) -> str | None:
        """Live read of the router's own callsign (Wave 1's `apply_callsign`
        keeps this current across a runtime node swap), used to recognise a
        positively-identified frame in `_learn_target_from_source`. Never
        cached — a stale copy here would make "a deliberate re-learn after
        an identity change" silently regress back to treating the new
        node's own frames as merely "unidentified".
        """
        router = self.message_router
        if router is None:
            return None
        callsign = getattr(router, "my_callsign", None)
        return callsign if isinstance(callsign, str) else None

    def _record_seen_source_ip(self, ip_str: str) -> bool:
        """Track a distinct trusted source IP seen on :1799, for GET
        /api/status visibility. Returns True iff `ip_str` was newly added
        this call — used to gate the "unexpected source" WARNING in
        `_learn_target_from_source` so it fires once per distinct IP, never
        per packet.

        Bounded at `_MAX_TRACKED_SOURCE_IPS`: this socket is unauthenticated
        (see `_is_trusted_node_source`), so an unbounded set here would let a
        flood of spoofed/foreign datagrams grow memory (and warning-log
        noise) without limit. Once the cap is hit, further genuinely-new IPs
        are silently NOT tracked/warned about individually — a single
        one-time WARNING names the cap so the operator knows tracking
        stopped, instead of concluding (wrongly) that no more foreign
        senders showed up.
        """
        if ip_str in self._known_source_ips:
            return False
        if len(self._known_source_ips) >= _MAX_TRACKED_SOURCE_IPS:
            if not self._source_ip_cap_logged:
                self._source_ip_cap_logged = True
                logger.warning(
                    "UDP: source-IP tracking cap (%d) reached on :1799; further "
                    "distinct sources will not be individually tracked or warned about",
                    _MAX_TRACKED_SOURCE_IPS,
                )
            return False
        self._known_source_ips[ip_str] = None
        return True

    def _note_untrusted_source(self, ip_str: str) -> None:
        """Report — once per distinct address, bounded — that a datagram
        source was rejected for target learning by `_is_trusted_node_source`.

        Without this the rejection is invisible: an operator whose node sits
        on a routed/public address, or whose node reaches this proxy over
        IPv6, would see the outbound target never adopt and find nothing in
        the log explaining it. The message names the remedy, because the
        rejection is not a fault to fix in the proxy — the static
        `MESHCOM_IOT_TARGET` is the supported answer for that topology.
        """
        if ip_str in self._untrusted_source_ips:
            return
        if len(self._untrusted_source_ips) >= _MAX_TRACKED_SOURCE_IPS:
            if not self._untrusted_cap_logged:
                self._untrusted_cap_logged = True
                logger.warning(
                    "UDP: untrusted-source reporting cap (%d) reached on :1799; further "
                    "distinct rejected sources will not be individually reported",
                    _MAX_TRACKED_SOURCE_IPS,
                )
            return
        self._untrusted_source_ips[ip_str] = None
        logger.warning(
            "UDP: datagram source %s is not eligible for outbound-target learning "
            "(only non-loopback private IPv4 — RFC1918/link-local — is trusted); "
            "target stays %s. If the node really lives on that address, set "
            "MESHCOM_IOT_TARGET in the config explicitly.",
            ip_str,
            self.target_address[0],
        )

    def source_ip_status(self) -> dict[str, Any]:
        """Snapshot of UDP source-IP learning state for `GET /api/status`
        (`sse_routes/stream.py`). Lets the operator notice a second node
        feeding this proxy on :1799 — a misconfiguration worth surfacing
        here, not just a log line that scrolls away.
        """
        return {
            "target": self.target_address[0],
            "target_kind": self._target_kind,
            "known_source_ips": list(self._known_source_ips),
            "multiple_sources": len(self._known_source_ips) > 1,
            # Non-zero means two or more senders are fighting over the target
            # (see `_TARGET_CHANGE_COOLDOWN_S`) — the one-shot WARNING that
            # reports it scrolls away, this does not.
            "suppressed_target_changes": self._suppressed_target_changes,
            "untrusted_source_ips": list(self._untrusted_source_ips),
        }

    def set_configured_target(self, host: str) -> bool:
        """Point a still-unlearned target at `host` (e.g. `<call>.local`).

        Acts only while the kind is "config", keeps it "config" (so the first
        trusted datagram still wins), persists nothing and leaves the
        cooldown state alone. Returns whether the address changed.
        """
        if self._target_kind != "config" or not host or host == self.target_address[0]:
            return False
        self.target_address = (host, self.target_port)
        return True

    async def _adopt_target(self, ip_str: str, kind: str) -> None:
        """Adopt `ip_str` as the outbound target at confidence `kind`
        ("first_seen" or "identified"). A true no-op (no log line, no
        persisted write) unless the ADDRESS itself changes — `kind` can
        silently strengthen from "first_seen" to "identified" without a log
        line when the IP doesn't move, since nothing about where we send
        actually changed.

        An actual address change is additionally rate-limited by
        `_TARGET_CHANGE_COOLDOWN_S`, which is the only thing standing between
        two same-callsign senders and one atomic `runtime.json` rewrite per
        inbound datagram.
        """
        old_ip = self.target_address[0]
        if ip_str == old_ip:
            self._target_kind = kind
            return

        now_s = time.monotonic()
        last_change_s = self._last_target_change_s
        # Rate-limit ONLY identified → identified, the single transition that
        # can repeat. Every other move strictly raises confidence and can
        # happen at most once per process by construction ("config" is only
        # ever left, never returned to; "first_seen" is only adopted while the
        # kind is still "config"), so throttling those would just delay the
        # designed "a positively identified frame beats a guess" upgrade —
        # by up to a minute, at boot, exactly when it matters most.
        is_repeatable_move = self._target_kind == "identified" and kind == "identified"
        if (
            is_repeatable_move
            and last_change_s is not None
            and (now_s - last_change_s) < _TARGET_CHANGE_COOLDOWN_S
        ):
            self._suppressed_target_changes += 1
            if not self._flap_warned:
                self._flap_warned = True
                logger.warning(
                    "UDP: outbound target is being contested — %s tried to take it from %s "
                    "less than %.0fs after the last change; keeping %s. Two senders "
                    "identifying as the same node (duplicate callsign, or one node on two "
                    "interfaces) is a misconfiguration; see udp_suppressed_target_changes "
                    "in GET /api/status.",
                    ip_str,
                    old_ip,
                    _TARGET_CHANGE_COOLDOWN_S,
                    old_ip,
                )
            return

        self.target_address = (ip_str, self.target_port)
        self._target_kind = kind
        self._last_target_change_s = now_s
        confirmed_or_learned = (
            "confirmed by node identity" if kind == "identified" else "learned from inbound traffic"
        )
        logger.info("UDP target %s: %s -> %s", confirmed_or_learned, old_ip, ip_str)
        await self._persist_learned_target(ip_str)

    async def _persist_learned_target(self, ip_str: str) -> None:
        """Persist a newly adopted target IP to the runtime overlay
        (`MESHCOM_IOT_TARGET`), off the asyncio thread. Split out from
        `_adopt_target` purely so tests can monkeypatch just the persist
        step (see `udp_handler_tests`). Same posture as Wave
        1's identity persist (`main.py`'s `_detect_node_identity`): this
        runs inline with mesh ingest on the single `_listen_loop`, so
        synchronous file I/O here must not run on the asyncio thread — it
        would stall UDP recv for every other inbound frame while the write
        is in flight.

        A `None` `_runtime_state_path` means persistence is opt-out (see
        `__init__`): the learned target still takes effect for this process,
        it just does not survive a restart. Reported once at DEBUG so a
        handler that quietly stops persisting is never a mystery.
        """
        if self._runtime_state_path is None:
            if not self._persist_disabled_logged:
                self._persist_disabled_logged = True
                logger.debug(
                    "UDP: learned target %s not persisted — this handler was built without "
                    "a runtime_state_path, so runtime-state persistence is disabled",
                    ip_str,
                )
            return
        await asyncio.to_thread(
            save_runtime_state,
            {"MESHCOM_IOT_TARGET": ip_str},
            path=self._runtime_state_path,
        )

    async def _learn_target_from_source(self, addr: tuple[str, int], src: Any) -> None:
        """Adopt (or confirm) the outbound UDP target from an inbound
        datagram's source address — the DNS-drift fix this wave exists for.
        `target_address` starts as whatever hostname config.json names, and
        CPython's `sendto()` re-resolves that hostname on EVERY outbound
        send (see `send_message`), so once the name stops resolving (node
        renamed/re-paired), every send fails forever with no recovery. The
        node's own inbound traffic on this same port is the one signal that
        is always fresher than the static config.

        Anti-flap policy (the "two-or-more-nodes" border case): once a
        target is locked (`_target_kind != "config"`), an UNIDENTIFIED
        datagram from a DIFFERENT source must NEVER silently replace it —
        that would let two legitimate (or one legitimate + one rogue)
        senders fight over the target every other packet. Only a POSITIVELY
        IDENTIFIED frame — its `src` field equals our own LIVE callsign,
        `MessageRouter.my_callsign` (Wave 1's `apply_callsign` keeps that
        current across a runtime node swap) — can override a locked target:
        that is proof "this address is us", not a guess. Because the
        comparison is always against the LIVE callsign, a deliberate node
        swap and mere flapping are automatically distinguished without any
        extra state to track across the transition: the new node's own
        frames start matching immediately, the old node's frames stop
        matching immediately.

        That leaves one flap the identity rule cannot decide on its own: TWO
        senders that both identify as us (duplicate callsign, or one node
        answering from two interfaces). Neither is more "right" than the
        other, so `_adopt_target` rate-limits actual address changes via
        `_TARGET_CHANGE_COOLDOWN_S` and surfaces the contention instead of
        rewriting `runtime.json` once per inbound datagram.
        """
        ip_str = addr[0]
        if not _is_trusted_node_source(ip_str):
            self._note_untrusted_source(ip_str)
            return

        is_new_ip = self._record_seen_source_ip(ip_str)

        identified = isinstance(src, str) and strip_relay_path(src) == self._current_my_callsign()
        if identified:
            await self._adopt_target(ip_str, "identified")
            return

        if self._target_kind == "config":
            await self._adopt_target(ip_str, "first_seen")
            return

        # Locked onto a target already, and this frame does NOT positively
        # identify as our own node: STICKY. `is_new_ip` gates the warning to
        # once per distinct IP (never per packet) — see _record_seen_source_ip.
        if ip_str != self.target_address[0] and is_new_ip:
            logger.warning(
                "UDP: datagram from unexpected source %s (current target %s) — "
                "ignoring; will not flap the outbound target between multiple senders",
                ip_str,
                self.target_address[0],
            )

    async def send_message(self, message_data: dict[str, Any]) -> None:
        """Transmit one JSON-encoded datagram to the current target.

        Network failures (unresolvable hostname, unreachable host, a send on
        a freshly-closed socket) PROPAGATE to the caller instead of being
        logged and swallowed. Before this fix, `except Exception:
        logger.exception(...)` caught `socket.gaierror` (an OSError
        subclass) on every failed DNS lookup, so `main.py`'s `_send_via_udp`
        — which already has a try/except around this call that surfaces the
        failure to the operator via a `websocket_message` SSE error event —
        never saw it: the operator got silence and `POST /api/send` still
        answered `{"status": "ok"}`. `json.dumps` failures are left
        unguarded on purpose too: a caller passing unserializable data is a
        programming error, not a transport failure, and swallowing it here
        hid bugs the same way.

        A dst/msg pair the node itself could never accept or would silently
        CLIP (see `_dst_msg_wire_violation`) is a THIRD case. It MUST raise,
        not merely log-and-return: `MessageRouter._send_via_udp` (main.py
        ~:1465-1491) already wraps this exact call in
        `try: await udp_handler.send_message(...) except Exception as e:` and,
        on exception, both surfaces a `websocket_message` error event to the
        operator AND publishes a per-message `msg_status{send_failed: true}`
        (`_publish_send_failed`). A bare `return` produces neither: the caller
        sees nothing raised, so its except-block never runs, `POST /api/send`
        still answers `{"status": "ok"}`, and the message silently vanishes —
        exactly the black hole this guard exists to close. Every real caller
        already has this try/except; there is no bare, unguarded call site
        (checked: `commands/response.py`, `commands/ctcping.py`,
        `commands/linkcheck.py`, `commands/topic_beacon.py` all publish to the
        router's `udp_message`/`ble_message` topics rather than calling
        `send_message` directly, so they all route through this same
        try/except, never around it).
        """
        # CHARS-01: same charset policy as the API model, applied before the
        # length guard so internal callers (which bypass SendMessageRequest)
        # are covered and the guard measures what is sent.
        if isinstance(message_data.get("msg"), str):
            message_data = {**message_data, "msg": sanitize_outbound(message_data["msg"])}
        violation = _dst_msg_wire_violation(message_data.get("dst"), message_data.get("msg"))
        if violation is not None:
            logger.warning(
                "UDP_SEND blocked: %s (dst=%r, msg=%.60r)",
                violation,
                message_data.get("dst"),
                message_data.get("msg"),
            )
            raise ValueError(f"UDP_SEND blocked: {violation}")

        json_data = json.dumps(message_data).encode("utf-8")
        logger.debug(
            "UDP_SEND to %s (%d bytes): %.200s",
            self.target_address,
            len(json_data),
            json_data.decode("utf-8"),
        )
        try:
            self._ensure_send_socket().sendto(json_data, self.target_address)
            if self.wire_log is not None:
                self.wire_log.log(
                    "tx", "udp1799", json_data, f"{self.target_address[0]}:{self.target_address[1]}"
                )
        except OSError:
            logger.exception("UDP_SEND failed to %s", self.target_address)
            raise

    def is_running(self) -> bool:
        return self._running

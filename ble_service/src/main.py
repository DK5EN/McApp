"""
BLE Service API - HTTP/SSE interface for remote BLE access.

This FastAPI-compatible (weblite) application exposes BLE functionality via REST endpoints
and Server-Sent Events for real-time notifications.
"""

import asyncio
import base64
import json
import logging
import os
import secrets
import sys
import time
from collections import deque
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Annotated, Any

from sse_starlette.sse import EventSourceResponse

from . import reconnect_policy as rp
from .applink_routes import CredentialStore, build_applink_router
from .ble_models import (
    _BLE_PIN_MAX,
    _BLE_PIN_MIN,
    ConnectRequest,
    DeviceResponse,
    EnsureConnectedResponse,
    EnsureConnectRequest,
    RegisterCacheResponse,
    ResultResponse,
    ScanResponse,
    SendRequest,
    SetPinRequest,
    StatusResponse,
)
from .ble_state import (  # noqa: F401  # re-exported: tests and callers use ble_main.<name>
    _DEFAULT_STATE_FILE,
    _UUID_RE,
    BLE_STATE_FILE,
    _address_kind_of,
    _clear_ble_state,
    _load_ble_pin,
    _load_stopped_reason,
    _load_transport,
    _read_ble_state_file,
    _save_ble_pin,
    _save_ble_state,
    _update_ble_state,
)
from .ble_state import _load_ble_state as _load_ble_state_for
from .ble_types import (
    DISCONNECT_LOST,
    MESHCOM_NAME_PREFIX,
    BleBackend,
    ConnectionState,
    DisconnectInfo,
    build_hello_bytes,
)
from .config_routes import build_config_router, build_node_router
from .post_connect import query_and_sync_clock
from .reconnect_policy import _AUTO_RECONNECT_PROFILE, _STARTUP_CONNECT_PROFILE, _RetryProfile
from .register_json import _json_frame_looks_truncated, _repair_truncated_json_object, _typ_hint
from .register_types import REGISTER_TYPES
from .transport_manager import (
    ERROR_CODE_CONNECT_FAILED,
    StopTarget,
    TransportKind,
    TransportManager,
    error_code_for_result,
    pop_last_disconnect,
    raise_if_busy,
    scan_adapter_or_409,
)
from .weblite import CORSMiddleware, Depends, FastAPI, Header, HTTPException, Query

NOTIFICATION_QUEUE_SIZE = 1000
ACTIVITY_LOG_SIZE = 50
RECONNECT_DELAYS_S = rp.FAST_DELAYS_S
SSE_PING_INTERVAL_S = 30.0  # ⚠ client (ble_client_remote.py SSE_READ_TIMEOUT_S) must exceed this
POST_CONNECT_SETTLE_S = 1.0
# Observed live on mcapp.local, 2026-08-21: after a deploy, the node's
# post-hello 0x44 config register burst (the auto-sent I/SN/G/SA/SE+S1/
# SW+S2/W/AN registers -- see the module docstring's "Extended Register
# Queries" section) never arrived at all, while explicitly queried IO/TM
# replies came back fine -- i.e. the link and the write path were both
# healthy, only the AUTOMATIC post-hello burst was missing. A phone app
# observably waits close to a second between subscribing to notifications
# (CCCD write / start_notify) and sending hello; this service was sending
# hello ~200ms after start_notify (main.py:535-567 pre-fix) -- far faster
# than any phone -- which is suspected of racing the firmware's own
# connect-callback setup so it never arms the burst. This delay is a
# mitigation pending a bench btmon repro against real firmware, NOT a
# proven fix -- the guaranteed recovery is the mcapp-side register-value
# reconciler (built in parallel; queries whatever this delay fails to
# shake loose). See `_connect_and_initialize` and `_ensure_connected_post_init`.
HELLO_SETTLE_DELAY_S = 0.7
# Hard deadline for the ensure_connected() composite (Wave B). Wave A replaced
# the old 3x-attempt connect ladder with a single attempt (plus at most one
# scan-retry for a not-yet-known MAC), each step already bounded by its own
# ble_adapter.py wait_for() (CONNECT_TIMEOUT_S, PROPERTY_SET_TIMEOUT_S, ...).
# This asyncio.wait_for() is main.py's outer safety net against a step that
# somehow doesn't honour its own timeout, not the expected typical duration --
# see CONNECT_REQUEST_TIMEOUT_S in ble_client_remote.py for how the mcapp
# client's timeout is derived from this number.
ENSURE_CONNECTED_DEADLINE_S = 28.0
# Hard deadline for /api/ble/ensure_connected's post-connect init (send_hello,
# POST_CONNECT_SETTLE_S, query_extended_registers), which runs AFTER
# ENSURE_CONNECTED_DEADLINE_S has already returned and is therefore NOT covered
# by it. Unbounded, the route's worst case was the 28s composite plus a hello
# write (WRITE_TIMEOUT_S), the settle second, and two register queries (each a
# write plus REGISTER_QUERY_DELAY_S, both constants from ble_adapter.py) —
# 28 + 5 + 1 + 11.6, i.e. 45.6s. That OVERRUNS the mcapp client's
# CONNECT_REQUEST_TIMEOUT_S of 40s (src/mcapp/ble_client_remote.py): the outer
# timeout fired while this route was still working, mcapp reported a bare
# "Connection error" with NO error_code, and the two processes disagreed about
# whether the node was connected.
# ⚠ INVARIANT, pinned by scripts/ble_service_tests.py — this deadline plus
# ENSURE_CONNECTED_DEADLINE_S must stay strictly under the client's
# CONNECT_REQUEST_TIMEOUT_S, i.e. 28 + 8 = 36 < 40, leaving ~4s for
# HTTP/network overhead. A timeout here
# is NOT a failure: the register queries are best effort (they already swallow
# their own per-command errors) and adapter.is_connected still decides the
# response, so a slow-but-live link is reported as the success it is.
POST_CONNECT_INIT_DEADLINE_S = 8.0
# How long after send_hello() a disconnect is attributed to a rejected
# app-layer hello hash (wrong BLE PIN) rather than a generic connection loss.
# The firmware (phone_commands.cpp) sets ble_disconnect_requested synchronously
# while handling the 0x10 hello frame, so BlueZ observes Connected -> False
# within about a second of the write completing on a healthy link.
# /api/ble/ensure_connected's own post-connect init (POST_CONNECT_SETTLE_S=1s
# settle + two extended-register queries, each up to
# WRITE_TIMEOUT_S+REGISTER_QUERY_DELAY_S ~= 5.8s) can itself run up to ~2.6s
# in the common case, so 5s gives that generous headroom against Pi-Zero-2W
# scheduler/D-Bus jitter while staying far short of the 300s keepalive
# interval or a typical multi-second interference blip -- it should not get
# confused with an unrelated later drop. See _on_adapter_disconnect() and the
# /api/ble/ensure_connected route.
PIN_REQUIRED_WINDOW_S = 5.0

# SSE `status` event `state` values and 409-response `reason` values (BLE-10).
# This is a small transitional/error vocabulary layered on top of BlueZ's own
# connection states — NOT the same thing as mcapp.ble_client.ConnectionState,
# which models BLEAdapter's low-level D-Bus state. ble_service and mcapp are
# separate processes (no shared code), so these are mirrored — not imported —
# as string constants in src/mcapp/ble_client_remote.py. Documented in
# ble_service/README.md's "Status/reason wire vocabulary" section. ⚠ changing
# any of these values is a wire-format break with the mcapp client.
STATUS_CONNECTED = "connected"
STATUS_DISCONNECTED = "disconnected"
STATUS_RECONNECTING = "reconnecting"
STATUS_RECONNECT_EXHAUSTED = "reconnect_exhausted"
REASON_BUSY = "busy"

# `error_code` values on /api/ble/ensure_connected's EnsureConnectedResponse
# (Wave B) -- same mirroring rule as STATUS_*/REASON_* above: mcapp's
# src/mcapp/ble_client_remote.py forwards these strings verbatim to the
# browser (as an added field on the existing `result: "error"` ble_status
# wire frame; NOT a new `result` value -- see that module's docstring) and
# additionally hardcodes "busy" itself for a bare 409 (which has no JSON body
# to carry error_code). ⚠ changing any of these values is a wire-format break.
_ERROR_CODE_PIN_REQUIRED = "pin_required"
_ERROR_CODE_TIMEOUT = "timeout"
_ERROR_CODE_BUSY = "busy"  # == REASON_BUSY; kept as its own name for the error_code vocabulary

# Register TYPs eligible for the GET /api/ble/registers cache (BLE-XX). This is
# every register the device auto-sends on connect PLUS the two it only sends
# on explicit query (see the module's "Extended Register Queries" docstring
# section: I, SN, G, SA, SE+S1, SW+S2, W, AN are auto-sent; IO and TM are
# query-only) -- i.e. every TYP that represents a real, cacheable slice of
# device config. IS1 (build date, follows I) and SN1 (via state, follows SN)
# are the newest two, both auto-sent right alongside their parent -- see
# doc/archive/2026-09-25_2041-is1-sn1-registers-plan.md in the mcapp repo. Deliberately
# excludes two TYPs that DO appear in `D{...}` frames but are not "a register":
#   - CONFFIN: a burst-terminator marker, not a config value in itself.
#   - MH: a rolling mheard list, not a stable register -- caching only the
#     last-seen MH frame would misrepresent it as "the" mheard state when it
#     is really just whichever station was heard most recently.
_CACHEABLE_REGISTER_TYPS = frozenset(REGISTER_TYPES)


def _now_ms() -> int:
    """Current time in milliseconds, matching the DB's millisecond timestamp convention.

    Not shared with src/mcapp/util.py.now_ms() — ble_service is a separate process.
    """
    return int(time.time() * 1000)


# Configure logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger(__name__)

# Configuration from environment
API_KEY = os.getenv("BLE_SERVICE_API_KEY", "")
CORS_ORIGINS = os.getenv("BLE_SERVICE_CORS_ORIGINS", "*").split(",")
BLE_AUTO_CONNECT = os.getenv("BLE_AUTO_CONNECT", "true").lower() != "false"
AUTO_CONNECT_DELAY = int(os.getenv("BLE_AUTO_CONNECT_DELAY", "8"))
_BLE_PIN_ENV = int(os.getenv("BLE_SERVICE_BLE_PIN", "0"))  # startup default from env


@dataclass
class ServiceState:
    """All mutable BLE-service state (BLE-03), replacing what used to be ~10
    module globals individually rebound via scattered `global` statements.

    That scattering had already caused a latent bug: `lifespan()`'s startup PIN
    load assigned a bare `_ble_pin = ...` without declaring `global _ble_pin`,
    so it silently created a function-local shadow instead of updating the
    module global — the service always started with `ble_pin == 0` regardless
    of persisted/env state. Mutating `state.ble_pin` here can't have that bug:
    attribute assignment on an existing object never needs `global`.
    """

    ble_adapter: BleBackend | None = None
    ble_pin: int = 0  # active PIN; 0 = disabled
    notification_queue: deque[dict[str, Any]] = field(
        default_factory=lambda: deque(maxlen=NOTIFICATION_QUEUE_SIZE)
    )
    notification_event: asyncio.Event = field(default_factory=asyncio.Event)
    reconnect_task: asyncio.Task[None] | None = None
    auto_connect_task: asyncio.Task[None] | None = None
    user_disconnected: bool = False
    last_connected_mac: str | None = None
    last_connected_name: str | None = None

    # Reconnect tracking (visible to status endpoint and 409 responses)
    reconnecting: bool = False
    reconnect_attempt: int = 0
    reconnect_max_attempts: int = 0
    reconnect_phase: str | None = None  # fast | slow | network_wait while reconnecting
    last_failure_code: str | None = None  # DisconnectInfo.code of the attempt that just failed

    # pin_required probe (Wave B): a `time.monotonic()` deadline set by
    # /api/ble/ensure_connected right before send_hello(). Consulted (and
    # one-shot-consumed) by _on_adapter_disconnect() to suppress scheduling
    # the auto-reconnect ladder for a disconnect that is really a rejected
    # BLE PIN, not a connection loss worth retrying blindly.
    #
    # ⚠ Must be None outside an in-flight ensure_connected's post-connect init
    # window, and the route clears it in a `finally` to guarantee that. The
    # PIN_REQUIRED_WINDOW_S deadline alone is not enough: on the success path
    # the route finishes its init in ~2.6s, so leaving the deadline armed left
    # ~2.4s in which a GENUINE RF drop was silently swallowed -- no ladder
    # scheduled, mcapp already told "connected", node down until a human
    # pressed Connect. Suppressing a real disconnect is strictly worse than the
    # futile-retry bug this mechanism exists to fix, so the armed window is
    # kept exactly co-extensive with the route's ability to REPORT
    # pin_required. See the route and _on_adapter_disconnect().
    pin_probe_deadline: float | None = None

    # Number of /api/ble/ensure_connected calls currently inside their
    # post-connect init (Wave B). adapter.ensure_connected() releases
    # `_operation_lock` before returning, so `adapter.is_busy` is False for the
    # whole of that init -- and _connect_and_initialize()'s reset_bus() gate
    # (which keys off is_busy) would happily drop the D-Bus bus underneath the
    # in-flight send_hello()/query_extended_registers(). The write then fails
    # with "Not connected", the adapter flips to DISCONNECTED, and the route
    # reports error_code=pin_required -- telling the user their BLE PIN is
    # wrong when nothing was wrong with it. A counter, not a bool: two
    # overlapping requests must not have the first one's exit re-open the gate
    # while the second is still initialising.
    post_connect_init: int = 0

    # Activity log ring buffer
    activity_log: deque[dict[str, Any]] = field(
        default_factory=lambda: deque(maxlen=ACTIVITY_LOG_SIZE)
    )

    # Register cache (GET /api/ble/registers): the last cleanly-parsed
    # `D{...}` frame per TYP, last-write-wins. This is memory the notification
    # deque alone never provided -- NOTIFICATION_QUEUE_SIZE is bounded and
    # unread entries are lost across an mcapp restart, so a register that only
    # arrives once per connect (the auto-sent burst) could be gone before
    # anything ever read it. See `_cache_register_if_applicable` and
    # `_note_register_cache_target`.
    register_cache: dict[str, dict[str, Any]] = field(default_factory=dict)
    # The MAC the register_cache's contents currently describe -- None until
    # the first connect attempt. See `_note_register_cache_target`.
    register_cache_mac: str | None = None

    # App Link transport: the manager owning the active backend, why an automatic
    # reconnect was stopped (None = not stopped), and a delay floor from a backend's
    # `retry_after_s` that the next reconnect wait must respect.
    manager: TransportManager | None = None
    stop_reason: str | None = None
    stop_detail: str | None = None
    retry_floor_s: float = 0.0
    connect_held_for_password: bool = False  # set where a missing password held a connect back


state = ServiceState()
credentials = CredentialStore()  # the App Link password: RAM only, pushed by mcapp


def _status_extras() -> dict[str, Any]:
    """Additive status fields shared by /api/ble/status, /health and every SSE status event."""
    adapter = state.ble_adapter
    kind = state.manager.transport if state.manager else "ble"
    device = adapter.status.device if adapter is not None and adapter.is_connected else None
    return {
        "transport": kind,
        "peer": device.address if device else None,
        "stop_reason": state.stop_reason,
        "stop_detail": state.stop_detail,
        "awaiting_credentials": kind == "applink" and not credentials.is_set,
    }


def _adapter() -> BleBackend:
    """Return the initialized BLE adapter.

    `state.ble_adapter` is typed as `BleBackend | None` because it starts out
    unset, but `lifespan()` always constructs it during ASGI startup, before
    the app accepts any request — so by the time any endpoint or background
    task runs, it is never None. This documents that invariant for mypy
    without changing behavior: if it were ever violated, callers would
    previously have hit an `AttributeError` on the next attribute access;
    they now hit this `RuntimeError` instead.
    """
    if state.ble_adapter is None:
        raise RuntimeError("BLE adapter not initialized (lifespan() must run first)")
    return state.ble_adapter


def _decode_register_frame(data: bytes, notification: dict[str, Any]) -> bool:
    """Decode a `D{...}` register-update notification into `notification`,
    in place. Never raises.

    A `D{` frame carries a full register snapshot (callsign, firmware
    version, group config, ...) as one JSON object; there is no
    multi-notification reassembly anywhere in this codebase (and adding one
    is a firmware-agreement protocol change, out of scope here -- see the
    module's "Multi-Part Responses" docstring for the one place the
    firmware DOES already split a response across notifications, by design
    and on a fixed schedule, not as an MTU workaround). So a truncated or
    malformed frame here has three possible outcomes, in order:

      1. Clean `json.loads` success -- `notification["format"] = "json"`,
         returns True. The common case.
      2. Looks truncated (`_json_frame_looks_truncated`) AND at least one
         complete top-level member survives (`_repair_truncated_json_object`
         -- whole members only, never a guessed/partial value; see its
         docstring): the salvaged object is applied, `notification["format"]
         = "json"`, `notification["partial"] = True`, logged at WARNING
         naming the `TYP`, original length, and which keys survived vs. how
         many characters were discarded, and this returns True. The frame
         still originates from the firmware's own 244-char register-JSON
         payload clamp (`BLE_JSON_PAYLOAD_MAX`, `configuration_global.h`;
         enforced in `addBLEComToOutBuffer`, `loop_functions.cpp:606-611`,
         244 usable chars of a 245-byte cap, 247 bytes including the
         length/type header) cutting a register JSON payload it tried to
         send whole -- a live GCB0..GCB5-full `I` register still overflows
         it even after the 2026-08-28 firmware fix for the worse case. This
         is NOT an ATT MTU issue -- the clamp binds before the frame ever
         reaches the GATT layer, well under either platform's negotiated
         MTU.
      3. Looks truncated but NOT ONE complete top-level member survives, or
         looks genuinely malformed (balanced/closed but not valid JSON, or
         not valid UTF-8 at all): `notification["format"] = "raw"`, no
         partial/best-effort value is applied, logged at ERROR (truncated,
         unsalvageable) or WARNING (malformed-but-intact -- a
         firmware/decoding bug, not a clamp/size problem), and this returns
         False so the caller drops the frame instead of forwarding it.

    Case 2 is the only one where a value reaching `notification["parsed"]`
    is anything less than the complete frame the firmware sent -- and even
    there, every member present is either fully intact or fully absent;
    nothing here ever applies a half-received field. Never raises.
    """
    raw_len = len(data)
    try:
        json_str = data.rstrip(b"\x00").decode("utf-8")[1:]
    except UnicodeDecodeError:
        # A byte sequence cut off mid multi-byte UTF-8 codepoint is itself
        # strong truncation evidence -- the firmware's producer clamp is
        # byte-exact, it does not respect codepoint boundaries.
        notification["format"] = "raw"
        logger.exception(
            "Dropped BLE register update: D{ frame (%d bytes) is not valid UTF-8 -- looks "
            "truncated (cut mid-character), most likely the firmware's 244-char register-"
            "JSON payload clamp (BLE_JSON_PAYLOAD_MAX, configuration_global.h; "
            "addBLEComToOutBuffer, loop_functions.cpp:606-611) cutting the payload before "
            "it reached the wire. The whole register update was discarded, not partially "
            "applied, and was not forwarded.",
            raw_len,
        )
        return False

    try:
        notification["parsed"] = json.loads(json_str)
    except json.JSONDecodeError as e:
        if _json_frame_looks_truncated(json_str):
            typ = _typ_hint(json_str)
            repaired = _repair_truncated_json_object(json_str)
            parsed_repair: Any = None
            if repaired is not None:
                repaired_json, discarded_chars = repaired
                try:
                    parsed_repair = json.loads(repaired_json)
                except json.JSONDecodeError:
                    parsed_repair = None
            if isinstance(parsed_repair, dict):
                notification["parsed"] = parsed_repair
                notification["format"] = "json"
                notification["partial"] = True
                logger.warning(
                    "Salvaged truncated BLE register update%s: D{ frame (%d bytes, %d chars "
                    "decoded) was cut by the firmware's 244-char register-JSON payload clamp "
                    "(BLE_JSON_PAYLOAD_MAX, configuration_global.h; addBLEComToOutBuffer, "
                    "loop_functions.cpp:606-611) -- recovered %d surviving key(s) (%s) and "
                    "discarded %d trailing char(s), including any partial member. Applying "
                    "and forwarding it as a PARTIAL register update.",
                    f" (TYP={typ!r})" if typ else "",
                    raw_len,
                    len(json_str),
                    len(parsed_repair),
                    ", ".join(sorted(parsed_repair)),
                    discarded_chars,
                )
                return True
            notification["format"] = "raw"
            logger.exception(
                "Dropped BLE register update%s: D{ frame (%d bytes, %d chars decoded) looks "
                "truncated (unbalanced or unclosed JSON) and no complete top-level member "
                "could be salvaged -- most likely the firmware's 244-char register-JSON "
                "payload clamp (BLE_JSON_PAYLOAD_MAX, configuration_global.h; "
                "addBLEComToOutBuffer, loop_functions.cpp:606-611), not an ATT MTU overflow. "
                "The whole register update was discarded, not partially applied, and was "
                "not forwarded.",
                f" (TYP={typ!r})" if typ else "",
                raw_len,
                len(json_str),
            )
        else:
            notification["format"] = "raw"
            logger.warning(
                "Dropped BLE register update: malformed JSON in D{ frame (%d bytes) -- the "
                "frame arrived intact (braces balanced, properly closed), so this is a "
                "firmware/decoding bug, not a clamp/size problem; json error: %s. The "
                "register update was discarded and was not forwarded.",
                raw_len,
                e,
            )
        return False
    else:
        notification["format"] = "json"
        return True


def _cache_register_if_applicable(parsed: Any) -> None:
    """Store a `D{...}` register frame in `state.register_cache`, keyed by
    its `TYP` value, last-write-wins -- called only from
    `notification_callback` after `_decode_register_frame` has reported
    success (format == "json", return True). A frame that could not be
    parsed or salvaged at all never reaches here (that function returns
    False and the caller drops it before this is ever called) -- but one
    that WAS salvaged from a truncated payload (`notification["partial"] =
    True`, see `_decode_register_frame`'s case 2 and
    `_repair_truncated_json_object`) reaches here the same as a fully clean
    parse and is cached the same way: whatever top-level keys survived the
    salvage are real, complete values, so caching a partial-but-honest
    snapshot is preferable to caching nothing and re-querying the register.
    This function itself has no notion of "partial" -- it just stores
    whatever dict it is handed.

    Never raises and does nothing for anything that is not one of
    `_CACHEABLE_REGISTER_TYPS` -- in particular CONFFIN (a burst terminator,
    not a register) and MH (a rolling mheard list, not a stable register) are
    silently ignored, not cached under a misleading "last MH" key.

    Deliberately never cleared on a plain disconnect (see
    `_note_register_cache_target` for the one event that DOES clear it): a
    cached register value is the node's last known config, and serving a
    stale-but-real value from before a dropped link is preferable to serving
    nothing, especially since this cache exists precisely because the
    post-hello auto-sent burst has been observed to go missing entirely (see
    HELLO_SETTLE_DELAY_S).
    """
    if not isinstance(parsed, dict):
        return
    typ = parsed.get("TYP")
    if not isinstance(typ, str) or typ not in _CACHEABLE_REGISTER_TYPS:
        return
    state.register_cache[typ] = parsed
    # Wake whoever waits for this register (set_time() waiting for the SN1
    # push, see BLEAdapter.wait_for_register). After the store, so a waiter
    # that wakes reads the value that tripped it.
    if state.ble_adapter is not None:
        state.ble_adapter.note_register(typ)


def _note_register_cache_target(mac: str) -> None:
    """Register `mac` as the device `state.register_cache`'s contents
    describe, clearing the cache first if it currently holds a DIFFERENT
    device's values.

    Deliberate choice: the cache is NOT cleared on every disconnect (see
    `_cache_register_if_applicable`'s docstring) -- but a cache populated by
    node X must never be attributed to node Y. Switching the connect TARGET
    is the one event this module can observe that means the cached values
    are no longer even about the currently-relevant device, so it is the
    only thing that clears the cache early rather than waiting for fresh
    values to overwrite each key one at a time (which could otherwise leave
    a stale mix of X's and Y's registers visible for however long it takes
    Y to resend its own full burst).

    Called from every connect entry point, BEFORE the connect attempt
    itself -- `_connect_and_initialize` (explicit /api/ble/connect,
    auto-reconnect, startup auto-connect) and `ensure_connected_route`
    (`/api/ble/ensure_connected`, which does not go through
    `_connect_and_initialize`) -- rather than only on success: clearing only
    after a successful connect would let a stale, wrong-device cache answer
    GET /api/ble/registers for the whole (sometimes tens-of-seconds)
    duration of a connect attempt to a different device.

    A no-op (does not clear) the first time it is ever called, since
    `register_cache_mac` starts at None and the cache starts empty -- and
    a no-op on every subsequent call for the SAME mac, which is what makes
    reconnecting to the same node (auto-reconnect, or the user re-tapping
    the node they were already on) keep the cache instead of blanking it.
    """
    if state.register_cache_mac is not None and state.register_cache_mac != mac:
        cleared = len(state.register_cache)
        state.register_cache.clear()
        logger.info(
            "Register cache cleared: connect target changed from %s to %s "
            "(%d cached register(s) discarded)",
            state.register_cache_mac,
            mac,
            cleared,
        )
    state.register_cache_mac = mac


def notification_callback(data: bytes) -> None:
    """Called when BLE notification received"""
    timestamp = _now_ms()

    # Try to parse as JSON or binary
    notification: dict[str, Any] = {
        "timestamp": timestamp,
        "raw_base64": base64.b64encode(data).decode("ascii"),
        "raw_hex": data.hex(),
    }

    # Attempt to decode
    try:
        if data.startswith(b"D{"):
            if not _decode_register_frame(data, notification):
                # Unsalvageable register frame (truncated with no complete
                # member recoverable, or genuinely malformed):
                # _decode_register_frame already logged why (loudly -- ERROR
                # or WARNING, never just DEBUG). A frame it COULD salvage
                # already came back True with format == "json" above and
                # was cached; nothing downstream consumes format == "raw"
                # for a D{ frame (ble_client_remote.py only handles
                # "json"/"binary"), so queuing it for SSE delivery was pure
                # noise dressed up as forwarding -- an "discarded" log next to
                # code that still shipped the fragment to every SSE client.
                # Drop it here instead: never enqueued, never forwarded.
                return
            _cache_register_if_applicable(notification.get("parsed"))
        elif data.startswith(b"@"):
            # Binary mesh message
            notification["format"] = "binary"
            notification["prefix"] = data[:2].decode("ascii", errors="replace")
        else:
            notification["format"] = "unknown"
    except Exception as e:
        logger.warning("Notification decode error: %s", e)
        notification["format"] = "raw"

    state.notification_queue.append(notification)
    state.notification_event.set()
    logger.debug("Notification queued: %s", notification.get("format", "unknown"))


# --- State persistence ---


def _resolved_device_name() -> str | None:
    """The device name BlueZ resolved for the currently-connected device.

    `adapter.connect()` populates `status.device.name` from the D-Bus `Name`
    property, so by the time a connect (explicit or auto-reconnect) has
    succeeded this is the real advertised name — e.g. "MC-b878-DK5EN-98".
    Returns None when nothing is connected or BlueZ gave no name, so callers
    can fall back rather than persist an empty string.
    """
    device = _adapter().status.device
    if device is not None and device.name:
        return str(device.name)
    return None


def _load_ble_state() -> str | None:
    """Thin wrapper: `ble_state._load_ble_state` with the active adapter."""
    return _load_ble_state_for(state.ble_adapter)


# --- Connect + initialize helper ---


async def _preempt_background_connect() -> None:
    """Cancel a reconnect/startup retry loop that is not the caller itself (INC-148).

    /api/ble/connect reaches this through `_connect_and_initialize` (its own source is
    pinned byte for byte); a retry loop (rp.IN_RETRY_LOOP) is left alone.
    """
    if rp.should_preempt(state.reconnect_task, state.auto_connect_task):
        await _cancel_background_connect_tasks()


async def _connect_and_initialize(mac: str) -> bool:
    """Connect to device and run post-connect initialization. Returns True on success."""
    _note_register_cache_target(mac)
    await _preempt_background_connect()  # an operator's connect cancels a running retry loop
    adapter = _adapter()

    # Clean up a stale bus before reconnect -- but only when nothing else is
    # mid-operation. reset_bus() drops adapter.bus WITHOUT taking
    # _operation_lock (it has no lock of its own -- see its docstring), so
    # calling it unconditionally here could rip the bus out from under a
    # DIFFERENT in-flight locked operation (e.g. /api/ble/ensure_connected)
    # that is using that same bus for its own D-Bus calls: this function is
    # also the entry point _auto_reconnect() uses on a disconnect-triggered
    # reconnect, which can race an unrelated caller that already holds the
    # lock. Skipping the reset while busy is safe: adapter.connect() (right
    # below) queues on _operation_lock until the busy operation releases it,
    # and _ensure_bus() lazily reconnects if adapter.bus ends up None anyway
    # -- so a live bus left behind by the operation that just finished is
    # reused instead of being torn down for no reason.
    #
    # `state.post_connect_init` extends that same skip over the one window
    # is_busy cannot see: adapter.ensure_connected() releases `_operation_lock`
    # before /api/ble/ensure_connected runs its own send_hello()/
    # query_extended_registers(), so is_busy reads False there while the bus is
    # very much in use. See ServiceState.post_connect_init.
    if not adapter.is_busy and state.post_connect_init == 0:
        adapter.reset_bus()

    success = await adapter.connect(mac)
    if success:
        await adapter.start_notify()
        # HELLO_SETTLE_DELAY_S: see its definition for why hello no longer
        # follows start_notify immediately.
        await asyncio.sleep(HELLO_SETTLE_DELAY_S)
        await adapter.send_hello()
        await asyncio.sleep(POST_CONNECT_SETTLE_S)
        await query_and_sync_clock(adapter)
    return success


async def _cancel_background_connect_tasks() -> None:
    """Cancel and AWAIT `state.reconnect_task`/`state.auto_connect_task`
    before an explicit /api/ble/ensure_connected starts (Wave B).

    Without the await, a background reconnect can race the caller: the user
    taps node B, the reconnect loop (still chasing node A) wakes and wins
    `_operation_lock` first, and the system ends up connected to node A while
    the user is looking at an error for node B. `task.cancel()` alone (as
    /api/ble/disconnect and /api/ble/cancel_reconnect already do) only
    *requests* cancellation -- it does not guarantee the task has actually
    stopped touching the adapter by the time this function returns; only
    awaiting it does.

    `asyncio.gather(..., return_exceptions=True)` rather than a
    `suppress(CancelledError)` around each individual await, for two reasons:
      - `suppress` also swallows a CancelledError raised into THIS task.
        Uvicorn cancels in-flight request handlers on shutdown, so the
        suppressing form silently resumed the route and started a fresh BLE
        connect on a service that was going away. gather re-raises that one
        while still absorbing the awaited tasks' own cancellations.
      - it cancels BOTH tasks before awaiting either, instead of letting the
        second keep running (and keep grabbing `_operation_lock`) for as long
        as the first takes to unwind.
    """
    tasks = [
        task
        for task in (state.reconnect_task, state.auto_connect_task)
        if task is not None and not task.done()
    ]
    for task in tasks:
        task.cancel()
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)
    state.reconnect_task = None
    state.auto_connect_task = None
    state.reconnecting = False
    state.reconnect_attempt = 0


async def _ensure_connected_post_init(adapter: BleBackend) -> None:
    """The post-connect initialisation /api/ble/ensure_connected runs after
    `adapter.ensure_connected()` returns -- the same steps
    `_connect_and_initialize()` performs, minus `start_notify()` (which
    `ensure_connected()` already did itself).

    Split out of the route body only so it can be wrapped in a single
    `asyncio.wait_for(POST_CONNECT_INIT_DEADLINE_S)`: none of these steps is
    covered by ENSURE_CONNECTED_DEADLINE_S, and together they can outlast the
    mcapp client's whole request budget. See POST_CONNECT_INIT_DEADLINE_S.
    """
    # HELLO_SETTLE_DELAY_S: `ensure_connected()` already ran start_notify()
    # before returning, so hello still followed it almost immediately without
    # this -- see that constant's definition.
    await asyncio.sleep(HELLO_SETTLE_DELAY_S)
    await adapter.send_hello()
    await asyncio.sleep(POST_CONNECT_SETTLE_S)
    if adapter.is_connected:
        await query_and_sync_clock(adapter)


# --- Auto-reconnect / auto-connect ---


def _log_activity(action: str, detail: str = "", level: str = "info") -> None:
    """Append an entry to the activity log ring buffer."""
    state.activity_log.append(
        {
            "ts": _now_ms(),
            "action": action,
            "detail": detail,
            "level": level,
        }
    )


def _push_status_event(conn_state: str, **kwargs: Any) -> None:
    """Push a BLE status change event into the notification queue for SSE delivery."""
    event: dict[str, Any] = {
        "event_type": "status",
        "state": conn_state,
        "timestamp": _now_ms(),
        **_status_extras(),
        **kwargs,
    }
    state.notification_queue.append(event)
    state.notification_event.set()
    logger.info("Status event pushed: %s", conn_state)


def _record_stop(info: DisconnectInfo) -> None:
    """The node (or a wrong password) says stop: remember why, persist it, push the event.

    `no_password` is shown but not persisted: pushing the password must be able to retry.
    """
    state.stop_reason = info.code
    state.stop_detail = info.detail
    state.reconnecting = False
    state.reconnect_attempt = 0
    if info.code != "no_password":
        _update_ble_state(stopped_reason=info.code, stopped_detail=info.detail)
    _push_status_event(STATUS_DISCONNECTED, reason=info.code)
    _log_activity("reconnect_stopped", f"Stopped: {info.code}", "warn")


def _stop_after_failed_attempt(adapter: BleBackend, target: StopTarget | None = None) -> bool:
    """Read what the backend recorded about the attempt that just failed.

    True: the node says stop (recorded once, even when the disconnect callback already did);
    the caller must not try again. With `target` (transport, address) a persisted stop also
    persists them, so the state file stays coherent. A `retry_after_s` raises the next floor.
    """
    info = pop_last_disconnect(adapter)
    state.last_failure_code = info.code if info is not None else None
    if info is None:
        return False
    if info.stop and info.code != "user":
        if (state.stop_reason, state.stop_detail) != (info.code, info.detail):
            _record_stop(info)
        if target is not None and info.code != "no_password":  # that stop is never persisted
            _update_ble_state(transport=target[0], device_mac=target[1])
        return True
    if info.retry_after_s:
        state.retry_floor_s = max(state.retry_floor_s, info.retry_after_s)
    return False


def _on_adapter_disconnect(info: DisconnectInfo = DISCONNECT_LOST) -> None:
    """Called by the backend on an unexpected disconnect, with the reason."""
    if info.stop and info.code != "user":
        _record_stop(info)
        return
    if info.retry_after_s:
        state.retry_floor_s = max(state.retry_floor_s, info.retry_after_s)
    _push_status_event(STATUS_DISCONNECTED)
    _log_activity("disconnect", "Unexpected connection loss", "warn")
    if state.user_disconnected:
        return

    # pin_required suppression (Wave B): a disconnect this soon after
    # /api/ble/ensure_connected sent hello is almost certainly the firmware
    # rejecting a wrong BLE PIN (phone_commands.cpp's ble_disconnect_requested),
    # not a connection worth chasing with the reconnect ladder. Scheduling
    # _auto_reconnect() here would re-send the SAME wrong hello on every one
    # of RECONNECT_DELAYS_S's 4 attempts (~95s) and bury the PIN prompt behind
    # a "Reconnecting (1/4)" spinner. One-shot: consumed (cleared) here
    # whether or not it was actually still within the window, so a stale
    # deadline can never suppress a LATER, unrelated disconnect.
    if state.pin_probe_deadline is not None:
        deadline = state.pin_probe_deadline
        state.pin_probe_deadline = None
        on_applink = state.manager is not None and state.manager.transport == "applink"
        if time.monotonic() <= deadline and not on_applink:  # PIN is BLE-only
            logger.warning(
                "Disconnect within %.1fs of hello -- treating as a rejected BLE PIN, "
                "suppressing auto-reconnect",
                PIN_REQUIRED_WINDOW_S,
            )
            return

    logger.warning("Unexpected disconnect detected, scheduling auto-reconnect")
    # Schedule reconnect (can't await from sync callback)
    if rp.may_spawn_reconnect(state.reconnect_task, state.auto_connect_task):
        state.reconnect_task = asyncio.create_task(_auto_reconnect())


def _end_retry(cancel_activity: bool = False) -> bool:
    """Common exit of `_retry_connect` when nothing got connected: clear the tracking."""
    state.reconnecting = False
    state.reconnect_attempt = 0
    state.reconnect_phase = None
    if cancel_activity:
        _log_activity("reconnect_cancelled", "Cancelled by user", "info")
    return False


async def _retry_connect(  # noqa: PLR0911, PLR0912, PLR0915 - consolidates two near-duplicate loops (BLE-02)
    mac: str,
    name: str,
    profile: _RetryProfile,
    delays: tuple[int, ...] = RECONNECT_DELAYS_S,
    slow_delays: tuple[int, ...] | None = None,
) -> bool:
    """Shared retry-with-backoff loop for BLE-02's two near-duplicate callers:
    `_auto_reconnect` (reacts to an unexpected disconnect — backs off *before*
    each attempt, no per-attempt timeout) and `_startup_auto_connect` (tries
    immediately after the initial hardware-settle wait, backs off *between*
    attempts on failure, wraps each attempt in a 30s timeout). See `profile`
    (`_AUTO_RECONNECT_PROFILE`/`_STARTUP_CONNECT_PROFILE`) for what varies.

    `delays` is the fast phase. With `slow_delays` the loop does not end after it: it
    continues on that schedule (last value repeating) until a connect succeeds or a stop
    ends it (INC-148), and a failure that is this host's own network being down holds the
    phase in `network_wait` (probe every rp.NETWORK_WAIT_S, no attempt spent). `slow_delays`
    defaults to rp.SLOW_DELAYS_S for the production `delays`; a caller passing its own ladder
    (tests) gets none unless it asks, and the loop gives up after `delays` (`reconnect_exhausted`).
    """
    label = profile.label
    sched = rp.ReconnectSchedule(delays, slow_delays)
    state.reconnecting = True
    attempt = 0
    delay = 0
    net_wait = False
    in_loop = rp.IN_RETRY_LOOP.set(True)
    try:
        while True:
            if net_wait:
                phase, delay = rp.PHASE_NETWORK_WAIT, rp.NETWORK_WAIT_S
            else:
                step = sched.next()
                if step is None:
                    break
                phase, delay = step
                attempt += 1
                if sched.entered_slow():
                    logger.warning(rp.SLOW_NOTICE, label, min(sched.slow), max(sched.slow), mac)
            if state.user_disconnected:
                if profile.log_cancel_info:
                    logger.info("%s cancelled (user disconnected)", label)
                return _end_retry(profile.log_cancel_activity)
            if not profile.sleep_before_attempt and _adapter().is_connected:
                logger.info("Already connected, stopping %s", label.lower())
                return _end_retry()

            state.reconnect_phase = phase
            state.reconnect_attempt = attempt
            state.reconnect_max_attempts = len(delays) if phase == rp.PHASE_FAST else 0
            of = f"{attempt}/{len(delays)}" if phase == rp.PHASE_FAST else str(attempt)
            pop_last_disconnect(_adapter())  # a stale reason must not be read as this attempt's
            wait = max(delay, state.retry_floor_s)  # a backend's retry_after_s is a floor
            event = {
                "attempt": attempt,
                "max_attempts": state.reconnect_max_attempts,
                "phase": phase,
                "device_name": name,
                "device_address": mac,
            }
            if profile.sleep_before_attempt:
                state.retry_floor_s = 0.0
                _push_status_event(STATUS_RECONNECTING, next_retry_in=wait, **event)
                if net_wait:
                    logger.debug("%s: network_wait probe in %ds (%s)", label, wait, mac)
                else:
                    _log_activity(
                        profile.attempt_action,
                        f"Attempt {of} to {name} (waiting {wait}s)",
                        profile.attempt_log_level,
                    )
                    logger.info("%s attempt %s in %ds to %s", label, of, wait, mac)
                await asyncio.sleep(wait)

                if state.user_disconnected:
                    return _end_retry(profile.log_cancel_activity)
                if _adapter().is_connected:
                    logger.info("Already reconnected, stopping %s", label.lower())
                    return _end_retry()
            else:
                _push_status_event(STATUS_RECONNECTING, next_retry_in=delay, **event)
                if net_wait:
                    logger.debug("%s: network_wait probe (%s)", label, mac)
                else:
                    logger.info("%s attempt %s to %s", label, of, mac)
                    _log_activity(
                        profile.attempt_action, f"Attempt {of} to {name}", profile.attempt_log_level
                    )

            if state.stop_reason not in (None, "no_password"):
                return _end_retry()  # a stop recorded by another path ends this loop too
            local_net_down = False
            try:
                coro = _connect_and_initialize(mac)
                success = (
                    await asyncio.wait_for(coro, timeout=profile.connect_timeout)
                    if profile.connect_timeout is not None
                    else await coro
                )
                if success and not _adapter().is_connected:  # lost again during post-init
                    logger.warning("%s attempt %s: link dropped during setup", label, of)
                    success = False
                if success:
                    logger.info("%s successful to %s", label, mac)
                    state.reconnecting = False
                    state.reconnect_attempt = 0
                    state.reconnect_phase = None
                    # Persist the name the adapter just resolved from BlueZ. Without
                    # this, `_save_ble_state` only ever ran from the /api/ble/connect
                    # route, so a device paired before the name-resolution fix (or
                    # connected by any path other than an explicit API call) kept
                    # `"device_name": null` in ble_state.json forever — every restart
                    # auto-reconnects, reloads the null, and logs "(None)" while
                    # /api/ble/status reports the real name. Observed live on
                    # mcapp.local after the 2026-07-31 deploy.
                    resolved = _resolved_device_name() or state.last_connected_name
                    if resolved and resolved != state.last_connected_name:
                        state.last_connected_name = resolved
                    if resolved:
                        _save_ble_state(mac, resolved)
                    _push_status_event(
                        STATUS_CONNECTED,
                        device_address=mac,
                        device_name=state.last_connected_name or name,
                    )
                    _log_activity(
                        profile.success_action, f"{profile.success_detail} {name}", "info"
                    )
                    return True
                (logger.debug if net_wait else logger.warning)("%s attempt %s failed", label, of)
                if not net_wait:  # a network_wait probe failing every 10 s is expected
                    _log_activity(profile.failed_action, f"Attempt {of} failed", "error")
            except Exception as e:
                local_net_down = rp.is_local_network_error(e)
                (logger.debug if net_wait else logger.warning)(
                    "%s attempt %s error: %s", label, of, e
                )
                if not net_wait:
                    _log_activity(profile.failed_action, f"Attempt {of} error: {e}", "error")

            if _stop_after_failed_attempt(_adapter()):
                return _end_retry()  # the node said stop (wrong password, taken over...)
            local_net_down = sched.unbounded and (
                local_net_down or state.last_failure_code == rp.NET_UNREACHABLE_CODE
            )
            if local_net_down and not net_wait:
                logger.info(
                    "%s: local network down, probing every %ds (%s)", label, rp.NETWORK_WAIT_S, mac
                )
            elif net_wait and not local_net_down:
                logger.info("%s: network is back, resuming the schedule (%s)", label, mac)
            net_wait = local_net_down

            if not profile.sleep_before_attempt and (net_wait or sched.has_next()):
                wait = max(rp.NETWORK_WAIT_S if net_wait else delay, state.retry_floor_s)
                state.retry_floor_s = 0.0
                (logger.debug if net_wait else logger.info)("Retrying in %ds...", wait)
                await asyncio.sleep(wait)
    finally:
        rp.IN_RETRY_LOOP.reset(in_loop)
        if net_wait:
            logger.info("%s: leaving network_wait (%s)", label, mac)

    _end_retry()
    _push_status_event(
        STATUS_RECONNECT_EXHAUSTED,
        attempts=len(delays),
        device_name=name,
        device_address=mac,
    )
    _log_activity(
        "reconnect_exhausted",
        f"All {len(delays)}{profile.exhausted_detail} to {name} failed",
        "error",
    )
    if profile.exhausted_log_count:
        logger.error("%s exhausted all %d attempts for %s", label, len(delays), mac)
    else:
        logger.error("%s exhausted all attempts for %s", label, mac)
    return False


async def _auto_reconnect() -> None:
    """Attempt to reconnect with exponential backoff after unexpected disconnect."""
    mac = state.last_connected_mac
    name = state.last_connected_name or mac or "unknown"
    if not mac:
        logger.warning("No previous MAC address for auto-reconnect")
        return

    await _retry_connect(mac, name, _AUTO_RECONNECT_PROFILE)


async def _startup_auto_connect() -> None:
    """Auto-connect to last-known device after service startup."""

    stopped = _load_stopped_reason()
    if stopped is not None:  # taken over / wrong password: only the user may connect again
        state.stop_reason, state.stop_detail = stopped
        logger.info("Auto-connect skipped: stopped (%s)", stopped[0])
        return
    mac = _load_ble_state()
    if not mac:
        logger.info("No saved BLE state — skipping auto-connect")
        return
    applink = state.manager is not None and state.manager.transport == "applink"
    if applink and not credentials.is_set:
        logger.info("App Link auto-connect waits for the password (awaiting_credentials)")
        state.connect_held_for_password = True
        return

    # Also load device name from state file. Type-checked the same way
    # `_load_ble_state` checks the MAC: `StatusResponse.device_name` is
    # `str | None`, so a non-string here (a corrupted or hand-edited state
    # file) reached pydantic's response-model validation and turned every
    # GET /api/ble/status into a 500 until the next successful connect.
    saved_name = _read_ble_state_file().get("device_name")
    state.last_connected_name = saved_name if isinstance(saved_name, str) and saved_name else None

    state.last_connected_mac = mac
    state.user_disconnected = False
    name = state.last_connected_name or mac

    if not applink:  # App Link has no hardware to settle
        logger.info("Auto-connect: waiting %ds for Bluetooth hardware...", AUTO_CONNECT_DELAY)
        _log_activity("startup_auto_connect", f"Waiting {AUTO_CONNECT_DELAY}s for hardware", "info")
        await asyncio.sleep(AUTO_CONNECT_DELAY)

    await _retry_connect(mac, name, _STARTUP_CONNECT_PROFILE)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Startup and shutdown lifecycle"""

    logger.info("Starting BLE Service")
    if not API_KEY:
        logger.warning("No API key configured — BLE service is unauthenticated")

    # PIN: persisted state takes priority over env var default
    state.ble_pin = _load_ble_pin() or _BLE_PIN_ENV
    logger.info("BLE PIN: %s", "disabled" if state.ble_pin == 0 else "set")

    credentials.clear()  # RAM only: after a restart mcapp pushes it again (awaiting_credentials)
    state.manager = TransportManager(
        ble_kind=os.environ.get("BLE_BACKEND"),
        notification_callback=notification_callback,
        register_lookup=lambda: state.register_cache,
        hello_bytes=build_hello_bytes(state.ble_pin),
        credentials=credentials,
        on_disconnect=_on_adapter_disconnect,
    )
    state.manager.pairing_passkey = state.ble_pin
    state.ble_adapter = state.manager.build(_load_transport())
    stopped = _load_stopped_reason()
    state.stop_reason, state.stop_detail = stopped or (None, None)

    # Auto-connect to last-known device if enabled
    if BLE_AUTO_CONNECT:
        state.auto_connect_task = asyncio.create_task(_startup_auto_connect())
    else:
        logger.info("Auto-connect disabled (BLE_AUTO_CONNECT=false)")

    yield

    # Cleanup
    logger.info("Shutting down BLE Service")
    if state.auto_connect_task and not state.auto_connect_task.done():
        state.auto_connect_task.cancel()
    if state.reconnect_task and not state.reconnect_task.done():
        state.reconnect_task.cancel()

    # Notify SSE clients before closing
    _push_status_event(STATUS_DISCONNECTED, reason="service_shutdown")
    await asyncio.sleep(0.5)  # allow SSE delivery

    if state.ble_adapter and state.ble_adapter.is_connected:
        await state.ble_adapter.disconnect()


app = FastAPI(
    title="McApp BLE Service",
    description="Remote BLE access for MeshCom devices",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- Authentication ---


def _api_key_valid(x_api_key: str | None) -> bool:
    """Constant-time API-key check (BLE-16). No key configured — or explicitly
    "disabled" — means auth is off and any request is authorized.
    """
    if not API_KEY or API_KEY == "disabled":
        return True
    if x_api_key is None:
        return False
    return secrets.compare_digest(x_api_key, API_KEY)


async def verify_api_key(x_api_key: Annotated[str | None, Header()] = None) -> bool:
    """Verify API key header"""
    if not _api_key_valid(x_api_key):
        raise HTTPException(status_code=401, detail="Invalid API key")
    return True


async def _on_credentials_set() -> None:
    """The password arrived: start the connect the missing password held back (never awaited)."""
    manager = state.manager
    held = state.connect_held_for_password or state.stop_reason == "no_password"
    if not held:
        return  # nothing was held back; a push ahead of a user connect must not log in itself
    state.connect_held_for_password = False
    if state.stop_reason == "no_password":
        state.stop_reason, state.stop_detail = None, None
    busy = (state.auto_connect_task, state.reconnect_task)
    if (
        manager is None
        or manager.transport != "applink"
        or manager.backend.is_connected
        or _load_stopped_reason() is not None
        or any(t is not None and not t.done() for t in busy)
    ):
        return
    state.auto_connect_task = asyncio.create_task(_startup_auto_connect())


def _adapter_late() -> BleBackend:
    """Late-bound `_adapter` for the split routers, so a patched `main._adapter` applies."""
    return _adapter()


app.include_router(build_config_router(adapter_fn=_adapter_late, api_key_dep=verify_api_key))
app.include_router(build_node_router(adapter_fn=_adapter_late, api_key_dep=verify_api_key))
app.include_router(
    build_applink_router(
        credentials=credentials, api_key_dep=verify_api_key, on_credentials_set=_on_credentials_set
    )
)

# --- API Endpoints ---


@app.get("/api/ble/status", response_model=StatusResponse)
async def get_status(_: bool = Depends(verify_api_key)) -> StatusResponse:
    """Get current BLE connection status"""
    adapter = _adapter()
    status = adapter.status

    return StatusResponse(
        connected=adapter.is_connected,
        state=STATUS_RECONNECTING if state.reconnecting else status.state.value,
        device_address=status.device.address if status.device else state.last_connected_mac,
        device_name=status.device.name if status.device else state.last_connected_name,
        address_kind=adapter.address_kind,
        last_activity=status.last_activity,
        error=status.error,
        reconnecting=state.reconnecting,
        reconnect_attempt=state.reconnect_attempt if state.reconnecting else None,
        reconnect_max_attempts=state.reconnect_max_attempts if state.reconnecting else None,
        reconnect_phase=state.reconnect_phase if state.reconnecting else None,
        **_status_extras(),
    )


@app.get("/api/ble/devices", response_model=ScanResponse)
async def scan_devices(
    timeout: float = Query(default=5.0, ge=1.0, le=30.0),  # noqa: ASYNC109 - public API takes timeout
    prefix: str = Query(default=MESHCOM_NAME_PREFIX),
    _: bool = Depends(verify_api_key),
) -> ScanResponse:
    """Scan for BLE devices"""
    adapter = state.ble_adapter = await scan_adapter_or_409(
        state, _adapter(), _push_status_event, _cancel_background_connect_tasks
    )
    if adapter.is_busy:
        detail: dict[str, str | int | None] = {
            "message": "Cannot scan: auto-reconnect in progress"
            if state.reconnecting
            else "Another BLE operation is in progress",
            "reason": STATUS_RECONNECTING if state.reconnecting else REASON_BUSY,
            "device_name": state.last_connected_name,
        }
        if state.reconnecting:
            detail["attempt"] = state.reconnect_attempt
            detail["max_attempts"] = state.reconnect_max_attempts
            detail["suggested_action"] = "wait_or_cancel"
        raise HTTPException(status_code=409, detail=detail)
    if adapter.is_connected:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Cannot scan while connected. Disconnect first.",
                "reason": STATUS_CONNECTED,
                "device_name": state.last_connected_name,
                "suggested_action": "disconnect_first",
            },
        )

    _log_activity("scan_start", f"Scanning for {timeout}s (prefix={prefix})", "info")
    try:
        devices = await adapter.scan(timeout=timeout, prefix=prefix)
        _log_activity("scan_result", f"Found {len(devices)} device(s)", "info")
        return ScanResponse(
            devices=[
                DeviceResponse(
                    name=d.name,
                    address=d.address,
                    rssi=d.rssi,
                    paired=d.paired,
                    known=d.known,
                    address_kind=adapter.address_kind,
                )
                for d in devices
            ],
            count=len(devices),
        )
    except Exception as e:
        logger.exception("Scan error")
        _log_activity("scan_error", str(e), "error")
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.post("/api/ble/connect", response_model=ResultResponse)
async def connect(request: ConnectRequest, _: bool = Depends(verify_api_key)) -> ResultResponse:
    """Connect to a BLE device"""
    if not request.device_address and not request.device_name:
        raise HTTPException(status_code=400, detail="Either device_address or device_name required")

    # If only name provided, scan for device
    mac = request.device_address
    if not mac and request.device_name:
        devices = await _adapter().scan(timeout=5.0)
        for device in devices:
            if device.name == request.device_name:
                mac = device.address
                break
        if not mac:
            raise HTTPException(status_code=404, detail=f"Device '{request.device_name}' not found")
    if mac is None:
        # Unreachable in practice: the guard above requires device_address or
        # device_name; if device_address is None, device_name is truthy, so
        # the scan branch runs and either assigns mac or raises 404. Narrows
        # the type for mypy and fails safely if that invariant is ever broken.
        raise HTTPException(status_code=400, detail="Unable to determine device address")
    if state.manager is not None and state.manager.transport == "applink":
        state.manager.require_applink_host(mac)

    try:
        state.user_disconnected = False
        _log_activity("connect_start", f"Connecting to {mac}", "info")
        success = await _connect_and_initialize(mac)
        if success:
            state.last_connected_mac = mac
            # The webapp's connect request sends only device_address, so
            # request.device_name is normally None here. adapter.connect()
            # (called via _connect_and_initialize above) has already resolved
            # the live name from BlueZ D-Bus into status.device.name by this
            # point — fall back to it so ble_state.json and this log line
            # don't end up with "(no name)" while /api/ble/status correctly
            # reports the real name (observed on the live Pi).
            resolved_name = request.device_name or _resolved_device_name()
            state.last_connected_name = resolved_name
            _save_ble_state(mac, resolved_name)
            _log_activity("connect_success", f"Connected to {mac}", "info")
            return ResultResponse(success=True, message=f"Connected to {mac}")
        _log_activity("connect_failed", f"Failed to connect to {mac}", "error")
        return ResultResponse(success=False, message="Connection failed")
    except Exception as e:
        logger.exception("Connect error")
        _log_activity("connect_error", str(e), "error")
        raise HTTPException(status_code=500, detail=str(e)) from e


def _raise_if_busy(adapter: BleBackend) -> None:
    """The synchronous 409 of the user connect route when another operation runs."""
    raise_if_busy(adapter, REASON_BUSY, state.last_connected_name)  # reason == error_code


async def _switch_for_user_connect(kind: TransportKind) -> BleBackend:
    """Busy check on the CURRENT backend, then the (serialised) switch (persisted on success)."""
    _raise_if_busy(_adapter())
    # Always switch: a same-kind call is a no-op but waits out a scan's in-flight switch.
    if state.manager is not None:
        state.ble_adapter = await state.manager.switch(kind)
    return _adapter()


@app.post("/api/ble/ensure_connected", response_model=EnsureConnectedResponse)
async def ensure_connected_route(
    request: EnsureConnectRequest, _: bool = Depends(verify_api_key)
) -> EnsureConnectedResponse:
    """Implicit-pairing composite connect (Wave B).

    A NEW route, not an overload of /api/ble/connect: a slot rollback on the
    Pi can put an old mcapp against a new ble_service, and overloading
    /api/ble/connect would silently change ITS semantics (ladder retry, no
    implicit pairing, PIN applied only via a separate PATCH /api/ble/pin)
    under a client tuned for the old behaviour. `pin` is folded into this
    single call instead -- see `EnsureConnectRequest`.

    The internal startup/reconnect paths (`_startup_auto_connect`,
    `_auto_reconnect`, both via `_retry_connect`) keep calling
    `_connect_and_initialize` directly; only THIS explicit, user-initiated
    route uses `BLEAdapter.ensure_connected()`.
    """
    mac = request.device_address
    manager = state.manager
    if request.transport == "applink" and manager is not None:
        mac = manager.require_applink_host(mac)

    # Preempt our OWN background reconnect/auto-connect before doing anything
    # else -- otherwise a background reconnect can race the caller: the user
    # taps node B, the reconnect loop (still chasing node A) wins
    # _operation_lock first, and the system ends up connected to node A while
    # the user is looking at an error for node B.
    await _cancel_background_connect_tasks()
    state.retry_floor_s = 0.0  # a user connect starts without the last attempt's floor

    # Only a genuinely concurrent OTHER operation (scan/pair/unpair/another
    # connect request racing this one) can still be busy at this point.
    # /api/ble/connect has no busy guard at all, so retries silently pile up
    # on the lock; this route answers synchronously instead of queueing. The
    # CURRENT backend is checked BEFORE a transport switch, which would
    # otherwise wait behind (or tear down) the running operation.
    adapter = await _switch_for_user_connect(request.transport)
    _note_register_cache_target(mac)
    _raise_if_busy(adapter)

    state.user_disconnected = False
    state.stop_reason = state.stop_detail = None  # a user connect lifts a stop
    _update_ble_state(stopped_reason=None, stopped_detail=None)
    _log_activity("ensure_connect_start", f"Connecting to {mac}", "info")

    try:
        result = await asyncio.wait_for(
            # user_initiated=True is what ARMS stale-bond recovery, and this
            # route is the only place it may be passed: a request to this
            # endpoint always originates from someone tapping a device in the
            # webapp. The unattended paths (_auto_reconnect,
            # _startup_auto_connect) go through adapter.connect(), never here,
            # and must never destroy a BlueZ bond with nobody watching — hence
            # the parameter defaults to False and is threaded explicitly rather
            # than inferred from "this is the only caller today".
            adapter.ensure_connected(mac, request.pin, user_initiated=True),
            timeout=ENSURE_CONNECTED_DEADLINE_S,
        )
    except TimeoutError:
        _log_activity("ensure_connect_failed", f"Timed out connecting to {mac}", "error")
        return EnsureConnectedResponse(
            success=False,
            message=f"Connect timed out after {ENSURE_CONNECTED_DEADLINE_S:.0f}s",
            error_code=_ERROR_CODE_TIMEOUT,
        )

    if not result.success:
        _log_activity(
            "ensure_connect_failed",
            f"Failed to connect to {mac} (stage={result.stage}): {result.error_text}",
            "error",
        )
        _stop_after_failed_attempt(adapter, (request.transport, mac))  # wrong password etc.
        return EnsureConnectedResponse(
            success=False,
            message=result.error_text or "Connection failed",
            error_code=error_code_for_result(result),
        )
    state.last_connected_mac = mac  # before post-init: a drop there must reconnect to THIS address

    # Same post-connect initialisation /api/ble/connect performs
    # (start_notify already ran inside ensure_connected() itself), plus the
    # pin_required probe: the firmware drops the link when the app-layer
    # hello hash is wrong, so a disconnect shortly after send_hello() means
    # "wrong PIN", not a generic connection loss. See PIN_REQUIRED_WINDOW_S
    # and _on_adapter_disconnect() for the matching background-reconnect
    # suppression, which is armed by the deadline set right here.
    #
    # Both markers are cleared in the `finally` -- unconditionally, on the
    # success path and on any exception alike. Leaving pin_probe_deadline armed
    # past this block hands the NEXT disconnect (a real RF drop, not a rejected
    # PIN) a free suppression of the auto-reconnect ladder; see
    # ServiceState.pin_probe_deadline. The deadline is cleared by identity, not
    # blindly, so a concurrent second request's arming survives this one's exit
    # and so a deadline already consumed by _on_adapter_disconnect() is not
    # resurrected.
    probe_deadline = time.monotonic() + PIN_REQUIRED_WINDOW_S
    state.pin_probe_deadline = probe_deadline
    state.post_connect_init += 1
    try:
        await asyncio.wait_for(
            _ensure_connected_post_init(adapter), timeout=POST_CONNECT_INIT_DEADLINE_S
        )
    except TimeoutError:
        # Not a failure: the register queries are best effort and the link is
        # very likely still up. adapter.is_connected below decides.
        logger.warning(
            "Post-connect init for %s exceeded %.0fs; continuing on connection state",
            mac,
            POST_CONNECT_INIT_DEADLINE_S,
        )
    finally:
        state.post_connect_init -= 1
        if state.pin_probe_deadline == probe_deadline:
            state.pin_probe_deadline = None

    if not adapter.is_connected and manager is not None and manager.transport == "applink":
        _stop_after_failed_attempt(adapter, (request.transport, mac))  # PIN is BLE-only
        return EnsureConnectedResponse(
            success=False,
            message="Connection dropped right after connecting",
            error_code=state.stop_reason or ERROR_CODE_CONNECT_FAILED,
        )
    if not adapter.is_connected:
        _log_activity(
            "ensure_connect_failed", f"Disconnected shortly after hello to {mac} (PIN?)", "error"
        )
        return EnsureConnectedResponse(
            success=False,
            message=(
                "Device disconnected immediately after connecting -- "
                "the configured BLE PIN is likely wrong"
            ),
            error_code=_ERROR_CODE_PIN_REQUIRED,
        )

    # Persist the PIN that just worked, exactly as PATCH /api/ble/pin does.
    # adapter.ensure_connected() only applied it to the LIVE adapter object
    # (pairing_passkey + hello_bytes), which dies with the process: without
    # this, the next service restart reloaded the OLD pin from ble_state.json,
    # _startup_auto_connect sent the stale hello, the firmware dropped the
    # link, and the reconnect ladder retried the same wrong PIN to exhaustion
    # -- a headless Pi that never comes back from a reboot until someone
    # re-enters the PIN by hand. Only on success: a PIN that was just rejected
    # (pin_required, above) must NOT overwrite a good stored one. Written
    # BEFORE _save_ble_state, which re-reads ble_pin off disk to preserve it.
    if request.pin is not None and request.pin != state.ble_pin:
        state.ble_pin = request.pin
        _save_ble_pin(request.pin)
        if manager is not None:  # a later rebuild (BLE <-> App Link) must keep the PIN
            manager.hello_bytes, manager.pairing_passkey = (
                build_hello_bytes(request.pin),
                request.pin,
            )

    resolved_name = _resolved_device_name()
    state.last_connected_name = resolved_name
    _save_ble_state(mac, resolved_name)
    _update_ble_state(transport=request.transport)
    _log_activity("ensure_connect_success", f"Connected to {mac}", "info")
    return EnsureConnectedResponse(success=True, message=f"Connected to {mac}")


@app.post("/api/ble/disconnect", response_model=ResultResponse)
async def disconnect(_: bool = Depends(verify_api_key)) -> ResultResponse:
    """Disconnect from current device (also resets ERROR state)"""
    state.user_disconnected = True
    _clear_ble_state()

    # Cancel any pending auto-reconnect or auto-connect
    if state.auto_connect_task and not state.auto_connect_task.done():
        state.auto_connect_task.cancel()
        state.auto_connect_task = None
    if state.reconnect_task and not state.reconnect_task.done():
        state.reconnect_task.cancel()
        state.reconnect_task = None

    state.reconnecting = False
    state.reconnect_attempt = 0

    if _adapter().status.state == ConnectionState.DISCONNECTED:
        _log_activity("disconnect", "Already disconnected (user request)", "info")
        return ResultResponse(success=True, message="Already disconnected")

    try:
        await _adapter().disconnect()
        _log_activity("disconnect", "User disconnected", "info")
        return ResultResponse(success=True, message="Disconnected")
    except Exception as e:
        logger.exception("Disconnect error")
        _log_activity("disconnect_error", str(e), "error")
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.post("/api/ble/cancel_reconnect", response_model=ResultResponse)
async def cancel_reconnect(_: bool = Depends(verify_api_key)) -> ResultResponse:
    """Cancel any in-progress auto-reconnect and return to idle state."""
    state.user_disconnected = True
    _clear_ble_state()

    cancelled = False
    if state.reconnect_task and not state.reconnect_task.done():
        state.reconnect_task.cancel()
        state.reconnect_task = None
        cancelled = True
    if state.auto_connect_task and not state.auto_connect_task.done():
        state.auto_connect_task.cancel()
        state.auto_connect_task = None
        cancelled = True

    state.reconnecting = False
    state.reconnect_attempt = 0
    _push_status_event(STATUS_DISCONNECTED, reason="reconnect_cancelled")
    _log_activity(
        "reconnect_cancelled",
        "User cancelled reconnect" if cancelled else "No reconnect in progress",
        "info",
    )

    return ResultResponse(
        success=True,
        message="Reconnect cancelled" if cancelled else "No reconnect in progress",
    )


@app.get("/api/ble/activity")
async def get_activity(_: bool = Depends(verify_api_key)) -> dict[str, Any]:
    """Return the activity log (last 50 events)."""
    return {"events": list(state.activity_log), "count": len(state.activity_log)}


@app.get("/api/ble/registers", response_model=RegisterCacheResponse)
async def get_registers(_: bool = Depends(verify_api_key)) -> RegisterCacheResponse:
    """Return every register value cached from a cleanly-parsed `D{...}`
    notification frame so far, keyed by `TYP`.

    Always 200 -- `registers: {}` when nothing has been cached yet (before
    the first successful connect, or right after the cache was cleared by a
    connect-target change; see `_note_register_cache_target`). Values persist
    across a plain disconnect/reconnect to the SAME device (last known config
    is more useful than nothing) and are last-write-wins per TYP, so a value
    here can be from any point since the last connect-target change, not
    necessarily the current connection -- staleness is the deliberate
    trade-off, see `_cache_register_if_applicable`.
    """
    return RegisterCacheResponse(
        registers=dict(state.register_cache), count=len(state.register_cache)
    )


@app.post("/api/ble/send", response_model=ResultResponse)
async def send_data(request: SendRequest, _: bool = Depends(verify_api_key)) -> ResultResponse:
    """Send data to connected device"""
    adapter = _adapter()
    if not adapter.is_connected:
        raise HTTPException(status_code=409, detail="Not connected")

    try:
        # Determine what to send
        if request.command:
            success = await adapter.send_command(request.command)
        elif request.message is not None and request.group is not None:
            success = await adapter.send_message(request.message, request.group)
        elif request.data_base64:
            data = base64.b64decode(request.data_base64)
            success = await adapter.write(data)
        elif request.data_hex:
            data = bytes.fromhex(request.data_hex)
            success = await adapter.write(data)
        else:
            raise HTTPException(  # noqa: TRY301 - HTTP error response raised inline
                status_code=400, detail="Provide command, message+group, data_base64, or data_hex"
            )

        # If write failed, check if device disconnected during the write
        if not success and not adapter.is_connected:
            raise HTTPException(  # noqa: TRY301 - HTTP error response raised inline
                status_code=409, detail="Not connected"
            )

        if request.command:
            msg = f"Command sent: {request.command}" if success else "Send failed"
        elif request.message is not None and request.group is not None:
            msg = (
                (
                    f"Message sent to group {request.group}"
                    if request.group
                    else "Message sent (broadcast)"
                )
                if success
                else "Send failed"
            )
        else:
            msg = f"Sent {len(data)} bytes" if success else "Send failed"

        return ResultResponse(success=success, message=msg)

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Send error")
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.patch("/api/ble/pin")
async def set_ble_pin(request: SetPinRequest, _: bool = Depends(verify_api_key)) -> dict[str, bool]:
    """
    Update the BLE app-layer PIN used by the proxy when authenticating to the device.

    pin=0 disables authentication (open hello).
    pin 100000-999999 enables SHA-256 hash authentication.

    This does NOT change the PIN on the device itself — use --btcode <value> for that.
    Call this endpoint after the device has accepted the PIN change to keep them in sync.
    """
    pin = request.pin
    if pin != 0 and not (_BLE_PIN_MIN <= pin <= _BLE_PIN_MAX):
        raise HTTPException(status_code=400, detail="PIN must be 0 or 100000–999999")
    state.ble_pin = pin
    _save_ble_pin(pin)
    if state.ble_adapter is not None:
        state.ble_adapter.hello_bytes = build_hello_bytes(pin)
        state.ble_adapter.pairing_passkey = pin
    if state.manager is not None:
        state.manager.hello_bytes, state.manager.pairing_passkey = build_hello_bytes(pin), pin
    logger.info("BLE PIN updated: %s", "disabled" if pin == 0 else "set")
    return {"ok": True}


# --- SSE Notifications ---


@app.get("/api/ble/notifications")
async def stream_notifications(
    x_api_key: Annotated[str | None, Header()] = None,
) -> EventSourceResponse:
    """
    Server-Sent Events stream of BLE notifications.

    Connect to this endpoint to receive real-time BLE notifications.
    Each event contains:
    - timestamp: Unix timestamp in milliseconds
    - raw_base64: Raw notification data (base64 encoded)
    - raw_hex: Raw notification data (hex encoded)
    - format: "json", "binary", or "raw"
    - parsed: Parsed JSON data (if format is "json")
    """
    # Verify API key
    if not _api_key_valid(x_api_key):
        raise HTTPException(status_code=401, detail="Invalid API key")

    async def event_generator() -> AsyncGenerator[dict[str, str], None]:
        """Generate SSE events from notification queue.

        Single-consumer contract: state.notification_queue is a module-level deque shared
        across all connected SSE clients; popleft() already guarantees each queued
        event is delivered exactly once, so a second concurrent consumer (e.g. a
        debugging curl session) steals events round-robin instead of duplicating them.
        """
        # Send initial status
        adapter = _adapter()
        yield {
            "event": "status",
            "data": json.dumps(
                {
                    "connected": adapter.is_connected,
                    "state": adapter.status.state.value,
                    "timestamp": _now_ms(),
                    **_status_extras(),
                }
            ),
        }

        while True:
            # Wait for new notifications
            try:
                await asyncio.wait_for(state.notification_event.wait(), timeout=SSE_PING_INTERVAL_S)
                state.notification_event.clear()
            except TimeoutError:
                # Send keepalive ping
                yield {"event": "ping", "data": json.dumps({"timestamp": _now_ms()})}
                continue

            # Send all queued notifications/status events
            while state.notification_queue:
                notification = state.notification_queue.popleft()
                # Status events use "status" SSE event type
                if notification.get("event_type") == "status":
                    yield {"event": "status", "data": json.dumps(notification)}
                else:
                    yield {"event": "notification", "data": json.dumps(notification)}

    return EventSourceResponse(event_generator())


# --- Health Check ---


@app.get("/health")
async def health_check() -> dict[str, Any]:
    """Health check endpoint"""
    adapter = state.ble_adapter
    return {
        "status": "healthy",
        "ble_connected": adapter.is_connected if adapter else False,
        "timestamp": _now_ms(),
        "backend": adapter.name if adapter else None,
        "platform": sys.platform,
        "address_kind": adapter.address_kind if adapter else None,
        "capabilities": dict(adapter.capabilities) if adapter else {},
        **_status_extras(),
    }


_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_API_KEY_MIN_LEN = 16


def _check_bind_security(host: str, api_key: str) -> None:
    """B13 rule: refuse a non-loopback bind without a real API key (>= 16 chars)."""
    if host in _LOOPBACK_HOSTS:
        return
    if not api_key or api_key.lower() == "disabled" or len(api_key) < _API_KEY_MIN_LEN:
        raise SystemExit(
            f"Refusing to bind {host}: a non-loopback bind requires BLE_SERVICE_API_KEY "
            f"(at least {_API_KEY_MIN_LEN} characters, not 'disabled')."
        )


if __name__ == "__main__":
    import uvicorn

    _bind_host = os.getenv("BLE_SERVICE_HOST", "0.0.0.0")  # noqa: S104 - LAN service default
    _check_bind_security(_bind_host, API_KEY)
    # The app object, not an import string: "main:app" cannot resolve from the repo
    # root and `python main.py` breaks on the relative imports; run it as
    # `python -m ble_service.src.main` from the repo root.
    uvicorn.run(
        app,
        host=_bind_host,
        port=int(os.getenv("BLE_SERVICE_PORT", "8081")),
        reload=False,
        ws="none",  # no WebSocket route exists; avoids importing `websockets` (B4.2a)
    )

"""MH register (`TYP: "MH"`) transform.

Firmware 4.41a sends up to 20 members (`mhJsonBuild()`, `mh_phone.cpp:76-223`):
`CALL DATE TIME PLT HW MOD RSSI SNR DIST PL MESH NCNT AGE HM ROLE EX NB GW VIA`.
Spec: doc/reference/2026-12-11_2330-meshcom-phone-interface-spec.md section 16.
Every member except `TYP` is optional (the node trims whole trailing members at
244 characters), so nothing here subscripts the frame.

* `CALL` is the LAST HOP: `RSSI`/`SNR` measure its transmission, and it keys
  `src` (migration v22). A frame without it is dropped.
* Observation time comes from `AGE` (minutes since the last direct reception,
  0..720): `timestamp = arrival - AGE`. `DATE`/`TIME` are node LOCAL time and
  are parsed in the Pi's zone, so they are only the fallback when `AGE` is
  absent; a zeroed or unparseable pair falls back to arrival, never 1970.
* `GW` is the neighbour-matrix flag describing `CALL` on every frame (decision
  D1). `1` is emitted as `1`; `0` and absent are `None`, so a stored `1` is
  never cleared (the writer uses `COALESCE(excluded.gw, gw)`).
* `HM ROLE EX NB VIA` ride along live only (decision D3): no column, no
  migration; ingest reads by `.get()` and ignores them.
* `SRC` and `PP` do not exist in this firmware; their parsing stays inert.
"""

from __future__ import annotations

import logging
from typing import Any

from .ble_protocol import (
    _coerce_optional_float,
    coerce_lora_mod,
    coerce_optional_int,
    timestamp_from_date_time,
)
from .hey_path import parse_hey_chain
from .util import is_placeholder_callsign, now_ms

logger = logging.getLogger(__name__)

AGE_MAX_MIN = 720  # NBR_WINDOW_MIN: the node's 12 h heard window
_MS_PER_MIN = 60_000
# Anything before 2001 is the 1970 fallback of a zeroed DATE/TIME, not a reception.
_MIN_PLAUSIBLE_MS = 978_307_200_000


def _coerce_gw(value: Any) -> int | None:
    """Neighbour-matrix `GW`: `1` stays `1`; `0`, absent and anything else are
    `None` (a `0` must never overwrite a stored `1`; D1)."""
    if isinstance(value, bool):
        return 1 if value else None
    if isinstance(value, str):
        value = value.strip()
        return 1 if value == "1" else None
    return 1 if value == 1 else None


def _coerce_mh_role(value: Any) -> str | None:
    """`ROLE` is one char `S`/`N`/`R`; anything else is unknown."""
    if isinstance(value, str) and value.strip().upper() in {"S", "N", "R"}:
        return value.strip().upper()
    return None


def _coerce_mh_dist(value: Any) -> float | None:
    """Coerce the MH register's `DIST` field to a distance in km, mapping the
    firmware's "unknown distance" sentinel to `None`.

    `mheardLine.mh_dist` is unconditionally initialised to `-1` on every
    received frame (`lora_functions.cpp:594`) and is overwritten only inside a
    branch requiring `payload_type == '!'` AND a position message AND a
    successful APRS decode AND `msg_source_call == msg_source_last` AND
    non-zero coordinates on both sides (`:670`) — a HEY beacon (`'@'`) never
    reaches it. `mheard_functions.cpp:317` repairs a negative only when a
    stored record already exists, and the `%.1lf` record buffer round-trips
    `"-1.0"`, so a first-seen station ships `DIST: -1`, and it is sticky.

    Any negative value maps to `None`, not just exactly `-1` — the sentinel is
    "negative", and a negative distance is physically meaningless regardless
    of the exact value. `0` (or `0.0`) is a real measurement — a station
    colocated with us — and passes through unchanged; do not fold it into the
    sentinel."""
    coerced = _coerce_optional_float(value)
    if coerced is not None and coerced < 0:
        return None
    return coerced


def _coerce_mh_ncnt(value: Any) -> int | None:
    """Coerce the MH register's `NCNT` field to a neighbour count, mapping the
    firmware's "never learned" sentinel to `None`.

    `mh_ncount` is re-initialised to `0` on every received frame
    (`lora_functions.cpp:597`), and the firmware itself reads `0` as "not
    set", back-filling from its own table (`mheard_functions.cpp:313-314`). A
    genuine measured zero is not distinguishable from it in this field:
    `updateMheard` builds the register at `lora_functions.cpp:701`, *before*
    `updateHeyPath` parses the fresh `R<ncnt>` at `:712`, so `NCNT` is always
    one beacon stale — the stored table value, never the count carried by the
    frame that ships it.

    Do NOT reuse this for `hey_chain.origin_ncnt` or `hops[].ncnt` — those are
    written fresh at transmit time (`loop_functions.cpp:4242`,
    `appendHeySignalReport`), so a `0` there is a real measurement, not the
    sentinel. `parse_hey_chain`/`hey_path.py` must stay untouched."""
    coerced = coerce_optional_int(value)
    if coerced == 0:
        return None
    return coerced


def _coerce_mh_origin(value: Any) -> str | None:
    """`SRC` -> uppercased, stripped callsign, or `None` if absent, blank,
    not a string, or an unconfigured-node placeholder.

    `SRC` was added upstream 2026-08-27 and REVERTED the next day, 2026-08-28
    (RX-07, doc/archive/2026-09-10_1900-ble-protocol-parity-audit.md); the current
    fork-main firmware's live MH builder never emits it, so this coercer is
    retained and inert — it always sees `None` today — purely so a firmware
    build that re-adds `SRC` is picked up with no code change here.

    The placeholder filter is load-bearing, not tidiness, for whenever `SRC`
    is live. A factory-fresh or reset node beacons as `XX0XXX-00`
    (esp32_flash.h's `node_call` default), and that is a valid callsign
    SHAPE, so nothing else rejects it. Observed on 2026-08-28, while `SRC`
    was still live: one in four HEY beacons carrying an originator named a
    placeholder. Recording it would create a station row that is not a
    station — and every unconfigured node in the field collapses onto that
    single row, so its `last_seen` and `gw` would be a meaningless mixture of
    them all. `_detect_node_identity` refuses the same set for the same
    reason (it will not ADOPT a placeholder as our identity); this refuses to
    RECORD one as a heard station.
    """
    if not isinstance(value, str):
        return None
    origin = value.strip().upper()
    if not origin or is_placeholder_callsign(origin):
        return None
    return origin


def _observation_ms(input_dict: dict[str, Any], arrival_ms: int) -> int:
    """When the node last heard `CALL` directly, in epoch ms."""
    age = coerce_optional_int(input_dict.get("AGE"))
    if age is not None:
        return arrival_ms - min(max(age, 0), AGE_MAX_MIN) * _MS_PER_MIN
    date, time_str = input_dict.get("DATE"), input_dict.get("TIME")
    if isinstance(date, str) and isinstance(time_str, str):
        parsed = timestamp_from_date_time(date, time_str)
        if parsed >= _MIN_PLAUSIBLE_MS:
            return parsed
    return arrival_ms


def transform_mh(
    input_dict: dict[str, Any], arrival_ms: int | None = None
) -> dict[str, Any] | None:
    """Transform a BLE MHeard register frame; `None` when `CALL` is missing.

    `arrival_ms` is when ble_service received the frame (the notification's
    `timestamp`); `AGE` counts back from it, never from mcapp's own clock. The
    caller must not restamp the result (`_finalize_transformed_output` leaves MH alone)."""
    call = input_dict.get("CALL")
    if not isinstance(call, str) or not call.strip():
        logger.debug("MH frame without CALL dropped: %r", input_dict)
        return None
    timestamp = _observation_ms(input_dict, arrival_ms if arrival_ms is not None else now_ms())
    pp_raw = input_dict.get("PP")
    hey_chain = parse_hey_chain(pp_raw) if isinstance(pp_raw, str) else None
    return {
        "transformer": "mh",
        "src_type": "ble",
        "type": "pos",
        "src": call,
        "rssi": input_dict.get("RSSI"),
        "snr": input_dict.get("SNR"),
        "hw_id": input_dict.get("HW"),
        "lora_mod": coerce_lora_mod(input_dict.get("MOD")),
        "mesh": input_dict.get("MESH"),
        "node_timestamp": timestamp,
        "timestamp": timestamp,
        "mh_origin": _coerce_mh_origin(input_dict.get("SRC")),
        "gw": _coerce_gw(input_dict.get("GW")),
        "mh_ncnt": _coerce_mh_ncnt(input_dict.get("NCNT")),
        "mh_path_len": coerce_optional_int(input_dict.get("PL")),
        "mh_dist": _coerce_mh_dist(input_dict.get("DIST")),
        # Live only (D3): never persisted.
        "mh_hm": coerce_optional_int(input_dict.get("HM")),
        "mh_role": _coerce_mh_role(input_dict.get("ROLE")),
        "mh_ex": coerce_optional_int(input_dict.get("EX")),
        "mh_nb": coerce_optional_int(input_dict.get("NB")),
        "mh_via": coerce_optional_int(input_dict.get("VIA")),
        # Minutes since the node last heard CALL; ingest uses it to spot a replay.
        "mh_age": coerce_optional_int(input_dict.get("AGE")),
        "hey_chain": hey_chain.as_dict() if hey_chain is not None else None,
        "hey_chain_raw": pp_raw if isinstance(pp_raw, str) else None,
    }

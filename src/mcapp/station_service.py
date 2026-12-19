"""The station: callsign, position, name and info text, set in the browser (GET/PUT /api/station).

One place decides what a known callsign does (`apply_known_callsign`): boot, the PUT and the
node's BLE `I` register all go through it, under ONE lock, so two writers never leave memory
and disk disagreeing. Contract: doc/plans/2026-12-19_2000-browser-setup-plan.md.

Rules that look arbitrary and are not:
- Everything is validated before anything is stored; a failed disk write is a 500 and memory
  keeps the old value (the box must never claim a value that will vanish at the next restart).
- The node's own callsign and GPS fix win over anything typed (409).
- The UDP target is DERIVED from the callsign while it is still the placeholder or the
  previous `<call>.local`; a learned target is never touched and nothing here persists it.
"""

from __future__ import annotations

import asyncio
import json
import math
import re
import unicodedata
from collections.abc import Callable
from typing import Any

from .commands.constants import CALLSIGN_STRICT_RE
from .commands.handler import default_user_info
from .logging_setup import get_logger
from .meteo import is_valid_position
from .util import is_placeholder_callsign, now_ms

logger = get_logger(__name__)

# The operator's own callsign: what the node firmware accepts (`checkRegexCall`,
# regex_functions.cpp), so special-event calls with several digits (DL50ABC, OE100XA) work.
# CALLSIGN_STRICT_RE allows one digit only and stays as it is for command targets; what it
# accepts beyond that (3DA0AB) stays accepted here too, see is_station_callsign.
STATION_CALL_RE = re.compile(r"^(?=[0-9]?[A-Z])[0-9A-Z]{1,2}[0-9]{1,4}[A-Z]{1,3}(-\d{1,2})?\Z")
STATION_NAME_MAX_BYTES = 40
USER_INFO_MAX_BYTES = 120
BODY_MAX_BYTES = 4096
_LAT_LIMIT = 90.0
_LON_LIMIT = 180.0
_FIELDS = ("call_sign", "lat", "lon", "station_name", "user_info_text")

Persist = Callable[[dict[str, Any]], bool | None]


def is_station_callsign(call: str) -> bool:
    """True for a callsign the station can have (upper case, placeholder shapes included)."""
    return bool(STATION_CALL_RE.match(call) or CALLSIGN_STRICT_RE.match(call))


class StationError(Exception):
    """A refused request: `status` and the `{"field", "message"}` detail the webapp shows."""

    def __init__(self, status: int, field: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.detail = {"field": field, "message": message}


def parse_body(raw: bytes) -> dict[str, Any]:
    """The PUT body as an object; anything else is a 422 in the usual shape."""
    if len(raw) > BODY_MAX_BYTES:
        raise StationError(422, "body", "The request is too large.")
    try:
        body = json.loads(raw) if raw else {}
    except ValueError:
        raise StationError(422, "body", "The request is not valid JSON.") from None
    if not isinstance(body, dict):
        raise StationError(422, "body", "The request must be a JSON object.")
    return body


def _text(body: dict[str, Any], field: str, label: str, max_bytes: int) -> str:
    value = body[field]
    if not isinstance(value, str):
        raise StationError(422, field, f"{label} must be text.")
    value = value.strip()
    if any(unicodedata.category(ch).startswith("C") for ch in value):
        raise StationError(
            422, field, f"{label} must not contain line breaks or control characters."
        )
    if len(value.encode("utf-8")) > max_bytes:
        raise StationError(422, field, f"{label} is too long. Please shorten it.")
    return value


def _number(body: dict[str, Any], field: str, label: str, limit: float) -> float:
    value = body[field]
    finite = False
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            finite = math.isfinite(value)
        except OverflowError:  # an int too large for a float
            finite = False
    if not finite:
        raise StationError(422, field, f"{label} must be a number, for example 48.402.")
    if abs(value) > limit:
        raise StationError(422, field, f"{label} must be between -{limit:g} and {limit:g}.")
    return float(value)


def _call(body: dict[str, Any]) -> str:
    value = body["call_sign"]
    call = value.strip().upper() if isinstance(value, str) else ""
    if not call:
        raise StationError(422, "call_sign", "Please enter your callsign, for example DK5EN-98.")
    if not is_station_callsign(call):
        raise StationError(
            422,
            "call_sign",
            "This does not look like a callsign. Use letters and digits, for example "
            "DK5EN-98, with an optional dash and a number.",
        )
    if is_placeholder_callsign(call):
        raise StationError(
            422, "call_sign", "This is a placeholder, not a real callsign. Please enter yours."
        )
    return call


def validate(body: dict[str, Any]) -> dict[str, Any]:
    """Every present key checked; the result holds only normalised keys. Raises before any store."""
    out: dict[str, Any] = {}
    if "call_sign" in body:
        out["call_sign"] = _call(body)
    has_lat, has_lon = "lat" in body, "lon" in body
    if has_lat != has_lon:
        missing = "lon" if has_lat else "lat"
        raise StationError(
            422, missing, "Latitude and longitude belong together. Please send both or neither."
        )
    if has_lat:
        if body["lat"] is None and body["lon"] is None:
            out["lat"] = out["lon"] = None
        else:
            if body["lat"] is None or body["lon"] is None:
                raise StationError(
                    422, "lat", "Latitude and longitude belong together. Clear both or set both."
                )
            lat = _number(body, "lat", "Latitude", _LAT_LIMIT)
            lon = _number(body, "lon", "Longitude", _LON_LIMIT)
            if not is_valid_position(lat, lon):
                raise StationError(
                    422, "lat", "0 / 0 is not a real position. Leave the position empty instead."
                )
            out["lat"], out["lon"] = lat, lon
    if "station_name" in body:
        out["station_name"] = _text(
            body, "station_name", "The city or name", STATION_NAME_MAX_BYTES
        )
    if "user_info_text" in body:
        out["user_info_text"] = _text(body, "user_info_text", "The info text", USER_INFO_MAX_BYTES)
    return out


class StationService:
    def __init__(  # noqa: PLR0913 - one value per overlay key
        self,
        router: Any,
        persist: Persist,
        *,
        lat: float | None = None,
        lon: float | None = None,
        station_name: str = "",
        user_info_text: str = "",
    ) -> None:
        self.router = router
        self.persist = persist
        # The ONE lock for "apply, persist, announce" (PUT and the BLE `I` register).
        self.lock = asyncio.Lock()
        self.lat = lat
        self.lon = lon
        self.station_name = station_name
        self.user_info_text = user_info_text
        # Last node fix written to runtime.json by the GPS handler (main.py); reset by a PUT
        # of a position so an unmoved node reports again and wins on disk.
        self.last_persisted_gps: dict[str, float] | None = None
        # Re-announce the identity to the internet feed (set by main once the feed exists).
        self.on_changed: Callable[[], None] | None = None

    # --- state -----------------------------------------------------------

    def node_call(self) -> str | None:
        """The callsign in the cached `I` register (cleared on disconnect), else None."""
        reg = self.router.cached_ble_registers.get("I")
        call = str(reg.get("CALL") or "").strip().upper() if isinstance(reg, dict) else ""
        if not call or not is_station_callsign(call) or is_placeholder_callsign(call):
            return None
        return call

    def position_source(self) -> str:
        if self.router.cached_gps is not None:
            return "node"
        return "user" if self.lat is not None and self.lon is not None else "none"

    def position(self) -> tuple[float, float] | None:
        """Where the station is: the node's live fix, else what was typed or configured."""
        gps = self.router.cached_gps
        if gps is not None:
            return gps["lat"], gps["lon"]
        if self.lat is not None and self.lon is not None:
            return self.lat, self.lon
        return None

    def state(self) -> dict[str, Any]:
        call = self.router.my_callsign or ""
        configured = bool(call) and not is_placeholder_callsign(call)
        pos = self.position()
        return {
            "configured": configured,
            "call_sign": call if configured else "",
            "node_call_sign": self.node_call(),
            "lat": pos[0] if pos else None,
            "lon": pos[1] if pos else None,
            "position_source": self.position_source(),
            "station_name": self.station_name,
            "user_info_text": self.user_info_text,
        }

    # --- one callsign path -----------------------------------------------

    def apply_known_callsign(self, call: str) -> bool:
        """The callsign became known or changed: router, handlers and the UDP target follow.

        Used by boot, PUT and the BLE `I` register. Returns True iff it changed. Memory only;
        the caller persists and announces.
        """
        old = self.router.my_callsign
        if not self.router.apply_callsign(call):
            return False
        self.follow_udp_target(old)
        return True

    def follow_udp_target(self, old_call: str | None) -> None:
        """While the target is still configured (never learned) and is the placeholder or
        `<old call>.local`, it becomes `<call>.local` (what the old installer wrote)."""
        udp = self.router.get_protocol("udp")
        call = self.router.my_callsign
        if udp is None or not call:
            return
        if udp.source_ip_status()["target_kind"] != "config":
            return
        host = str(udp.target_address[0])
        if is_placeholder_callsign(host) or (
            old_call and host.casefold() == f"{old_call}.local".casefold()
        ):
            udp.set_configured_target(f"{call}.local")

    async def learn_node_callsign(self, call: str) -> bool:
        """The node told us its callsign (BLE `I`): apply, persist, announce. Caller holds lock."""
        old = self.router.my_callsign
        if not self.apply_known_callsign(call):
            return False
        logger.info("Node identity changed: %s -> %s", old, call)
        await asyncio.to_thread(self.persist, {"CALL_SIGN": call, "detected_at": now_ms()})
        await self._announce(call)
        return True

    async def _announce(self, call: str) -> None:
        sse = self.router.get_protocol("sse")
        if sse is not None and hasattr(sse, "broadcast_event"):
            await sse.broadcast_event(
                "proxy:identity_changed",
                {"type": "response", "msg": "identity_changed", "call_sign": call},
            )

    # --- PUT -------------------------------------------------------------

    async def put(self, body: dict[str, Any]) -> dict[str, Any]:
        values = validate(body)
        async with self.lock:
            self._check_node_wins(values)
            updates = self._overlay_updates(values)
            if updates and await asyncio.to_thread(self.persist, updates) is False:
                raise StationError(
                    500,
                    "body",
                    "Your settings could not be saved on this box. Please try again; if it "
                    "keeps failing, check the free space on the SD card.",
                )
            changed = self._apply(values)
            if "lat" in values:
                self.last_persisted_gps = None
        if changed:
            await self._announce(values["call_sign"])
        if self.on_changed is not None:
            self.on_changed()
        return self.state()

    def _check_node_wins(self, values: dict[str, Any]) -> None:
        node = self.node_call()
        if "call_sign" in values and node is not None and values["call_sign"] != node:
            raise StationError(
                409,
                "call_sign",
                f"Your node reports the callsign {node}. The node's callsign is used; "
                "change it on the node if it is wrong.",
            )
        if "lat" in values and self.router.cached_gps is not None:
            raise StationError(
                409,
                "lat",
                "Your node reports its own position (GPS), and that is used. "
                "A typed position cannot replace it.",
            )

    @staticmethod
    def _overlay_updates(values: dict[str, Any]) -> dict[str, Any]:
        updates: dict[str, Any] = {}
        for field, key in (
            ("call_sign", "CALL_SIGN"),
            ("lat", "LAT"),
            ("lon", "LONG"),
            ("station_name", "STAT_NAME"),
            ("user_info_text", "USER_INFO_TEXT"),
        ):
            if field in values:
                updates[key] = values[field]
        return updates

    def _apply(self, values: dict[str, Any]) -> bool:
        """Memory after a successful write. Returns True iff the callsign changed."""
        changed = "call_sign" in values and self.apply_known_callsign(values["call_sign"])
        if "lat" in values:
            self.lat, self.lon = values["lat"], values["lon"]
        if "station_name" in values:
            self.station_name = values["station_name"]
        if "user_info_text" in values:
            self.user_info_text = values["user_info_text"]
        self._push_to_handlers(values)
        return changed

    def _push_to_handlers(self, values: dict[str, Any]) -> None:
        cmd = self.router.get_protocol("commands")
        if cmd is None:
            return
        if "user_info_text" in values:
            cmd.user_info_text = values["user_info_text"] or default_user_info(
                self.router.my_callsign or ""
            )
        if "station_name" in values:
            cmd.stat_name = self.station_name
        pos = self.position()
        if "lat" in values and pos is not None:
            cmd.lat, cmd.lon = pos
        elif "lat" in values:
            cmd.lat = cmd.lon = None
        weather = getattr(cmd, "weather_service", None)
        if weather is not None and ("lat" in values or "station_name" in values):
            weather.set_station(pos[0] if pos else None, pos[1] if pos else None, self.station_name)

    def note_node_position(self, lat: float, lon: float) -> None:
        """A valid node fix arrived: it is the station position from now on (memory only)."""
        self.lat, self.lon = lat, lon

#!/usr/bin/env python3
"""
Centralized configuration for McApp.

Provides dataclass-based configuration with defaults and validation.
Supports environment variable overrides for deployment flexibility.
"""

import json
import math
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .logging_setup import get_logger

# Re-exported (import-as-itself) so identity_tests.py can monkeypatch
# config_loader.load_runtime_state as a module attribute under mypy --strict's
# no_implicit_reexport.
from .runtime_state import (
    load_runtime_state as load_runtime_state,  # noqa: PLC0414 - explicit re-export for mypy
)
from .util import is_placeholder_callsign

logger = get_logger(__name__)

# Keys the persisted runtime overlay (auto-detected facts, e.g. the node's real
# callsign learned from its BLE "I" register, or its last-known GPS position)
# is allowed to feed into `_from_dict`'s mapping. `runtime.json` may also carry
# `BLE_DEVICE_NAME` and `detected_at` (see `runtime_state.py`), but those
# aren't consumed by Config yet, so they are deliberately filtered out here
# rather than spread in unchecked — `_from_dict` ignores unknown keys anyway,
# but an explicit allowlist keeps the overlay's blast radius limited to what
# it should affect. LAT/LONG reuse config.json's own key spelling (not e.g.
# GPS_LAT) so they flow through the exact same `_pluck_present` mapping below
# with no extra wiring.
_RUNTIME_OVERLAY_KEYS = frozenset(
    {"CALL_SIGN", "MESHCOM_IOT_TARGET", "LAT", "LONG", "STAT_NAME", "USER_INFO_TEXT"}
)

# "Drop this entry" marker for `_sanitize_overlay_value`. None cannot serve:
# a JSON null LAT/LONG is a valid tombstone (position cleared) and must stay
# distinguishable from an absent or invalid entry.
_DROP: Any = object()

# Coordinate bounds for LAT/LONG overlay entries — see `_sanitize_overlay_value`.
_LAT_BOUNDS = (-90.0, 90.0)
_LON_BOUNDS = (-180.0, 180.0)

# LAT/LONG are ONE fact (a position), not two independent scalars — see
# `_apply_position_pair_rule`. Kept as a tuple, not a set, so the ordering in
# log/error text is stable.
_POSITION_KEYS = ("LAT", "LONG")


def _sanitize_coordinate(key: str, value: Any) -> Any:
    """LAT/LONG entry: a finite in-range float, None (tombstone) or `_DROP`."""
    if value is None:
        return None  # tombstone, only valid as a pair (see the pair rule)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return _DROP
    numeric = float(value)
    if not math.isfinite(numeric):
        return _DROP
    lo, hi = _LAT_BOUNDS if key == "LAT" else _LON_BOUNDS
    return numeric if lo <= numeric <= hi else _DROP


def _sanitize_overlay_value(key: str, value: Any) -> Any:
    """Per-key validation for one persisted runtime-overlay entry, returning
    the sanitized value or `_DROP` if it must be dropped (see `Config.load`'s
    overlay docstring for why this exists at all — `runtime.json` is a plain
    file that can be hand-edited or half-written).

    CALL_SIGN / MESHCOM_IOT_TARGET stay string-only, exactly as before this
    function existed. LAT / LONG are new (Wave 3, GPS cold-start seed): a
    *numeric* overlay value the old blanket `isinstance(value, str)` check
    would have silently dropped, so each key gets its own predicate instead
    of loosening the check for everything. `bool` is rejected before the
    `int`/`float` check because `bool` is a subclass of `int` in Python.
    NaN/inf and out-of-range coordinates are rejected so a corrupt
    hand-edited runtime.json can never poison the weather seed the way it
    already can't poison the callsign.
    """
    if key in ("CALL_SIGN", "MESHCOM_IOT_TARGET"):
        if not isinstance(value, str) or not value.strip():
            return _DROP
        # A placeholder overlay callsign must not hide a real file callsign.
        return _DROP if key == "CALL_SIGN" and is_placeholder_callsign(value) else value.strip()
    if key in ("STAT_NAME", "USER_INFO_TEXT"):
        # "" is a tombstone hiding config.json's value; only non-strings drop.
        return value if isinstance(value, str) else _DROP
    if key in ("LAT", "LONG"):
        return _sanitize_coordinate(key, value)
    return _DROP


def _apply_position_pair_rule(overlay: dict[str, Any]) -> None:
    """Drop a half-valid position from `overlay` in place: either BOTH LAT and
    LONG survived `_sanitize_overlay_value` and both are adopted, or neither is.

    LAT and LONG are one fact, and validating them independently FABRICATES a
    third location that neither input ever claimed. Observed shape of the bug:
    config.json seeds 48.402/11.749 (Freising, DE), a half-written runtime.json
    carries LAT 999.0 (dropped) plus LONG 17.321 (kept) — and per-key merging
    then produced 48.402/17.321, Freising's latitude fused with Bratislava's
    longitude, a point ~430 km east of the station in open Slovak farmland.
    Weather for that point is not "slightly off", it is a different country's
    weather served as if it were the station's — precisely the failure Wave 3
    exists to end. A half-position is therefore no position at all: the
    config.json seed survives intact, which is at least a location a human
    once wrote down.

    Deliberately NOT applied to CALL_SIGN / MESHCOM_IOT_TARGET: those really
    are independent scalars, and dropping a good callsign because an unrelated
    key was corrupt would be the opposite mistake.
    """
    if all(key in overlay for key in _POSITION_KEYS):
        if (overlay["LAT"] is None) != (overlay["LONG"] is None):
            for key in _POSITION_KEYS:
                del overlay[key]  # one null and one number: half a position
        return
    dropped = [key for key in _POSITION_KEYS if key in overlay]
    for key in dropped:
        del overlay[key]
    if dropped:
        logger.warning(
            "Runtime overlay carries a half position (%s without its partner); "
            "ignoring both and keeping config.json's LAT/LONG seed",
            ", ".join(dropped),
        )


# ── Protocol constants (fixed by hardware / architecture) ─────────────

MESHCOM_UDP_PORT = 1799  # MeshCom IoT — not configurable
SSE_HOST = "127.0.0.1"  # Behind lighttpd reverse proxy
SSE_PORT = 2981  # Tied to lighttpd proxy rule

BLE_SERVICE_URL = "http://127.0.0.1:8081"  # Remote BLE service on same Pi
BLE_NUS_RX_UUID = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"  # Nordic UART RX
BLE_NUS_TX_UUID = "6e400002-b5a3-f393-e0a9-e50e24dcca9e"  # Nordic UART TX
BLE_HELLO_BYTES = b"\x04\x10\x20\x30"  # ESP32 handshake init packet


def _parse_flag(value: object) -> bool:
    """Boolean from a config value or env string: "false"/"0"/"no"/"off"/"" are off."""
    if isinstance(value, str):
        return value.strip().lower() not in ("0", "false", "no", "off", "")
    return bool(value)


@dataclass
class UDPConfig:
    """UDP transport configuration."""

    target: str = "DX0XXX-99"  # MeshCom IoT node hostname/callsign


@dataclass
class BLEConfig:
    """Bluetooth Low Energy configuration."""

    mode: str = "remote"  # "remote" | "disabled"
    api_key: str = ""  # per-deployment auth key


@dataclass
class StorageConfig:
    """Message storage configuration."""

    db_path: str = "/var/lib/mcapp/messages.db"
    prune_hours: int = 720  # 30 days — retention for chat messages
    prune_hours_pos: int = 192  # 8 days — retention for position data
    prune_hours_ack: int = 192  # 8 days — retention for ACKs
    wire_log_enabled: bool = True  # persist every raw frame (Wire record v1), never pruned
    wire_log_dir: str = "/var/lib/mcapp/wire"


@dataclass
class LocationConfig:
    """Geographic location configuration.

    latitude/longitude ARE read from config.json's LAT/LONG keys (the bash
    installer always writes them — bootstrap/lib/config.sh) and used as
    WeatherService's cold-start seed. An earlier version of this docstring
    claimed they were ignored; they are not — `_from_dict` plucks them
    straight into these fields, and that seed is served as real weather
    until something better arrives. It IS refined at runtime, two ways: the
    paired node's own BLE "G" register overwrites it via
    `WeatherService.update_location()` as soon as a fix arrives, and that
    live position is itself persisted to the runtime overlay (this module's
    LAT/LONG overlay keys, written by `main.py`'s `_cache_gps`) so the NEXT
    boot seeds from the node's last-known real position instead of
    config.json's guess again. A wrong config.json seed (transposed
    coordinates, a copied example) is otherwise served as real weather for
    up to 5 minutes on every cold start — check the "WX Service for ..."
    startup log line, which logs the seed actually in use.
    """

    latitude: float | None = None  # config.json LAT — cold-start seed, refined by GPS
    longitude: float | None = None  # config.json LONG — cold-start seed, refined by GPS
    station_name: str = ""


@dataclass
class NodeConsoleConfig:
    """Node debug console bridge (`node_console.py`) — the MeshCom firmware's
    TCP net console (port 2323, ESP32 only). Flat top-level config.json keys,
    same convention as StorageConfig above, not a nested sub-object like
    `stalls` — there is no other console-shaped grouping to nest under.

    `password` must never be logged or surfaced in `/api/monitor/console`
    status (see `node_console.NodeConsoleSession.status`) — it is read here
    only to compute the HMAC-SHA256 handshake response.
    """

    password: str = ""
    port: int = 2323
    max_session_s: int = 1800


@dataclass
class StallsConfig:
    """Thresholds and limits for stall tracking.

    Read from the `stalls` key in config.json (nested dict, field names as
    JSON keys); absent key or absent sub-key = the default below. See
    doc/archive/2026-09-15_1530-stall-tracking-plan.md §1/§6 for what each threshold
    gates and why the defaults are what they are.
    """

    stall_ms: int = 500
    critical_ms: int = 2000
    sample_every: int = 50
    loop_lag_ms: int = 100
    pool_wait_ms: int = 100
    handler_ms: int = 500
    # Handler sampling has its OWN rate: `time_handler` wraps every subscriber
    # of every publish (~11 timings per frame heard on both transports, ~80k
    # calls/day on mcapp.local). At the http rate of 1-in-50 that is ~1.6k
    # sample rows/day against `max_rows` = 5000, pruned oldest-first regardless
    # of severity — the baseline would evict the stall rows it exists to be
    # diffed against within ~3 days. 1-in-500 keeps ~160/day: a p50 in an hour.
    handler_sample_every: int = 500
    body_cap_bytes: int = 8192
    max_rows: int = 5000


@dataclass
class NodeAdminConfig:
    """Node Admin (RM1 remote admin) settings, under the optional `node_admin` key.

    The feature itself is always on (no switch, 2026-10-05): the API has no
    authentication, so `/api/node-admin/*` is LAN-only through a Host/Origin guard.
    `allowed_origins` is a developer escape hatch that extends the Origin check for
    the webapp's cross-origin proxy mode and the Vite dev server; nothing needs it
    in normal use. Plan: doc/archive/2026-10-05_1000-node-admin-ui-concept-and-plan.md §5.
    """

    allowed_origins: list[str] = field(default_factory=list)


@dataclass
class Config:
    """Main McApp configuration."""

    # Identity
    call_sign: str = ""
    # CALL_SIGN as config.json has it, before the runtime overlay ("" if unset).
    file_call_sign: str = ""
    user_info_text: str = ""

    # Transport configurations
    udp: UDPConfig = field(default_factory=UDPConfig)
    ble: BLEConfig = field(default_factory=BLEConfig)

    # Storage configuration
    storage: StorageConfig = field(default_factory=StorageConfig)

    # Location configuration
    location: LocationConfig = field(default_factory=LocationConfig)

    # Node debug console bridge configuration
    node_console: NodeConsoleConfig = field(default_factory=NodeConsoleConfig)

    # Stall tracking configuration
    stalls: StallsConfig = field(default_factory=StallsConfig)

    # Node Admin (RM1 remote admin): always on, only developer-only settings live here
    node_admin: NodeAdminConfig = field(default_factory=NodeAdminConfig)

    # Raw config for backward compatibility
    _raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def load(cls, path: str | Path | None = None) -> "Config":
        """
        Load configuration from file.

        Args:
            path: Path to config file. If None, uses environment-based default.

        Returns:
            Config instance with loaded values.
        """
        if path is None:
            path = cls._get_default_path()

        path = Path(path)

        file_data: dict[str, Any]
        if path.exists():
            with path.open(encoding="utf-8") as f:
                file_data = json.load(f)
            logger.info("Loaded config from %s", path)
        else:
            # DELIBERATE: this branch used to `return cls()` outright, which
            # skipped `_from_dict` and therefore silently ignored the documented
            # MCAPP_BLE_MODE / MCAPP_BLE_API_KEY env overrides ("Override BLE
            # mode without editing config" — doc/operations-reference.md)
            # whenever the config file was absent. Routing the empty case
            # through `_from_dict({})` honours them and is otherwise
            # byte-identical to `cls()` (every other field falls through to its
            # dataclass default, and `_raw` ends up `{}` either way). Pinned by
            # identity_tests.py so the difference cannot regress unnoticed.
            logger.warning("Config file not found: %s, using defaults", path)
            file_data = {}

        # Layer the auto-detected runtime overlay (e.g. the callsign the node
        # itself reported over BLE, which may have changed since config.json
        # was last written by the installer) on top so overlay keys win. A
        # missing/empty overlay is a complete no-op — `data` is then exactly
        # `file_data`, so this flows through the exact same `_from_dict`
        # mapping (and MESHCOM_IOT_TARGET > UDP_TARGET precedence) as before.
        #
        # VALUES are sanity-checked, not just keys: `runtime.json` is a plain
        # file in /var/lib/mcapp that can be hand-edited or half-written. A
        # `null` (or numeric) CALL_SIGN used to reach
        # `MessageRouter.set_callsign`, where `None.strip()` raised
        # AttributeError on the uncaught boot path and took the whole proxy
        # down; an empty/blank string silently overrode a perfectly good
        # config.json callsign with "". `_sanitize_overlay_value` drops
        # anything invalid FOR ITS OWN KEY (a non-blank string for
        # CALL_SIGN/MESHCOM_IOT_TARGET, a finite in-range number for
        # LAT/LONG) so the config.json value survives instead — same
        # never-raise posture as `load_runtime_state` itself. LAT/LONG then get
        # a second, PAIRWISE gate (`_apply_position_pair_rule`): per-key
        # sanitisation alone would happily fuse a surviving overlay LONG with
        # config.json's LAT into a position neither file ever claimed.
        overlay: dict[str, Any] = {}
        for key, raw_value in load_runtime_state().items():
            if key not in _RUNTIME_OVERLAY_KEYS:
                continue
            sanitized = _sanitize_overlay_value(key, raw_value)
            if sanitized is not _DROP:
                overlay[key] = sanitized
        _apply_position_pair_rule(overlay)
        data = {**file_data, **overlay}
        # A placeholder callsign in config.json counts as unset.
        if isinstance(data.get("CALL_SIGN"), str) and is_placeholder_callsign(data["CALL_SIGN"]):
            data["CALL_SIGN"] = ""
        cfg = cls._from_dict(data)
        file_call = file_data.get("CALL_SIGN")
        if isinstance(file_call, str) and not is_placeholder_callsign(file_call):
            cfg.file_call_sign = file_call.strip()
        return cfg

    @staticmethod
    def _get_default_path() -> Path:
        """Get default config path based on environment."""
        if os.getenv("MCAPP_ENV") == "dev":
            logger.debug("DEV environment detected")
            return Path("/etc/mcapp/config.dev.json")
        return Path("/etc/mcapp/config.json")

    @staticmethod
    def _apply_wire_log_overrides(storage_kwargs: dict[str, Any], data: dict[str, Any]) -> None:
        """Wire log: env var override -> config file -> dataclass default."""
        if "MCAPP_WIRE_LOG_ENABLED" in os.environ:
            storage_kwargs["wire_log_enabled"] = _parse_flag(os.environ["MCAPP_WIRE_LOG_ENABLED"])
        elif "WIRE_LOG_ENABLED" in data:
            storage_kwargs["wire_log_enabled"] = _parse_flag(data["WIRE_LOG_ENABLED"])
        if "MCAPP_WIRE_LOG_DIR" in os.environ:
            storage_kwargs["wire_log_dir"] = os.environ["MCAPP_WIRE_LOG_DIR"]
        elif "WIRE_LOG_DIR" in data:
            storage_kwargs["wire_log_dir"] = data["WIRE_LOG_DIR"]

    @staticmethod
    def _pluck_present(
        kwargs: dict[str, Any], data: dict[str, Any], mapping: dict[str, str]
    ) -> None:
        """Copy data[json_key] -> kwargs[field_name] only for keys actually present,
        so the caller ends up passing no kwarg (and the dataclass default applies)
        for anything missing from the config file.
        """
        for json_key, field_name in mapping.items():
            if json_key in data:
                kwargs[field_name] = data[json_key]

    @classmethod
    def _from_dict(cls, data: dict[str, Any]) -> "Config":
        """Create Config from dictionary (JSON data).

        Backward compatible: old config files with legacy keys (UDP_PORT_list,
        SSE_ENABLED, BLE_DEVICE_NAME, etc.) are silently ignored via data.get().

        Only keys actually present (in the file, or via env var override for BLE)
        are passed to the dataclass constructors; anything absent falls through to
        the dataclass field's own default, so each default value is spelled out in
        exactly one place instead of being duplicated here too.
        """
        udp_kwargs: dict[str, Any] = {}
        if "MESHCOM_IOT_TARGET" in data:
            udp_kwargs["target"] = data["MESHCOM_IOT_TARGET"]
        elif "UDP_TARGET" in data:
            udp_kwargs["target"] = data["UDP_TARGET"]
        udp = UDPConfig(**udp_kwargs)

        # BLE mode/api_key: env var override → config file → dataclass default.
        # Presence-checked (not `or`-chained) so an explicitly-empty-string env var
        # still wins over the config file, matching the old os.getenv(key, default)
        # semantics exactly.
        ble_kwargs: dict[str, Any] = {}
        if "MCAPP_BLE_MODE" in os.environ:
            ble_kwargs["mode"] = os.environ["MCAPP_BLE_MODE"]
        elif "BLE_MODE" in data:
            ble_kwargs["mode"] = data["BLE_MODE"]
        if "MCAPP_BLE_API_KEY" in os.environ:
            ble_kwargs["api_key"] = os.environ["MCAPP_BLE_API_KEY"]
        elif "BLE_API_KEY" in data:
            ble_kwargs["api_key"] = data["BLE_API_KEY"]
        ble = BLEConfig(**ble_kwargs)

        storage_kwargs: dict[str, Any] = {}
        cls._pluck_present(
            storage_kwargs,
            data,
            {
                "DB_PATH": "db_path",
                "PRUNE_HOURS": "prune_hours",
                "PRUNE_HOURS_POS": "prune_hours_pos",
                "PRUNE_HOURS_ACK": "prune_hours_ack",
            },
        )
        cls._apply_wire_log_overrides(storage_kwargs, data)
        storage = StorageConfig(**storage_kwargs)

        location_kwargs: dict[str, Any] = {}
        cls._pluck_present(
            location_kwargs,
            data,
            {"LAT": "latitude", "LONG": "longitude", "STAT_NAME": "station_name"},
        )
        location = LocationConfig(**location_kwargs)

        node_console_kwargs: dict[str, Any] = {}
        cls._pluck_present(
            node_console_kwargs,
            data,
            {
                "NODE_CONSOLE_PASSWORD": "password",
                "NODE_CONSOLE_PORT": "port",
                "NODE_CONSOLE_MAX_SESSION_S": "max_session_s",
            },
        )
        node_console = NodeConsoleConfig(**node_console_kwargs)

        # Nested `stalls` sub-object (not one of the flat UPPER_CASE top-level
        # keys the rest of config.json uses) — field names double as the JSON
        # keys, so `_pluck_present`'s 1:1 mapping still fits. A non-dict or
        # absent "stalls" key leaves stalls_kwargs empty and every field falls
        # through to StallsConfig's own default, same convention as above.
        stalls_kwargs: dict[str, Any] = {}
        stalls_raw = data.get("stalls")
        if isinstance(stalls_raw, dict):
            cls._pluck_present(
                stalls_kwargs,
                stalls_raw,
                {
                    "stall_ms": "stall_ms",
                    "critical_ms": "critical_ms",
                    "sample_every": "sample_every",
                    "loop_lag_ms": "loop_lag_ms",
                    "pool_wait_ms": "pool_wait_ms",
                    "handler_ms": "handler_ms",
                    "handler_sample_every": "handler_sample_every",
                    "body_cap_bytes": "body_cap_bytes",
                    "max_rows": "max_rows",
                },
            )
        stalls = StallsConfig(**stalls_kwargs)

        # Nested `node_admin` sub-object, same convention as `stalls`. A leftover
        # `enabled` key from an earlier dev build is ignored; `allowed_origins`
        # keeps only string entries.
        node_admin_kwargs: dict[str, Any] = {}
        node_admin_raw = data.get("node_admin")
        if isinstance(node_admin_raw, dict):
            origins = node_admin_raw.get("allowed_origins")
            if isinstance(origins, list):
                node_admin_kwargs["allowed_origins"] = [o for o in origins if isinstance(o, str)]
        node_admin = NodeAdminConfig(**node_admin_kwargs)

        top_kwargs: dict[str, Any] = {}
        cls._pluck_present(
            top_kwargs, data, {"CALL_SIGN": "call_sign", "USER_INFO_TEXT": "user_info_text"}
        )

        return cls(
            **top_kwargs,
            udp=udp,
            ble=ble,
            storage=storage,
            location=location,
            node_console=node_console,
            stalls=stalls,
            node_admin=node_admin,
            _raw=data,
        )


def hours_to_dd_hhmm(hours: int) -> str:
    """Convert hours to human-readable days/hours format."""
    days = hours // 24
    remainder_hours = hours % 24
    return f"{days:02d} day(s) {remainder_hours:02d}:00h"

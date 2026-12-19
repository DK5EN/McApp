"""Suite for the station-setup foundation: runtime overlay tombstones, the
locked `save_runtime_state`, `UDPHandler.set_configured_target` and
`WeatherService.set_station`. Offline; every path is a temp path.
"""

from __future__ import annotations

import json
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import config_loader
from .config_loader import Config
from .meteo import WeatherService
from .runtime_state import save_runtime_state
from .udp_handler import UDPHandler

_THREAD_ROUNDS = 200


def _load_config(file_data: dict[str, Any], overlay: dict[str, Any]) -> Config:
    """Config.load against a temp config file and an injected overlay."""
    original = config_loader.load_runtime_state
    with tempfile.TemporaryDirectory() as tmp:
        cfg = Path(tmp) / "config.json"
        cfg.write_text(json.dumps(file_data), encoding="utf-8")
        config_loader.load_runtime_state = lambda *_a, **_k: overlay
        try:
            return Config.load(cfg)
        finally:
            config_loader.load_runtime_state = original


def _test_save_runtime_state(check: Callable[[str, bool], None]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "runtime.json"
        check("save returns True on success", save_runtime_state({"A": 1}, path) is True)
        errors: list[BaseException] = []

        def _worker(key: str) -> None:
            try:
                for i in range(_THREAD_ROUNDS):
                    save_runtime_state({key: i}, path)
            except BaseException as exc:
                errors.append(exc)

        threads = [threading.Thread(target=_worker, args=(k,)) for k in ("X", "Y")]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        data = json.loads(path.read_text(encoding="utf-8"))
        check(
            "two threads x200 saves: no key lost",
            not errors
            and data.get("X") == _THREAD_ROUNDS - 1
            and data.get("Y") == _THREAD_ROUNDS - 1,
        )
        blocker = Path(tmp) / "file"
        blocker.write_text("x", encoding="utf-8")
        check(
            "save returns False on OSError",
            save_runtime_state({"A": 1}, blocker / "r.json") is False,
        )
        try:
            save_runtime_state({"bad": object()}, path)
            raised = False
        except TypeError:
            raised = True
        check(
            "non-OSError propagates and leaves no temp file",
            raised and not list(Path(tmp).glob(".runtime-*")),
        )


def _test_overlay() -> list[tuple[str, bool]]:
    out: list[tuple[str, bool]] = []
    base = {
        "CALL_SIGN": "DK5EN-14",
        "LAT": 48.4,
        "LONG": 11.7,
        "STAT_NAME": "Frei",
        "USER_INFO_TEXT": "hi",
    }
    c = _load_config(base, {"STAT_NAME": "München", "USER_INFO_TEXT": 'My "Node"'})
    out.append(
        (
            "overlay strings win, umlauts and quotes survive",
            c.location.station_name == "München" and c.user_info_text == 'My "Node"',
        )
    )
    c = _load_config(base, {"CALL_SIGN": "DK5EN-99"})
    out.append(
        (
            "the config.json callsign stays known under a newer overlay call",
            c.call_sign == "DK5EN-99" and c.file_call_sign == "DK5EN-14",
        )
    )
    c = _load_config(base, {"STAT_NAME": "", "USER_INFO_TEXT": ""})
    out.append(
        ("empty string is a tombstone", c.location.station_name == "" and c.user_info_text == "")
    )
    c = _load_config(base, {"STAT_NAME": 5, "USER_INFO_TEXT": None})
    out.append(
        (
            "non-string text dropped",
            c.location.station_name == "Frei" and c.user_info_text == "hi",
        )
    )
    c = _load_config(base, {"LAT": None, "LONG": None})
    out.append(
        (
            "LAT/LONG null pair clears position",
            c.location.latitude is None and c.location.longitude is None,
        )
    )
    for half in ({"LAT": None, "LONG": 5.0}, {"LAT": 5.0, "LONG": None}, {"LAT": None}):
        c = _load_config(base, half)
        out.append(
            (
                f"half position {half} ignored",
                c.location.latitude == 48.4 and c.location.longitude == 11.7,
            )
        )
    c = _load_config(base, {"LAT": 1.5, "LONG": 2.5})
    out.append(
        ("numeric pair still wins", c.location.latitude == 1.5 and c.location.longitude == 2.5)
    )
    c = _load_config(base, {"CALL_SIGN": None, "MESHCOM_IOT_TARGET": "  "})
    out.append(("null callsign / blank target dropped", c.call_sign == "DK5EN-14"))
    c = _load_config({"CALL_SIGN": "XX0XXX-1"}, {})
    out.append(("placeholder in file gives empty call", c.call_sign == ""))
    c = _load_config({"CALL_SIGN": "XX0XXX-1"}, {"CALL_SIGN": "dk5en-98"})
    out.append(("real overlay call beats placeholder file", c.call_sign == "dk5en-98"))
    c = _load_config({}, {"CALL_SIGN": "XX0XXX"})
    out.append(("placeholder overlay alone gives empty call", c.call_sign == ""))
    c = _load_config(base, {"CALL_SIGN": "XX0XXX"})
    out.append(("placeholder overlay does not hide real file call", c.call_sign == "DK5EN-14"))
    return out


def _test_udp_target(check: Callable[[str, bool], None]) -> None:
    h = UDPHandler(listen_port=0, target_host="placeholder.local", target_port=1799)
    try:
        check(
            "set_configured_target changes a config target",
            h.set_configured_target("dk5en-98.local"),
        )
        check(
            "target set, kind stays config, no cooldown state",
            h.target_address == ("dk5en-98.local", 1799)
            and h._target_kind == "config"
            and h._last_target_change_s is None,
        )
        check("same host reports no change", not h.set_configured_target("dk5en-98.local"))
        check("blank host refused", not h.set_configured_target(""))
        h._target_kind = "first_seen"
        check(
            "a learned target is never replaced",
            not h.set_configured_target("other.local") and h.target_address[0] == "dk5en-98.local",
        )
        h2 = UDPHandler(listen_port=0, target_host="a.local", target_port=1799)
        h2.set_configured_target("b.local")

        async def _learn() -> None:
            await h2._adopt_target("192.168.1.9", "first_seen")

        import asyncio

        # A fresh thread owns its own loop, so this works inside a running one.
        runner = threading.Thread(target=lambda: asyncio.run(_learn()))
        runner.start()
        runner.join()
        check(
            "learning still works afterwards",
            h2.target_address[0] == "192.168.1.9" and h2._target_kind == "first_seen",
        )
        h2.send_socket.close()
    finally:
        h.send_socket.close()


def _test_weather(check: Callable[[str, bool], None]) -> None:
    w = WeatherService(48.4, 11.7, "Frei")
    w._cache = {"temp": 1}
    w._cached_generation = w._cache_generation
    gen = w._cache_generation
    w.set_station(48.4, 11.7, "Frei")
    check("unchanged station keeps the cache generation", w._cache_generation == gen)
    w.set_station(None, None, "")
    check(
        "set_station None/None and empty name",
        w.lat is None and w.lon is None and w.stat_name == "" and w._cache_generation == gen + 1,
    )
    data = w.get_weather_data()
    check("cleared position: error, no stale weather", "error" in data and "temp" not in data)
    check("format_for_lora copes with no position", isinstance(w.format_for_lora(data), str))
    check(
        "solar read copes with no position",
        w._is_daytime(None) is True,
    )
    w.set_station(48.5, 11.8, "Neu")
    check("set_station sets all three", (w.lat, w.lon, w.stat_name) == (48.5, 11.8, "Neu"))


def run_station_overlay_tests() -> bool:
    results: list[tuple[str, bool]] = []

    def _check(label: str, ok: bool) -> None:
        results.append((label, ok))
        print(f"    {'PASS' if ok else 'FAIL'} | {label}")

    for fn in (_test_save_runtime_state, _test_udp_target, _test_weather):
        try:
            fn(_check)
        except Exception as exc:
            _check(f"{fn.__name__} raised {type(exc).__name__}: {exc}", False)
    try:
        for label, ok in _test_overlay():
            _check(label, ok)
    except Exception as exc:
        _check(f"_test_overlay raised {type(exc).__name__}: {exc}", False)
    return all(ok for _, ok in results)

"""Startup test suite for the App Link protocol module (`ble_service/src/applink_proto.py`).

Pure and offline. Mutation check (2026-12-11): flipping `stop=True` on the 4401
mapping makes `_test_close_decision` fail.
"""

from __future__ import annotations

import asyncio
import json
import pathlib
import sys
from collections.abc import Awaitable, Callable
from typing import Any

_REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from ble_service.src import applink_proto as ap  # noqa: E402 - needs the sys.path bootstrap above
from ble_service.src.ble_types import DisconnectInfo  # noqa: E402 - same
from mcapp.commands.constants import has_console  # noqa: E402 - same

Record = Callable[[str, bool], None]

_VECTORS: dict[str, Any] = json.loads(
    (_REPO_ROOT / "ble_service" / "src" / "applink_vectors.json").read_text(encoding="utf-8")
)
assert _VECTORS["mac_vectors"], (
    "applink_vectors.json mac_vectors is empty: the suite would pass vacuously"
)
assert _VECTORS["password_refused"], "applink_vectors.json password_refused is empty"
_NONCE = "000102030405060708090a0b0c0d0e0f"


def _raises(fn: Callable[[], object]) -> bool:
    try:
        fn()
    except ValueError:
        return True
    return False


async def _test_mac_vectors(record: Record) -> None:
    for v in _VECTORS["mac_vectors"]:
        record(f"mac vector {v['name']}", ap.compute_mac(v["password"], v["nonce"]) == v["mac"])
    upper = ap.compute_mac("secret", _NONCE.upper())
    record("mac accepts upper-case nonce", upper == ap.compute_mac("secret", _NONCE))


async def _test_password(record: Record) -> None:
    for pw in _VECTORS["password_refused"]:
        record(f"password refused {pw!r}", _raises(lambda pw=pw: ap.normalize_password(pw)))
        record(f"compute_mac refuses {pw!r}", _raises(lambda pw=pw: ap.compute_mac(pw, _NONCE)))
    record("normalize strips trailing only", ap.normalize_password(" a b  ") == " a b")
    record("normalize 14 ok", ap.normalize_password("x" * 14) == "x" * 14)
    record("normalize refuses umlaut", _raises(lambda: ap.normalize_password("pässword")))
    record("normalize refuses control char", _raises(lambda: ap.normalize_password("ab\x01cd")))
    record("normalize refuses tab", _raises(lambda: ap.normalize_password("ab\tcd")))
    record("normalize refuses DEL", _raises(lambda: ap.normalize_password("ab\x7fcd")))
    record("compute_mac refuses umlaut", _raises(lambda: ap.compute_mac("pässword", _NONCE)))
    edge = " !~" + "x" * 11
    record("normalize accepts 0x20..0x7E edges", ap.normalize_password(edge) == edge)


async def _test_nonce_errors(record: Record) -> None:
    for label, nonce in (
        ("short", "00"),
        ("long", _NONCE + "00"),
        ("non-hex", "zz" + _NONCE[2:]),
        ("empty", ""),
    ):
        record(f"nonce {label} refused", _raises(lambda n=nonce: ap.compute_mac("secret", n)))


async def _test_parse_control(record: Record) -> None:
    record("control object", ap.parse_control('{"t":"hb"}') == {"t": "hb"})
    for label, text in (
        ("invalid json", "{"),
        ("list", '[{"t":"hb"}]'),
        ("missing t", '{"x":1}'),
        ("non-str t", '{"t":1}'),
        ("scalar", "5"),
        ("empty", ""),
    ):
        record(f"control {label} -> None", ap.parse_control(text) is None)


async def _test_challenge(record: Record) -> None:
    msg = ap.parse_control(_VECTORS["challenge_example"])
    assert msg is not None
    ch = ap.parse_challenge(msg)
    record(
        "challenge example",
        ch == ap.Challenge(_NONCE, 2, "DK5EN-1", "4.35a.11.21", "HELTEC_V3"),
    )
    bare = ap.parse_challenge({"t": "chal", "nonce": _NONCE})
    record("challenge defaults", bare == ap.Challenge(_NONCE, 1, None, None, None))
    for label, bad in (
        ("wrong t", {"t": "ok", "nonce": _NONCE}),
        ("no nonce", {"t": "chal"}),
        ("short nonce", {"t": "chal", "nonce": "ab"}),
        ("non-hex nonce", {"t": "chal", "nonce": "g" * 32}),
        ("v zero", {"t": "chal", "nonce": _NONCE, "v": 0}),
        ("v str", {"t": "chal", "nonce": _NONCE, "v": "2"}),
    ):
        record(f"challenge {label} refused", _raises(lambda b=bad: ap.parse_challenge(b)))


async def _test_ok(record: Record) -> None:
    full = ap.parse_ok({"t": "ok", "mtu": 200, "caps": ["bye", "status"], "boot": 7})
    record("ok full", full == ap.LoginOk(200, frozenset({"bye", "status"}), 7))
    old = ap.parse_ok({"t": "ok"})
    record("ok v1.0 defaults", old == ap.LoginOk(257, frozenset(), None))
    record("ok wrong t refused", _raises(lambda: ap.parse_ok({"t": "err"})))
    record("ok bad caps refused", _raises(lambda: ap.parse_ok({"t": "ok", "caps": [1]})))
    record("ok bad mtu refused", _raises(lambda: ap.parse_ok({"t": "ok", "mtu": "x"})))
    for label, mtu in (("zero", 0), ("negative", -5), ("301", 301), ("bool", True)):
        record(
            f"ok mtu {label} refused", _raises(lambda mtu=mtu: ap.parse_ok({"t": "ok", "mtu": mtu}))
        )
    record("ok mtu 300 accepted", ap.parse_ok({"t": "ok", "mtu": 300}).mtu == 300)
    record("ok mtu 1 accepted", ap.parse_ok({"t": "ok", "mtu": 1}).mtu == 1)


async def _test_close_decision(record: Record) -> None:
    lost = DisconnectInfo("lost", False)
    for code in (None, 1000, 1001, 1006, 1009, 4408, 4999, 1011):
        record(f"close {code} -> lost", ap.close_decision(code, None) == lost)
    record("4401", ap.close_decision(4401, None) == DisconnectInfo("auth_failed", True))
    record("4403", ap.close_decision(4403, None) == DisconnectInfo("applink_off", True))
    record("4429", ap.close_decision(4429, None) == DisconnectInfo("locked_out", False, 60.0))
    ble = ap.close_decision(4409, {"by": "ble"})
    record("4409 by ble", ble == DisconnectInfo("taken_over", True, None, "ble"))
    lan = ap.close_decision(4409, {"by": "lan", "ip": "192.168.1.20"})
    record("4409 by lan", lan == DisconnectInfo("taken_over", True, None, "lan 192.168.1.20"))
    record("4409 no bye", ap.close_decision(4409, None) == DisconnectInfo("taken_over", True))
    reboot = ap.close_decision(1001, {"reason": "reboot", "back": 15})
    record("lost reboot back", reboot == DisconnectInfo("lost", False, 15.0, "reboot"))
    record("lost ignores empty bye", ap.close_decision(1006, {}) == lost)
    for label, back in (
        ("huge int", 10**400),
        ("just over 3600", 3601),
        ("negative", -1),
        ("bool", True),
        ("float", 1.5),
        ("str", "15"),
    ):
        info = ap.close_decision(1001, {"reason": "reboot", "back": back})
        record(f"lost back {label} ignored", info == DisconnectInfo("lost", False, None, "reboot"))
    edge = ap.close_decision(1001, {"back": 3600})
    record("lost back 3600 kept", edge == DisconnectInfo("lost", False, 3600.0))
    zero = ap.close_decision(1001, {"back": 0})
    record("lost back 0 kept", zero == DisconnectInfo("lost", False, 0.0))
    taken = DisconnectInfo("taken_over", True, None, "lan")
    for label, ip in (("garbage", "evil; rm"), ("ipv6", "::1"), ("octet 300", "1.2.3.300")):
        got = ap.close_decision(4409, {"by": "lan", "ip": ip})
        record(f"4409 lan bad ip {label} -> bare lan", got == taken)
    record("4409 lan no ip", ap.close_decision(4409, {"by": "lan"}) == taken)
    other = ap.close_decision(4409, {"by": "wifi", "ip": "192.168.1.2"})
    record("4409 unknown by -> no detail", other == DisconnectInfo("taken_over", True))


async def _test_allowed_host(record: Record) -> None:
    table = {
        "10.1.2.3": True,
        "172.16.0.1": True,
        "172.31.255.255": True,
        "192.168.1.20": True,
        "169.254.9.9": True,
        "172.32.0.1": False,
        "8.8.8.8": False,
        "127.0.0.1": False,
        "::1": False,
        "fe80::1": False,
        "::ffff:192.168.1.1": False,
        "meshcom.local": False,
        "192.168.1.300": False,
        "": False,
    }
    for host, want in table.items():
        record(f"allowed host {host!r} is {want}", ap.is_allowed_host(host) is want)


async def _test_builders(record: Record) -> None:
    record("build_auth", json.loads(ap.build_auth("ab")) == {"t": "auth", "mac": "ab"})
    record("build_hb", ap.build_hb() == '{"t":"hb"}')


async def run_applink_proto_tests() -> bool:
    """Run the App Link protocol suite. True iff every case passed."""
    if has_console:
        print("\n🧪 Testing applink_proto:")
        print("=" * 55)

    results: list[tuple[str, bool]] = []

    def _record(label: str, ok: bool) -> None:
        results.append((label, ok))
        if has_console:
            print(f"{'✅ PASS' if ok else '❌ FAIL'} | {label}")

    cases: list[Callable[[Record], Awaitable[None]]] = [
        _test_mac_vectors,
        _test_password,
        _test_nonce_errors,
        _test_parse_control,
        _test_challenge,
        _test_ok,
        _test_close_decision,
        _test_allowed_host,
        _test_builders,
    ]
    for case in cases:
        try:
            await case(_record)
        except Exception as e:  # a crashing case is a failed case, not a dead suite
            _record(f"{case.__name__} raised {type(e).__name__}: {e}", False)

    passed = sum(1 for _, ok in results if ok)
    total = len(results)
    if has_console:
        print(f"\n🧪 applink_proto Summary: {passed}/{total} tests passed")
        print("=" * 55)
    return passed == total


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(run_applink_proto_tests()) else 1)

"""Startup test suite for `ble_service/src/applink_discovery.py` (App Link W2c).

Fully offline: a fake bus (`call` / `add_message_handler` / `remove_message_handler` /
`disconnect`) stands in for the system D-Bus via `bus_factory`; real `dbus_next.Message`
objects are used for requests, replies and signals.
"""

from __future__ import annotations

import asyncio
import pathlib
import sys
from collections.abc import Awaitable, Callable
from typing import Any

_REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from dbus_next.message import Message  # noqa: E402 - same

from ble_service.src.applink_discovery import (  # noqa: E402 - same
    ApplinkNode,
    discover,
    parse_txt,
    resolve_call,
)
from mcapp.commands.constants import has_console  # noqa: E402 - same

Record = Callable[[str, bool], None]

BROWSER = "/Client0/ServiceBrowser0"
BROWSER_IF = "org.freedesktop.Avahi.ServiceBrowser"
SVC = "_meshcom._tcp"
ITEM_IF = 3  # a concrete interface, so the ResolveService passthrough is observable
ITEM_PROTO = 0

# (name, address, port, txt entries)
Entry = tuple[str, str, int, list[bytes]]


class FakeBus:
    def __init__(
        self,
        entries: list[Entry],
        *,
        all_for_now: bool = True,
        has_prepare: bool = True,
        service_unknown: bool = False,
    ) -> None:
        self.entries = entries
        self.all_for_now = all_for_now
        self.has_prepare = has_prepare
        self.service_unknown = service_unknown
        self.resolve_delay_s = 0.0  # set after construction
        self.raise_on: str | None = None
        self.violations: list[str] = []  # wire-shape mismatches (a raise would be swallowed)
        self.handlers: list[Callable[[Any], None]] = []
        self.calls: list[str] = []
        self.freed = False
        self.disconnected = False

    def add_message_handler(self, cb: Callable[[Any], None]) -> None:
        self.handlers.append(cb)

    def remove_message_handler(self, cb: Callable[[Any], None]) -> None:
        self.handlers.remove(cb)

    def disconnect(self) -> None:
        self.disconnected = True

    def _emit(self) -> None:
        for name, _a, _p, _t in self.entries:
            self._signal("ItemNew", "iissu", [ITEM_IF, ITEM_PROTO, name, SVC, "local", 0])
        if self.all_for_now:
            self._signal("AllForNow", "", [])

    def _signal(self, member: str, sig: str, body: list[Any]) -> None:
        m = Message.new_signal(BROWSER, BROWSER_IF, member, sig, body)
        for h in list(self.handlers):
            h(m)

    def _check_wire(self, msg: Any, member: str) -> None:
        sig, body = str(msg.signature), list(msg.body)
        if member in ("ServiceBrowserPrepare", "ServiceBrowserNew"):
            want = (-1, 0, SVC, "local", 0)  # IF_UNSPEC, PROTO_INET, type, domain, flags
            if (sig, body) != ("iissu", list(want)):
                self.violations.append(f"{member}: {sig!r} {body!r}")
        elif member == "ResolveService":
            names = [e[0] for e in self.entries]
            want_body = [ITEM_IF, ITEM_PROTO, body[2] if len(body) > 2 else None, SVC]
            want_body += ["local", 0, 0]  # domain, aprotocol (INET), flags
            if sig != "iisssiu" or body != want_body or body[2] not in names:
                self.violations.append(f"ResolveService: {sig!r} {body!r}")

    async def call(self, msg: Any) -> Any:  # noqa: PLR0911 - one return per fake D-Bus method
        member = str(msg.member)
        msg.serial = 1  # a real bus assigns it; replies need reply_serial
        self.calls.append(member)
        self._check_wire(msg, member)
        if self.raise_on == member:
            raise ValueError("boom")
        if self.service_unknown:
            return Message.new_error(msg, "org.freedesktop.DBus.Error.ServiceUnknown", "no avahi")
        if member in {"AddMatch", "Free"}:
            self.freed = self.freed or member == "Free"
            return Message.new_method_return(msg)
        if member in ("ServiceBrowserPrepare", "ServiceBrowserNew"):
            if member == "ServiceBrowserPrepare" and not self.has_prepare:
                return Message.new_error(msg, "org.freedesktop.DBus.Error.UnknownMethod", "nope")
            if member == "ServiceBrowserNew":
                asyncio.get_running_loop().call_soon(self._emit)
            return Message.new_method_return(msg, "o", [BROWSER])
        if member == "Start":
            asyncio.get_running_loop().call_soon(self._emit)
            return Message.new_method_return(msg)
        if member == "ResolveService":
            name = msg.body[2]
            if self.resolve_delay_s:
                await asyncio.sleep(self.resolve_delay_s)
            for n, addr, port, txt in self.entries:
                if n == name:
                    body = [
                        ITEM_IF,
                        0,
                        n,
                        "_meshcom._tcp",
                        "local",
                        f"{n}.local",
                        0,
                        addr,
                        port,
                        txt,
                        0,
                    ]
                    return Message.new_method_return(msg, "iissssisqaayu", body)
            return Message.new_error(msg, "org.freedesktop.Avahi.TimeoutError", "t")
        return Message.new_error(msg, "org.freedesktop.DBus.Error.UnknownMethod", member)


def _factory(bus: FakeBus) -> Callable[[], Awaitable[Any]]:
    async def make() -> FakeBus:
        return bus

    return make


NODE_A: Entry = ("a", "192.168.1.10", 8002, [b"call=DK5EN-99", b"fw=4.35", b"hw=43", b"al=on"])
NODE_B: Entry = ("b", "192.168.1.11", 8002, [b"call=OE1ABC-1", b"fw=4.35", b"hw=7", b"al=nopw"])
NODE_A_DUP: Entry = ("a2", "192.168.1.10", 8002, [b"call=DK5EN-99", b"al=on"])
NODE_NO_AL: Entry = ("c", "192.168.1.12", 8002, [b"call=DL0XYZ-2", b"fw=4.35", b"hw=9"])


async def _test_parse_txt(rec: Record) -> None:
    rec(
        "parse_txt normal",
        parse_txt([b"call=DK5EN-99", b"al=on"]) == {"call": "DK5EN-99", "al": "on"},
    )
    rec("parse_txt entry without '=' ignored", parse_txt([b"junk", b"fw=1"]) == {"fw": "1"})
    rec(
        "parse_txt upper-case key lowered",
        parse_txt([b"CALL=X", b"Al=off"]) == {"call": "X", "al": "off"},
    )
    rec("parse_txt bad utf-8 replaced", parse_txt([b"call=A\xffB"]) == {"call": "A�B"})
    rec("parse_txt empty", parse_txt([]) == {})
    rec("parse_txt value keeps later '='", parse_txt([b"hw=a=b"]) == {"hw": "a=b"})
    rec(
        "parse_txt duplicate key: first wins (RFC 6763 6.4)",
        parse_txt([b"call=A", b"call=B", b"fw=1"]) == {"call": "A", "fw": "1"},
    )
    rec(
        "parse_txt duplicate across case: first wins",
        parse_txt([b"al=on", b"AL=off"]) == {"al": "on"},
    )


async def _test_discover_dedup(rec: Record) -> None:
    bus = FakeBus([NODE_A, NODE_B, NODE_A_DUP])
    r = await discover(2.0, bus_factory=_factory(bus))
    rec("discover: no error", r.error is None)
    hosts = sorted((n.host, n.port) for n in r.nodes)
    rec(
        "discover: two nodes, duplicate dropped",
        hosts == [("192.168.1.10", 8002), ("192.168.1.11", 8002)],
    )
    a = next(n for n in r.nodes if n.host == "192.168.1.10")
    rec(
        "discover: TXT mapped",
        a == ApplinkNode("192.168.1.10", 8002, "DK5EN-99", "4.35", "43", "on"),
    )
    rec(
        "discover: Prepare then Start used",
        "ServiceBrowserPrepare" in bus.calls and "Start" in bus.calls,
    )
    rec(
        "discover: browser freed and bus disconnected",
        bus.freed and bus.disconnected and not bus.handlers,
    )
    rec("discover: Prepare and ResolveService wire shape", bus.violations == [])


async def _test_no_al(rec: Record) -> None:
    r = await discover(2.0, bus_factory=_factory(FakeBus([NODE_NO_AL])))
    rec(
        "node without al -> al None",
        len(r.nodes) == 1 and r.nodes[0].al is None and r.nodes[0].call == "DL0XYZ-2",
    )


async def _test_new_fallback(rec: Record) -> None:
    bus = FakeBus([NODE_A], has_prepare=False)
    r = await discover(2.0, bus_factory=_factory(bus))
    rec(
        "Prepare unknown -> New fallback finds node",
        len(r.nodes) == 1 and "ServiceBrowserNew" in bus.calls,
    )
    rec("fallback does not call Start", "Start" not in bus.calls)
    rec("fallback: New and ResolveService wire shape", bus.violations == [])


async def _test_unavailable(rec: Record) -> None:
    r = await discover(1.0, bus_factory=_factory(FakeBus([], service_unknown=True)))
    rec("ServiceUnknown -> avahi_unavailable", r.nodes == [] and r.error == "avahi_unavailable")

    async def broken() -> Any:
        raise ConnectionRefusedError("no bus")

    r = await discover(1.0, bus_factory=broken)
    rec("bus connect error -> avahi_unavailable", r.nodes == [] and r.error == "avahi_unavailable")


async def _test_timeout(rec: Record) -> None:
    bus = FakeBus([NODE_A, NODE_B], all_for_now=False)
    t0 = asyncio.get_running_loop().time()
    r = await discover(0.3, bus_factory=_factory(bus))
    took = asyncio.get_running_loop().time() - t0
    rec("timeout without AllForNow returns partial results", r.error is None and len(r.nodes) == 2)
    rec("timeout bounded", took < 2.0)
    empty = await discover(0.2, bus_factory=_factory(FakeBus([], all_for_now=False)))
    rec("empty LAN on timeout -> ([], None)", empty.nodes == [] and empty.error is None)


async def _test_unexpected_error(rec: Record) -> None:
    bus = FakeBus([NODE_A])
    bus.raise_on = "ServiceBrowserPrepare"
    r = await discover(1.0, bus_factory=_factory(bus))
    rec("unexpected exception -> ([], avahi_error)", r.nodes == [] and r.error == "avahi_error")
    rec("unexpected exception: bus still disconnected", bus.disconnected)
    empty = await discover(0.2, bus_factory=_factory(FakeBus([])))
    rec("empty LAN stays ([], None)", empty.nodes == [] and empty.error is None)


async def _test_resolve_budget(rec: Record) -> None:
    # Browse never sees AllForNow, so it runs to its cap; resolution (0.25 s) must still fit.
    bus = FakeBus([NODE_A], all_for_now=False)
    bus.resolve_delay_s = 0.25
    r = await discover(1.0, bus_factory=_factory(bus))
    rec("browse capped: slow resolve still lands", len(r.nodes) == 1 and r.error is None)


async def _test_resolve_call(rec: Record) -> None:
    f = _factory(FakeBus([NODE_A, NODE_B]))
    hit = await resolve_call("DK5EN-99", 2.0, bus_factory=f)
    rec("resolve_call hit", hit is not None and hit.host == "192.168.1.10")
    low = await resolve_call("oe1abc-1", 2.0, bus_factory=_factory(FakeBus([NODE_A, NODE_B])))
    rec("resolve_call case-insensitive", low is not None and low.host == "192.168.1.11")
    miss = await resolve_call("NOPE-1", 2.0, bus_factory=_factory(FakeBus([NODE_A, NODE_B])))
    rec("resolve_call miss -> None", miss is None)


async def run_applink_discovery_tests() -> bool:
    """Run the App Link discovery suite. True iff every case passed."""
    if has_console:
        print("\n🧪 Testing applink_discovery:")
        print("=" * 55)
    results: list[tuple[str, bool]] = []

    def _record(label: str, ok: bool) -> None:
        results.append((label, ok))
        if has_console:
            print(f"{'✅ PASS' if ok else '❌ FAIL'} | {label}")

    cases: list[Callable[[Record], Awaitable[None]]] = [
        _test_parse_txt,
        _test_discover_dedup,
        _test_no_al,
        _test_new_fallback,
        _test_unavailable,
        _test_timeout,
        _test_unexpected_error,
        _test_resolve_budget,
        _test_resolve_call,
    ]
    for case in cases:
        try:
            await case(_record)
        except Exception as e:
            _record(f"{case.__name__} raised {type(e).__name__}: {e}", False)

    passed = sum(1 for _, ok in results if ok)
    if has_console:
        print(f"\n🧪 applink_discovery Summary: {passed}/{len(results)} tests passed")
        print("=" * 55)
    return passed == len(results)


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(run_applink_discovery_tests()) else 1)

"""LAN discovery of MeshCom nodes offering App Link (mDNS `_meshcom._tcp`) via avahi-daemon.

Talks to avahi over the system D-Bus with `dbus-next` (no subprocess). `dbus-next` is
imported lazily so a host without it (or without a system bus, e.g. macOS) imports this
module fine and `discover()` answers `avahi_unavailable`. Contract section 2 of
`MeshCom-Firmware-DEV-Main/docs/applink-api-contract.md`; plan section 7 (W2c).

The D-Bus side is isolated in `_browse` / `_resolve`, which take a bus object offering
`call(msg)`, `add_message_handler(cb)`, `remove_message_handler(cb)` and `disconnect()`;
tests pass such a fake through `bus_factory`.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

SERVICE_TYPE = "_meshcom._tcp"
DOMAIN = "local"
ERR_UNAVAILABLE = "avahi_unavailable"
ERR_FAILED = "avahi_error"
_BROWSE_SHARE = 0.6  # of timeout_s; resolution keeps the rest

_AVAHI = "org.freedesktop.Avahi"
_SERVER_IF = "org.freedesktop.Avahi.Server"
_BROWSER_IF = "org.freedesktop.Avahi.ServiceBrowser"
_IF_UNSPEC = -1
_PROTO_INET = 0  # IPv4 only
_UNKNOWN_METHOD_ERRORS = (
    "org.freedesktop.DBus.Error.UnknownMethod",
    "org.freedesktop.DBus.Error.UnknownInterface",
    "org.freedesktop.DBus.Error.UnknownObject",
)

BusFactory = Callable[[], Awaitable[Any]]


@dataclass(frozen=True)
class ApplinkNode:
    host: str
    port: int
    call: str | None
    fw: str | None
    hw: str | None
    al: str | None


@dataclass(frozen=True)
class DiscoverResult:
    nodes: list[ApplinkNode]
    error: str | None  # "avahi_unavailable" | "avahi_error"; an empty LAN is `error=None`


class _AvahiUnavailableError(Exception):
    """Bus, avahi or dbus-next is not there."""


def parse_txt(txt: Sequence[bytes]) -> dict[str, str]:
    """Decode `key=value` TXT entries (utf-8, errors replaced, keys lower-cased)."""
    out: dict[str, str] = {}
    for entry in txt:
        text = bytes(entry).decode("utf-8", errors="replace")
        key, sep, value = text.partition("=")
        if not sep or not key:
            continue
        out.setdefault(key.strip().lower(), value)  # RFC 6763 6.4: first occurrence wins
    return out


async def _default_bus_factory() -> Any:
    from dbus_next.aio.message_bus import MessageBus  # noqa: PLC0415 - lazy, see module docstring
    from dbus_next.constants import BusType  # noqa: PLC0415 - same

    return await MessageBus(bus_type=BusType.SYSTEM).connect()


def _msg(
    target: tuple[str, str, str], member: str, signature: str = "", body: list[Any] | None = None
) -> Any:
    """Method call to `target` = (destination, object path, interface)."""
    from dbus_next.message import Message  # noqa: PLC0415 - lazy

    destination, path, interface = target
    return Message(
        destination=destination,
        path=path,
        interface=interface,
        member=member,
        signature=signature,
        body=body or [],
    )


async def _call(bus: Any, msg: Any) -> Any:
    """Send `msg`; return the reply body.

    Raises `_AvahiUnavailableError`, or `RuntimeError(error_name)` for any other D-Bus error.
    """
    from dbus_next.constants import MessageType  # noqa: PLC0415 - lazy

    reply = await bus.call(msg)
    if reply is None:
        raise _AvahiUnavailableError("no reply")
    if reply.message_type == MessageType.ERROR:
        name = str(reply.error_name)
        if name == "org.freedesktop.DBus.Error.ServiceUnknown":
            raise _AvahiUnavailableError(name)
        raise RuntimeError(name)
    return reply.body


async def _browse(bus: Any, timeout_s: float) -> list[tuple[int, int, str, str, str]]:
    """Browse for `_meshcom._tcp`; return `(interface, protocol, name, type, domain)` items."""
    from dbus_next.constants import MessageType  # noqa: PLC0415 - lazy

    items: list[tuple[int, int, str, str, str]] = []
    done = asyncio.Event()
    state: dict[str, str] = {"path": ""}

    def on_message(m: Any) -> None:
        if m.message_type != MessageType.SIGNAL or m.interface != _BROWSER_IF:
            return
        if state["path"] and m.path != state["path"]:
            return
        if m.member == "ItemNew":
            items.append(
                (int(m.body[0]), int(m.body[1]), str(m.body[2]), str(m.body[3]), str(m.body[4]))
            )
        elif m.member in ("AllForNow", "Failure"):
            done.set()

    bus.add_message_handler(on_message)
    path = ""
    try:
        # Match first (all avahi signals) so nothing between New and our path lookup is lost.
        await _call(
            bus,
            _msg(
                ("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus"),
                "AddMatch",
                "s",
                [f"type='signal',sender='{_AVAHI}',interface='{_BROWSER_IF}'"],
            ),
        )
        args = [_IF_UNSPEC, _PROTO_INET, SERVICE_TYPE, DOMAIN, 0]
        try:
            body = await _call(
                bus, _msg((_AVAHI, "/", _SERVER_IF), "ServiceBrowserPrepare", "iissu", args)
            )
            prepared = True
        except RuntimeError as e:
            if str(e) not in _UNKNOWN_METHOD_ERRORS:
                raise
            body = await _call(
                bus, _msg((_AVAHI, "/", _SERVER_IF), "ServiceBrowserNew", "iissu", args)
            )
            prepared = False
        path = str(body[0])
        state["path"] = path
        if prepared:
            await _call(bus, _msg((_AVAHI, path, _BROWSER_IF), "Start", "", []))
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(done.wait(), timeout_s)
    finally:
        bus.remove_message_handler(on_message)
        if path:
            with contextlib.suppress(Exception):
                await _call(bus, _msg((_AVAHI, path, _BROWSER_IF), "Free", "", []))
    return items


async def _resolve(bus: Any, item: tuple[int, int, str, str, str]) -> ApplinkNode | None:
    body = await _call(
        bus,
        _msg((_AVAHI, "/", _SERVER_IF), "ResolveService", "iisssiu", [*item, _PROTO_INET, 0]),
    )
    # reply fields 7, 8, 9 are address, port, txt (after interface..domain, host, aprotocol)
    address, port, txt = str(body[7]), int(body[8]), body[9]
    if not address or not port:
        return None
    fields = parse_txt([bytes(t) for t in txt])
    return ApplinkNode(
        host=address,
        port=port,
        call=fields.get("call"),
        fw=fields.get("fw"),
        hw=fields.get("hw"),
        al=fields.get("al"),
    )


async def _discover(bus: Any, timeout_s: float) -> list[ApplinkNode]:
    deadline = time.monotonic() + timeout_s
    items = await _browse(bus, timeout_s * _BROWSE_SHARE)
    tasks = [asyncio.ensure_future(_resolve(bus, item)) for item in dict.fromkeys(items)]
    if tasks:
        await asyncio.wait(tasks, timeout=max(0.2, deadline - time.monotonic()))
    nodes: dict[tuple[str, int], ApplinkNode] = {}
    for task in tasks:
        if not task.done():
            task.cancel()
            continue
        if task.cancelled() or task.exception() is not None:
            continue
        node = task.result()
        if node is not None:
            nodes.setdefault((node.host, node.port), node)
    return list(nodes.values())


async def discover(
    timeout_s: float = 3.0, *, bus_factory: BusFactory | None = None
) -> DiscoverResult:
    """Browse the LAN for App Link nodes. Never raises."""
    bus: Any = None
    try:
        try:
            bus = await (bus_factory or _default_bus_factory)()
        except Exception as e:  # ImportError, connection errors, no bus on this OS
            logger.debug("applink discovery: no system bus: %s", e)
            return DiscoverResult([], ERR_UNAVAILABLE)
        try:
            return DiscoverResult(await _discover(bus, timeout_s), None)
        except _AvahiUnavailableError as e:
            logger.debug("applink discovery: avahi unavailable: %s", e)
            return DiscoverResult([], ERR_UNAVAILABLE)
        except Exception:
            logger.exception("applink discovery failed")
            return DiscoverResult([], ERR_FAILED)
    finally:
        if bus is not None:
            with contextlib.suppress(Exception):
                bus.disconnect()


async def resolve_call(
    call: str, timeout_s: float = 3.0, *, bus_factory: BusFactory | None = None
) -> ApplinkNode | None:
    """The discovered node whose TXT `call` equals `call` (case-insensitive), else None."""
    wanted = call.strip().lower()
    result = await discover(timeout_s, bus_factory=bus_factory)
    for node in result.nodes:
        if node.call is not None and node.call.lower() == wanted:
            return node
    return None

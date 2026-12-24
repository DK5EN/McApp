"""From one raw console line to the structure and notices the RF monitor shows.

Sits between `NodeConsoleSession` (sockets, flags) and the stateless parsers: keeps the
per-connection state of the new log format and attaches the decoded frame of an old
`[MC-TEST] RX_FRAME` line (the new-format parser attaches its own).
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from typing import Any

from .console_parse import ConsoleParsed, parse_console_line
from .console_session_v1 import ConsoleStreamTracker
from .frame_decode import decode_frame
from .logging_setup import get_logger

logger = get_logger(__name__)


def _num_or_none(v: object) -> int | float | None:
    return v if isinstance(v, int | float) and not isinstance(v, bool) else None


def parse_for_monitor(text: str) -> ConsoleParsed | None:
    """Structure for one raw console line (never a notice). Pure, inline-cheap."""
    parsed = parse_console_line(text)
    if parsed is None:
        return None
    if parsed["family"] == "mc-test" and parsed["kind"] in ("RX_FRAME", "TX_FRAME"):
        hex_str = parsed["fields"].get("hex")
        if isinstance(hex_str, str):
            parsed["frame"] = decode_frame(
                hex_str,
                _num_or_none(parsed["fields"].get("rssi")),
                _num_or_none(parsed["fields"].get("snr")),
            )
    return parsed


StoredPassword = Callable[[], Awaitable[str | None]]


async def login_password(stored: StoredPassword | None, config: str) -> str:
    """The password set on the web page (also used for App Link), else the config file's."""
    try:
        return (await stored() if stored is not None else None) or config
    except Exception as exc:
        logger.warning("stored node password not readable (%s)", type(exc).__name__)
        return config


class ConsoleLines:
    """Reads the lines of one connection. `reset()` after every connect: the node
    writes on while nobody listens, so the numbers of two connections do not join up."""

    def __init__(self) -> None:
        self._tracker = ConsoleStreamTracker()

    def reset(self) -> None:
        self._tracker.reset()

    def read(self, text: str, frame: dict[str, Any]) -> list[str]:
        """Set `frame["parsed"]`, return the notices to show before the line. Never raises."""
        try:
            parsed = parse_for_monitor(text)
            if parsed is None:
                return []
            frame["parsed"] = parsed
            return self._tracker.feed(parsed, time.monotonic())
        except Exception:
            logger.exception("console line parse failed")
            return []

    def due(self) -> list[str]:
        """Notices held back that are due while the console is silent."""
        return self._tracker.tick(time.monotonic())

    def drain(self, stopping: bool) -> list[str]:
        """The held-back total before the connection goes. Nothing on a requested stop."""
        return [] if stopping else self._tracker.flush(time.monotonic())

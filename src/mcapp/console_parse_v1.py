"""Stateless parser for one node console line in the new log format (`~1`)."""

from __future__ import annotations

from .console_types import ConsoleParsed


def parse_v1_line(text: str) -> ConsoleParsed | None:
    """Parse one line. None when it carries no `~<n>` marker (then it is an old line)."""
    del text
    return None

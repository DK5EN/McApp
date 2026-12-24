"""MECP emergency codes: the two text rules shared by the spam filter and Web Push.

MECP (https://github.com/mecp-org/MECP) is plain text on the air: "MECP/1/M01 2pax". Full decoding
is the webapp's job. The rules here are pinned by contract/suppression_vectors.json (v7) and
contract/push_contract.json (v14); mc-chat, MCProxy and the webapp each carry the same two patterns.
"""

from __future__ import annotations

import re

# "\Z", not "$": Python's "$" also matches before a trailing newline, JavaScript's does not.
_MECP_RE = re.compile(r"MECP/[0-3]/[A-Z][0-9]{2}(?:\Z|[ {])")
_ALERT_RE = re.compile(r"(?:\[EMCOM!?\] )?MECP/[01]/([A-Z][0-9]{2}(?: [A-Z][0-9]{2})*)(?:\Z|[ {])")
_DRILL_CODE = "D01"


def is_mecp_text(text: str) -> bool:
    """True iff `text` starts with a MECP header: severity 0 to 3 and a first code."""
    return _MECP_RE.match(text) is not None


def is_mecp_alert(text: str) -> bool:
    """True iff `text` is a MAYDAY (0) or URGENT (1) that is not marked as an exercise (D01)."""
    m = _ALERT_RE.match(text)
    return m is not None and _DRILL_CODE not in m.group(1).split(" ")


def alert_reaches(target: str, own_callsign: str) -> bool:
    """True iff an alert to the resolved `target` may pass the push filter: everyone, a group,
    a hashtag channel or the node itself. A direct message between two other stations never does."""
    if target in ("*", own_callsign):
        return bool(target)
    return target.startswith("#") or (target.isascii() and target.isdigit())

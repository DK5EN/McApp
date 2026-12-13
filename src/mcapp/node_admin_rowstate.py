"""Server-side state of one Node Admin log row (split out of `node_admin_service`).

`compute_state` is what the operator sees; `gate_state` is what the send gates
(in flight, cool-down, possible lockout) judge. They differ for exactly one
case: a reply that failed its tag.
"""

from __future__ import annotations

from typing import Any

from . import remote_cmd


def compute_state(row: dict[str, Any], now_ms: int) -> str:
    """Server-side state of one log row; never stored.

    `verified` wins over everything (a verified reply proves the frame arrived,
    even when the transport reported a timeout); `bad_tag` keeps the raw text
    as evidence but is not final; `waiting` becomes `no_reply` after
    `RM_REPLY_TIMEOUT_MS` and a late verified reply still flips it.
    """
    handed_off = row.get("handed_off_at")
    # A row whose hand-off bookkeeping never landed must not stay queued (and
    # block its target) for the process lifetime: it ages from `sent_at`.
    anchor = handed_off if handed_off is not None else row.get("sent_at")
    state = "queued"
    if anchor is not None and now_ms - int(anchor) >= remote_cmd.RM_REPLY_TIMEOUT_MS:
        state = "no_reply"
    elif handed_off is not None:
        state = "waiting"
    if row.get("result") == "abandoned" and not row.get("reply_text"):
        state = "abandoned"
    if row.get("verified") == 0 and row.get("reply_text"):
        state = "bad_tag"
    if row.get("send_error"):
        state = "send_failed"
    if row.get("verified") == 1:
        state = "verified"
    return state


def gate_state(row: dict[str, Any], now_ms: int) -> str:
    """State for the send gates: a `bad_tag` row is judged by its timestamps (P-13).

    Anyone on air can forge a reply with a wrong tag. It is evidence for the operator
    (`compute_state` keeps `bad_tag`), but it proves nothing about the node, so it must
    not hide a waiting or silent row from the in-flight, cool-down and lockout gates.
    """
    if row.get("verified") == 0 and row.get("reply_text"):
        row = {**row, "verified": None, "reply_text": None}
    return compute_state(row, now_ms)

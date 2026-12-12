"""Gate on every inbound frame published to the router (`MessageRouter.publish`).

Runs BEFORE any subscriber (storage, SSE, push, commands, monitor) sees the
frame, so what it masks or absorbs never reaches them:

* a node register is masked in place (`secret_redact.redact_register`), so the
  register cache, the SSE replay and live stream carry "***" for BPIN/WSPWD;
* a node `response` frame (the console echo of a command line) has its secret
  arguments masked (`--webpwd` is echoed back in clear);
* a back-pressure notice (`backpressure.classify_notice`) is absorbed: a
  `send_failed` for `NOT SENT - <text>` (carrying the ORIGINAL text when
  `MessageRouter.recent_outbound` still knows it), an RF-monitor envelope
  `dropped / backpressure`, no chat row, no bubble, no push, no command path.

`send_failed_event` builds the one `send_failed` payload (also used by
`MessageRouter._publish_send_failed`).
"""

from __future__ import annotations

from typing import Any

from .backpressure import NOT_SENT_REASON, classify_notice, not_sent_text
from .logging_setup import get_logger
from .secret_redact import redact_command_text, redact_outbound_text, redact_register
from .util import now_ms

logger = get_logger(__name__)

INBOUND_TOPICS = frozenset({"mesh_message", "ble_notification"})


def send_failed_event(normalized_data: dict[str, Any], reason: str) -> dict[str, Any]:
    """The `msg_status` payload telling the webapp one outbound message did not leave."""
    return {
        "send_failed": True,
        "src": normalized_data.get("src"),
        "dst": normalized_data.get("dst"),
        "msg": redact_outbound_text(normalized_data.get("msg")),
        "reason": reason,
        "timestamp": now_ms(),
    }


async def gate_inbound(router: Any, source: str, topic: str, data: dict[str, Any]) -> bool:
    """Mask secrets in place; True means the frame was absorbed (do not dispatch)."""
    if topic not in INBOUND_TOPICS or not isinstance(data, dict):
        return False
    typ = data.get("TYP")
    if isinstance(typ, str):
        data.update(redact_register(typ, data))
    code = classify_notice(data, router.my_callsign)
    shown = not_sent_text(data) if code is not None else None  # before the masking below
    msg = data.get("msg")
    if (data.get("src") == "response" or code is not None) and isinstance(msg, str):
        data["msg"] = redact_command_text(msg)
    if code is None:
        return False
    logger.info("Back-pressure notice from own node: %s (dst=%s)", code, data.get("dst"))
    sent = router.recent_outbound.match(data.get("dst"), shown) if shown is not None else None
    if sent is not None:  # exact dst + text as sent, so the webapp's bubble matches
        failed = {"src": router.my_callsign, "dst": sent[0], "msg": sent[1]}
        await router.publish("system", "msg_status", send_failed_event(failed, NOT_SENT_REASON))
    elif shown is not None:  # stale (replayed after a reconnect) or not ours: no bubble
        logger.info("Nack matches no message sent in the last 60 s; no send_failed")
    if router.wire_monitor is not None and source in ("udp", "ble"):
        await router.wire_monitor.capture(source, "rx", "dropped", "backpressure", data)
    return True

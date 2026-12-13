"""Classification of a pong copy by transport (split out of linkcheck.py)."""

from enum import StrEnum

from .. import linkcheck


class _PongPath(StrEnum):
    """What a pong copy says about HOW the target's answer reached our node."""

    RF_SIGNAL = "rf_signal"  # Extern-UDP src_type "lora": on air, with RSSI/SNR
    RF = "rf"  # BLE, no server flag: on air, but no signal footer
    INTERNET = "internet"  # Extern-UDP src_type "udp", or BLE with msg_server


def _pong_path(frame: linkcheck.LinkCheckFrame) -> _PongPath | None:
    """Classify one pong copy; `None` for a copy that says nothing (our own
    node's `src_type:"node"` sentinel, or an unknown src_type)."""
    if frame.src_type == "lora":
        return _PongPath.RF_SIGNAL
    if frame.src_type == "udp":
        return _PongPath.INTERNET
    if frame.src_type in linkcheck.BLE_SRC_TYPES:
        return _PongPath.INTERNET if frame.msg_server else _PongPath.RF
    return None

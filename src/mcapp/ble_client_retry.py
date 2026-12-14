"""Retry policy of the BLE HTTP client (review P-04).

A POST that writes to the node (`/api/ble/send`, `/api/ble/settime`,
`/api/ble/config/save`) must not be repeated once the request may have reached
ble_service: it already wrote the frame, and a second copy goes out on air (for
an RM1 admin frame it is a counted replay strike on the managed node). Only a
connect failure proves nothing was sent; a 409 (busy) is answered before the
adapter acts and is handled by the caller's own branch.
"""

from __future__ import annotations

import httpx

NON_IDEMPOTENT_ENDPOINTS = frozenset({"/api/ble/send", "/api/ble/settime", "/api/ble/config/save"})


def retry_allowed(endpoint: str, exc: BaseException) -> bool:
    """True when `exc` on `endpoint` may be retried without risking a duplicate."""
    if endpoint not in NON_IDEMPOTENT_ENDPOINTS:
        return True
    return isinstance(exc, httpx.ConnectError | httpx.ConnectTimeout)


class InflightCounter:
    """Counts requests on the shared httpx client; a reset must not close it under them."""

    def __init__(self) -> None:
        self.count = 0

    def __enter__(self) -> None:
        self.count += 1

    def __exit__(self, *exc: object) -> None:
        self.count -= 1

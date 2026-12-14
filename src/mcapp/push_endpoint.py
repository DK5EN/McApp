"""Web Push endpoint hygiene (push_contract.json v13, P-01).

The server POSTs every matching chat message to the stored endpoint, so the
subscribe-time check (`endpoint_semantics`) keeps a caller from aiming the
backend at an arbitrary URL, and the stored-subscription cap
(`subscription_cap`) keeps one from exhausting it. This module is the only
place that parses a push endpoint.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import re
from typing import Any
from urllib.parse import urlsplit

from .lan_origin import lan_name
from .weblite import HTTPException

PUSH_ENDPOINT_REFUSED = "push_endpoint_refused"
PUSH_SUBSCRIPTION_CAP = 20
_HTTPS_PORT = 443
PUSH_ENDPOINT_MAX_LEN = 2048
_HOST_CHARS = re.compile(r"[a-z0-9.-]+")
_CONTROL_OR_SPACE = re.compile(r"[\x00-\x20\x7f]")  # urlsplit strips tab/CR/LF silently


def endpoint_accepted(endpoint: str) -> bool:
    """True iff `endpoint` passes contract v13 `endpoint_semantics`: https, no
    userinfo, no whitespace or control character anywhere, host not an IP
    literal, host has a dot, does not end in '.local' or '.internal' (private-use
    TLD; the push check only, lan_origin stays as is) and its last label starts
    with a letter (after ONE trailing root dot is removed; refuses 127.1 and
    0x7f.0.0.1), port absent or 443. Never raises."""
    try:
        parts = urlsplit(endpoint)
        host = (parts.hostname or "").lower()
        port = parts.port
    except ValueError:
        return False
    if (
        len(endpoint) > PUSH_ENDPOINT_MAX_LEN
        or _CONTROL_OR_SPACE.search(endpoint)
        or parts.scheme.lower() != "https"
        or "@" in parts.netloc
    ):
        return False
    host = host.removesuffix(".")
    if not _HOST_CHARS.fullmatch(host) or lan_name(host):
        return False  # `127.0.0.1\.x` style smuggling; LAN suffixes (E-01, E-02)
    if (
        "." not in host
        or host.endswith((".local", ".internal"))
        or not host.rsplit(".", 1)[1][:1].isalpha()
    ):
        return False
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return port in (None, _HTTPS_PORT)
    return False


def check_endpoint(endpoint: str) -> str:
    """Return `endpoint` or raise HTTP 422 `push_endpoint_refused`."""
    if not endpoint_accepted(endpoint):
        raise HTTPException(422, detail=PUSH_ENDPOINT_REFUSED)
    return endpoint


def evict_stmt(endpoint: str) -> tuple[str, tuple[Any, ...]]:
    """One DELETE that, only when `endpoint` is NEW, drops the oldest
    `updated_at` rows (ties: earliest inserted) so one more insert fits the cap."""
    return (
        """DELETE FROM push_subscriptions
           WHERE NOT EXISTS (SELECT 1 FROM push_subscriptions WHERE endpoint = ?)
             AND rowid IN (
               SELECT rowid FROM push_subscriptions
               ORDER BY updated_at ASC, rowid ASC
               LIMIT MAX(0, (SELECT COUNT(*) FROM push_subscriptions) - ?))""",
        (endpoint, PUSH_SUBSCRIPTION_CAP - 1),
    )


def upsert_stmt(
    endpoint: str, subscription: dict[str, Any], filt: dict[str, Any]
) -> tuple[str, tuple[Any, ...]]:
    """The upsert-by-endpoint INSERT (a re-POST overwrites the stored filter)."""
    return (
        """INSERT INTO push_subscriptions (endpoint, subscription, filter_json, updated_at)
           VALUES (?, ?, ?, CURRENT_TIMESTAMP)
           ON CONFLICT(endpoint) DO UPDATE SET
             subscription = excluded.subscription,
             filter_json = excluded.filter_json,
             updated_at = CURRENT_TIMESTAMP""",
        (endpoint, json.dumps(subscription), json.dumps(filt)),
    )


async def upsert_capped(
    storage: Any, endpoint: str, subscription: dict[str, Any], filt: dict[str, Any]
) -> None:
    """Evict (when `endpoint` is new) and upsert in ONE transaction under the
    writer lock, so concurrent new subscribes cannot overshoot the cap (E-04)."""

    def _run() -> None:
        with storage._writer_lock:  # noqa: SLF001  # the storage's own write transaction, one commit
            conn = storage._get_writer_conn()  # noqa: SLF001  # same writer connection as _mutate
            try:
                conn.execute(*evict_stmt(endpoint))
                conn.execute(*upsert_stmt(endpoint, subscription, filt))
                conn.commit()
            except Exception as exc:
                storage._writer_failed(conn, exc)  # noqa: SLF001  # same rollback path as _mutate
                raise

    await asyncio.to_thread(_run)

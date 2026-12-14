"""P-01 (a): a push service's error body is read bounded.

A 5 MB (or endless) error body from a push endpoint must never land in
memory, in the `WebPushError` text or in a log line. Status-code behaviour
(prune on 401/403/404/410, 3xx non-pruning) is unchanged. Driven over
`httpx.MockTransport`, never a real socket.
"""

from __future__ import annotations

import asyncio
import functools
import logging
from collections.abc import Iterator
from typing import Any

import httpx

from . import push_send
from .push_delivery import PushDispatcher
from .push_tests import _generate_subscriber, _real_vapid_for_tests

BODY_TOTAL = 5 * 1024 * 1024
CHUNK = 64 * 1024
LIMIT = 1024


class _FakeStorage:
    def __init__(self) -> None:
        self.deleted: list[str] = []

    async def delete_push_subscription(self, endpoint: str) -> None:
        self.deleted.append(endpoint)


class _Capture(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(record.getMessage())


def _big_response(status: int, produced: list[int]) -> httpx.Response:
    def _gen() -> Iterator[bytes]:
        sent = 0
        while sent < BODY_TOTAL:
            produced[0] = sent
            sent += CHUNK
            yield b"E" * CHUNK
        produced[0] = sent

    return httpx.Response(status, stream=_Stream(_gen()))


class _Stream(httpx.SyncByteStream):
    def __init__(self, it: Iterator[bytes]) -> None:
        self._it = it

    def __iter__(self) -> Iterator[bytes]:
        return self._it


async def _drive(status: int) -> tuple[list[str], list[str], int, list[str]]:
    """Returns (log lines, exception texts, bytes pulled, pruned endpoints)."""
    _, keys, _ = _generate_subscriber()
    produced = [0]
    endpoint = f"https://push.example.test/bounded-{status}"
    texts: list[str] = []

    def _handler(_request: httpx.Request) -> httpx.Response:
        return _big_response(status, produced)

    storage = _FakeStorage()
    cap = _Capture()
    plog = logging.getLogger("mcapp.push_delivery")
    old_level = plog.level
    plog.addHandler(cap)
    plog.setLevel(logging.DEBUG)
    try:
        with httpx.Client(transport=httpx.MockTransport(_handler)) as client:
            # Exception text straight from push_send.
            try:
                push_send.webpush(
                    subscription_info={"endpoint": endpoint, "keys": keys},
                    data="x",
                    vapid_private_key=_real_vapid_for_tests()["private_key"],
                    vapid_claims={"sub": "mailto:t@example.test"},
                    client=client,
                )
            except push_send.WebPushError as exc:
                texts.append(str(exc))
            produced_direct = produced[0]
            dispatcher = PushDispatcher(
                storage=storage,
                vapid=_real_vapid_for_tests(),
                webpush_fn=functools.partial(push_send.webpush, client=client),
                now=lambda: 0.0,
            )
            sub: dict[str, Any] = {
                "endpoint": endpoint,
                "subscription": {"endpoint": endpoint, "keys": keys},
            }
            await dispatcher._deliver_one(sub, {"t": 1})
    finally:
        plog.removeHandler(cap)
        plog.setLevel(old_level)
    return cap.lines, texts, produced_direct, storage.deleted


async def run_push_bounded_read_tests() -> bool:
    ok = True

    def record(name: str, passed: bool, detail: str = "") -> None:
        nonlocal ok
        ok = ok and passed
        print(f"  [{'PASS' if passed else 'FAIL'}] {name}{(' - ' + detail) if detail else ''}")

    lines, texts, pulled, pruned = await _drive(500)
    record(
        "5 MB 500 body: exception text < 1 KB",
        len(texts) == 1 and len(texts[0]) < LIMIT,
        f"len={[len(t) for t in texts]}",
    )
    record(
        "5 MB 500 body: every log line < 1 KB",
        bool(lines) and all(len(x) < LIMIT for x in lines),
        f"max={max((len(x) for x in lines), default=0)}",
    )
    record("5 MB 500 body: read stopped early", pulled < BODY_TOTAL // 2, f"pulled={pulled}")
    record("500 does not prune", pruned == [])

    for status in (401, 403, 404, 410):
        lines, texts, _, pruned = await _drive(status)
        record(f"{status} still prunes", len(pruned) == 1)
        record(f"{status} exception text < 1 KB", len(texts) == 1 and len(texts[0]) < LIMIT)

    lines, texts, _, pruned = await _drive(302)
    record("302 raises, does not prune", len(texts) == 1 and pruned == [])
    record("302 log line < 1 KB", all(len(x) < LIMIT for x in lines))
    return ok


if __name__ == "__main__":
    raise SystemExit(0 if asyncio.run(run_push_bounded_read_tests()) else 1)

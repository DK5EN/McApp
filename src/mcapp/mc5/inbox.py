"""One ordered, bounded queue between the BLE notification path and the MeshCom 5 service.

The notification path only puts bytes (or the raw text message) in and returns: MeshCom 5 work
never delays the normal chat. One worker takes the items in the order they came, so link frames and
texts keep their order. Nothing here logs message text.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections import deque
from collections.abc import Awaitable, Callable
from typing import Any

logger = logging.getLogger(__name__)

INBOX_MAX = 500
STOP_WAIT_S = 2.0
_FRAME, _TEXT = 0, 1


class Mc5Inbox:
    def __init__(
        self,
        on_frame: Callable[[bytes], Awaitable[None]],
        on_text: Callable[[dict[str, Any]], Awaitable[None]],
        *,
        limit: int = INBOX_MAX,
    ) -> None:
        self._on_frame, self._on_text, self._limit = on_frame, on_text, limit
        self._queue: deque[tuple[int, Any]] = deque()
        self._wake = asyncio.Event()
        self._idle = asyncio.Event()
        self._idle.set()
        self._open = 0  # queued plus the one in the handler
        self._task: asyncio.Task[None] | None = None
        self._closed = False
        self._warned = False

    async def start(self) -> None:
        if self._task is None:
            self._closed = False
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        """Never raises, never waits long: a handler stuck in a call is cancelled and left."""
        self._closed = True
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            with contextlib.suppress(Exception):
                await asyncio.wait({task}, timeout=STOP_WAIT_S)
        self._queue.clear()
        self._open = 0
        self._idle.set()

    async def drain(self) -> None:
        """Wait until everything put in so far was handled."""
        await self._idle.wait()

    def put_frame(self, data: bytes) -> None:
        self._put(_FRAME, data)

    def put_text(self, message: dict[str, Any]) -> None:
        self._put(_TEXT, message)

    def _put(self, kind: int, item: Any) -> None:
        if self._closed:
            return
        if len(self._queue) >= self._limit:
            self._drop_one()
        self._queue.append((kind, item))
        self._open += 1
        self._idle.clear()
        self._wake.set()

    def _drop_one(self) -> None:
        """The oldest text goes; only when there is none, the oldest frame (and it is said)."""
        for i, (kind, _) in enumerate(self._queue):
            if kind == _TEXT:
                del self._queue[i]
                self._open -= 1
                if not self._warned:
                    self._warned = True
                    logger.warning("MeshCom 5 inbox full: dropping the oldest texts")
                return
        self._queue.popleft()
        self._open -= 1
        logger.warning("MeshCom 5 inbox full of link frames: the oldest one was dropped")

    async def _run(self) -> None:
        while True:
            while not self._queue:
                self._warned = False
                self._wake.clear()
                await self._wake.wait()
            kind, item = self._queue.popleft()
            try:
                await (self._on_frame(item) if kind == _FRAME else self._on_text(item))
            except Exception as exc:  # no text in the log, not even in a traceback
                logger.warning("MeshCom 5 inbox handler failed: %s", type(exc).__name__)
            self._open -= 1
            if self._open <= 0:
                self._open = 0
                self._idle.set()

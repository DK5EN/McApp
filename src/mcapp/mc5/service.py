"""MeshCom 5 service: node link, text with signature, transfers, keys (contract: doc/mc5.md).

Connects `link.py` (frames), `proof.py` (signature), `transfer.py` and `store.py` (objects) with
the node, the database and the SSE events. The node is untrusted input: nothing that comes by
radio (text, names, callsigns, bodies) is written to the log. Time runs through `tick()`, called
once per second by `start()`; tests call it directly.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import secrets
import time
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

from ..secret_box import SecretBox
from . import link, proof
from .inbox import Mc5Inbox
from .link import Direction, Feature, Kind
from .proof import ProofBook, ProofError
from .service_keys import KEY_ANSWER_S, KeyRecord, KeysMixin, KeyStore
from .service_proofs import ProofsMixin
from .service_send import SendMixin
from .service_text import Assembler, OwnTexts, ProofBatch
from .service_view import (
    Mc5Error,
    object_json,
    state_json,
    transfer_json,
)
from .store import DiskStore, StoredObject, detect_mime
from .transfer import Effect, Progress, Send, Stored, TransferBusyError, Transfers

logger = logging.getLogger(__name__)

T = TypeVar("T")
QUERY_TIMEOUT_S = 3.0
QUERY_TRIES = 3
VIEW_KEEP_S = 600.0
LISTEN_MODES = (4, 5)
_TERMINAL = ("done", "refused", "cancelled", "failed")
_FEATURE = {Kind.IMAGE: Feature.IMAGE, Kind.VOICE: Feature.VOICE, Kind.FILE: Feature.FILE}
_KINDS = {"image": Kind.IMAGE, "voice": Kind.VOICE, "file": Kind.FILE}

Emit = Callable[[str, dict[str, Any]], Awaitable[None]]


def _random_xid() -> int:
    return secrets.randbelow(link.U16_MAX) + 1


class Mc5Service(SendMixin, ProofsMixin, KeysMixin):
    def __init__(  # noqa: PLR0913 - one keyword per collaborator
        self,
        *,
        storage: Any,
        secret_box: SecretBox,
        store: DiskStore,
        send_frame: Callable[[bytes], Awaitable[bool | None]],
        send_command: Callable[[str], Awaitable[bool]],
        connected: Callable[[], bool],
        emit: Emit,
        clock: Callable[[], float] = time.time,
        new_xid: Callable[[], int] = _random_xid,
        key_answer_s: float = KEY_ANSWER_S,
        is_blocked: Callable[[str], bool] = lambda _call: False,
        mono: Callable[[], float] = time.monotonic,
        link_id: Callable[[], int] = lambda: 0,
    ) -> None:
        self._is_blocked = is_blocked
        self._clock = clock
        self._mono = mono  # for waits: a corrected system time must not move them
        self._link_id = link_id
        self._link_seen = link_id()
        self._send_frame = send_frame
        self._send_command = send_command
        self._connected = connected
        self._emit = emit
        self._store = store
        self._keys = KeyStore(storage, secret_box)
        self.book = ProofBook(clock)
        self._tf = Transfers(store, mono, new_xid, is_blocked=is_blocked)
        self._lock = asyncio.Lock()  # one caller at a time in the transfer engine
        self._asm = Assembler(mono)
        self._texts = OwnTexts(mono)
        self._batch = ProofBatch(mono)
        self._known: dict[tuple[str, bytes], KeyRecord] = {}
        self._own: tuple[proof.KeyPair, int] | None = None
        self._last_key_send: float | None = None
        self._key_lock = asyncio.Lock()  # one own_key / send_own_key at a time
        self._key_answer: tuple[int, asyncio.Future[int]] | None = None
        self._key_answer_s = key_answer_s
        self._unrevoked: bytes | None = None
        self._revocation: tuple[int, bytes] | None = None
        self._init_proofs()
        self._init_send()
        self._view: dict[tuple[str, int], tuple[dict[str, Any], float]] = {}
        self._out_data: dict[int, tuple[str, bytes]] = {}
        self._node: link.State_ | None = None
        self._available = False
        self._up = False
        self._tries = 0
        self._query_at: float | None = None
        self._ref = secrets.randbelow(link.U16_MAX)  # no fixed first reference after a restart
        self._last_state: dict[str, Any] | None = None
        self._task: asyncio.Task[None] | None = None
        # link frames and raw texts of the BLE path: one ordered queue, one worker
        self.inbox = Mc5Inbox(self.on_node_bytes, self._on_inbox_text)

    # ------------------------------------------------------------ life

    async def start(self) -> None:
        await self.load()
        await self.inbox.start()
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        """Never raises: main.py goes on stopping the transports behind it."""
        with contextlib.suppress(Exception):
            await self.inbox.stop()
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def load(self) -> None:
        """Known keys and confirmations and the own key come back from the database."""
        for rec in await self._keys.load_known():
            try:
                if not self.book.add_key(rec.call, rec.body):
                    continue
                if rec.confirmed and not rec.revoked:
                    self.book.confirm_key(rec.call, proof.key_number(rec.public_key))
            except ProofError:
                continue
            self._known[(rec.call, rec.public_key)] = rec
        self._own = await self._keys.load_own()

    async def _loop(self) -> None:
        while True:
            await asyncio.sleep(1.0)
            try:
                await self.tick()
            except Exception:
                logger.exception("MeshCom 5 tick failed")

    # ------------------------------------------------------------ helpers

    async def _tf_call(self, fn: Callable[[], T]) -> T:
        async with self._lock:
            return await asyncio.to_thread(fn)

    async def _deliver(self, frame: bytes) -> bool | None:
        """True sent, False surely not sent, None unknown (the frame may have gone out)."""
        try:
            sent = await self._send_frame(frame)
        except Exception:
            logger.warning("MeshCom 5 frame: outcome unknown")
            return None
        return None if sent is None else bool(sent)

    async def _send(self, frame: bytes) -> bool:
        """For frames that need no certainty (query, transfers, proofs): unknown counts as no."""
        return await self._deliver(frame) is True

    async def _on_inbox_text(self, message: dict[str, Any]) -> None:
        await self.on_mesh_message({"data": message})

    def _next_ref(self) -> int:
        self._ref = self._ref % link.U16_MAX + 1
        return self._ref

    def _require(self, feature: Feature | None = None) -> link.State_:
        node = self._node
        if node is None or not self._available or node.listen_mode != link.ListenMode.MC5:
            raise Mc5Error(409, "the node does not listen for MeshCom 5")
        if feature is not None and not node.features & feature:
            raise Mc5Error(409, "the node does not offer this function")
        return node

    def state(self) -> dict[str, Any]:
        rows = sorted((v for v, _ in self._view.values()), key=lambda t: (t["direction"], t["xid"]))
        return state_json(
            self._node, available=self._available, transfers=rows, texts=self.texts_json()
        )

    async def _emit_state(self) -> None:
        now = self.state()
        if now != self._last_state:
            self._last_state = now
            await self._emit("mc5:state", now)

    # ------------------------------------------------------------ node input

    async def on_node_bytes(self, data: bytes) -> None:
        """One 0x4D frame from the node (untrusted)."""
        try:
            frame = link.parse_node_frame(data)
        except link.NodeFrameError:
            logger.debug("bad MeshCom 5 frame")
            return
        if frame is None:
            return
        if isinstance(frame, link.ProofRx | link.KeyRx) and self._is_blocked(frame.sender):
            return  # a blocked station's proofs and keys are ignored
        if isinstance(frame, link.Sent):
            await self._on_sent(frame)
            await self._kick()  # an answer frees the slot for the next text
        elif isinstance(frame, link.ProofRx):
            await self._on_proof(frame)
        elif isinstance(frame, link.KeyRx):
            await self._on_key(frame)
        else:
            if isinstance(frame, link.State_):
                await self._on_state(frame)
            elif isinstance(frame, link.ErrorFrame):
                await self._on_proof_error(frame)
                await self._on_key_error(frame)
                await self._text_error(frame)
            await self._apply(await self._tf_call(lambda: self._tf.on_frame(frame)))
            await self._emit_state()
            if isinstance(frame, link.ErrorFrame):
                await self._kick()

    async def _on_state(self, f: link.State_) -> None:
        old = self._node
        self._node, self._available, self._tries = f, True, 0
        if old is not None and (old.listen_mode != f.listen_mode or old.features != f.features):
            await self._send(link.build_query())

    async def _on_sent(self, f: link.Sent) -> None:
        """The answer of the node: the only thing that proves a text went on air."""
        await self._text_sent(f)
        if f.result != 0:
            logger.warning("MeshCom 5 text refused, result %d", f.result)
            return
        echo = self._texts.on_sent(f.reference, f.parts, f.message_id)
        if echo is not None:
            await self._signed(echo)

    # ------------------------------------------------------------ transfers

    async def _apply(self, effects: list[Effect]) -> None:
        for effect in effects:
            if isinstance(effect, Send):
                await self._send(effect.frame)
            elif isinstance(effect, Progress):
                await self._on_progress(effect)
            elif isinstance(effect, Stored):
                await self._on_stored(effect)

    async def _on_progress(self, p: Progress) -> None:
        view = transfer_json(p)
        self._view[(view["direction"], p.xid)] = (view, self._clock())
        await self._emit("mc5:transfer", view)
        if p.direction == Direction.OUTGOING and p.state in _TERMINAL:
            sent = self._out_data.pop(p.xid, None)
            if p.state == "done" and sent is not None and p.meta is not None:
                oid = await asyncio.to_thread(self._store.add_own, sent[0], p.meta, sent[1])
                await self._emit_object(oid)

    async def _on_stored(self, e: Stored) -> None:
        await self._emit_object(e.object_id)

    async def _emit_object(self, object_id: int) -> None:
        for obj in self._store.list():
            if obj.id == object_id and not self._hidden(obj):
                await self._emit("mc5:object", object_json(obj))

    async def start_transfer(self, dst: str, kind: str, fmt: int, name: str, data: bytes) -> int:
        k = _KINDS.get(kind)
        if k is None:
            raise Mc5Error(422, "kind must be image, voice or file")
        node = self._require(_FEATURE[k])
        limit = {Kind.IMAGE: node.image_limit, Kind.VOICE: node.voice_limit}.get(k, node.file_limit)
        if not data:
            raise Mc5Error(422, "no data")
        if len(data) > limit:
            raise Mc5Error(413, "the object is too big")
        try:
            xid, effects = await self._tf_call(lambda: self._tf.start(dst, k, fmt, name, data))
        except TransferBusyError:
            raise Mc5Error(409, "a transfer is running") from None
        except ValueError:
            raise Mc5Error(422, "bad destination, name or format") from None
        self._out_data[xid] = (dst, data)
        await self._apply(effects)
        await self._emit_state()
        return xid

    async def cancel_transfer(self, direction: str, xid: int) -> None:
        if direction not in ("out", "in"):
            raise Mc5Error(422, "direction must be out or in")
        d = Direction.OUTGOING if direction == "out" else Direction.INCOMING
        effects = await self._tf_call(lambda: self._tf.cancel(d, xid))
        if not effects:
            raise Mc5Error(404, "no such transfer")
        await self._apply(effects)
        await self._emit_state()

    def objects(self) -> list[dict[str, Any]]:
        return [object_json(o) for o in self._store.list() if not self._hidden(o)]

    def _hidden(self, obj: StoredObject) -> bool:
        return obj.direction == "in" and self._is_blocked(obj.peer)

    async def object_content(self, object_id: int) -> tuple[StoredObject, bytes, str | None]:
        """The object and its bytes; the mime type only for an image whose magic bytes are right."""
        found = await asyncio.to_thread(self._store.read, object_id)
        if found is None or self._hidden(found[0]):
            raise Mc5Error(404, "no such object")
        obj, data = found
        return obj, data, detect_mime(data) if obj.kind == Kind.IMAGE else None

    async def delete_object(self, object_id: int) -> None:
        found = await asyncio.to_thread(self._store.read, object_id)
        if found is not None and self._hidden(found[0]):
            raise Mc5Error(404, "no such object")
        if not await asyncio.to_thread(self._store.delete, object_id):
            raise Mc5Error(404, "no such object")

    # ------------------------------------------------------------ node control

    async def listen(self, mode: int) -> None:
        if mode not in LISTEN_MODES:
            raise Mc5Error(422, "mode must be 4 or 5")
        if not self._connected() or not await self._send_command(f"--listen {mode}"):
            raise Mc5Error(409, "the node is not connected")
        self._tries, self._query_at = 0, None  # ask again at the next tick

    async def tick(self) -> None:
        now, waited_at = self._clock(), self._mono()
        up, link_now = self._connected(), self._link_id()
        if up != self._up or link_now != self._link_seen:  # also a short drop between two ticks
            fresh = up and link_now != self._link_seen
            self._up, self._link_seen = up, link_now
            self._tries, self._query_at, self._available = 0, None, False
            if not up or fresh:
                await self._tf_call(self._tf.node_lost)
            await self._emit_state()
        waited = self._query_at is None or waited_at - self._query_at >= QUERY_TIMEOUT_S
        if up and not self._available and self._tries < QUERY_TRIES and waited:
            self._tries, self._query_at = self._tries + 1, waited_at
            await self._send(link.build_query())
        await self._apply(await self._tf_call(self._tf.tick))
        await self._tick_proofs()
        await self._tick_texts()
        self._asm.expire()
        for key, (_, seen) in list(self._view.items()):
            if self._view[key][0]["state"] in _TERMINAL and now - seen > VIEW_KEEP_S:
                self._view.pop(key, None)
        await self._emit_state()

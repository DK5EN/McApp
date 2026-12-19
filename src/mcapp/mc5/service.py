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
from .link import Direction, Feature, Kind
from .proof import ProofBook, ProofError
from .service_keys import KEY_ANSWER_S, KeyRecord, KeysMixin, KeyStore
from .service_proofs import ProofsMixin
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
DEST_MAX_BYTES = 15
SPACE = 0x20
LISTEN_MODES = (4, 5)
_TERMINAL = ("done", "refused", "cancelled", "failed")
_FEATURE = {Kind.IMAGE: Feature.IMAGE, Kind.VOICE: Feature.VOICE, Kind.FILE: Feature.FILE}
_KINDS = {"image": Kind.IMAGE, "voice": Kind.VOICE, "file": Kind.FILE}

Emit = Callable[[str, dict[str, Any]], Awaitable[None]]


def _random_xid() -> int:
    return secrets.randbelow(link.U16_MAX) + 1


class Mc5Service(ProofsMixin, KeysMixin):
    def __init__(  # noqa: PLR0913 - one keyword per collaborator
        self,
        *,
        storage: Any,
        secret_box: SecretBox,
        store: DiskStore,
        send_frame: Callable[[bytes], Awaitable[bool]],
        send_command: Callable[[str], Awaitable[bool]],
        connected: Callable[[], bool],
        emit: Emit,
        clock: Callable[[], float] = time.time,
        new_xid: Callable[[], int] = _random_xid,
        key_answer_s: float = KEY_ANSWER_S,
    ) -> None:
        self._clock = clock
        self._send_frame = send_frame
        self._send_command = send_command
        self._connected = connected
        self._emit = emit
        self._store = store
        self._keys = KeyStore(storage, secret_box)
        self.book = ProofBook(clock)
        self._tf = Transfers(store, clock, new_xid)
        self._lock = asyncio.Lock()  # one caller at a time in the transfer engine
        self._asm = Assembler(clock)
        self._texts = OwnTexts(clock)
        self._batch = ProofBatch(clock)
        self._known: dict[tuple[str, bytes], KeyRecord] = {}
        self._own: tuple[proof.KeyPair, int] | None = None
        self._last_key_send: float | None = None
        self._key_answer: tuple[int, asyncio.Future[int]] | None = None
        self._key_answer_s = key_answer_s
        self._init_proofs()
        self._view: dict[tuple[str, int], tuple[dict[str, Any], float]] = {}
        self._out_data: dict[int, tuple[str, bytes]] = {}
        self._node: link.State_ | None = None
        self._available = False
        self._up = False
        self._tries = 0
        self._query_at: float | None = None
        self._ref = 0
        self._last_state: dict[str, Any] | None = None
        self._task: asyncio.Task[None] | None = None

    # ------------------------------------------------------------ life

    async def start(self) -> None:
        await self.load()
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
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

    async def _send(self, frame: bytes) -> bool:
        try:
            return bool(await self._send_frame(frame))
        except Exception:
            logger.warning("MeshCom 5 frame not sent")
            return False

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
        return state_json(self._node, available=self._available, transfers=rows)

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
        if isinstance(frame, link.Sent):
            await self._on_sent(frame)
        elif isinstance(frame, link.ProofRx):
            await self._on_proof(frame)
        elif isinstance(frame, link.KeyRx):
            await self._on_key(frame)
        else:
            if isinstance(frame, link.State_):
                await self._on_state(frame)
            elif isinstance(frame, link.ErrorFrame):
                await self._on_proof_error(frame)
                self._on_key_error(frame)
            await self._apply(await self._tf_call(lambda: self._tf.on_frame(frame)))
            await self._emit_state()

    async def _on_state(self, f: link.State_) -> None:
        old = self._node
        self._node, self._available, self._tries = f, True, 0
        if old is not None and (old.listen_mode != f.listen_mode or old.features != f.features):
            await self._send(link.build_query())

    async def _on_sent(self, f: link.Sent) -> None:
        if f.result != 0:
            self._texts.forget(f.reference)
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
            if obj.id == object_id:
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
        return [object_json(o) for o in self._store.list()]

    async def object_content(self, object_id: int) -> tuple[StoredObject, bytes, str | None]:
        """The object and its bytes; the mime type only for an image whose magic bytes are right."""
        found = await asyncio.to_thread(self._store.read, object_id)
        if found is None:
            raise Mc5Error(404, "no such object")
        obj, data = found
        return obj, data, detect_mime(data) if obj.kind == Kind.IMAGE else None

    async def delete_object(self, object_id: int) -> None:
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
        now = self._clock()
        up = self._connected()
        if up != self._up:
            self._up = up
            self._tries, self._query_at, self._available = 0, None, False
            if not up:
                await self._tf_call(self._tf.node_lost)
            await self._emit_state()
        waited = self._query_at is None or now - self._query_at >= QUERY_TIMEOUT_S
        if up and not self._available and self._tries < QUERY_TRIES and waited:
            self._tries, self._query_at = self._tries + 1, now
            await self._send(link.build_query())
        await self._apply(await self._tf_call(self._tf.tick))
        if self._batch.due():
            await self._flush_proofs()
        self._texts.expire()
        self._asm.expire()
        for key, (_, seen) in list(self._view.items()):
            if self._view[key][0]["state"] in _TERMINAL and now - seen > VIEW_KEEP_S:
                del self._view[key]
        await self._emit_state()

    # ------------------------------------------------------------ text

    async def send_text(self, dst: str, text: str, priority: int, *, sign: bool) -> int:
        node = self._require(Feature.EMCOM_PRIORITY if priority else None)
        if not dst or len(dst.encode()) > DEST_MAX_BYTES or any(ord(c) < SPACE for c in dst):
            raise Mc5Error(422, "bad destination")
        if not text or priority not in (0, 1, 2):
            raise Mc5Error(422, "bad text or priority")
        if len(text.encode()) > min(node.text_max, link.MAX_TEXT):
            raise Mc5Error(413, "the text is too long")
        if sign:
            self._require(Feature.EMCOM_PROOF_KEY)
            if self._own is None:
                raise Mc5Error(409, "there is no own key")
        ref = self._next_ref()
        if sign:
            self._texts.expect(ref)
        for frame in link.build_send_text(ref, priority, dst, text, max_text=node.text_max):
            if not await self._send(frame):
                self._texts.forget(ref)
                raise Mc5Error(409, "the node is not connected")
        return ref

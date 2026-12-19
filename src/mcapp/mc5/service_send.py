"""Own texts of the MeshCom 5 service: queue, send states, repeats, notices (doc/mc5.md).

Event `mc5:text` {id, state, reason, dst, text, priority, sign, at}: `waiting` until the node
answers, then `sent` (SENT result 0, nothing else proves it: not even the own echo),
`not_sent` (SENT with a result, ERROR, or never started) or `not_confirmed` (no answer after the
repeats, the link gone or a piece lost; a late SENT still makes it `sent`).

The node keeps one collect buffer and remembers its last texts only 60 s, so at most ONE text
without an answer is on its way; later ones wait in a queue (priority first, then age). The pieces
of one text go out one after the other under one lock, nothing in between. A failed piece ends the
text for good: no restart (a node that holds half a text appends or drops it). Message text never
goes into a log.
"""

from __future__ import annotations

import asyncio
import logging
import math
import secrets
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from . import link
from .link import Feature
from .service_text import OwnTexts
from .service_view import Mc5Error, reason_text

if TYPE_CHECKING:
    from .link import State_

logger = logging.getLogger(__name__)

DEST_MAX_BYTES = 15
SPACE = 0x20
REPEAT_AFTER_S = 5.0  # contract: nothing within 5 s, send all pieces again
REPEATS = 3
REPEAT_LIMIT_S = 50.0  # no repeat later than this after the first try (the node keeps 60 s)
SENT_SHOWN_S = 60.0
TEXTS_MAX = 50
TEXTS_KEEP_S = 86400.0
CLIENT_ID_MAX = 64
GONE_SENT_MAX = 200  # sent texts whose client id is still known after their entry went


@dataclass(slots=True)
class OutText:
    id: str
    ref: int
    dst: str
    text: str
    priority: int
    sign: bool
    created: float
    frames: list[bytes] = field(repr=False)
    state: str = "waiting"
    reason: str | None = None
    last_try: float = 0.0
    tries: int = 0
    done_at: float = 0.0
    seq: int = 0  # order of arrival
    born: float = 0.0  # monotonic: a corrected wall clock must not age an entry
    started: bool = False  # a piece went out (or may have): it counts as unanswered
    first_try: float = 0.0
    link_id: int = 0  # the connection it went out on
    announced: bool = False  # an event was sent
    refusal: Mc5Error | None = None  # the POST that sent it directly raises this
    client: str | None = None  # id made by the page: the same one again is the same text
    settled: asyncio.Event = field(default_factory=asyncio.Event, repr=False)  # first POST done

    def json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "state": self.state,
            "reason": self.reason,
            "dst": self.dst,
            "text": self.text,
            "priority": self.priority,
            "sign": self.sign,
            "client": self.client,
            "at": int(self.created),
        }


class SendMixin:
    """Own texts of `Mc5Service`."""

    if TYPE_CHECKING:
        _clock: Callable[[], float]
        _mono: Callable[[], float]
        _link_id: Callable[[], int]
        _emit: Callable[[str, dict[str, Any]], Awaitable[None]]
        _texts: OwnTexts
        _node: State_ | None
        _own: Any
        _available: bool
        _connected: Callable[[], bool]

        async def _deliver(self, frame: bytes) -> bool | None: ...
        async def _unsigned(self, *msg_ids: int, reason: int = ...) -> None: ...
        def _next_ref(self) -> int: ...
        def _require(self, feature: Feature | None = None) -> State_: ...

    def _init_send(self) -> None:
        self._out: dict[str, OutText] = {}
        self._text_seq = 0
        self._text_prefix = secrets.token_hex(4)  # new per start: an id never repeats
        self._tx_lock = asyncio.Lock()  # the pieces of one text, nothing in between
        self._again = False  # something changed while the lock was held
        self._gone_sent: OrderedDict[str, tuple[int, dict[str, Any]]] = OrderedDict()

    # ------------------------------------------------------------ sending

    async def send_text(self, dst: str, text: str, priority: int, *, sign: bool) -> int:
        return int((await self.send_text_tracked(dst, text, priority, sign=sign))["ref"])

    async def send_text_tracked(
        self, dst: str, text: str, priority: int, *, sign: bool, client: str | None = None
    ) -> dict[str, Any]:
        """Returns {"ref", "id"}. With nothing ahead it sends at once and raises when surely
        nothing went out (no entry stays); behind an unanswered text it waits, reports by event.
        The same `client` id again sends nothing and gives the first answer (also while the
        first call still runs)."""
        known = self._known_client(client)
        if known is not None:
            await known.settled.wait()
            if known.refusal is not None:
                raise known.refusal
            await self._emit("mc5:text", known.json())  # the page asks: tell it again
            return {"ref": known.ref, "id": known.id}
        if client is not None and client in self._gone_sent:
            ref, shown = self._gone_sent[client]
            await self._emit("mc5:text", shown)
            return {"ref": ref, "id": shown["id"]}
        node = self._check_text(dst, text, priority, sign=sign)
        evicted = self._make_room()
        ref = self._next_ref()
        frames = link.build_send_text(ref, priority, dst, text, max_text=node.text_max)
        self._text_seq += 1
        entry = OutText(
            f"{self._text_prefix}-{self._text_seq}",
            ref,
            dst,
            text,
            priority,
            sign,
            self._clock(),
            frames,
            seq=self._text_seq,
            client=client,
            born=self._mono(),
        )
        self._out[entry.id] = entry  # before sending: the answer can overtake the send call
        entry.last_try = math.inf
        try:
            if evicted is not None:
                await self._gone(evicted)
            if self._tx_lock.locked():
                self._again = True  # behind a text that is going out
            else:
                await self._pump(entry)
        finally:
            entry.settled.set()
        if entry.refusal is not None:
            raise entry.refusal
        if not entry.announced and self._out.get(entry.id) is entry:
            entry.announced = True
            await self._emit("mc5:text", entry.json())
        return {"ref": ref, "id": entry.id}

    def _known_client(self, client: str | None) -> OutText | None:
        if client is None:
            return None
        if (
            not client
            or len(client) > CLIENT_ID_MAX
            or not (client.isascii() and client.isprintable())
        ):
            raise Mc5Error(422, "bad client id")
        return next((e for e in self._out.values() if e.client == client), None)

    def _check_text(self, dst: str, text: str, priority: int, *, sign: bool) -> State_:
        node = self._require(Feature.EMCOM_PRIORITY if priority else None)
        try:
            (dst + text).encode()
        except UnicodeEncodeError:  # half a surrogate pair
            raise Mc5Error(422, "bad characters") from None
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
        return node

    def _make_room(self) -> OutText | None:
        """Sent entries go first, then other finished ones; waiting ones never. Returns the
        entry that had to go (its event is sent by the caller)."""
        if len(self._out) < TEXTS_MAX:
            return None
        done = [e for e in self._out.values() if e.state != "waiting"]
        if not done:
            raise Mc5Error(429, "too many texts are waiting")
        sent = [e for e in done if e.state == "sent"]
        victim = min(sent or done, key=lambda e: e.seq)
        self._forget_entry(victim)
        return victim

    def _forget_entry(self, e: OutText) -> None:
        self._out.pop(e.id, None)
        if e.client is not None and e.state == "sent":  # the same id never sends it again
            self._gone_sent[e.client] = (e.ref, e.json())
            while len(self._gone_sent) > GONE_SENT_MAX:
                self._gone_sent.popitem(last=False)

    async def _gone(self, e: OutText) -> None:
        """Other open pages drop the row (the state `dismissed` exists in the event only)."""
        await self._emit("mc5:text", {**e.json(), "state": "dismissed"})

    async def dismiss_text(self, text_id: str) -> None:
        entry = self._out.pop(text_id, None)
        if entry is None:
            raise Mc5Error(404, "no such text")
        if not entry.started:
            self._texts.forget(entry.ref)
        await self._gone(entry)
        await self._kick()  # its slot may be free now

    def texts_json(self) -> list[dict[str, Any]]:
        now = self._clock()
        return [
            e.json()
            for e in sorted(self._out.values(), key=lambda e: e.seq)
            if e.state != "sent" or now - e.done_at <= SENT_SHOWN_S
        ]

    # ------------------------------------------------------------ the queue

    async def _kick(self) -> None:
        """Something changed: look at the queue, or leave that to the holder of the lock."""
        if self._tx_lock.locked():
            self._again = True
        else:
            await self._pump(None)

    async def _pump(self, direct: OutText | None) -> None:
        async with self._tx_lock:
            while True:
                self._again = False
                while await self._step(direct):
                    pass
                if not self._again:
                    return

    def _blocker(self) -> str | None:
        node = self._node
        if not self._connected() or not self._available or node is None:
            return "link_lost"
        if node.listen_mode != link.ListenMode.MC5:
            return "not_listening_mc5"
        return None

    async def _step(self, direct: OutText | None) -> bool:
        """One decision; True when something changed (look again)."""
        waiting = [e for e in self._out.values() if e.state == "waiting"]
        active = next((e for e in waiting if e.started), None)
        best = min(
            (e for e in waiting if not e.started), key=lambda e: (-e.priority, e.seq), default=None
        )
        if active is not None:
            if best is not None and best.priority > active.priority:
                await self._set_text(active, "not_confirmed", "no_answer")  # no more repeats
                return True
            return await self._step_active(active, self._mono())
        if best is None:
            return False
        await self._start(best, refuse=best is direct)
        return True

    async def _start(self, e: OutText, *, refuse: bool) -> None:
        why = self._blocker()
        if why is not None:
            if refuse:
                await self._refuse(e, why)
            else:
                await self._set_text(e, "not_sent", why)
            return
        if e.sign:
            self._texts.expect(e.ref)
        e.started, e.first_try, e.link_id = True, self._mono(), self._link_id()
        await self._send_pieces(e, refuse=refuse)

    async def _refuse(self, e: OutText, why: str) -> None:
        """The POST raises and no entry stays. It goes right here, before the queue goes on: no
        state list may show it as `not_sent`, the page would take that for the last word."""
        e.state, e.reason = "not_sent", why
        e.refusal = Mc5Error(
            409,
            "the node is not connected"
            if why == "link_lost"
            else "the node does not listen for MeshCom 5",
        )
        self._out.pop(e.id, None)
        self._texts.forget(e.ref)
        e.client = None  # a list may have shown it as `waiting`: the page keeps its own row
        await self._gone(e)

    async def _step_active(self, e: OutText, now: float) -> bool:
        why = self._blocker()
        if e.link_id != self._link_id():  # the node may have restarted and forgotten the text
            why = "link_lost"
        if why is not None:
            await self._set_text(e, "not_confirmed", why)
            return True
        if now - e.last_try < REPEAT_AFTER_S:
            return False
        if e.tries >= REPEATS or now - e.first_try > REPEAT_LIMIT_S:
            await self._set_text(e, "not_confirmed", "no_answer")
            return True
        e.tries += 1
        await self._send_pieces(e)  # same reference: the node takes it for the same message
        return True

    async def _send_pieces(self, e: OutText, *, refuse: bool = False) -> None:
        """All pieces in a row; the first piece that fails ends the text for good."""
        e.last_try = math.inf  # no repeat while the pieces still go out
        try:
            await self._send_frames(e, refuse=refuse)
        finally:
            if e.state == "waiting" and e.last_try == math.inf:
                # cancelled or failed between two pieces: never left hanging
                e.state, e.reason, e.done_at = "not_confirmed", "link_lost", self._clock()

    async def _send_frames(self, e: OutText, *, refuse: bool) -> None:
        for i, frame in enumerate(e.frames):
            if e.tries > 0 and self._mono() - e.first_try > REPEAT_LIMIT_S:
                await self._set_text(e, "not_confirmed", "no_answer")
                return
            if i > 0 and e.link_id != self._link_id():
                await self._set_text(e, "not_confirmed", "link_lost")
                return
            sent = await self._deliver(frame)
            if self._out.get(e.id) is not e or e.state != "waiting":
                return  # dismissed or answered meanwhile: the rest stays back
            if sent is not True:
                if sent is False and i == 0 and e.tries == 0:  # surely nothing went out
                    if refuse:
                        await self._refuse(e, "link_lost")
                    else:
                        await self._set_text(e, "not_sent", "link_lost")
                else:
                    await self._set_text(e, "not_confirmed", "link_lost")
                return
        e.last_try = self._mono()

    # ------------------------------------------------------------ answers

    def _open_text(self, ref: int) -> OutText | None:
        for e in reversed(list(self._out.values())):
            if e.ref == ref and e.started and e.state in ("waiting", "not_confirmed"):
                return e
        return None

    async def _set_text(self, e: OutText, state: str, reason: str | None = None) -> None:
        e.state, e.reason, e.done_at, e.announced = state, reason, self._clock(), True
        await self._emit("mc5:text", e.json())

    async def _text_sent(self, f: link.Sent) -> None:
        e = self._open_text(f.reference)
        if e is None:
            return
        if f.result != 0:
            await self._text_refused(e, f.result)
            return
        await self._set_text(e, "sent")
        if e.sign and not self._texts.knows(e.ref):  # too late: its signature cannot follow
            await self._unsigned(f.message_id)

    async def _text_error(self, f: link.ErrorFrame) -> None:
        if f.operation != link.Op.SEND_TEXT:
            return
        logger.warning("MeshCom 5 text not sent by the node, reason %d", int(f.reason))
        e = self._open_text(f.reference)
        if e is not None:
            await self._text_refused(e, int(f.reason))

    async def _text_refused(self, e: OutText, reason: int) -> None:
        if e.tries > 0:  # only the repeat is refused: the first try may be on air
            await self._set_text(e, "not_confirmed", reason_text(reason))
            return
        self._texts.forget(e.ref)
        await self._set_text(e, "not_sent", reason_text(reason))

    async def _notice(self, what: str, reason: int) -> None:
        """The node dropped a KEY_TX or PROOF_TX later: the page offers to send it again."""
        await self._emit("mc5:notice", {"what": what, "reason": reason_text(reason)})

    # ------------------------------------------------------------ time

    async def _tick_texts(self) -> None:
        now = self._mono()
        for e in list(self._out.values()):
            if e.state != "waiting" and now - e.born > TEXTS_KEEP_S:
                self._forget_entry(e)
                await self._gone(e)  # open pages drop the row, they do not call it lost
        await self._kick()

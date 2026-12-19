"""Messages, proofs and their stored states of the MeshCom 5 service (docs/mc5-app-api.md).

Received messages and proofs go into the `ProofBook`; every change of what the app shows for a
message is written to `mc5_proof_state` together with the `mc5:proof` event, so a reload or a
restart still knows it. A confirmation or a revocation of a key re-works the stored states of that
callsign by the key number of each row, also for messages the book has long forgotten.
"""

from __future__ import annotations

import logging
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from . import link, proof
from .proof import ProofBook, ProofError, ProofItem
from .proof import State as ProofState
from .service_keys import KeyRecord, KeyStore
from .service_text import Assembler, Message, OwnTexts, ProofBatch, parse_text
from .service_view import proof_json

logger = logging.getLogger(__name__)

SHOWN_MAX = 500
KEYS_MAX = 1000
KEEP_S = 30 * 86_400
SENT_PROOFS_MAX = 16
PROOF_SENDS_MAX = 3  # one proof goes to the node at most so often
PROOF_RETRY_S = 10.0  # a proof that did not reach the node is tried again
PROOF_GIVE_UP_S = 600.0
_BY_NAME = {
    "not_signed": ProofState.NOT_SIGNED,
    "signed_unknown": ProofState.SIGNED_UNKNOWN,
    "confirmed": ProofState.CONFIRMED,
    "wrong_key": ProofState.WRONG_KEY,
}


def reclassify(
    state: str, old: bool, number: bytes, revoked: set[bytes], confirmed: bytes | None
) -> ProofState | None:
    """What a stored row becomes after a key changed (the rule of `ProofBook`); None: unchanged."""
    if state == "not_signed" or not number:
        return None
    if number in revoked or (confirmed is not None and confirmed != number):
        return ProofState.WRONG_KEY
    if old:
        return ProofState.OLD
    return ProofState.CONFIRMED if confirmed == number else ProofState.SIGNED_UNKNOWN


@dataclass(slots=True)
class ProofJob:
    """One proof on its way to the node."""

    items: list[ProofItem]
    since: float
    sends: int = 1  # how often the node took it
    next_at: float = 0.0


class ProofsMixin:
    if TYPE_CHECKING:
        _keys: KeyStore
        book: ProofBook
        _known: dict[tuple[str, bytes], KeyRecord]
        _own: tuple[proof.KeyPair, int] | None
        _node: link.State_ | None
        _clock: Callable[[], float]
        _mono: Callable[[], float]
        _connected: Callable[[], bool]
        _emit: Callable[[str, dict[str, Any]], Awaitable[None]]
        _asm: Assembler
        _texts: OwnTexts
        _batch: ProofBatch

        async def _send(self, frame: bytes) -> bool: ...
        async def _notice(self, what: str, reason: int) -> None: ...
        def _next_ref(self) -> int: ...

    _shown: dict[tuple[str, int], tuple[ProofState, float]]
    _proof_keys: OrderedDict[tuple[str, int], bytes]
    _sent_proofs: OrderedDict[int, ProofJob]  # by reference
    _unsent_proofs: list[ProofJob]

    def _init_proofs(self) -> None:
        self._shown = {}
        self._proof_keys = OrderedDict()
        self._sent_proofs = OrderedDict()
        self._unsent_proofs = []

    async def _publish(self, call: str, msg_id: int, state: ProofState) -> None:
        """Store the new state and tell the browser, one step."""
        row = proof_json(call, msg_id, state, int(self._clock()))
        await self._keys.save_proof(row, self._proof_keys.get((call, row["msg_id"]), b""))
        await self._emit("mc5:proof", row)

    async def proofs(self, since: int) -> list[dict[str, Any]]:
        floor = max(since, int(self._clock()) - KEEP_S)
        rows = await self._keys.proofs(floor)
        for row in rows:
            del row["key_number"]
        return rows

    async def _on_proof(self, f: link.ProofRx) -> None:
        try:
            parsed = proof.parse_proof_body(f.body)
            kept = self.book.add_proof(f.sender, f.body)
        except ProofError:
            return  # junk is dropped without a trace
        if kept:
            for item in parsed.items:
                self._proof_keys[(f.sender, item.msg_id)] = parsed.key_number
            while len(self._proof_keys) > KEYS_MAX:
                self._proof_keys.popitem(last=False)
            await self._refresh_proofs()

    async def on_mesh_message(self, routed: dict[str, Any]) -> None:
        """Subscriber of `ble_notification`: parts, markers, echoes of own texts, EMCOM state."""
        data = routed.get("data")
        if not isinstance(data, dict) or data.get("type") != "msg":
            return
        src, dst, msg, mid = data.get("src"), data.get("dst"), data.get("msg"), data.get("msg_id")
        if not (isinstance(src, str) and isinstance(dst, str) and isinstance(msg, str)):
            return
        try:
            msg_id = int(str(mid), 16)
        except ValueError:
            return
        call = src.upper()
        whole = self._asm.add(call, dst, msg_id, parse_text(msg))
        if whole is None:
            return
        node = self._node
        if node is not None and call == node.callsign.upper():
            echo = self._texts.on_echo(whole)
            if echo is not None:
                await self._signed(echo)
            return
        try:
            self.book.add_message(call, whole.msg_id, whole.priority, whole.dest, whole.text)
        except ProofError:
            return
        key = (call, proof.mask_id(whole.msg_id))
        if key not in self._shown:
            self._shown[key] = (ProofState.NOT_SIGNED, self._clock())
            while len(self._shown) > SHOWN_MAX:
                del self._shown[next(iter(self._shown))]
        await self._refresh_proofs()

    async def _refresh_proofs(self) -> None:
        now = self._clock()
        for key, (state, seen) in list(self._shown.items()):
            if now - seen > proof.WINDOW_SECONDS:
                del self._shown[key]
                continue
            new = self.book.state(*key)
            if new != state:
                self._shown[key] = (new, seen)
                await self._publish(key[0], key[1], new)

    async def _reclassify(self, call: str) -> None:
        """A key of `call` was confirmed or revoked: every stored state of the callsign follows."""
        mine = [r for r in self._known.values() if r.call == call]
        revoked = {proof.key_number(r.public_key) for r in mine if r.revoked}
        confirmed = next(
            (proof.key_number(r.public_key) for r in mine if r.confirmed and not r.revoked), None
        )
        for row in await self._keys.proofs(0, call):
            new = reclassify(row["state"], row["old"], row["key_number"], revoked, confirmed)
            if new is None:
                continue
            shown = proof_json(call, row["msg_id"], new, 0)
            if (shown["state"], shown["old"]) != (row["state"], row["old"]):
                self._proof_keys[(call, row["msg_id"])] = row["key_number"]
                if (call, row["msg_id"]) in self._shown:
                    self._shown[(call, row["msg_id"])] = (new, self._clock())
                await self._publish(call, row["msg_id"], new)

    async def _signed(self, msg: Message) -> None:
        """An own text with its echo complete: it goes into the next proof."""
        try:
            digest = proof.message_hash(msg.call, msg.msg_id, msg.priority, msg.dest, msg.text)
        except ProofError:
            await self._unsigned(msg.msg_id)
            return
        item = ProofItem(proof.mask_id(msg.msg_id), digest)
        if self._batch.add(item, urgent=msg.priority == link.Priority.EMCOM_URGENT):
            await self._flush_proofs()

    async def _flush_proofs(self) -> None:
        items = self._batch.take()
        if items:
            await self._send_proof(ProofJob(items, self._mono()))

    async def _send_proof(self, job: ProofJob) -> None:
        """A proof that did not surely reach the node stays and is tried again: the same proof
        twice does no harm, a message without its signature does."""
        if self._own is None or self._node is None or not self._connected():
            self._keep_proof(job)
            return
        call, now = self._node.callsign, int(self._clock())
        body = proof.build_proof_body(self._own[0], call, now, job.items)
        ref = self._next_ref()
        self._sent_proofs[ref] = job
        while len(self._sent_proofs) > SENT_PROOFS_MAX:
            self._sent_proofs.popitem(last=False)
        if not await self._send(link.build_proof_tx(ref, body)):
            if self._sent_proofs.pop(ref, None) is not None:  # no ERROR took it meanwhile
                self._keep_proof(job)
            return
        if ref in self._sent_proofs:
            await self._mark_own([i.msg_id for i in job.items], ProofState.CONFIRMED)

    def _keep_proof(self, job: ProofJob) -> None:
        logger.warning("MeshCom 5 proof not sent yet")
        job.next_at = self._mono() + PROOF_RETRY_S
        self._unsent_proofs.append(job)

    async def _tick_proofs(self) -> None:
        for msg_id in self._texts.expire():
            await self._unsigned(msg_id)
        if self._batch.due():
            await self._flush_proofs()
        now = self._mono()
        jobs, self._unsent_proofs = self._unsent_proofs, []
        for job in jobs:
            if now < job.next_at:
                self._unsent_proofs.append(job)
            elif now - job.since > PROOF_GIVE_UP_S:
                await self._unsigned(*(i.msg_id for i in job.items))
            else:
                await self._send_proof(job)

    async def _unsigned(self, *msg_ids: int, reason: int = link.Reason.TIMEOUT) -> None:
        """Texts chosen to be signed went out, their signature will not: the user is told."""
        await self._mark_own(list(msg_ids), ProofState.NOT_SIGNED)
        await self._notice("proof", reason)

    async def _mark_own(self, msg_ids: list[int], state: ProofState) -> None:
        """What the own messages show: nobody sends our proof back to us, so it is set here.
        An error in the database costs the stored state only: the page is told all the same, and
        a proof the node has is never sent again for it."""
        if self._own is None or self._node is None:
            return
        call = self._node.callsign.upper()
        number = proof.key_number(self._own[0].public_key)
        for msg_id in map(proof.mask_id, msg_ids):
            self._proof_keys[(call, msg_id)] = number
            try:
                await self._publish(call, msg_id, state)
            except Exception:
                logger.exception("MeshCom 5 proof state not stored")
                await self._emit("mc5:proof", proof_json(call, msg_id, state, int(self._clock())))

    async def _on_proof_error(self, f: link.ErrorFrame) -> None:
        """No gap on the channel for 5 minutes, the node dropped the proof: send it again."""
        if f.operation != link.Op.PROOF_TX:
            return
        job = self._sent_proofs.pop(f.reference, None)
        if job is None:
            return  # an error for a proof we no longer know is no news
        if f.reason == link.Reason.TIMEOUT and job.sends < PROOF_SENDS_MAX:
            job.sends += 1
            await self._send_proof(job)
        else:
            logger.warning("MeshCom 5 proof refused by the node, reason %d", int(f.reason))
            await self._unsigned(*(i.msg_id for i in job.items), reason=int(f.reason))

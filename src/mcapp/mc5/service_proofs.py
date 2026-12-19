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


class ProofsMixin:
    if TYPE_CHECKING:
        _keys: KeyStore
        book: ProofBook
        _known: dict[tuple[str, bytes], KeyRecord]
        _own: tuple[proof.KeyPair, int] | None
        _node: link.State_ | None
        _clock: Callable[[], float]
        _emit: Callable[[str, dict[str, Any]], Awaitable[None]]
        _asm: Assembler
        _texts: OwnTexts
        _batch: ProofBatch

        async def _send(self, frame: bytes) -> bool: ...
        def _next_ref(self) -> int: ...

    _shown: dict[tuple[str, int], tuple[ProofState, float]]
    _proof_keys: OrderedDict[tuple[str, int], bytes]
    # reference -> what the proof covers and how often it was given to the node
    _sent_proofs: OrderedDict[int, tuple[list[ProofItem], int]]

    def _init_proofs(self) -> None:
        self._shown = {}
        self._proof_keys = OrderedDict()
        self._sent_proofs = OrderedDict()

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
            return
        item = ProofItem(proof.mask_id(msg.msg_id), digest)
        if self._batch.add(item, urgent=msg.priority == link.Priority.EMCOM_URGENT):
            await self._flush_proofs()

    async def _flush_proofs(self) -> None:
        await self._send_proof(self._batch.take(), 1)

    async def _send_proof(self, items: list[ProofItem], sends: int) -> None:
        if not items or self._own is None or self._node is None:
            return
        body = proof.build_proof_body(self._own[0], self._node.callsign, int(self._clock()), items)
        ref = self._next_ref()
        self._sent_proofs[ref] = (items, sends)
        while len(self._sent_proofs) > SENT_PROOFS_MAX:
            self._sent_proofs.popitem(last=False)
        if not await self._send(link.build_proof_tx(ref, body)):
            logger.warning("MeshCom 5 proof not sent")
            return
        if sends == 1:
            await self._mark_own(items, ProofState.CONFIRMED)

    async def _mark_own(self, items: list[ProofItem], state: ProofState) -> None:
        """What the own messages show: nobody sends our proof back to us, so it is set here."""
        if self._own is None or self._node is None:
            return
        call = self._node.callsign.upper()
        number = proof.key_number(self._own[0].public_key)
        for item in items:
            self._proof_keys[(call, item.msg_id)] = number
            await self._publish(call, item.msg_id, state)

    async def _on_proof_error(self, f: link.ErrorFrame) -> None:
        """No gap on the channel for 5 minutes, the node dropped the proof: send it again."""
        if f.operation != link.Op.PROOF_TX:
            return
        items, sends = self._sent_proofs.pop(f.reference, ([], 0))
        if f.reason == link.Reason.TIMEOUT and items and sends < PROOF_SENDS_MAX:
            await self._send_proof(items, sends + 1)
        else:
            logger.warning("MeshCom 5 proof refused by the node, reason %d", int(f.reason))
            await self._mark_own(items, ProofState.NOT_SIGNED)

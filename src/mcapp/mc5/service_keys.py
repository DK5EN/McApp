"""Keys of the MeshCom 5 service in the database (tables `mc5_keys`, `mc5_own_key`).

Known keys keep the signed body: the proof book checks the self-signature again after a restart.
The own private key is SecretBox-encrypted like the App Link password and never logged.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from ..secret_box import SecretBox, SecretBoxError
from ..storage.constants import db_read, db_write
from . import link, proof
from .link import Feature
from .proof import KeyPair, ProofBook, ProofError
from .service_view import Mc5Error, key_json

logger = logging.getLogger(__name__)

AAD = "mc5.own_key"
MAX_KEYS_PER_CALL = 4
MAX_KEYS = 500
REVOCATIONS_MAX = 16
KEY_SEND_EVERY_S = 3600.0
KEY_ANSWER_S = 1.5  # a node that refuses a key says so at once
_SPACES = re.compile(r"\s+")


@dataclass(slots=True)
class KeyRecord:
    call: str
    public_key: bytes
    created: int
    revoked: bool
    confirmed: bool
    body: bytes


class KeyStore:
    def __init__(self, storage: Any, secret_box: SecretBox) -> None:
        self._storage = storage
        self._box = secret_box

    async def load_known(self) -> list[KeyRecord]:
        def _run() -> list[KeyRecord]:
            with db_read(self._storage.db_path) as conn:
                rows = conn.execute(
                    "SELECT call, public_key, created, revoked, confirmed, body FROM mc5_keys"
                ).fetchall()
            return [
                KeyRecord(r[0], bytes(r[1]), r[2], bool(r[3]), bool(r[4]), bytes(r[5]))
                for r in rows
            ]

        return await asyncio.to_thread(_run)

    async def save_known(self, rec: KeyRecord) -> None:
        def _run() -> None:
            with db_write(self._storage.db_path) as conn:
                conn.execute(
                    "INSERT INTO mc5_keys (call, public_key, created, revoked, confirmed, body)"
                    " VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(call, public_key) DO UPDATE SET"
                    " revoked = excluded.revoked, confirmed = excluded.confirmed,"
                    " body = excluded.body",
                    (
                        rec.call,
                        rec.public_key,
                        rec.created,
                        int(rec.revoked),
                        int(rec.confirmed),
                        rec.body,
                    ),
                )

        await asyncio.to_thread(_run)

    async def set_confirmed(self, call: str, public_key: bytes | None) -> None:
        """One confirmed key per call; None withdraws the confirmation."""

        def _run() -> None:
            with db_write(self._storage.db_path) as conn:
                conn.execute(
                    "UPDATE mc5_keys SET confirmed = (public_key = ?) WHERE call = ?",
                    (public_key if public_key is not None else b"", call),
                )

        await asyncio.to_thread(_run)

    async def load_own(self) -> tuple[KeyPair, int] | None:
        def _read() -> tuple[str, int] | None:
            with db_read(self._storage.db_path) as conn:
                row = conn.execute(
                    "SELECT private_enc, created FROM mc5_own_key WHERE id = 1"
                ).fetchone()
            return None if row is None else (str(row[0]), int(row[1]))

        row = await asyncio.to_thread(_read)
        if row is None:
            return None
        try:
            seed = bytes.fromhex(await asyncio.to_thread(self._box.decrypt, row[0], AAD))
            return proof.import_private_key(seed), row[1]
        except (SecretBoxError, ValueError):
            logger.warning("MeshCom 5 own key is unreadable")
            return None

    async def save_own(self, pair: KeyPair, created: int) -> None:
        token = await asyncio.to_thread(
            self._box.encrypt, proof.export_private_key(pair).hex(), AAD
        )

        def _run() -> None:
            with db_write(self._storage.db_path) as conn:
                conn.execute(
                    "INSERT INTO mc5_own_key (id, private_enc, public_key, created)"
                    " VALUES (1, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET"
                    " private_enc = excluded.private_enc, public_key = excluded.public_key,"
                    " created = excluded.created",
                    (token, pair.public_key, created),
                )

        await asyncio.to_thread(_run)

    async def save_proof(self, row: dict[str, Any], key_number: bytes) -> None:
        def _run() -> None:
            with db_write(self._storage.db_path) as conn:
                conn.execute(
                    "INSERT INTO mc5_proof_state (call, msg_id, state, old, at, key_number)"
                    " VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(call, msg_id) DO UPDATE SET"
                    " state = excluded.state, old = excluded.old, at = excluded.at,"
                    " key_number = excluded.key_number",
                    (
                        row["call"],
                        row["msg_id"],
                        row["state"],
                        int(row["old"]),
                        row["at"],
                        key_number,
                    ),
                )

        await asyncio.to_thread(_run)

    async def proofs(self, since: int, call: str | None = None) -> list[dict[str, Any]]:
        """Stored states, newest first, at most 1000, with the key number."""

        def _run() -> list[dict[str, Any]]:
            sql = "SELECT call, msg_id, at, state, old, key_number FROM mc5_proof_state"
            sql += " WHERE at >= ?"
            args: list[Any] = [since]
            if call is not None:
                sql += " AND call = ?"
                args.append(call)
            with db_read(self._storage.db_path) as conn:
                rows = conn.execute(sql + " ORDER BY at DESC, msg_id DESC LIMIT 1000", args)
                return [
                    {
                        "call": r[0],
                        "msg_id": r[1],
                        "at": r[2],
                        "state": r[3],
                        "old": bool(r[4]),
                        "key_number": bytes(r[5]),
                    }
                    for r in rows.fetchall()
                ]

        return await asyncio.to_thread(_run)


async def prune_proof_states(storage: Any, before: int) -> int:
    """Nightly job: forget stored proof states older than `before` (unix seconds)."""

    def _run() -> int:
        with db_write(storage.db_path) as conn:
            return conn.execute("DELETE FROM mc5_proof_state WHERE at < ?", (before,)).rowcount

    return await asyncio.to_thread(_run)


class KeysMixin:
    """Known keys, confirmations and the own key of `Mc5Service`."""

    if TYPE_CHECKING:
        _keys: KeyStore
        book: ProofBook
        _known: dict[tuple[str, bytes], KeyRecord]
        _own: tuple[proof.KeyPair, int] | None
        _last_key_send: float | None
        _key_lock: asyncio.Lock
        _key_answer: tuple[int, asyncio.Future[int]] | None
        _key_answer_s: float
        _unrevoked: list[bytes]  # revocations of replaced keys that may not be on air
        _revocations: dict[int, bytes]  # sent ones by reference, for a late ERROR
        _node: link.State_ | None
        _clock: Callable[[], float]
        _emit: Callable[[str, dict[str, Any]], Awaitable[None]]

        async def _deliver(self, frame: bytes) -> bool | None: ...
        async def _refresh_proofs(self) -> None: ...
        async def _reclassify(self, call: str) -> None: ...
        async def _notice(self, what: str, reason: int) -> None: ...
        def _next_ref(self) -> int: ...
        def _require(self, feature: Feature | None = None) -> link.State_: ...

    async def _on_key(self, f: link.KeyRx) -> None:
        call = f.sender
        try:
            body = proof.parse_key_body(f.body)
            rec = self._known.get((call, body.public_key))
            per_call = sum(1 for c, _ in self._known if c == call)
            if rec is None and (per_call >= MAX_KEYS_PER_CALL or len(self._known) >= MAX_KEYS):
                return
            if not self.book.add_key(call, f.body):
                return
        except ProofError:
            return
        if rec is None:
            rec = KeyRecord(call, body.public_key, body.created, body.revoked, False, f.body)
        elif body.revoked and not rec.revoked:
            rec.revoked, rec.body = True, f.body
            if rec.confirmed:
                rec.confirmed = False
                self.book.unconfirm_key(call)
        else:
            return
        self._known[(call, body.public_key)] = rec
        await self._keys.save_known(rec)
        await self._emit("mc5:key", self._known_json(rec))
        await self._refresh_proofs()
        if rec.revoked:
            await self._reclassify(call)

    def _own_json(self) -> dict[str, Any] | None:
        if self._own is None:
            return None
        call = self._node.callsign if self._node is not None else ""
        return key_json(call, self._own[0].public_key, self._own[1], confirmed=True, revoked=False)

    @staticmethod
    def _known_json(rec: KeyRecord) -> dict[str, Any]:
        return key_json(
            rec.call, rec.public_key, rec.created, confirmed=rec.confirmed, revoked=rec.revoked
        )

    def keys(self) -> dict[str, Any]:
        known = sorted(self._known.values(), key=lambda r: (r.call, r.created))
        return {"own": self._own_json(), "known": [self._known_json(r) for r in known]}

    async def own_key(self, *, replace: bool) -> dict[str, Any]:
        """The own key; `replace=True` makes a new one.

        Order: (1) the new pair is stored and becomes the own key. (2) The old key is revoked by
        radio, from the old pair held in memory. If the node refuses that, the old pair comes
        back and the error is raised; a crash in between leaves the new key stored, never a
        key that is revoked on air but still used as own. (3) The new key goes out; if the node
        refuses it or the link is gone, the answer is the normal key plus `"sent": false` and
        the page offers `send_own_key` again, at once. An unknown outcome of the revocation
        counts as sent (it cannot be taken back), but it is kept in memory and goes out again in
        front of the next `send_own_key`, also when the node drops it later.
        One call at a time: a second replace that waited behind the first finds the key already
        new and changes nothing.
        """
        before = self._own
        async with self._key_lock:
            if self._own is not None and replace and self._own is before:
                return await self._replace_key(self._own)
            if self._own is None:
                await self._store_new_key()
            own = self._own_json() or {}
            if replace and before is not None and self._last_key_send is None:
                return {**own, "sent": False}  # the replace just before did not send it
            return own

    async def _replace_key(self, old: tuple[KeyPair, int]) -> dict[str, Any]:
        node = self._require(Feature.EMCOM_PROOF_KEY)
        revoked = proof.build_key_body(old[0], node.callsign, old[1], revoked=True)
        await self._store_new_key()
        try:
            delivered = await self._send_key_body(revoked, stamp=False)
        except Mc5Error:
            await self._restore_key(old)
            raise
        if delivered is False:  # surely not out: nothing changed on air
            await self._restore_key(old)
            raise Mc5Error(409, "the node is not connected")
        self._last_key_send = None  # the revocation is no send of the new key
        if delivered is None:
            self._unrevoked.append(revoked)
        sent = False
        with contextlib.suppress(Mc5Error):
            sent = await self._send_own_key(node.callsign)
        own = self._own_json() or {}
        return own if sent and not self._unrevoked else {**own, "sent": False}

    async def _restore_key(self, old: tuple[KeyPair, int]) -> None:
        self._own = old
        try:
            await self._keys.save_own(*old)
        except Exception:
            logger.warning("MeshCom 5 old own key could not be put back in the database")

    async def _store_new_key(self) -> None:
        pair, created = proof.make_key_pair(), int(self._clock())
        await self._keys.save_own(pair, created)
        self._own = (pair, created)

    async def _send_own_key(self, call: str) -> bool:
        """True when the key went out; unknown counts as not sent (a second frame is harmless)."""
        if self._own is None:
            return False
        body = proof.build_key_body(self._own[0], call, self._own[1])
        return await self._send_key_body(body) is True

    async def _send_key_body(self, body: bytes, *, stamp: bool = True) -> bool | None:
        """KEY_TX, then a short wait: the node answers only when it refuses.

        False: surely not sent; None: unknown; True: taken. `stamp=False` (the revocation) leaves
        the hourly guard alone."""
        ref = self._next_ref()
        answer: asyncio.Future[int] = asyncio.get_running_loop().create_future()
        self._key_answer = (ref, answer)
        if not stamp:
            self._revocations[ref] = body
            while len(self._revocations) > REVOCATIONS_MAX:
                del self._revocations[next(iter(self._revocations))]
        before = self._last_key_send
        sent = await self._deliver(link.build_key_tx(ref, body))
        if sent is not True:
            self._key_answer = None
            return sent
        if stamp:
            self._last_key_send = self._clock()
        try:
            reason = await asyncio.wait_for(asyncio.shield(answer), self._key_answer_s)
        except TimeoutError:
            self._key_answer = None  # a later ERROR is a notice, not an answer
            return True  # the node took it; it may still give up later (`_on_key_error`)
        self._last_key_send = before
        if not stamp:
            self._revocations.pop(ref, None)  # the caller knows
        if reason == link.Reason.TOO_OFTEN:
            raise Mc5Error(429, "the node refused: too many keys in this hour")
        raise Mc5Error(409, f"the node refused the key, reason {reason}")

    async def _on_key_error(self, f: link.ErrorFrame) -> None:
        if f.operation != link.Op.KEY_TX:
            return
        logger.warning("MeshCom 5 key not sent by the node, reason %d", int(f.reason))
        self._last_key_send = None  # it did not go out: the user may try again
        waiting = self._key_answer
        if waiting is not None and waiting[0] == f.reference and not waiting[1].done():
            waiting[1].set_result(int(f.reason))
        else:
            body = self._revocations.pop(f.reference, None)
            if body is not None and body not in self._unrevoked:
                self._unrevoked.append(body)  # the old key is not revoked on air yet
            await self._notice("key", int(f.reason))  # too late for the caller: tell the page

    async def send_own_key(self) -> None:
        node = self._require(Feature.EMCOM_PROOF_KEY)
        async with self._key_lock:
            if self._own is None:
                raise Mc5Error(409, "there is no own key")
            last = self._last_key_send
            if (
                not self._unrevoked
                and last is not None
                and 0 <= self._clock() - last < KEY_SEND_EVERY_S
            ):
                raise Mc5Error(429, "the key was sent less than an hour ago")
            while self._unrevoked:
                body = self._unrevoked[0]
                if await self._send_key_body(body, stamp=False) is not True:
                    raise Mc5Error(409, "the node did not take the key, try again")
                self._unrevoked.remove(body)
            if not await self._send_own_key(node.callsign):
                raise Mc5Error(409, "the node did not take the key, try again")

    async def confirm_key(self, call: str, fingerprint: str) -> dict[str, Any]:
        wanted = _SPACES.sub("", fingerprint).lower()
        rec = next(
            (
                r
                for r in self._known.values()
                if r.call == call and proof.fingerprint(r.public_key).replace(" ", "") == wanted
            ),
            None,
        )
        if rec is None:
            raise Mc5Error(404, "no such key")
        if rec.revoked:
            raise Mc5Error(409, "the key is revoked")
        self.book.confirm_key(call, proof.key_number(rec.public_key))
        for other in self._known.values():
            if other.call == call:
                other.confirmed = other is rec
        await self._keys.set_confirmed(call, rec.public_key)
        for other in self._known.values():
            if other.call == call:
                await self._emit("mc5:key", self._known_json(other))
        await self._refresh_proofs()
        await self._reclassify(call)
        return self._known_json(rec)

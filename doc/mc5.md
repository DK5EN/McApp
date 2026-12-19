# MeshCom 5 in McApp: EMCOM, images, voice and files

**The node is a modem, McApp holds the objects.** The frames between McApp and node are in the firmware repository,
`docs/mc5-app-api.md`; this page is the contract between the parts of McApp. All functions need a node that listens for MeshCom 5.

**Release switch:** MeshCom 5 is on while `src/mcapp/mc5/preview.json` is there. Production tarballs leave it out, so it is off there until
the radio test has passed and `MC5_RADIO_TESTED` in `wiring.py` is set to `True`. When it is off, the routes do not exist (404) and nothing
is sent to the node.

## Parts

| File                                                                    | Content                                                                                          |
| ----------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------ |
| `src/mcapp/mc5/link.py`                                                 | Frames to and from the node. Pure                                                                |
| `src/mcapp/mc5/proof.py`                                                | EMCOM signature. Pure                                                                            |
| `src/mcapp/mc5/transfer.py`                                             | One outgoing and one incoming transfer, seen from the app. Pure, injected clock and `BlockStore` |
| `src/mcapp/mc5/store.py`                                                | `BlockStore` on disk: parts and finished objects under `<data dir>/mc5/`, limits per sender      |
| `src/mcapp/mc5/service.py`                                              | Connects node, transfers, signature, database, events                                            |
| `src/mcapp/mc5/service_send.py`                                         | Own texts: queue, states, repeats, notices                                                       |
| `src/mcapp/mc5/inbox.py`                                                | One ordered, bounded queue and one worker between the BLE notification path and the service      |
| `src/mcapp/mc5/service_proofs.py`, `service_text.py`, `service_keys.py` | Signatures, joining of long texts, keys                                                          |
| `src/mcapp/mc5/raw_text.py`                                             | Text of a radio frame exactly as received, for the signature. Never stored or shown              |
| `src/mcapp/mc5/wiring.py`                                               | Connects service, BLE client, blocklist, events; release switch                                  |
| `src/mcapp/sse_routes/mc5.py`                                           | HTTP routes                                                                                      |

## Interfaces

```python
# transfer.py
class BlockStore(Protocol):
    def open(
        self, key: ObjectKey, meta: ObjectMeta
    ) -> bytes | None: ...  # 32 byte map of the blocks on disk; None = refuse (limits)
    def put(self, key: ObjectKey, index: int, data: bytes) -> None: ...  # durable when it returns
    def finish(
        self, key: ObjectKey
    ) -> (
        int | None
    ): ...  # size and digest checked; id of the object, None = digest wrong, part removed
    def drop(self, key: ObjectKey) -> None: ...


# ObjectKey = (sender call, xid, digest); ObjectMeta = kind, format, size, block length, name
# Effects: Send(frame: bytes) | Progress(direction, xid, peer, state, reason, done, total, meta) | Stored(object id, key, meta)


class Transfers:
    def __init__(
        self,
        store: BlockStore,
        clock: Callable[[], float],
        new_xid: Callable[[], int],
        *,
        is_blocked: Callable[[str], bool] = ...,
    ) -> None: ...
    def start(
        self, dest: str, kind: Kind, fmt: int, name: str, data: bytes
    ) -> tuple[int, list[Effect]]: ...
    def cancel(self, direction: Direction, xid: int) -> list[Effect]: ...
    def on_frame(
        self, frame: NodeFrame
    ) -> list[Effect]: ...  # also STATE and ERROR: block length, resume, mode 4
    def node_lost(self) -> None: ...  # link down: keep everything
    def tick(self) -> list[Effect]: ...  # once per second: transfers the node has forgotten


# store.py
class DiskStore(BlockStore):
    def __init__(
        self,
        root: Path,
        max_objects_per_day: int = 10,
        max_bytes_per_day: int = 250_000,
        max_total: int = 50_000_000,
    ) -> None: ...
    def list(self) -> list[StoredObject]: ...
    def read(self, object_id: int) -> tuple[StoredObject, bytes] | None: ...
    def delete(self, object_id: int) -> bool: ...
    def add_own(
        self, dest: str, meta: ObjectMeta, data: bytes
    ) -> int: ...  # what was sent, for the chat view
```

## HTTP

Reachable wherever McApp is (ADR-0026). Every `POST` needs `Content-Type: application/json`, also without a body (415 otherwise).

| Route                                             | Body / answer                                                                                                                  |
| ------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------ |
| `GET /api/mc5/state`                              | `State`, see below                                                                                                             |
| `POST /api/mc5/listen`                            | `{"mode": 4 or 5}`                                                                                                             |
| `POST /api/mc5/text`                              | `{"dst", "text", "priority": 0..2, "sign": bool, "client"?}` -> `{"ref", "id"}`; the result comes as `mc5:text` with this `id` |
| `DELETE /api/mc5/texts/{id}`                      | removes a text from the list in `State`                                                                                        |
| `POST /api/mc5/transfers`                         | `{"dst", "kind": "image" or "voice" or "file", "format", "name", "data_base64"}` -> `{"xid"}`                                  |
| `DELETE /api/mc5/transfers/{direction}/{xid}`     | direction `out` or `in`                                                                                                        |
| `GET /api/mc5/objects`                            | list of `Object`                                                                                                               |
| `GET /api/mc5/objects/{id}/content`               | the bytes, always `Content-Disposition: attachment`, `nosniff`; an image only after its magic bytes were checked               |
| `DELETE /api/mc5/objects/{id}`                    |                                                                                                                                |
| `GET /api/mc5/proofs?since=<unix>`                | list of `Proof`, newest first, at most 1000, at most 30 days old                                                               |
| `GET /api/mc5/keys`                               | `{"own": Key or null, "known": [Key]}`                                                                                         |
| `POST /api/mc5/keys/own`                          | creates the own key if there is none -> `Key`. `{"replace": true}` revokes the old one and makes a new one                     |
| `POST /api/mc5/keys/own/send`                     | sends the key by radio, at most once per hour (429)                                                                            |
| `POST /api/mc5/keys/{call}/{fingerprint}/confirm` | the user has compared the fingerprint                                                                                          |

Errors: `{"detail": text}`, 404 = no such object, key or transfer, 409 = node does not listen for MeshCom 5, a transfer is running, there is no own key to sign with, or the key to confirm is revoked, 413 too big, 415 no JSON content type, 422 bad field, 429 own key sent less than an hour ago, or 50 texts waiting.

- `replace` needs a node in mode 5 (409 otherwise). Order: the new pair is stored first and becomes the own key, then the old key is revoked by radio (from the old pair held in memory), then the new key goes out. If the node refuses the revocation, the old pair is put back and the route answers 429 (too many) or 409. A crash in between leaves the new key stored, never a key that is revoked on air but still shown as own. When only the new key is refused or the link is gone, it is the own key all the same: the answer is the key with `"sent": false`, and `keys/own/send` works at once (the revocation does not count as the send of the hour; the send of the new key does). An unknown outcome of the revocation counts as sent, but the answer says `"sent": false` and the revocation goes out once more in front of the new key with the next `keys/own/send`; the same when the node drops it later. Several are kept in order, in memory only. One `own_key` or `send_own_key` runs at a time; a second replace that waited finds the key already new and changes nothing. The node takes three `KEY_TX` per hour.
- **Texts:** `waiting` until the node answers. `sent` only after `SENT` (result 0): the own message coming back proves nothing, because the node can replay old own texts after a reconnect. `not_sent` after a refusal (`SENT` with a result or `ERROR`), or when a queued text finds the conditions gone, with the reason. Open and failed texts stay in `State` for 24 h, sent ones for 60 s.
- **One text without an answer at a time.** The node has one collect buffer and remembers its last texts for 60 s only, so a repeat after a newer text could put a message on air twice. A text that finds another one unanswered waits in a queue (state `waiting`, the POST answers `{"ref","id"}` at once, the result comes by event): higher priority first, then age. A text of higher priority in the queue ends the repeats of the lower unanswered one (`not_confirmed`, reason `no_answer`) and goes out at once. A queued text is sent only when its conditions still hold (connected, mode 5), else `not_sent` with `link_lost` or `not_listening_mc5`. With nothing ahead the POST sends directly and answers 409 when surely nothing went out (no entry stays). Up to 50 entries are kept: sent ones go first, then other finished ones, waiting ones never (429 beyond).
- **Pieces.** All pieces of one text go out one after the other under one lock, nothing in between (a second text or a repeat waits). The first piece that fails ends the text for good, there is no restart: `not_confirmed`, reason `link_lost`; when the first piece surely did not go out, it is `not_sent` (a direct POST answers 409). A late `SENT` still makes a `not_confirmed` text `sent`.
- **Repeats.** Without an answer McApp repeats all pieces with the same reference every 5 s, three times, never later than 50 s after the first try, then `not_confirmed` (`no_answer`): the message may be on air or not. A repeat gets the same `SENT` from the node, which is also how a lost `SENT` is fetched. A signed text is signed once, when `SENT` and the echo of every part (kept 120 s) are known; if `SENT` never comes there is no signature. An `ERROR` for a repeat is `not_confirmed`, never `not_sent`: the first try may be on air. A new connection ends the repeats (`link_lost`), also after a drop shorter than a second, because the node may have restarted. Waits run on the monotonic clock.
- **A signature never vanishes silently.** A proof that does not reach the node is tried again every 10 s for 10 minutes. When it cannot go out, or the echo never comes, the own message shows `not_signed` and `mc5:notice` (`proof`) tells the user.
- **`client`:** the page makes an id (1 to 64 printable ASCII characters, else 422). It is kept in the entry and shown in `Text` (`null` without one). The same id again sends nothing and gives the first `{"ref","id"}` (also while the first call still runs; a refused first call refuses the second the same way) and shows the entry again as event. The id of a sent text stays known after its entry went. `mc5:text` with `dismissed` comes when an entry is dismissed, thrown out or finished for more than 24 h (a waiting one never ages), and with `client: null` when the POST that made the entry is refused in the end.
- **Dismiss and eviction:** `DELETE /api/mc5/texts/{id}` and the eviction of an entry send `mc5:text` with the entry and the state `dismissed` (this state exists in the event only, never in `State`), so other open pages drop the row. A queued text that is dismissed never goes out; dismissing one whose pieces are going out stops the rest of its pieces.
- **Link outcome of a frame** (`send_mc5_frame`): `True` sent, `False` surely not sent (not connected, request refused with 400, 401, 403, 404, 405 or 422, connection refused), `None` unknown (time-out, 5xx, broken connection, `success: false` and 409: ble_service answers both also when a write was under way). The client never repeats a frame by itself. Unknown on a text piece is `not_confirmed` (`link_lost`). For a key, a proof, a transfer frame and the query unknown counts as not sent (transfers retry by their own timers; a key frame twice is harmless; a proof is only marked own-confirmed when it surely went out), except the revocation of `replace`, which cannot be taken back and counts as sent.
- **Inbox:** link frames and raw texts of the BLE path go into one ordered, bounded queue (500) with one worker, started and stopped with the service; the notification path only puts bytes in. On overflow the oldest text goes first, a frame only when no text is left, and it is logged once, never with text. An exception in a handler never ends the worker; `stop()` never raises or hangs.
- **Busy node:** when the node refuses a transfer because another one runs, McApp asks again every 10 s for 10 minutes (`waiting`, reason
  `other_transfer_running`).
- **Blocked stations:** their transfers are refused and not shown, their stored objects are hidden, their keys and signatures ignored. An
  EMCOM text passes the spam filter and the blocked texts, not the station blocklist.
- Every received text enters the proof book, not only EMCOM ones; `mc5:proof` comes only when a state changes from `not_signed`. A proof older than 30 minutes is `signed_unknown` with `old: true`.
- A key heard by radio is stored with its signed body (`mc5_keys.body`), so the book can check it again after a restart. At most 4 keys per callsign and 500 in all are kept.
- `mc5_proof_state` keeps the shown state per (call, masked id) with `at` and the key number of the proof. A confirmation or revocation re-works the rows of that callsign by key number; the nightly prune removes rows older than 30 days.
- The key number of a row is that of the last accepted proof for the message.

- `State`: `{"available": bool, "listen": 4, "features": {"prio", "proof", "image", "voice", "file"}, "limits": {"text", "image", "voice", "file"}, "call", "transfers": [Transfer], "texts": [Text]}`
- `Transfer`: `{"direction": "out", "xid", "peer", "kind", "name", "size", "state": "accepted" or "in_progress" or "done" or "refused" or "cancelled" or "failed" or "waiting", "reason": text or null, "done", "total"}`
- `Text`: `{"id", "state": "waiting" or "sent" or "not_sent" or "not_confirmed", "reason": text or null, "dst", "text", "priority", "sign": bool, "client": text or null, "at": unix time}`; the event may also carry the state `dismissed`
- `Object`: `{"id", "direction", "peer", "kind", "format", "name", "size", "received_at", "mime": text or null}`
- `Key`: `{"call", "fingerprint", "created", "confirmed": bool, "revoked": bool}`
- `Proof`: `{"call", "msg_id": number, the message id with bits 10 and 11 cleared, "at": unix time, "state": "not_signed" or "signed_unknown" or "confirmed" or "wrong_key", "old": bool}`

Events: `mc5:state` (State), `mc5:transfer` (Transfer), `mc5:object` (Object), `mc5:proof` (Proof), `mc5:key` (Key), `mc5:text` (Text), `mc5:notice` (`{"what": "key" or "proof", "reason"}`: the node dropped a key or a signature later).

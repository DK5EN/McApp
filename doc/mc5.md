# MeshCom 5 in McApp: EMCOM, images, voice and files

**The node is a modem, McApp holds the objects.** The frames between McApp and node are in the firmware repository,
`docs/mc5-app-api.md`; this page is the contract between the parts of McApp. All functions need a node that listens for MeshCom 5.

## Parts

| File                          | Content                                                                                          |
| ----------------------------- | ------------------------------------------------------------------------------------------------ |
| `src/mcapp/mc5/link.py`       | Frames to and from the node. Pure                                                                |
| `src/mcapp/mc5/proof.py`      | EMCOM signature. Pure                                                                            |
| `src/mcapp/mc5/transfer.py`   | One outgoing and one incoming transfer, seen from the app. Pure, injected clock and `BlockStore` |
| `src/mcapp/mc5/store.py`      | `BlockStore` on disk: parts and finished objects under `<data dir>/mc5/`, limits per sender      |
| `src/mcapp/mc5/service.py`    | Connects node, transfers, signature, database, events                                            |
| `src/mcapp/sse_routes/mc5.py` | HTTP routes                                                                                      |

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
        self, store: BlockStore, clock: Callable[[], float], new_xid: Callable[[], int]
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

## HTTP (LAN guard as for `/api/applink/*`)

| Route                                             | Body / answer                                                                                                    |
| ------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------- |
| `GET /api/mc5/state`                              | `State`, see below                                                                                               |
| `POST /api/mc5/listen`                            | `{"mode": 4 or 5}`                                                                                               |
| `POST /api/mc5/text`                              | `{"dst", "text", "priority": 0..2, "sign": bool}` -> `{"ref"}`                                                   |
| `POST /api/mc5/transfers`                         | `{"dst", "kind": "image" or "voice" or "file", "format", "name", "data_base64"}` -> `{"xid"}`                    |
| `DELETE /api/mc5/transfers/{direction}/{xid}`     | direction `out` or `in`                                                                                          |
| `GET /api/mc5/objects`                            | list of `Object`                                                                                                 |
| `GET /api/mc5/objects/{id}/content`               | the bytes, always `Content-Disposition: attachment`, `nosniff`; an image only after its magic bytes were checked |
| `DELETE /api/mc5/objects/{id}`                    |                                                                                                                  |
| `GET /api/mc5/proofs?since=<unix>`                | list of `Proof`, newest first, at most 1000, at most 30 days old                                                 |
| `GET /api/mc5/keys`                               | `{"own": Key or null, "known": [Key]}`                                                                           |
| `POST /api/mc5/keys/own`                          | creates the own key if there is none -> `Key`. `{"replace": true}` revokes the old one and makes a new one       |
| `POST /api/mc5/keys/own/send`                     | sends the key by radio, at most once per hour (429)                                                              |
| `POST /api/mc5/keys/{call}/{fingerprint}/confirm` | the user has compared the fingerprint                                                                            |

Errors: `{"detail": text}`, 404 = no such object, key or transfer, 409 = node does not listen for MeshCom 5, a transfer is running, there is no own key to sign with, or the key to confirm is revoked, 413 too big, 422 bad field, 429 own key sent less than an hour ago.

- `replace` needs a node in mode 5 (409 otherwise): it sends the revoked old key and then the new one, and that counts as the send of the hour. The node takes three `KEY_TX` per hour. When it refuses one, the route answers 429 (too many) or 409, and the key counts as not sent.
- Every received text enters the proof book, not only EMCOM ones; `mc5:proof` comes only when a state changes from `not_signed`. A proof older than 30 minutes is `signed_unknown` with `old: true`.
- A key heard by radio is stored with its signed body (`mc5_keys.body`), so the book can check it again after a restart. At most 4 keys per callsign and 500 in all are kept.
- `mc5_proof_state` keeps the shown state per (call, masked id) with `at` and the key number of the proof. A confirmation or revocation re-works the rows of that callsign by key number; the nightly prune removes rows older than 30 days.
- The key number of a row is that of the last accepted proof for the message.

- `State`: `{"available": bool, "listen": 4, "features": {"prio", "proof", "image", "voice", "file"}, "limits": {"text", "image", "voice", "file"}, "call", "transfers": [Transfer]}`
- `Transfer`: `{"direction": "out", "xid", "peer", "kind", "name", "size", "state": "accepted" or "in_progress" or "done" or "refused" or "cancelled" or "failed" or "waiting", "reason": text or null, "done", "total"}`
- `Object`: `{"id", "direction", "peer", "kind", "format", "name", "size", "received_at", "mime": text or null}`
- `Key`: `{"call", "fingerprint", "created", "confirmed": bool, "revoked": bool}`
- `Proof`: `{"call", "msg_id": number, the message id with bits 10 and 11 cleared, "at": unix time, "state": "not_signed" or "signed_unknown" or "confirmed" or "wrong_key", "old": bool}`

Events: `mc5:state` (State), `mc5:transfer` (Transfer), `mc5:object` (Object), `mc5:proof` (Proof), `mc5:key` (Key).

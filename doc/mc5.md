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
    def on_frame(self, frame: NodeFrame) -> list[Effect]: ...  # also STATE and ERROR: block length, resume, mode 4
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
| `GET /api/mc5/keys`                               | `{"own": Key or null, "known": [Key]}`                                                                           |
| `POST /api/mc5/keys/own`                          | creates the own key if there is none -> `Key`. `{"replace": true}` revokes the old one and makes a new one       |
| `POST /api/mc5/keys/own/send`                     | sends the key by radio, at most once per hour (429)                                                              |
| `POST /api/mc5/keys/{call}/{fingerprint}/confirm` | the user has compared the fingerprint                                                                            |

Errors: `{"detail": text}`, 409 = node does not listen for MeshCom 5 or a transfer is running, 413 too big, 422 bad field.

- `State`: `{"available": bool, "listen": 4, "features": {"prio", "proof", "image", "voice", "file"}, "limits": {"text", "image", "voice", "file"}, "call", "transfers": [Transfer]}`
- `Transfer`: `{"direction": "out", "xid", "peer", "kind", "name", "size", "state": "accepted" or "in_progress" or "done" or "refused" or "cancelled" or "failed" or "waiting", "reason": text or null, "done", "total"}`
- `Object`: `{"id", "direction", "peer", "kind", "format", "name", "size", "received_at", "mime": text or null}`
- `Key`: `{"call", "fingerprint", "created", "confirmed": bool, "revoked": bool}`
- `Proof`: `{"call", "msg_id": id with bits 10 and 11 cleared, "state": "not_signed" or "signed_unknown" or "confirmed" or "wrong_key", "old": bool}`

Events: `mc5:state` (State), `mc5:transfer` (Transfer), `mc5:object` (Object), `mc5:proof` (Proof), `mc5:key` (Key).

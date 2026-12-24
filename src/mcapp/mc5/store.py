"""`BlockStore` on disk: parts and finished objects under one root (doc/mc5.md).

Layout: `parts/<hash>.part` + `.json` (map of blocks, rewritten after every block),
`objects/<id>.bin` + `.json`, `ledger.json` (admissions of the last 24 h, per sender), `next_id`.
Directories are mode 700, files 600, every file is written under a temporary name and
renamed. File names come from the object id or from a hash of the key, never from the
radio; a sender or a name is only data inside the JSON. A restart (new `DiskStore` on the
same root) continues where the old one stopped.

Limits at `open()` of a new object: per sender and day (`max_objects_per_day`, `max_bytes_per_day`,
counted from a ledger, so cancelling and offering again does not help) and in all (`max_total`:
finished objects of both directions plus parts). Own sent objects (`add_own`) count only to the
total. A part older than 24 h is removed. The clock is injectable; a clock that goes back never
frees a limit.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import link
from .transfer import (
    MAX_BLOCKS,
    BlockStore,
    ObjectKey,
    ObjectMeta,
    StoreError,
    block_count,
    clean_name,
)

DAY = 86_400.0
LEDGER_MAX = 5000
_FULL = 0xFF


@dataclass(frozen=True, slots=True)
class StoredObject:
    id: int
    direction: str  # "in" or "out"
    peer: str
    kind: int
    format: int
    name: str
    size: int
    received_at: float
    mime: str | None


def detect_mime(data: bytes) -> str | None:
    """jpeg, png, webp, avif by their magic bytes; anything else None."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[4:8] == b"ftyp" and data[8:12] in (b"avif", b"avis"):
        return "image/avif"
    return None


def _full_map(total: int) -> bytes:
    out = bytearray(link.HAVE_MAP_BYTES)
    for i in range(total):
        out[i // 8] |= 0x80 >> (i % 8)
    return bytes(out)


def _write_atomic(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise
    tmp.replace(path)
    _sync_dir(path.parent)


def _sync_dir(path: Path) -> None:
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return  # a platform that cannot open a directory: the rename still happened
    try:
        os.fsync(fd)
    except OSError:
        pass  # same: durability of the directory entry is best effort
    finally:
        os.close(fd)


def _read_json(path: Path) -> dict[str, Any] | None:
    """A damaged or foreign file is treated as absent; the caller deletes what it owns."""
    try:
        value = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _key_hash(key: ObjectKey) -> str:
    raw = f"{key[0]}\0{key[1]}\0{key[2].hex()}".encode()
    return hashlib.sha256(raw).hexdigest()[:32]


class DiskStore(BlockStore):
    def __init__(
        self,
        root: Path,
        max_objects_per_day: int = 10,
        max_bytes_per_day: int = 250_000,
        max_total: int = 50_000_000,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._root = Path(root)
        self._parts = self._root / "parts"
        self._objects = self._root / "objects"
        self._max_objects = max_objects_per_day
        self._max_bytes = max_bytes_per_day
        self._max_total = max_total
        self._clock = clock
        for d in (self._root, self._parts, self._objects):
            d.mkdir(mode=0o700, parents=True, exist_ok=True)
            d.chmod(0o700)
        self._index: dict[int, dict[str, Any]] = {}
        self._by_key: dict[ObjectKey, int] = {}
        self._part_meta: dict[ObjectKey, dict[str, Any]] = {}
        self._ledger: list[dict[str, Any]] = []
        self._next_id = 1
        self._load()

    # ------------------------------------------------------------ loading
    def _load(self) -> None:
        for tmp in [
            *self._parts.glob("*.tmp"),
            *self._objects.glob("*.tmp"),
            *self._root.glob("*.tmp"),
        ]:
            tmp.unlink(missing_ok=True)
        for path in sorted(self._objects.glob("*.json")):
            rec = _read_json(path)
            ident = None if rec is None else self._valid_object(path, rec)
            if rec is None or ident is None:
                continue
            self._index[ident] = rec
            self._by_key[(rec["peer"], rec["xid"], bytes.fromhex(rec["digest"]))] = ident
        for path in sorted(self._parts.glob("*.json")):
            self._load_part(path)
        ledger = _read_json(self._root / "ledger.json")
        if ledger is not None and isinstance(ledger.get("items"), list):
            self._ledger = [i for i in ledger["items"] if self._valid_ledger(i)][:LEDGER_MAX]
        counter = self._root / "next_id"
        try:
            stored = int(counter.read_text("ascii").strip())
        except (OSError, ValueError):
            stored = 0
        self._next_id = max([stored, *self._index, 0]) + 1
        self.expire()

    def _valid_object(self, path: Path, rec: dict[str, Any]) -> int | None:
        try:
            ident = int(rec["id"])
            ok = (
                path.name == f"{ident}.json"
                and (self._objects / f"{ident}.bin").is_file()
                and isinstance(rec["peer"], str)
                and isinstance(rec["xid"], int)
                and isinstance(rec["name"], str)
                and len(bytes.fromhex(rec["digest"])) == link.DIGEST_BYTES
                and rec["direction"] in ("in", "out")
                and all(isinstance(rec[k], int) for k in ("kind", "format", "size"))
                and isinstance(rec["received_at"], int | float)
            )
        except (KeyError, ValueError, TypeError):
            return None
        return ident if ok else None

    @staticmethod
    def _valid_ledger(item: object) -> bool:
        return (
            isinstance(item, dict)
            and isinstance(item.get("sender"), str)
            and isinstance(item.get("size"), int)
            and isinstance(item.get("ts"), int | float)
        )

    def _load_part(self, path: Path) -> None:
        rec = _read_json(path) or {}
        try:
            key: ObjectKey = (str(rec["sender"]), int(rec["xid"]), bytes.fromhex(rec["digest"]))
            size, bl = int(rec["size"]), int(rec["block_length"])
            have = bytes.fromhex(rec["have"])
            ok = (
                path.name == _key_hash(key) + ".json"
                and len(have) == link.HAVE_MAP_BYTES
                and size >= 1
                and 1 <= bl <= link.MAX_BLOCK
                and block_count(size, bl) <= MAX_BLOCKS
                and path.with_suffix(".part").stat().st_size == size
            )
        except (KeyError, ValueError, TypeError, OSError):
            ok = False
        if not ok:
            path.unlink(missing_ok=True)
            path.with_suffix(".part").unlink(missing_ok=True)
            return
        self._part_meta[key] = rec

    # ------------------------------------------------------------ limits
    def _live_ledger(self, now: float) -> list[dict[str, Any]]:
        # an entry dated after "now" (clock went back) still counts
        return [i for i in self._ledger if now - i["ts"] < DAY]

    def _total_bytes(self) -> int:
        return sum(r["size"] for r in self._index.values()) + sum(
            r["size"] for r in self._part_meta.values()
        )

    def _admit(self, key: ObjectKey, meta: ObjectMeta) -> bool:
        now = self._clock()
        mine = [i for i in self._live_ledger(now) if i["sender"] == key[0]]
        if len(self._ledger) >= LEDGER_MAX and len(self._live_ledger(now)) >= LEDGER_MAX:
            return False
        if (
            len(mine) >= self._max_objects
            or sum(i["size"] for i in mine) + meta.size > self._max_bytes
        ):
            return False
        if self._total_bytes() + meta.size > self._max_total:
            return False
        self._ledger = [*self._live_ledger(now), {"sender": key[0], "size": meta.size, "ts": now}]
        _write_atomic(self._root / "ledger.json", json.dumps({"items": self._ledger}).encode())
        return True

    def expire(self) -> None:
        """Remove parts older than 24 h. Called at start and at every `open`."""
        now = self._clock()
        for key, rec in list(self._part_meta.items()):
            if now - rec["created"] >= DAY:
                self._remove_part(key)

    # ------------------------------------------------------------ BlockStore
    def _part_paths(self, key: ObjectKey) -> tuple[Path, Path]:
        h = _key_hash(key)
        return self._parts / f"{h}.part", self._parts / f"{h}.json"

    def _remove_part(self, key: ObjectKey) -> None:
        self._part_meta.pop(key, None)
        for p in self._part_paths(key):
            p.unlink(missing_ok=True)

    def _save_part(self, key: ObjectKey) -> None:
        _write_atomic(self._part_paths(key)[1], json.dumps(self._part_meta[key]).encode())

    @staticmethod
    def _meta_ok(meta: ObjectMeta) -> bool:
        return (
            meta.size >= 1
            and 1 <= meta.block_length <= link.MAX_BLOCK
            and block_count(meta.size, meta.block_length) <= MAX_BLOCKS
        )

    def open(self, key: ObjectKey, meta: ObjectMeta) -> bytes | None:
        self.expire()
        if not self._meta_ok(meta) or len(key[2]) != link.DIGEST_BYTES:
            return None
        total = block_count(meta.size, meta.block_length)
        done = self._by_key.get(key)
        if done is not None:
            return _full_map(total) if self._index[done]["size"] == meta.size else None
        part = self._part_meta.get(key)
        if part is not None:
            if part["size"] != meta.size or part["block_length"] != meta.block_length:
                return None
            return bytes.fromhex(part["have"])
        if not self._admit(key, meta):
            return None
        data_path, _ = self._part_paths(key)
        _write_atomic(data_path, bytes(meta.size))
        self._part_meta[key] = {
            "sender": key[0],
            "xid": key[1],
            "digest": key[2].hex(),
            "kind": int(meta.kind),
            "format": int(meta.format),
            "size": meta.size,
            "block_length": meta.block_length,
            "name": clean_name(meta.name),
            "have": bytes(link.HAVE_MAP_BYTES).hex(),
            "created": self._clock(),
        }
        self._save_part(key)
        return bytes(link.HAVE_MAP_BYTES)

    def put(self, key: ObjectKey, index: int, data: bytes) -> None:
        rec = self._part_meta.get(key)
        if rec is None:
            raise StoreError("no open part")
        bl, size = rec["block_length"], rec["size"]
        if not 0 <= index < block_count(size, bl) or len(data) != min(bl, size - index * bl):
            raise StoreError("block does not fit")
        fd = os.open(self._part_paths(key)[0], os.O_WRONLY)
        try:
            os.pwrite(fd, data, index * bl)
            os.fsync(fd)
        finally:
            os.close(fd)
        have = bytearray.fromhex(rec["have"])
        have[index // 8] |= 0x80 >> (index % 8)
        rec["have"] = bytes(have).hex()
        self._save_part(key)

    def finish(self, key: ObjectKey) -> int | None:
        done = self._by_key.get(key)
        if done is not None:
            return done
        rec = self._part_meta.get(key)
        if rec is None:
            return None
        total = block_count(rec["size"], rec["block_length"])
        if bytes.fromhex(rec["have"]) != _full_map(total):
            raise StoreError("blocks missing")
        data = self._part_paths(key)[0].read_bytes()
        if len(data) != rec["size"] or hashlib.sha256(data).digest()[: link.DIGEST_BYTES] != key[2]:
            self._remove_part(key)
            return None
        meta = ObjectMeta(rec["kind"], rec["format"], rec["size"], rec["block_length"], rec["name"])
        ident = self._store_object("in", key, meta, data)
        self._remove_part(key)
        return ident

    def drop(self, key: ObjectKey) -> None:
        self._remove_part(key)

    # ------------------------------------------------------------ objects
    def _store_object(self, direction: str, key: ObjectKey, meta: ObjectMeta, data: bytes) -> int:
        ident = self._next_id
        self._next_id += 1
        _write_atomic(self._root / "next_id", str(ident).encode("ascii"))
        if direction == "out":  # an own object never collides with another by key
            key = (key[0], -ident, key[2])
        mime = detect_mime(data) if meta.kind == link.Kind.IMAGE else None
        rec = {
            "id": ident,
            "direction": direction,
            "peer": key[0],
            "xid": key[1],
            "digest": key[2].hex(),
            "kind": int(meta.kind),
            "format": int(meta.format),
            "name": clean_name(meta.name),
            "size": meta.size,
            "received_at": self._clock(),
            "mime": mime,
        }
        _write_atomic(self._objects / f"{ident}.bin", data)
        _write_atomic(self._objects / f"{ident}.json", json.dumps(rec).encode())
        self._index[ident] = rec
        self._by_key[key] = ident
        return ident

    @staticmethod
    def _obj(rec: dict[str, Any]) -> StoredObject:
        return StoredObject(
            rec["id"], rec["direction"], rec["peer"], rec["kind"], rec["format"], rec["name"],
            rec["size"], rec["received_at"], rec.get("mime"),
        )  # fmt: skip

    def list(self) -> list[StoredObject]:
        return [self._obj(self._index[i]) for i in sorted(self._index)]

    def read(self, object_id: int) -> tuple[StoredObject, bytes] | None:
        rec = self._index.get(object_id)
        if rec is None:
            return None
        try:
            data = (self._objects / f"{int(object_id)}.bin").read_bytes()
        except OSError:
            return None
        if len(data) != rec["size"]:
            return None
        return self._obj(rec), data

    def delete(self, object_id: int) -> bool:
        rec = self._index.pop(object_id, None)
        if rec is None:
            return False
        key = (rec["peer"], rec["xid"], bytes.fromhex(rec["digest"]))
        if self._by_key.get(key) == object_id:
            del self._by_key[key]
        for suffix in (".json", ".bin"):
            (self._objects / f"{int(object_id)}{suffix}").unlink(missing_ok=True)
        return True

    def add_own(self, dest: str, meta: ObjectMeta, data: bytes) -> int:
        """What was sent, for the chat view. Counts to the total only, never refused."""
        if len(data) != meta.size:
            raise ValueError("size does not match the data")
        digest = hashlib.sha256(data).digest()[: link.DIGEST_BYTES]
        return self._store_object("out", (dest, 0, digest), meta, data)

"""`mc5/store.py` on a temporary directory: blocks in any order, restart, limits, expiry, clock
jumps, hostile names and damaged files. Offline, injected clock."""

from __future__ import annotations

import hashlib
import json
import random
import stat
import tempfile
from pathlib import Path

from .mc5 import link
from .mc5.store import DiskStore, detect_mime
from .mc5.transfer import ObjectKey, ObjectMeta, StoreError, block_count

Case = tuple[str, bool]
T0 = 1_800_000_000.0
BL = 100


class Clock:
    def __init__(self, now: float = T0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def make(data: bytes, sender: str = "DK5EN-9", xid: int = 7) -> tuple[ObjectKey, ObjectMeta]:
    key = (sender, xid, hashlib.sha256(data).digest()[:8])
    return key, ObjectMeta(int(link.Kind.FILE), 0, len(data), BL, "n.bin")


def fill(st: DiskStore, key: ObjectKey, meta: ObjectMeta, data: bytes, skip: int = -1) -> None:
    for i in range(block_count(meta.size, meta.block_length)):
        if i != skip:
            st.put(key, i, data[i * BL : (i + 1) * BL])


def blob(n: int, seed: int = 1) -> bytes:
    return random.Random(seed).randbytes(n)  # noqa: S311  # reproducible test data


def _roundtrip() -> list[Case]:
    data = blob(1234)
    key, meta = make(data)
    with tempfile.TemporaryDirectory() as d:
        st = DiskStore(Path(d) / "mc5", clock=Clock())
        have = st.open(key, meta)
        order = list(range(block_count(len(data), BL)))
        random.Random(3).shuffle(order)  # noqa: S311  # reproducible test data
        for i in order + order[:4]:  # shuffled, four blocks twice
            st.put(key, i, data[i * BL : (i + 1) * BL])
        oid = st.finish(key)
        got = st.read(oid) if oid is not None else None
        again = st.finish(key)
        reopen = st.open(key, meta)
        listed = st.list()
        return [
            ("store: new object starts with an empty 32 byte map", have == bytes(32)),
            ("store: shuffled and duplicated blocks finish", oid is not None),
            ("store: read gives the same bytes", got is not None and got[1] == data),
            ("store: object record", got is not None and got[0].peer == "DK5EN-9"),
            ("store: finish twice gives the same id", again == oid),
            (
                "store: open of a finished object gives a full map",
                reopen == b"\xff\xf8" + bytes(30),
            ),
            ("store: list has one entry", len(listed) == 1 and listed[0].id == oid),
            ("store: delete removes it", oid is not None and st.delete(oid) and st.list() == []),
            ("store: delete twice is False", oid is not None and not st.delete(oid)),
            ("store: read of an unknown id is None", st.read(99) is None),
        ]


def _modes_and_names() -> list[Case]:
    data = blob(300)
    out: list[Case] = []
    with tempfile.TemporaryDirectory() as d:
        root = Path(d) / "mc5"
        st = DiskStore(root, clock=Clock())
        names = ["../../x", "", "a/b\\c\x00\n", "\u00e4" * 40, "x" * 200, "/etc/passwd"]
        for n, name in enumerate(names):
            body = data + bytes([n])
            key = ("../../evil/..", 100 + n, hashlib.sha256(body).digest()[:8])
            meta = ObjectMeta(3, 0, len(body), BL, name)
            st.open(key, meta)
            fill(st, key, meta, body)
            st.finish(key)
        key, meta = make(data, "../../x", 1)
        st.open(key, meta)
        fill(st, key, meta, data)
        oid = st.finish(key)
        files = [p for p in root.rglob("*") if p.is_file()]
        dirs = [p for p in root.rglob("*") if p.is_dir()] + [root]
        inside = all(p.resolve().is_relative_to(root.resolve()) for p in files)
        plain = all(p.name.replace(".", "").replace("_", "").isalnum() for p in files)
        out.append(("store: every file stays under the root", inside))
        out.append(("store: file names are ids or hashes, never radio text", plain))
        out.append(
            ("store: files mode 600", all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in files))
        )
        out.append(
            (
                "store: directories mode 700",
                all(stat.S_IMODE(p.stat().st_mode) == 0o700 for p in dirs),
            )
        )
        out.append(("store: no temporary file left", not [p for p in files if p.suffix == ".tmp"]))
        rec = st.read(oid) if oid is not None else None
        out.append(
            (
                "store: a finished object with sender ../../x",
                rec is not None and rec[0].peer == "../../x",
            )
        )
        out.append(("store: six hostile names all stored", len(st.list()) == 7))
        long = st.open(("X", 5, bytes(8)), ObjectMeta(3, 0, 10, BL, "\u00e4" * 40))
        out.append(("store: open accepts a 40 character name", long is not None))
        out.extend(
            (
                f"store: name '{p.name[:6]}' has no slash and at most 40 bytes",
                "/" not in p.name and "\\" not in p.name and len(p.name.encode()) <= 40,
            )
            for p in st.list()
        )
    return out


def _restart() -> list[Case]:
    data = blob(1000, 4)
    key, meta = make(data)
    with tempfile.TemporaryDirectory() as d:
        root = Path(d) / "mc5"
        st = DiskStore(root, clock=Clock())
        st.open(key, meta)
        for i in (0, 2, 9):
            st.put(key, i, data[i * BL : (i + 1) * BL])
        st2 = DiskStore(root, clock=Clock())
        have = st2.open(key, meta)
        bits = [(have[i // 8] >> (7 - i % 8)) & 1 for i in range(10)] if have else []
        fill(st2, key, meta, data)
        oid = st2.finish(key)
        st3 = DiskStore(root, clock=Clock())
        got = st3.read(oid) if oid is not None else None
        st3.delete(oid or 0)
        again = DiskStore(root, clock=Clock())
        k2, m2 = make(blob(50, 9), xid=8)
        again.open(k2, m2)
        fill(again, k2, m2, blob(50, 9))
        oid2 = again.finish(k2)
        return [
            ("store: restart keeps the map of blocks", bits == [1, 0, 1, 0, 0, 0, 0, 0, 0, 1]),
            ("store: finish after the restart", oid is not None),
            ("store: finished object survives a restart", got is not None and got[1] == data),
            (
                "store: an id is not used again after delete and restart",
                oid2 is not None and oid is not None and oid2 > oid,
            ),
        ]


def _digest_and_errors() -> list[Case]:
    data = blob(250, 5)
    key, meta = make(data)
    bad_key = (key[0], key[1], bytes(8))
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        st = DiskStore(root, clock=Clock())
        st.open(bad_key, meta)
        fill(st, bad_key, meta, data)
        res = st.finish(bad_key)
        parts_left = list((root / "parts").iterdir())

        def raises(f: object, *a: object) -> bool:
            try:
                f(*a)  # type: ignore[operator]  # any callable
            except StoreError:
                return True
            return False

        st.open(key, meta)
        return [
            (
                "store: wrong digest gives None and removes the part",
                res is None and parts_left == [],
            ),
            (
                "store: put without open is a StoreError",
                raises(st.put, ("Q", 1, bytes(8)), 0, b"x"),
            ),
            ("store: put with a bad index is a StoreError", raises(st.put, key, 3, b"x" * 100)),
            ("store: put with a wrong length is a StoreError", raises(st.put, key, 0, b"x" * 99)),
            ("store: finish with missing blocks is a StoreError", raises(st.finish, key)),
            ("store: finish of an unknown key is None", st.finish(("Z", 9, bytes(8))) is None),
            (
                "store: open with size 0 refused",
                st.open(("A", 1, bytes(8)), ObjectMeta(3, 0, 0, 10, "")) is None,
            ),
            (
                "store: open with block length 0 refused",
                st.open(("A", 1, bytes(8)), ObjectMeta(3, 0, 5, 0, "")) is None,
            ),
            (
                "store: open with more than 255 blocks refused",
                st.open(("A", 1, bytes(8)), ObjectMeta(3, 0, 20000, 50, "")) is None,
            ),
            (
                "store: open with another size for the same key refused",
                st.open(key, ObjectMeta(3, 0, 251, BL, "")) is None,
            ),
        ]


def _limits() -> list[Case]:
    clk = Clock()
    out: list[Case] = []
    with tempfile.TemporaryDirectory() as d:
        st = DiskStore(Path(d), 3, 1000, 2500, clock=clk)
        metas = [ObjectMeta(3, 0, 200, BL, "")] * 6
        opened = [st.open(("DL1ABC", i, bytes([i]) * 8), metas[i]) for i in range(5)]
        out.append(
            (
                "store: 3 objects per sender and day, the fourth refused",
                [o is not None for o in opened] == [True, True, True, False, False],
            )
        )
        out.append(
            (
                "store: another sender is not affected",
                st.open(("DL2XYZ", 1, bytes(8)), metas[0]) is not None,
            )
        )
        for i in range(3):
            st.drop(("DL1ABC", i, bytes([i]) * 8))
        out.append(
            (
                "store: dropping and offering again does not refund",
                st.open(("DL1ABC", 20, bytes(8)), metas[0]) is None,
            )
        )
        clk.now += 86_401
        out.append(
            (
                "store: a day later the sender may send again",
                st.open(("DL1ABC", 21, bytes(8)), metas[0]) is not None,
            )
        )
    with tempfile.TemporaryDirectory() as d:
        st = DiskStore(Path(d), 100, 1000, 100_000, clock=Clock())
        a = st.open(("A", 1, bytes(8)), ObjectMeta(3, 0, 600, BL, ""))
        b = st.open(("A", 2, bytes(8)), ObjectMeta(3, 0, 401, BL, ""))
        c = st.open(("A", 3, bytes(8)), ObjectMeta(3, 0, 400, BL, ""))
        out.append(
            (
                "store: bytes per day: 600 + 401 refused, 600 + 400 allowed",
                a is not None and b is None and c is not None,
            )
        )
    with tempfile.TemporaryDirectory() as d:
        st = DiskStore(Path(d), 100, 100_000, 1000, clock=Clock())
        a = st.open(("A", 1, bytes(8)), ObjectMeta(3, 0, 600, BL, ""))
        b = st.open(("B", 1, bytes(8)), ObjectMeta(3, 0, 401, BL, ""))
        c = st.open(("C", 1, bytes(8)), ObjectMeta(3, 0, 400, BL, ""))
        out.append(
            ("store: total limit counts all senders", a is not None and b is None and c is not None)
        )
    with tempfile.TemporaryDirectory() as d:
        st = DiskStore(Path(d), 1, 300, 1000, clock=Clock())
        own = [st.add_own("DL9ZZZ", ObjectMeta(3, 0, 100, BL, "o"), bytes(100)) for _ in range(5)]
        got = st.open(("A", 1, bytes(8)), ObjectMeta(3, 0, 300, BL, ""))
        over = st.add_own("DL9ZZZ", ObjectMeta(3, 0, 600, BL, "o"), bytes(600))
        blocked = st.open(("B", 1, bytes(8)), ObjectMeta(3, 0, 100, BL, ""))
        out.append(
            (
                "store: own objects do not use the day limit of a sender",
                len(set(own)) == 5 and got is not None,
            )
        )
        out.append(("store: own objects count to the total", over > 0 and blocked is None))
        out.append(("store: own object with a wrong size is a ValueError", _raises_value(st)))
    return out


def _raises_value(st: DiskStore) -> bool:
    try:
        st.add_own("X", ObjectMeta(3, 0, 5, BL, ""), b"abc")
    except ValueError:
        return True
    return False


def _expiry_and_clock() -> list[Case]:
    clk = Clock()
    data = blob(300, 6)
    key, meta = make(data)
    out: list[Case] = []
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        st = DiskStore(root, 2, 100_000, 10_000, clock=clk)
        st.open(key, meta)
        st.put(key, 0, data[:BL])
        clk.now = T0 - 100_000  # the clock jumps back by more than a day
        back = st.open(key, meta)
        out.append(
            ("store: a clock that goes back keeps the part", back is not None and back[0] == 0x80)
        )
        for x in (11, 12, 13):
            st.open(("A", x, bytes(8)), ObjectMeta(3, 0, 10, BL, ""))
        out.append(
            (
                "store: a clock that goes back does not free the day limit",
                st.open(("A", 14, bytes(8)), ObjectMeta(3, 0, 10, BL, "")) is None,
            )
        )
        clk.now = T0 + 23 * 3600
        st.expire()
        out.append(
            (
                "store: a part younger than 24 h stays",
                (root / "parts").glob("*.part") is not None
                and len(list((root / "parts").glob("*.part"))) >= 1,
            )
        )
        clk.now = T0 + 86_400 + 5
        st.expire()
        left = [p for p in (root / "parts").iterdir() if p.name.endswith((".part", ".json"))]
        # parts opened at the back-dated clock (T0 - 100000) are older still: all removed
        out.append(("store: parts older than 24 h are removed", left == []))
        clk.now = T0 + 10 * 365 * 86_400  # a jump of ten years: no exception, nothing stored left
        st.expire()
        out.append(("store: a jump of years raises nothing", st.list() == []))
    return out


def _damaged_files() -> list[Case]:
    data = blob(250, 7)
    key, meta = make(data)
    with tempfile.TemporaryDirectory() as d:
        root = Path(d) / "mc5"
        st = DiskStore(root, clock=Clock())
        st.open(key, meta)
        fill(st, key, meta, data)
        oid = st.finish(key)
        k2, m2 = make(blob(250, 8), xid=9)
        st.open(k2, m2)
        st.put(k2, 0, blob(250, 8)[:BL])
        (root / "objects" / "99.json").write_text("{not json")
        (root / "objects" / "98.json").write_text(json.dumps({"id": 98}))
        (root / "objects" / "x.json").write_text("[]")
        (root / "ledger.json").write_text("garbage")
        (root / "next_id").write_text("zzz")
        (root / "objects" / "5.json.tmp").write_text("x")
        for p in (root / "parts").glob("*.part"):
            p.write_bytes(b"short")  # size no longer matches
        st2 = DiskStore(root, clock=Clock())
        got = st2.read(oid) if oid is not None else None
        (root / "objects" / f"{oid}.bin").write_bytes(b"cut")
        st3 = DiskStore(root, clock=Clock())
        return [
            (
                "store: damaged JSON and a short part are ignored at start",
                got is not None and got[1] == data,
            ),
            ("store: the part with a wrong size is dropped", st2.open(k2, m2) == bytes(32)),
            (
                "store: a leftover .tmp file is removed",
                not (root / "objects" / "5.json.tmp").exists(),
            ),
            ("store: an object whose file changed is not read", st3.read(oid or 0) is None),
            (
                "store: files of an object with a wrong size are not listed as ok",
                all(st3.read(o.id) is None for o in st3.list()),
            ),
        ]


def _mime() -> list[Case]:
    avif = b"\x00\x00\x00\x1cftypavif\x00\x00\x00\x00avifmif1"
    webp = b"RIFF\x24\x00\x00\x00WEBPVP8 "
    cases = [
        (b"\xff\xd8\xff\xe0abc", "image/jpeg"),
        (b"\x89PNG\r\n\x1a\nrest", "image/png"),
        (webp, "image/webp"),
        (avif, "image/avif"),
        (b"GIF89a", None),
        (b"<svg onload=x>", None),
        (b"RIFF\x00\x00\x00\x00WAVE", None),
        (b"", None),
        (b"\xff\xd8", None),
    ]
    out: list[Case] = [
        (f"store: mime of {data[:8]!r}", detect_mime(data) == want) for data, want in cases
    ]
    with tempfile.TemporaryDirectory() as d:
        st = DiskStore(Path(d), clock=Clock())
        png = b"\x89PNG\r\n\x1a\n" + bytes(40)
        key, _ = make(png)
        img = ObjectMeta(int(link.Kind.IMAGE), 4, len(png), BL, "p.png")
        st.open(key, img)
        st.put(key, 0, png)
        oid = st.finish(key)
        k2, _ = make(png, xid=8)
        fil = ObjectMeta(int(link.Kind.FILE), 0, len(png), BL, "p.png")
        st.open(k2, fil)
        st.put(k2, 0, png)
        oid2 = st.finish(k2)
        own = st.add_own("DL1ABC", img, png)
        objs = {o.id: o for o in st.list()}
        out.append(
            (
                "store: an image object carries its mime",
                oid is not None and objs[oid].mime == "image/png",
            )
        )
        out.append(
            (
                "store: a file with image bytes has no mime",
                oid2 is not None and objs[oid2].mime is None,
            )
        )
        out.append(
            (
                "store: an own image has a mime and direction out",
                objs[own].mime == "image/png" and objs[own].direction == "out",
            )
        )
    return out


def _fuzz() -> list[Case]:
    rng = random.Random(11)  # noqa: S311  # reproducible test data
    with tempfile.TemporaryDirectory() as d:
        root = Path(d) / "mc5"
        st = DiskStore(root, 50, 10_000_000, 10_000_000, clock=Clock())
        bad = 0
        for _ in range(400):
            key = (
                rng.choice(["A", "../x", "", "\u00e4"]),
                rng.randrange(0, 70000),
                rng.randbytes(8),
            )
            meta = ObjectMeta(
                rng.randrange(0, 5),
                rng.randrange(0, 300),
                rng.randrange(-5, 3000),
                rng.randrange(-5, 300),
                rng.choice(["a", "../b", ""]),
            )
            try:
                st.open(key, meta)
                st.put(key, rng.randrange(-2, 300), rng.randbytes(rng.randrange(0, 200)))
                st.finish(key)
            except StoreError:
                pass
            except OSError:
                bad += 1
        count = sum(1 for _ in root.rglob("*"))
        return [
            (
                "store: random calls raise only StoreError",
                bad == 0 and count > 0 and root.is_dir(),
            )
        ]


def run_mc5_store_tests() -> bool:
    """Run the store suite; return True iff every case passed."""
    results: list[Case] = []
    for part in (
        _roundtrip, _modes_and_names, _restart, _digest_and_errors, _limits,
        _expiry_and_clock, _damaged_files, _mime, _fuzz,
    ):  # fmt: skip
        results.extend(part())
    for label, passed in results:
        if not passed:
            print(f"    FAIL | {label}")
    ok = all(p for _, p in results)
    print(f"mc5_store: {'PASS' if ok else 'FAIL'} ({len(results)} cases)")
    return ok

"""Raw text of `@:` frames for the MeshCom 5 service, part counters, notices, release switch.

Run via scripts/run_startup_tests.py (`run_mc5_raw_text_tests`).
"""

from __future__ import annotations

import base64
import itertools
import json
import logging
import re
import struct
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any, ClassVar

from .ble_client_remote import BLEClientRemote
from .ble_protocol import calc_fcs, decode_binary_message, dispatcher
from .mc5 import proof, wiring
from .mc5.inbox import Mc5Inbox
from .mc5.raw_text import raw_text_message
from .mc5.service import Mc5Service
from .mc5.service_text import Assembler, Message, parse_text
from .mc5_service_fake import PEER, T0, Cases, Env, _nf, msg_dict, oracle_hash

_ROOT = Path(__file__).resolve().parents[2]
_BASE_ID = 0x0A000000


def _frame(src: str, dst: str, text: str | bytes, msg_id: int, via: str = "") -> bytes:
    """A live `@:` notification as the node sends it, correct FCS."""
    raw = text if isinstance(text, bytes) else text.encode()
    body = f"{src}{via}>{dst}:".encode() + raw
    head = b"@" + struct.pack("<BIB", 0x3A, msg_id, 3) + body

    def footer(fcs: int) -> bytes:
        return (
            struct.pack("<BBBHBBBB", 0, 43, 3, fcs, 44, 43, 0, 0)
            + struct.pack(">I", 1_800_000_000)
            + b"\x00"
        )

    fcs = calc_fcs((head + footer(0))[1:-11])
    return head + footer(fcs)


def _note(frame: bytes) -> dict[str, Any]:
    return {"format": "binary", "raw_base64": base64.b64encode(frame).decode()}


class _Router:
    def __init__(self) -> None:
        self.published: list[dict[str, Any]] = []

    async def publish(self, _src: str, _kind: str, payload: dict[str, Any]) -> None:
        self.published.append(payload)


def _client(router: Any) -> BLEClientRemote:
    client = BLEClientRemote(remote_url="http://127.0.0.1:1", message_router=router)
    client._arm_ble_register_reconciler = lambda **_kw: None  # type: ignore[method-assign]  # test stub
    return client


class _Spy(Mc5Service):
    """Records what the service sibling's `_notice` and the echo matcher will receive."""

    notices: list[tuple[str, int]]
    own: list[Message]

    async def _notice(self, what: str, reason: int) -> None:
        self.notices.append((what, reason))


async def _open_spy(tmp: Path, name: str) -> tuple[Env, _Spy]:
    env = await Env(tmp, name).open()
    old = env.svc
    spy = _Spy.__new__(_Spy)
    spy.__dict__.update(old.__dict__)
    spy.notices, spy.own = [], []
    real_echo = spy._texts.on_echo

    def record(message: Message) -> Message | None:
        spy.own.append(message)
        return real_echo(message)

    spy._texts.on_echo = record  # type: ignore[method-assign]  # test spy
    env.svc = spy
    return env, spy


def _compare_cases() -> Cases:
    out: Cases = []
    texts = ["Hello", "[EMCOM] (1/2) Grüße", "ä ö ü ß", "x{123", "(2/3) 😀 ok", "[EMCOM!] Test{087"]
    same = True
    for i, text in enumerate(texts):
        frame = _frame("DL1ABC-5", "9999" if i % 2 else "DK5EN-1", text, _BASE_ID + i, ",DB0XYZ-12")
        old = dispatcher(decode_binary_message(frame) or {}, "DK5EN-1")
        new = raw_text_message(frame)
        same = same and old is not None and new is not None
        if old is None or new is None:
            continue
        same = same and all(old[k] == new[k] for k in ("type", "src", "dst", "msg", "msg_id"))
    out.append(("raw message equals today's transform for src, dst, msg, msg_id", same))
    spaced = _frame("DL1ABC-5", "9999", "[EMCOM] (1/2) abc ", _BASE_ID, "")
    got = raw_text_message(spaced)
    old2 = dispatcher(decode_binary_message(spaced) or {}, "")
    out.append(
        (
            "raw text keeps the space at the end of a part that the cleaned text loses",
            got is not None
            and got["msg"].endswith("abc ")
            and old2 is not None
            and old2["msg"].endswith("abc"),
        )
    )
    tab = raw_text_message(_frame("A1B", "9999", "a\tb\u200bc", _BASE_ID))
    out.append(
        ("control and zero-width characters stay", tab is not None and tab["msg"] == "a\tb\u200bc")
    )
    bad: list[bytes] = [
        b"",
        b"@",
        b"@:" + bytes(30),
        _frame("A1B", "9999", b"caf\xe9", _BASE_ID),  # CP1252, not UTF-8
        b"@A" + bytes(30),
        _frame("A1B", "100001", "xxxxxxxx:T#1", _BASE_ID),  # telemetry over text
        _frame("A1B", "9999", "x", _BASE_ID)[:20],
    ]
    out.append(
        (
            "anything else is None, never raises",
            not [b for b in bad if raw_text_message(b) is not None],
        )
    )
    return out


async def _long_signed_case(tmp: Path) -> Cases:
    """Two parts cut at a space, as BLE frames through the client into a real service."""
    env = await Env(tmp, "raw.db").open()
    env.node.part_len = 100
    await env.online()
    await env.svc.own_key(replace=False)
    client = _client(None)
    svc = env.svc

    async def on_text(message: dict[str, Any]) -> None:
        await svc.on_mesh_message({"data": message})

    client.mc5_text_handler = on_text
    text = "a" * 99 + " " + "b" * 50  # part 1 ends in a space
    await svc.send_text(PEER if False else "9999", text, 1, sign=True)
    await _pump_frames(env, client)
    env.advance(61)
    await svc.tick()
    frames = env.node.ops(8)
    sent = env.node.texts[0]
    items = proof.parse_proof_body(frames[0][5:]).items if frames else []
    want = oracle_hash("DK5EN-1", sent["id"], 1, "9999", text)
    return [
        (
            "signed text cut at a space: hash over the raw text, through real BLE frames",
            len(items) == 1 and items[0].message_hash == want,
        )
    ]


async def _pump_frames(env: Env, client: BLEClientRemote) -> None:
    """Like `Node.pump`, but an echo goes out as a BLE frame through the client."""
    node = env.node
    while node._cursor < len(node.sent):
        frame = node.sent[node._cursor]
        node._cursor += 1
        for item in node.react(frame):
            if isinstance(item, dict):
                raw = _frame(item["src"], item["dst"], item["msg"], int(item["msg_id"], 16))
                await client._handle_notification(json.dumps(_note(raw)))
            else:
                await env.svc.on_node_bytes(item)


async def _path_cases() -> Cases:
    out: Cases = []
    router = _Router()
    client = _client(router)
    seen: list[dict[str, Any]] = []

    async def boom(message: dict[str, Any]) -> None:
        seen.append(message)
        raise RuntimeError("secret text must not reach the log")

    client.mc5_text_handler = boom
    records: list[logging.LogRecord] = []

    class _Cap(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    cap = _Cap(logging.DEBUG)
    logging.getLogger().addHandler(cap)
    try:
        await client._handle_notification(
            json.dumps(_note(_frame("DL1ABC-5", "9999", "SECRETTEXT-4711 ", _BASE_ID)))
        )
    finally:
        logging.getLogger().removeHandler(cap)
    shown = router.published[0] if router.published else {}
    shared = json.dumps(shown, default=str)
    out.append(
        (
            "a failing handler does not stop the message path; stored text is the cleaned one",
            len(seen) == 1 and shown.get("msg") == "SECRETTEXT-4711",
        )
    )
    out.append(("the raw text is not in the shared dict", "SECRETTEXT-4711 " not in shared))
    out.append(
        (
            "a handler error is logged without its message or text",
            not any("secret text" in r.getMessage() or "4711" in r.getMessage() for r in records),
        )
    )
    # the other formats never reach the text handler
    seen.clear()
    await client._handle_notification(json.dumps({"format": "json", "parsed": {"TYP": "I"}}))
    out.append(("a JSON notification does not reach the text handler", not seen))
    return out


def _counter_cases() -> Cases:
    out: Cases = []

    def whole(ids: list[int], order: tuple[int, ...]) -> list[Message]:
        asm = Assembler(lambda: T0)
        n = len(ids)
        got: list[Message] = []
        for k in order:
            m = asm.add("DL1ABC-5", "9999", ids[k], parse_text(f"({k + 1}/{n}) p{k + 1}"))
            if m is not None:
                got.append(m)
        return got

    two = whole([_BASE_ID + 999, _BASE_ID], (0, 1))
    out.append(("parts at counter 999 and 0 join", [m.text for m in two] == ["p1p2"]))
    out.append(
        ("... and the id is that of the first part", bool(two) and two[0].msg_id == _BASE_ID + 999)
    )
    ok = True
    for order in itertools.permutations(range(3)):
        got = whole([_BASE_ID + 998, _BASE_ID + 999, _BASE_ID], order)
        ok = ok and [m.text for m in got] == ["p1p2p3"]
    out.append(("three parts 998/999/0 join in every order", ok))
    a = whole([_BASE_ID + 5, _BASE_ID + 6], (0, 1))
    out.append(("ordinary consecutive parts still join", [m.text for m in a] == ["p1p2"]))
    return out


def _err(op: int, ref: int, reason: int) -> bytes:
    return _nf(0x8A, struct.pack("<BHB", op, ref, reason))


async def _notice_cases(tmp: Path) -> Cases:
    out: Cases = []
    env, spy = await _open_spy(tmp, "n1.db")
    await env.online()
    await spy.own_key(replace=False)
    await spy.send_text(PEER, "hello", 1, sign=True)
    await env.node.pump(spy)
    spy.book  # noqa: B018 - the service is built
    env.advance(61)
    await spy.tick()
    ref = struct.unpack_from("<H", env.node.ops(8)[-1], 3)[0]
    await spy.on_node_bytes(_err(8, ref, 9))
    out.append(("proof given up with reason 9: one notice", spy.notices == [("proof", 9)]))
    out.append(("... and it is not sent again", len(env.node.ops(8)) == 1))

    env, spy = await _open_spy(tmp, "n2.db")
    await env.online()
    await spy.own_key(replace=False)
    await spy.send_text(PEER, "hello", 1, sign=True)
    await env.node.pump(spy)
    env.advance(61)
    await spy.tick()
    seen_notice: list[int] = []
    for _ in range(3):
        ops = env.node.ops(8)
        ref = struct.unpack_from("<H", ops[-1], 3)[0]
        await spy.on_node_bytes(_err(8, ref, 6))
        seen_notice.append(len(spy.notices))
    out.append(
        (
            "proof refused with reason 6: sent three times, notice only after the last",
            len(env.node.ops(8)) == 3
            and seen_notice == [0, 0, 1]
            and spy.notices == [("proof", 6)],
        )
    )
    return out


async def _own_cases(tmp: Path) -> Cases:
    env, spy = await _open_spy(tmp, "o.db")
    await env.online()
    await spy.on_mesh_message({"data": msg_dict("DK5EN-1", "9999", "mine", _BASE_ID)})
    await spy.on_mesh_message({"data": msg_dict("DL1ABC-5", "9999", "theirs", _BASE_ID + 1)})
    await spy.on_mesh_message({"data": msg_dict("DK5EN-1", "9999", "(1/2) a", _BASE_ID + 5)})
    one = [m.text for m in spy.own]
    await spy.on_mesh_message({"data": msg_dict("DK5EN-1", "9999", "(2/2) b", _BASE_ID + 6)})
    return [
        (
            "a whole own message is handed to the echo matcher once, a foreign one not",
            one == ["mine"],
        ),
        ("a long own text once, when complete", [m.text for m in spy.own] == ["mine", "ab"]),
    ]


class _FakeService:
    """Stands in for Mc5Service in the wiring cases (the real one is covered above)."""

    made: ClassVar[list[dict[str, Any]]] = []

    def __init__(self, **kw: Any) -> None:
        self.kw = kw
        _FakeService.made.append(kw)
        self.on_mesh_message_calls: list[Any] = []
        self.frames: list[bytes] = []
        self.inbox = Mc5Inbox(self.on_node_bytes, self._text)

    async def start(self) -> None:
        await self.inbox.start()

    async def _text(self, message: dict[str, Any]) -> None:
        await self.on_mesh_message({"data": message})

    async def on_node_bytes(self, b: bytes) -> None:
        self.frames.append(b)

    async def on_mesh_message(self, routed: dict[str, Any]) -> None:
        self.on_mesh_message_calls.append(routed)


async def _through_inbox(node: Any, svc: Any) -> Cases:
    await node.mc5_text_handler({"type": "msg"})
    await node.mc5_handler(b"\x4d")
    queued_only = svc.on_mesh_message_calls == [] and svc.frames == []
    await svc.inbox.drain()
    return [
        ("the BLE handlers only queue: nothing ran before the worker", queued_only),
        (
            "text and frame reach the service through the inbox",
            svc.on_mesh_message_calls == [{"data": {"type": "msg"}}] and svc.frames == [b"\x4d"],
        ),
    ]


async def _wiring_cases(tmp: Path) -> Cases:
    out: Cases = []
    names = vars(wiring)
    real_service = names["Mc5Service"]
    names["Mc5Service"] = _FakeService
    saved = (wiring.MC5_RADIO_TESTED, wiring.PREVIEW_FILE)
    try:

        def build() -> dict[str, Any]:
            handler = SimpleNamespace(blocked_callsigns=set())
            router: Any = SimpleNamespace(
                subscribed=[],
                subscribe=lambda *a: router.subscribed.append(a),
                get_protocol=lambda name: handler if name == "commands" else None,
            )
            node = SimpleNamespace(
                frames=[],
                is_connected=True,
                mc5_handler=None,
                mc5_text_handler=None,
            )

            async def send_frame(f: bytes) -> bool:
                node.frames.append(f)
                return True

            node.send_mc5_frame = send_frame
            node.send_command = send_frame
            sse = SimpleNamespace(emit_mc5=send_frame, mc5_service=None)
            cfg = SimpleNamespace(storage=SimpleNamespace(db_path=str(tmp / "w" / "m.db")))
            box = None
            return {
                "cfg": cfg,
                "storage_handler": None,
                "secret_box": box,
                "message_router": router,
                "sse_manager": sse,
                "ble_client": node,
                "_handler": handler,
            }

        async def wire(args: dict[str, Any]) -> Any:
            return await wiring.wire_mc5(**{k: v for k, v in args.items() if k != "_handler"})

        wiring.MC5_RADIO_TESTED = False
        wiring.PREVIEW_FILE = tmp / "absent.json"
        args = build()
        off = await wire(args)
        out.append(
            (
                "no preview.json, not tested: wire_mc5 gives None, nothing wired or sent",
                off is None
                and args["ble_client"].mc5_text_handler is None
                and args["ble_client"].frames == []
                and args["sse_manager"].mc5_service is None,
            )
        )
        wiring.PREVIEW_FILE = tmp / "preview.json"
        wiring.PREVIEW_FILE.write_text("{}")
        args = build()
        _FakeService.made.clear()
        svc = await wire(args)
        node = args["ble_client"]
        out.append(
            ("preview.json present: on", svc is not None and node.mc5_text_handler is not None)
        )
        out.append(("the router subscription is gone", args["message_router"].subscribed == []))
        out += await _through_inbox(node, svc)
        await svc.inbox.stop()
        is_blocked = _FakeService.made[0]["is_blocked"]
        before = is_blocked("NF0JN-12")
        args["_handler"].blocked_callsigns.add("NF0JN")
        out.append(
            (
                "is_blocked follows the live set, bare entry covers SSIDs",
                before is False and is_blocked("NF0JN-12") is True and is_blocked("DK5EN") is False,
            )
        )
        args["message_router"].get_protocol = lambda _n: None
        out.append(("... and tolerates a missing handler", is_blocked("NF0JN") is False))
        wiring.PREVIEW_FILE = tmp / "absent.json"
        wiring.MC5_RADIO_TESTED = True
        args = build()
        out.append(("MC5_RADIO_TESTED on, no file: on", await wire(args) is not None))
    finally:
        names["Mc5Service"] = real_service
        wiring.MC5_RADIO_TESTED, wiring.PREVIEW_FILE = saved
    return out


def _packaging_cases() -> Cases:
    shipped = _ROOT / "src/mcapp/mc5/preview.json"
    release = (_ROOT / "scripts/release.sh").read_text()
    m = re.search(r"\n  else\n(    src_pred=\(.*?\n    \))\n  fi", release, re.DOTALL)
    prod = m.group(1) if m else ""
    dev = re.search(
        r"if \[\[ \"\$include_tests\" == \"true\" \]\]; then\n(.*?)\n  else", release, re.DOTALL
    )
    named = re.findall(r"-name '([^']*\.json)'", prod)
    try:
        valid = isinstance(json.loads(shipped.read_text()), dict)
    except (OSError, ValueError):
        valid = False
    return [
        (
            "preview.json exists next to the module and is a JSON object",
            valid and shipped == wiring.PREVIEW_FILE,
        ),
        (
            "production file list names exactly three json files, never preview.json",
            sorted(named)
            == ["axes_contract.json", "classifier_contract.json", "group_labels_icssw.json"]
            and "preview.json" not in prod
            and "'*.json'" not in prod,
        ),
        ("development file list takes every json", dev is not None and "'*.json'" in dev.group(1)),
    ]


async def run_mc5_raw_text_tests() -> bool:
    cases: Cases = []
    cases += _compare_cases()
    cases += _counter_cases()
    cases += _packaging_cases()
    cases += await _path_cases()
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        cases += await _long_signed_case(tmp)
        cases += await _notice_cases(tmp)
        cases += await _own_cases(tmp)
        cases += await _wiring_cases(tmp)
    ok = True
    for label, passed in cases:
        print(f"  {'PASS' if passed else 'FAIL'}: {label}")
        ok = ok and passed
    return ok

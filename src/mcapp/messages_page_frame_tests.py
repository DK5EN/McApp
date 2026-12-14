"""Regression suite: `next_before` reaches the `messages_page` response frame.

`MessageRouter._handle_messages_page_command` builds the frame the webapp turns
into `proxy:messages_page`. Storage (`get_messages_page`) returns
`{messages, has_more, next_before}`; the handler pops `messages` into `data` and
spreads the rest. A handler rebuilt from explicit keys would silently drop
`next_before`, and the client could no longer continue past a page of blocklisted
rows (finding P-23). Storage-side behaviour is pinned by
`storage/page_cursor_tests.py`; this suite pins the hop to the wire frame.

Storage is a stub; the frame is captured at the targeted-SSE `send_to` the real
`_send_response` calls. Nothing touches the network or a database.
"""

from __future__ import annotations

from typing import Any

from .main import MessageRouter

_CURSOR = 123
_ROWS = [{"src": "DL1OK-1", "dst": "*", "msg": "hi", "timestamp": 456}]


class _StubStorage:
    def __init__(self, page: dict[str, Any]) -> None:
        self._page = page
        self.calls: list[tuple[Any, ...]] = []

    async def get_messages_page(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(args)
        return dict(self._page)  # the handler pops from what it receives


class _StubSse:
    def __init__(self) -> None:
        self.sent: list[tuple[str, dict[str, Any]]] = []

    async def send_to(self, client_id: str, payload: dict[str, Any], **_kw: Any) -> bool:
        self.sent.append((client_id, payload))
        return True


async def _frame(page: dict[str, Any], params: dict[str, Any]) -> dict[str, Any] | None:
    router = MessageRouter(None)
    router.storage_handler = _StubStorage(page)  # type: ignore[assignment]  # stub
    sse = _StubSse()
    router._protocols["sse"] = sse
    await router._handle_messages_page_command(None, params, "client-1")
    return sse.sent[0][1] if sse.sent else None


def _check(label: str, ok: bool, results: list[tuple[str, bool]], detail: Any = "") -> None:
    if not ok:
        print(f"FAIL: {label}: {detail!r}")
    results.append((label, ok))


async def run_messages_page_frame_tests() -> bool:
    """Run the messages_page frame suite. Returns True iff all pass."""
    results: list[tuple[str, bool]] = []

    page = {"messages": list(_ROWS), "has_more": True, "next_before": _CURSOR}
    frame = await _frame(page, {"dst": "*", "request_id": "r1"})
    _check("frame sent", frame is not None, results)
    frame = frame or {}
    _check("type and msg unchanged", frame.get("type") == "response", results, frame)
    _check("msg is messages_page", frame.get("msg") == "messages_page", results, frame)
    _check("data is the row list", frame.get("data") == _ROWS, results, frame.get("data"))
    _check("has_more forwarded", frame.get("has_more") is True, results, frame)
    _check("next_before forwarded", frame.get("next_before") == _CURSOR, results, frame)
    _check("messages key not leaked", "messages" not in frame, results, frame)
    _check("request_id and dst kept", frame.get("request_id") == "r1" and frame.get("dst") == "*",
           results, frame)  # fmt: skip

    # No rows read: storage omits the key; the frame must not invent one.
    bare = await _frame({"messages": [], "has_more": False}, {"dst": "*"}) or {}
    _check("no cursor key when storage has none", "next_before" not in bare, results, bare)
    _check("empty page still framed", bare.get("data") == [], results, bare)

    for label, ok in results:
        print(f"    {'✅ PASS' if ok else '❌ FAIL'} | {label}")
    all_ok = all(ok for _, ok in results)
    print(f"    messages_page_frame: {'PASS' if all_ok else 'FAIL'}")
    return all_ok

"""Regression suite for push endpoint hygiene (contract v13, P-01).

Runs every `endpoint_vectors` entry of the vendored contract against
`push_endpoint.endpoint_accepted`, then drives the REAL subscribe route over a
temp DB (no network): a refused endpoint answers 422 `push_endpoint_refused`
and stores nothing, and the 21st subscription evicts the oldest `updated_at`.
"""

from __future__ import annotations

import json
import pathlib
import tempfile
from typing import TYPE_CHECKING, Any, cast

from .push_delivery import PushDispatcher
from .push_endpoint import PUSH_ENDPOINT_REFUSED, endpoint_accepted
from .push_tests import (
    _FAKE_VAPID,
    _find_route_endpoint,
    _StubManager,
    _StubMessageRouter,
)
from .sqlite_storage import create_sqlite_storage
from .sse_routes.push import (
    PushFilter,
    PushSubscribeRequest,
    PushSubscriptionInfo,
    PushSubscriptionKeys,
    build_push_router,
)
from .weblite import HTTPException

if TYPE_CHECKING:
    from .sse_handler import SSEManager

_CONTRACT = pathlib.Path(__file__).parent / "contract" / "push_contract.json"
_GOOD = (
    "https://fcm.googleapis.com/fcm/send/abc:APA91b",
    "https://updates.push.services.mozilla.com/wpush/v2/gAAAA",
    "https://web.push.apple.com/QToken",
)
_BAD = (
    "http://127.0.0.1:9/x",
    "https://user:pw@example.com/x",
    "https://10.0.0.5/x",
    "https://box.local/x",
)


def _req(endpoint: str) -> PushSubscribeRequest:
    return PushSubscribeRequest(
        subscription=PushSubscriptionInfo(
            endpoint=endpoint, keys=PushSubscriptionKeys(p256dh="p", auth="a")
        ),
        filter=PushFilter(),
    )


async def run_push_endpoint_tests() -> bool:
    results: list[tuple[str, bool]] = []

    def record(name: str, ok: bool) -> None:
        results.append((name, ok))
        if not ok:
            print(f"  FAIL: {name}")

    contract = json.loads(_CONTRACT.read_text())
    vectors = contract["endpoints"]["subscribe"]["endpoint_vectors"]
    record("corpus is non-empty", len(vectors) > 0)
    for v in vectors:
        record(
            f"vector {v.get('name', v['endpoint'])!r}",
            endpoint_accepted(v["endpoint"]) is v["accepted"],
        )
    for url in _GOOD:
        record(f"accepted {url}", endpoint_accepted(url))
    for url in _BAD:
        record(f"refused {url}", not endpoint_accepted(url))

    with tempfile.TemporaryDirectory() as tmp:
        storage = await create_sqlite_storage(pathlib.Path(tmp) / "push_endpoint.db")
        manager = _StubManager(_StubMessageRouter(storage, "DK5EN-99"))
        dispatcher = PushDispatcher(storage=storage, vapid=_FAKE_VAPID, now=lambda: 0.0)
        router = build_push_router(
            cast("SSEManager", manager), vapid=_FAKE_VAPID, dispatcher=dispatcher
        )
        try:
            subscribe: Any = _find_route_endpoint(router, "/api/push/subscribe")
            for url in _BAD:
                status = detail = None
                try:
                    await subscribe(_req(url))
                except HTTPException as exc:
                    status, detail = exc.status_code, exc.detail
                record(
                    f"route refuses {url} with 422",
                    (status, detail) == (422, PUSH_ENDPOINT_REFUSED),
                )
            record(
                "refused subscribes stored nothing", await storage.list_push_subscriptions() == []
            )

            for i in range(20):
                await subscribe(_req(f"https://push.example.org/ep-{i}"))
            # Make ep-7 (not the first inserted) the oldest `updated_at`.
            for i in range(20):
                stamp = "2000-01-01 00:00:00" if i == 7 else f"2001-01-01 00:00:{i:02d}"
                await storage._mutate(
                    "UPDATE push_subscriptions SET updated_at = ? WHERE endpoint = ?",
                    (stamp, f"https://push.example.org/ep-{i}"),
                )
            await subscribe(_req("https://push.example.org/ep-3"))  # re-POST evicts nothing
            record(
                "re-POST at the cap keeps 20", len(await storage.list_push_subscriptions()) == 20
            )
            await subscribe(_req("https://push.example.org/ep-new"))
            names = {s["endpoint"] for s in await storage.list_push_subscriptions()}
            record("21st subscription keeps the table at 20", len(names) == 20)
            record(
                "21st subscription evicts the oldest updated_at",
                "https://push.example.org/ep-7" not in names,
            )
            record("21st subscription is stored", "https://push.example.org/ep-new" in names)
            record("other rows survive", "https://push.example.org/ep-0" in names)
        finally:
            await dispatcher.stop()
            await storage.close()

    failed = [n for n, ok in results if not ok]
    print(f"push endpoint tests: {len(results) - len(failed)}/{len(results)} passed")
    return not failed

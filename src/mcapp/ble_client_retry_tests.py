"""P-04 / P-29: BLE client retry policy against a fake ble_service (MockTransport)."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx

from .ble_client_remote import BLEClientRemote


class _Fake(BLEClientRemote):
    """Client whose every (re)created httpx client talks to an in-process fake."""

    handler: Any = None

    async def _ensure_client(self) -> None:
        if self._running and (self._client is None or self._client.is_closed):
            self._client = httpx.AsyncClient(
                transport=httpx.MockTransport(self.handler), timeout=httpx.Timeout(self.timeout)
            )


def _client(handler: Any) -> _Fake:
    c = _Fake("http://fake", timeout=5.0)
    c.handler = handler
    c._running = True
    return c


class _ClosingTransport(httpx.AsyncBaseTransport):
    """Like a real pool: aclose() fails every request still running on it."""

    def __init__(self, handler: Any) -> None:
        self.handler = handler
        self.closed = asyncio.Event()

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        work = asyncio.ensure_future(self.handler(request))
        gone = asyncio.ensure_future(self.closed.wait())
        done, _ = await asyncio.wait({work, gone}, return_when=asyncio.FIRST_COMPLETED)
        gone.cancel()
        if work in done:
            response: httpx.Response = work.result()
        return response
        work.cancel()
        raise httpx.ReadError("client closed under a running request", request=request)

    async def aclose(self) -> None:
        self.closed.set()


class _FakeClosing(_Fake):
    async def _ensure_client(self) -> None:
        if self._running and (self._client is None or self._client.is_closed):
            self._client = httpx.AsyncClient(
                transport=_ClosingTransport(self.handler), timeout=httpx.Timeout(self.timeout)
            )


async def _post(c: _Fake, path: str) -> str:
    try:
        await c._request("POST", path, {"message": "x"}, retries=2, retry_delay=0.01)
    except Exception as e:
        return type(e).__name__
    return "ok"


async def _case_non_json_500_then_concurrent_get() -> bool:
    calls: dict[str, int] = {"send": 0, "status": 0}
    send_done = asyncio.Event()

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/ble/send":
            calls["send"] += 1
            send_done.set()
            return httpx.Response(500, text="<html>boom</html>")
        calls["status"] += 1
        await send_done.wait()
        await asyncio.sleep(0.05)
        return httpx.Response(200, json={"ok": True})

    c = _client(handler)
    send = asyncio.create_task(_post(c, "/api/ble/send"))
    status = asyncio.create_task(c._request("GET", "/api/ble/status", retries=2, retry_delay=0.01))
    r_send, r_status = await asyncio.gather(send, status, return_exceptions=True)
    ok = calls["send"] == 1 and r_send == "RuntimeError" and isinstance(r_status, dict)
    print(f"send handler ran {calls['send']}x, send={r_send!r}, status={r_status!r}")
    return ok


async def _case_reset_spares_running_send() -> bool:
    """P-04 (b): a GET-triggered client reset must not close the client under a slow send."""
    calls: dict[str, int] = {"send": 0, "status": 0}
    send_started = asyncio.Event()
    status_retried = asyncio.Event()

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/ble/send":
            calls["send"] += 1
            send_started.set()
            await status_retried.wait()  # the GET has failed, reset and retried by now
            await asyncio.sleep(0.02)
            return httpx.Response(200, json={"success": True})
        calls["status"] += 1
        if calls["status"] == 1:
            await send_started.wait()
            return httpx.Response(500, text="<html>boom</html>")
        status_retried.set()
        return httpx.Response(200, json={"ok": True})

    c = _FakeClosing("http://fake", timeout=5.0)
    c.handler = handler
    c._running = True
    send = asyncio.create_task(_post(c, "/api/ble/send"))
    status = asyncio.create_task(c._request("GET", "/api/ble/status", retries=2, retry_delay=0.01))
    r_send, r_status = await asyncio.gather(send, status, return_exceptions=True)
    print(f"send handler ran {calls['send']}x, send={r_send!r}, status={r_status!r}")
    return calls["send"] == 1 and r_send == "ok" and isinstance(r_status, dict)


async def _case_connect_error_retried() -> bool:
    n = {"c": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        n["c"] += 1
        if n["c"] < 3:
            raise httpx.ConnectError("refused", request=request)
        return httpx.Response(200, json={"success": True})

    r = await _post(_client(handler), "/api/ble/send")
    print(f"connect error: attempts={n['c']} result={r}")
    return r == "ok" and n["c"] == 3


async def _case_read_timeout_not_retried() -> bool:
    n = {"c": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        n["c"] += 1
        raise httpx.ReadTimeout("slow", request=request)

    for path in ("/api/ble/send", "/api/ble/settime", "/api/ble/config/save"):
        n["c"] = 0
        await _post(_client(handler), path)
        if n["c"] != 1:
            print(f"{path}: {n['c']} attempts after read timeout")
            return False
    return True


async def _case_idempotent_still_retried() -> bool:
    n = {"c": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        n["c"] += 1
        return httpx.Response(500, text="nope") if n["c"] < 2 else httpx.Response(200, json={})

    c = _client(handler)
    await c._request("GET", "/api/ble/status", retries=2, retry_delay=0.01)
    return n["c"] == 2


async def _case_409_retried_for_send() -> bool:
    n = {"c": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        n["c"] += 1
        return (
            httpx.Response(409, json={"detail": "busy"})
            if n["c"] < 2
            else httpx.Response(200, json={"success": True})
        )

    return await _post(_client(handler), "/api/ble/send") == "ok" and n["c"] == 2


async def _case_default_timeout_applies() -> bool:
    seen: list[Any] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.extensions.get("timeout"))
        return httpx.Response(200, json={})

    await _client(handler)._request("GET", "/api/ble/status", retries=0)
    print(f"timeout extension: {seen}")
    return bool(seen) and seen[0] is not None and seen[0].get("read") == 5.0


async def run_ble_client_retry_tests() -> bool:
    cases = [
        _case_non_json_500_then_concurrent_get,
        _case_reset_spares_running_send,
        _case_connect_error_retried,
        _case_read_timeout_not_retried,
        _case_idempotent_still_retried,
        _case_409_retried_for_send,
        _case_default_timeout_applies,
    ]
    ok = True
    for case in cases:
        passed = await case()
        print(f"{'PASS' if passed else 'FAIL'} {case.__name__}")
        ok = ok and passed
    return ok

"""mcapp half of the Wave B ensure_connected contract (split from ble_service_tests.py).

`src/mcapp/ble_client_remote.py` (published `ble_status` frames), the mirrored
request model in `src/mcapp/schemas.py` and the forwarding route in
`src/mcapp/sse_routes/deploy.py`, checked against ble_service across the
process boundary. Helpers and the sys.path bootstrap come from ble_service_tests.
"""

from __future__ import annotations

import asyncio
import sys
from typing import Any, cast

from ble_service_tests import (  # sys.path bootstrap + shared fixtures
    _ENSURE_CONNECTED_TEST_MAC,
    McappConnectionState,
    ble_main,
    has_console,
    mcapp_ble_remote,
)
from starlette.exceptions import HTTPException as StarletteHTTPException

from mcapp import schemas as mcapp_schemas
from mcapp.sse_routes import deploy as deploy_routes

# --- mcapp side of Wave B (src/mcapp/ble_client_remote.py, sse_routes/deploy.py) ---


class _FakeRouter:
    """Captures what `BLEClientRemote._publish_status()` publishes."""

    def __init__(self) -> None:
        self.published: list[tuple[str, str, dict[str, Any]]] = []

    async def publish(self, source: str, kind: str, payload: dict[str, Any]) -> None:
        self.published.append((source, kind, payload))


def _make_remote_client(router: _FakeRouter) -> Any:
    return mcapp_ble_remote.BLEClientRemote("http://127.0.0.1:8081", message_router=router)


async def _test_mcapp_ensure_connected_wire_frames(record: Any) -> None:
    """`BLEClientRemote.ensure_connected()`'s published `ble_status` frames.

    The wire rule Wave C depends on: `error_code` is an ADDED field on the
    EXISTING `result: "error"` frame -- never a new `result` value, and never
    present (not even as null) when there is nothing to report. An older
    frontend must keep seeing byte-identical frames.
    """
    expected_keys = {"src_type", "TYP", "command", "result", "msg", "timestamp"}
    expected_keys |= set(mcapp_ble_remote.BLEStatus().transport_fields())  # App Link, additive

    # --- success: no error_code anywhere, state CONNECTED ---
    router = _FakeRouter()
    client = _make_remote_client(router)

    async def _ok_request(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {"success": True, "message": "Connected to AA:BB:CC:DD:EE:FF"}

    client._request = _ok_request
    result = await client.ensure_connected(_ENSURE_CONNECTED_TEST_MAC, 654321)
    frames = [payload for _src, _kind, payload in router.published]
    record(
        "mcapp ensure_connected: a success returns success=True with error_code None",
        result["success"] is True and result["error_code"] is None,
    )
    record(
        "mcapp ensure_connected: no published frame carries an error_code on success -- "
        "every frame is byte-identical in shape to the pre-Wave-B ones",
        bool(frames) and all(set(f) == expected_keys for f in frames),
    )
    record(
        "mcapp ensure_connected: a success leaves the cached state CONNECTED",
        client._status.state is McappConnectionState.CONNECTED,
    )

    # --- failure with an error_code: forwarded verbatim, result stays "error" ---
    router = _FakeRouter()
    client = _make_remote_client(router)

    async def _pin_required_request(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {"success": False, "message": "wrong PIN", "error_code": "pin_required"}

    client._request = _pin_required_request
    result = await client.ensure_connected(_ENSURE_CONNECTED_TEST_MAC)
    error_frames = [p for _s, _k, p in router.published if p["result"] == "error"]
    record(
        "mcapp ensure_connected: ble_service's error_code is forwarded verbatim rather "
        f"than re-derived -- got {result['error_code']!r}",
        result["error_code"] == "pin_required",
    )
    record(
        "mcapp ensure_connected: error_code rides an existing result='error' frame, NOT "
        "a new `result` value (an old frontend keeps its hard-error handling)",
        len(error_frames) == 1
        and error_frames[0]["error_code"] == "pin_required"
        and set(error_frames[0]) == expected_keys | {"error_code"},
    )
    record(
        "mcapp ensure_connected: the results of the frame's other fields are unchanged "
        "(src_type/TYP/command still what the webapp keys off)",
        error_frames[0]["src_type"] == "BLE"
        and error_frames[0]["TYP"] == "blueZ"
        and error_frames[0]["command"] == "connect BLE result",
    )

    # --- 409: mcapp has to synthesize "busy" itself (no JSON body to forward) ---
    router = _FakeRouter()
    client = _make_remote_client(router)
    seen_kwargs: dict[str, Any] = {}

    async def _busy_request(*_args: Any, **kwargs: Any) -> dict[str, Any]:
        seen_kwargs.update(kwargs)
        raise mcapp_ble_remote.BLEServiceError(
            "API error (409): busy", status_code=409, reason="busy"
        )

    client._request = _busy_request
    result = await client.ensure_connected(_ENSURE_CONNECTED_TEST_MAC)
    busy_frames = [p for _s, _k, p in router.published if p["result"] == "error"]
    record(
        "mcapp ensure_connected: a bare 409 becomes error_code=busy, synthesized locally "
        "(a 409 has no JSON body with an error_code to forward)",
        result["error_code"] == mcapp_ble_remote.ERROR_CODE_BUSY
        and len(busy_frames) == 1
        and busy_frames[0]["error_code"] == "busy",
    )
    record(
        "mcapp ensure_connected: the request is issued with retries=0 -- ble_service "
        "answers busy synchronously, so retrying here just re-queues the pile-up the "
        "409 guard exists to prevent",
        seen_kwargs.get("retries") == 0,
    )
    record(
        "mcapp ensure_connected: the request carries the connect budget, not the "
        "client's default per-request timeout",
        seen_kwargs.get("request_timeout") == mcapp_ble_remote.CONNECT_REQUEST_TIMEOUT_S,
    )

    # --- a transport failure has no error_code to forward, and must not invent one ---
    router = _FakeRouter()
    client = _make_remote_client(router)

    async def _boom_request(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        raise RuntimeError("Connection error: timed out")

    client._request = _boom_request
    result = await client.ensure_connected(_ENSURE_CONNECTED_TEST_MAC)
    boom_frames = [p for _s, _k, p in router.published if p["result"] == "error"]
    record(
        "mcapp ensure_connected: a transport failure reports error_code=None and omits "
        "the field from the frame entirely (never null, never a guessed code)",
        result["error_code"] is None and set(boom_frames[0]) == expected_keys,
    )


def _test_mcapp_ensure_connect_request_parity(record: Any) -> None:
    """mcapp's `BleEnsureConnectRequest` and ble_service's
    `EnsureConnectRequest` are mirrored, not shared (separate processes), so
    they must accept and reject exactly the same inputs. A validator that
    drifts turns a clean 400 at the edge into a confusing failure one hop in.
    """
    cases: list[tuple[str, dict[str, Any], bool]] = [
        ("a bare MAC", {"device_address": _ENSURE_CONNECTED_TEST_MAC}, True),
        ("MAC + a valid PIN", {"device_address": _ENSURE_CONNECTED_TEST_MAC, "pin": 123456}, True),
        (
            "MAC + pin=0 (auth disabled)",
            {"device_address": _ENSURE_CONNECTED_TEST_MAC, "pin": 0},
            True,
        ),
        ("MAC + pin=None", {"device_address": _ENSURE_CONNECTED_TEST_MAC, "pin": None}, True),
        ("an empty device_address", {"device_address": ""}, False),
        ("a missing device_address", {"pin": 123456}, False),
        ("a too-short PIN", {"device_address": _ENSURE_CONNECTED_TEST_MAC, "pin": 99999}, False),
        ("a too-long PIN", {"device_address": _ENSURE_CONNECTED_TEST_MAC, "pin": 1000000}, False),
        ("a negative PIN", {"device_address": _ENSURE_CONNECTED_TEST_MAC, "pin": -1}, False),
    ]

    def _accepts(model: Any, payload: dict[str, Any]) -> bool:
        try:
            model(**payload)
        except Exception:
            return False
        return True

    for label, payload, expected in cases:
        service_ok = _accepts(ble_main.EnsureConnectRequest, payload)
        mcapp_ok = _accepts(mcapp_schemas.BleEnsureConnectRequest, payload)
        record(
            f"ensure_connected request validation: {label} is "
            f"{'accepted' if expected else 'rejected'} by BOTH ble_service and mcapp "
            f"-- ble_service={service_ok}, mcapp={mcapp_ok}",
            service_ok is expected and mcapp_ok is expected,
        )


async def _test_mcapp_ensure_connected_forward_route(record: Any) -> None:
    """mcapp's forwarding route (`sse_routes/deploy.py`) is the only path the
    browser has: ble_service's own :8081 is not browser-reachable. It must
    forward both fields, hand the client's dict back unchanged (including
    error_code), and 503 rather than AttributeError when the active BLE client
    has no `ensure_connected` at all (BLE-disabled mode).
    """
    forwarded: list[tuple[str, int | None]] = []

    class _StubBLE:
        async def ensure_connected(self, mac: str, pin: int | None = None) -> dict[str, Any]:
            forwarded.append((mac, pin))
            return {"success": False, "message": "wrong PIN", "error_code": "pin_required"}

    class _NoEnsureBLE:
        pass

    class _StubRouter:
        def __init__(self, ble: Any) -> None:
            self._ble = ble

        def get_protocol(self, name: str) -> Any:
            return self._ble if name == "ble_client" else None

    class _StubManager:
        def __init__(self, ble: Any) -> None:
            self.message_router = _StubRouter(ble)

    def _route(manager: Any) -> Any:
        router = deploy_routes.build_deploy_router(cast(Any, manager))
        for route in router.routes:
            if getattr(route, "path", "") == "/api/ble/ensure_connected":
                return route.endpoint
        return None

    endpoint = _route(_StubManager(_StubBLE()))
    record(
        "mcapp /api/ble/ensure_connected: the forwarding route is actually registered",
        endpoint is not None,
    )
    result = await endpoint(
        mcapp_schemas.BleEnsureConnectRequest(device_address=_ENSURE_CONNECTED_TEST_MAC, pin=654321)
    )
    record(
        "mcapp /api/ble/ensure_connected: forwards BOTH device_address and pin to the "
        f"BLE client -- got {forwarded}",
        forwarded == [(_ENSURE_CONNECTED_TEST_MAC, 654321)],
    )
    record(
        "mcapp /api/ble/ensure_connected: hands the client's dict back unchanged, "
        "error_code included (a failed connect is a 200 with success=False, not an HTTP "
        "error -- Wave C branches on the body)",
        result == {"success": False, "message": "wrong PIN", "error_code": "pin_required"},
    )

    disabled_endpoint = _route(_StubManager(_NoEnsureBLE()))
    # mcapp's route raises mcapp.weblite.HTTPException, a different class from
    # ble_service's copy; both share this Starlette base.
    raised: StarletteHTTPException | None = None
    try:
        await disabled_endpoint(
            mcapp_schemas.BleEnsureConnectRequest(device_address=_ENSURE_CONNECTED_TEST_MAC)
        )
    except StarletteHTTPException as e:
        raised = e
    record(
        "mcapp /api/ble/ensure_connected: a BLE client without ensure_connected() gets a "
        f"clean 503, not an AttributeError -- got {raised.status_code if raised else None}",
        raised is not None and raised.status_code == 503,
    )


async def run_ble_mcapp_wave_b_tests() -> bool:
    results: list[tuple[str, bool]] = []

    def _record(name: str, ok: bool) -> None:
        results.append((name, ok))
        if has_console:
            print(f"{'✅ PASS' if ok else '❌ FAIL'} | {name}")

    _test_mcapp_ensure_connect_request_parity(_record)
    await _test_mcapp_ensure_connected_wire_frames(_record)
    await _test_mcapp_ensure_connected_forward_route(_record)
    passed = sum(1 for _, ok in results if ok)
    if has_console:
        print(f"\n🧪 ble mcapp Wave B Summary: {passed}/{len(results)} tests passed")
    return passed == len(results)


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(run_ble_mcapp_wave_b_tests()) else 1)

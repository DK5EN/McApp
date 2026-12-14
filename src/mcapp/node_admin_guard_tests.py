"""Regression suite for review findings P-13, P-18 and P-27 of the Node Admin service.

  1. P-13: a reply with a wrong tag (anyone on air can forge one) must not open the
     in-flight gate, the post-silence cool-down or the possible-lockout guard; the row
     still DISPLAYS as `bad_tag`.
  2. P-18: the verified UPDATE and the high-water mark are one transaction.
  3. P-27: `set_key` during a cold key load must not leave the old HMAC key cached.

Reuses the harness of `node_admin_service_tests` (real SQLite on a temp DB, fake clock).
"""

from __future__ import annotations

import asyncio
import contextlib
import threading
import traceback
from collections.abc import Awaitable, Callable
from unittest import mock

from . import remote_cmd
from .node_admin_service_tests import (
    PASSWD,
    T0,
    TARGET,
    Record,
    make_env,
    seed_row,
    settle,
)
from .storage import node_admin as storage_node_admin

NEW_PASSWD = "other-secret-1"


async def _busy(coro: Awaitable[object]) -> bool:
    try:
        await coro
    except Exception as exc:
        return type(exc).__name__ == "NodeAdminBusyError"
    return False


async def case_p13_gates(record: Record) -> None:
    async with make_env() as env:
        await env.setup()
        a = await env.send()
        await env.svc.drain()
        await env.time.advance(11_000)  # past the 10 s frame spacing, row still waiting
        await env.reply(a["ctr"], bad=True)
        await settle()
        state = await env.state_of(a["log_id"])
        await env.time.advance(11_000)
        record(
            "p13a. forged reply: row shows bad_tag but the target stays in flight",
            state == "bad_tag" and await _busy(env.send()),
        )
    async with make_env() as env:
        await env.setup()
        a = await env.send()
        await env.svc.drain()
        await env.time.advance(121_000)  # no_reply
        await env.reply(a["ctr"], bad=True)  # late forged reply
        await settle()
        await env.time.advance(20_000)
        st = await env.state()
        record(
            "p13b. forged reply after silence does not lift the cool-down",
            await env.state_of(a["log_id"]) == "bad_tag"
            and st["cooldown_until"] == T0 + 300_000
            and await _busy(env.send()),
        )
    async with make_env() as env:
        await env.setup()
        r1 = await seed_row(env, T0)
        r2 = await seed_row(env, T0 + 100_000)
        await env.time.advance(250_000)
        await env.reply(r1["ctr"], bad=True)
        await settle()
        await env.reply(r2["ctr"], bad=True)
        await settle()
        st = await env.state()
        record(
            "p13c. forged replies to two silent rows do not clear the lockout guard",
            st["possible_lockout_until_ms"] == T0 + 100_000 + 300_000,
        )


async def case_p18_atomic(record: Record) -> None:
    async with make_env() as env:
        await env.setup()
        a = await env.send()
        await env.svc.drain()
        with (
            mock.patch.object(storage_node_admin, "_raise_hwm", side_effect=RuntimeError("x")),
            contextlib.suppress(Exception),
        ):
            await env.reply(a["ctr"])
            await settle()
        state = await env.state_of(a["log_id"])
        hwm = await env.hwm()
        record(
            "p18a. a failing high-water write leaves the row unverified (no half state)",
            state != "verified" and hwm == 0,
        )
        await env.reply(a["ctr"])
        await settle()
        record(
            "p18b. the retried reply then verifies and raises the mark",
            await env.state_of(a["log_id"]) == "verified" and await env.hwm() == a["ctr"],
        )


async def case_p27_key(record: Record) -> None:
    async with make_env() as env:
        await env.setup()
        env.svc._keys.pop(TARGET, None)  # cold cache
        started, release = threading.Event(), threading.Event()
        real = env.box.decrypt
        calls = {"n": 0}

        def slow(token: str, aad: str) -> str:
            calls["n"] += 1
            out = real(token, aad)
            if calls["n"] == 1:
                started.set()
                release.wait(5)
            return out

        env.box.decrypt = slow  # type: ignore[assignment]  # test seam
        task = asyncio.create_task(env.svc._get_key(TARGET))
        for _ in range(200):
            if started.is_set():
                break
            await asyncio.sleep(0.01)
        await env.svc.set_key(TARGET, NEW_PASSWD, None)
        release.set()
        key = await task
        fresh = await env.svc._get_key(TARGET)
        want = remote_cmd.derive_key(NEW_PASSWD)
        record(
            "p27a. set_key during a cold load: the new key is returned and cached",
            key == want and fresh == want and key != remote_cmd.derive_key(PASSWD),
        )


async def run_node_admin_guard_tests() -> bool:
    results: list[tuple[str, bool]] = []

    def record(label: str, ok: bool) -> None:
        results.append((label, ok))
        print(f"{'PASS' if ok else 'FAIL'} | {label}")

    cases: list[Callable[[Record], Awaitable[None]]] = [
        case_p13_gates,
        case_p18_atomic,
        case_p27_key,
    ]
    for case in cases:
        try:
            await asyncio.wait_for(case(record), timeout=60)
        except Exception:
            record(f"{case.__name__} raised", False)
            traceback.print_exc()
    passed = sum(1 for _, ok in results if ok)
    ok_all = passed == len(results)
    print(f"\nNode admin guard: {passed}/{len(results)} passed")
    print(f"node_admin_guard: {'PASS' if ok_all else 'FAIL'}")
    return ok_all


if __name__ == "__main__":
    raise SystemExit(0 if asyncio.run(run_node_admin_guard_tests()) else 1)

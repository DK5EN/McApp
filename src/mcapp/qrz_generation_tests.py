"""Regression suite for P-26: a QRZ login must not outlive a credential change.

`step()` reads the stored credentials, then awaits (decrypt, ledger reads)
before the login request. The operator may save new credentials in that
window; a rejection of the OLD password must not be written over the NEW
credentials as `auth_failed`. Offline: QRZ is the `FakeQrz` transport of
`qrz_tests`, time is a fake clock.
"""

from __future__ import annotations

import asyncio
import sys
from typing import Any

from .qrz_service import MIN_INTERVAL_MS, QrzLookupService
from .qrz_tests import PASSWORD, T0, Env, Record, _session_xml, _with_env


async def _test_change_before_login(env: Env, record: Record) -> None:
    await env.add_heard("DK5EN", T0)
    seen: list[str] = []

    def responder(form: dict[str, str]) -> tuple[int, str, dict[str, str]]:
        seen.append(form.get("password", ""))
        if form.get("password") == "old":
            return 200, _session_xml(key=None, error="Username/password incorrect"), {}
        return env.qrz.default(form)

    env.qrz.responder = responder
    await env.service.set_credentials("DK5EN", "old")

    real = env.storage.count_qrz_lookups_since
    swapped = False

    async def count_and_swap(since: int) -> int:
        # The operator saves new credentials after step() read the old ones
        # and before the login request is sent.
        nonlocal swapped
        if not swapped:
            swapped = True
            await env.service.set_credentials("DK5EN", PASSWORD)
        return await real(since)

    env.storage.count_qrz_lookups_since = count_and_swap  # type: ignore[method-assign,assignment]  # test hook
    await env.service.step()
    env.storage.count_qrz_lookups_since = real  # type: ignore[method-assign]  # restore
    state = await env.storage.get_qrz_state()
    record(
        "G1. a rejection of replaced credentials does not set auth_failed", not state["auth_failed"]
    )
    env.clock.now += MIN_INTERVAL_MS
    await env.service.step()
    state = await env.storage.get_qrz_state()
    record(
        "G2. the next step logs in with the new credentials",
        PASSWORD in seen and not state["auth_failed"] and state["last_login_ms"] is not None,
    )


async def _test_wake_set_during_step(env: Env, record: Record) -> None:
    service: QrzLookupService = env.service
    stop = asyncio.Event()
    calls = 0
    real_step: Any = service.step

    async def step() -> int:
        nonlocal calls
        calls += 1
        if calls == 1:
            service._wake.set()  # a credential save landing mid-step
            return 3_600_000
        stop.set()
        return int(await real_step())

    service.step = step  # type: ignore[method-assign]  # test hook
    await asyncio.wait_for(service.run(stop), timeout=5)
    record("G3. a wake set during step() is not lost", calls == 2)


async def _test_step_during_credential_write(env: Env, record: Record) -> None:
    """A step that starts while set_credentials is still writing reads the OLD row."""
    await env.add_heard("DK5EN", T0)

    def responder(form: dict[str, str]) -> tuple[int, str, dict[str, str]]:
        if form.get("password") == "old":
            return 200, _session_xml(key=None, error="Username/password incorrect"), {}
        return env.qrz.default(form)

    env.qrz.responder = responder
    service: Any = env.service
    await service.set_credentials("DK5EN", "old")

    entered, release = asyncio.Event(), asyncio.Event()
    real_update = env.storage.update_qrz_state
    real_send = service._send

    async def held_update(**kwargs: Any) -> Any:
        if kwargs.get("password_enc") is not None and not release.is_set():
            entered.set()
            await release.wait()
        return await real_update(**kwargs)

    env.storage.update_qrz_state = held_update  # type: ignore[method-assign]  # test hook
    saving = asyncio.create_task(service.set_credentials("DK5EN", PASSWORD))
    await entered.wait()

    async def send_after_save(form: dict[str, str], **kwargs: Any) -> Any:
        if form.get("password") == "old":
            # The old login is in flight; the new credentials land before its answer.
            release.set()
            await saving
        return await real_send(form, **kwargs)

    service._send = send_after_save
    await service.step()
    service._send = real_send
    env.storage.update_qrz_state = real_update  # type: ignore[method-assign]  # restore
    state = await env.storage.get_qrz_state()
    record(
        "G4. a step during the credential write does not fail the new credentials",
        not state["auth_failed"],
    )


async def run_qrz_generation_tests() -> bool:
    results: list[tuple[str, bool]] = []

    def record(name: str, ok: bool) -> None:
        results.append((name, ok))
        print(f"  {'PASS' if ok else 'FAIL'}  {name}")

    await _with_env(lambda env: _test_change_before_login(env, record))
    await _with_env(lambda env: _test_wake_set_during_step(env, record))
    await _with_env(lambda env: _test_step_during_credential_write(env, record))
    return all(ok for _, ok in results)


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(run_qrz_generation_tests()) else 1)

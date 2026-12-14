"""Regression suite: contract loading must not block the event loop at startup (P-33).

Measures the longest gap of a 10 ms ticker while the contract preload runs, and checks that
``build_app`` goes through the preload helper instead of calling the loaders inline.
"""

import ast
import asyncio
import inspect
import time
from collections.abc import Awaitable, Callable

from . import contract_preload
from . import main as main_module
from .contract_preload import start_contract_preload

MAX_GAP_S = 0.1


async def _max_gap(work: Callable[[], Awaitable[object]]) -> float:
    stop = False
    gaps: list[float] = []

    async def ticker() -> None:
        last = time.monotonic()
        while not stop:
            await asyncio.sleep(0.01)
            now = time.monotonic()
            gaps.append(now - last)
            last = now

    task = asyncio.ensure_future(ticker())
    await asyncio.sleep(0.05)
    await work()
    stop = True
    await task
    return max(gaps)


async def _preload_work() -> None:
    pre = start_contract_preload()
    await pre.engine
    await pre.axes


def _build_app_source_ok() -> bool:
    tree = ast.parse(inspect.getsource(main_module.build_app).lstrip())
    called = {
        n.func.id
        for n in ast.walk(tree)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
    }
    return "start_contract_preload" in called and not called & {"load_engine", "load_axes"}


async def run_startup_offloop_tests() -> bool:
    ok = True
    gap = await _max_gap(_preload_work)
    good = gap < MAX_GAP_S
    ok &= good
    print(f"[{'PASS' if good else 'FAIL'}] preload max loop gap {gap:.3f} s (limit {MAX_GAP_S})")
    used = _build_app_source_ok()
    ok &= used
    print(
        f"[{'PASS' if used else 'FAIL'}] build_app uses start_contract_preload, no inline loaders"
    )

    # Real loaders are fast on a dev machine (~15 ms), so also pin the property with a
    # deliberately slow loader: a blocking call on the loop would show as a >0.3 s gap.
    def slow_engine() -> object:
        time.sleep(0.3)
        return object()

    def slow_axes() -> object:
        time.sleep(0.3)
        return object()

    ns = vars(contract_preload)
    orig = {name: ns[name] for name in ("load_engine", "load_axes")}
    ns["load_engine"] = slow_engine
    ns["load_axes"] = slow_axes
    try:
        slow_gap = await _max_gap(_preload_work)
    finally:
        for name, fn in orig.items():
            ns[name] = fn
    slow_ok = slow_gap < MAX_GAP_S
    ok &= slow_ok
    print(
        f"[{'PASS' if slow_ok else 'FAIL'}] slow loaders stay off the loop (gap {slow_gap:.3f} s)"
    )
    return bool(ok)

"""Start the classifier and axes contract loads in worker threads.

Compiling the contract regexes costs ~2.6 s of pure CPU on a Pi; run on the event loop in
``build_app`` it blocks every other startup task. ``start_contract_preload`` is called right
after the executor is installed, and the results are awaited where the classifier is built.
"""

import asyncio
from dataclasses import dataclass

from .axes_contract import AxesRuntime, load_axes
from .classifier.engine import Engine
from .classifier_contract import load_engine
from .logging_setup import get_logger

logger = get_logger(__name__)


async def _load_axes_or_none() -> AxesRuntime | None:
    """A missing or broken axes contract leaves the feature off, never fatal."""
    try:
        return await asyncio.to_thread(load_axes)
    except Exception:
        logger.exception("Axes contract failed to load; message axes disabled")
        return None


@dataclass(frozen=True)
class ContractPreload:
    engine: "asyncio.Task[Engine]"
    axes: "asyncio.Task[AxesRuntime | None]"


def start_contract_preload() -> ContractPreload:
    return ContractPreload(
        engine=asyncio.ensure_future(asyncio.to_thread(load_engine)),
        axes=asyncio.ensure_future(_load_axes_or_none()),
    )

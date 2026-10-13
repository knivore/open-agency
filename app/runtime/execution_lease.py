"""Cooperative lease supervision shared by local and isolated workers.

This stops future awaited work after observed ownership loss. It is not an
atomic fencing token for arbitrary writes or already-started external actions.
"""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import TypeVar

from app.runtime.native.state import ExecutionStore

T = TypeVar("T")


class ExecutionLeaseLostError(RuntimeError):
    """The worker can no longer prove authority over the execution."""


async def run_with_execution_lease(
        *, execution_store: ExecutionStore, execution_id: str, worker_id: str,
        operation: Callable[[], Awaitable[T]], interval_seconds: float,
) -> T:
    if interval_seconds <= 0:
        raise ValueError("Lease heartbeat interval must be positive")

    async def renew() -> None:
        try:
            current = await execution_store.heartbeat(execution_id, worker_id)
        except Exception as exc:
            # A failed persistence call cannot establish continued authority.
            raise ExecutionLeaseLostError("Execution lease renewal could not be verified") from exc
        if current is None or current.worker_id != worker_id:
            raise ExecutionLeaseLostError("Execution lease is no longer owned by this worker")

    async def heartbeat() -> None:
        while True:
            await asyncio.sleep(interval_seconds)
            await renew()

    # Do not invoke the adapter before confirming the first renewal.
    await renew()
    work = asyncio.ensure_future(operation())
    monitor = asyncio.create_task(heartbeat())
    try:
        done, _ = await asyncio.wait({work, monitor}, return_when=asyncio.FIRST_COMPLETED)
        if monitor in done:
            # Ownership loss wins even if work finished in the same event-loop turn.
            monitor.result()
        # Check again before returning either a result or an adapter exception.
        # This also detects loss during work shorter than the heartbeat interval.
        await renew()
        return work.result()
    finally:
        # Await both cancellations; never leave an unobserved monitor exception
        # or cooperative adapter task running after this supervisor exits.
        for task in (work, monitor):
            if not task.done():
                task.cancel()
        await asyncio.gather(work, monitor, return_exceptions=True)

"""Authority loss must stop cooperative work without mutating its successor."""
import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from app.domain import Execution
from app.runtime.execution_lease import ExecutionLeaseLostError, run_with_execution_lease
from app.runtime.native.state import InMemoryExecutionStore


class ExecutionLeaseSupervisionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.store = InMemoryExecutionStore()
        self.execution = Execution(id="supervised-fixture", workflow_id=None, runtime_adapter_id="native",
                                   worker_id="worker-one")
        await self.store.save_execution(self.execution)

    async def supervise(self, operation, interval=0.01):
        return await run_with_execution_lease(execution_store=self.store,
                                              execution_id=self.execution.id, worker_id="worker-one",
                                              operation=operation,
                                              interval_seconds=interval)

    async def test_initial_foreign_lease_never_invokes_operation(self):
        self.execution.worker_id = "worker-two"
        await self.store.update_execution(self.execution)
        operation = AsyncMock()
        with self.assertRaises(ExecutionLeaseLostError):
            await self.supervise(operation)
        operation.assert_not_awaited()

    async def test_short_operation_result_is_rejected_if_it_loses_ownership(self):
        async def operation():
            self.assertTrue(await self.store.acquire_lock(self.execution.id, "worker-two", stale_after_seconds=0))
            return "Do not accept this stale result"

        with self.assertRaises(ExecutionLeaseLostError):
            await self.supervise(operation, interval=60)
        self.assertEqual((await self.store.get_execution(self.execution.id)).worker_id, "worker-two")

    async def test_renewal_outage_cancels_operation_and_preserves_the_cause(self):
        entered, cancelled = asyncio.Event(), asyncio.Event()

        async def operation():
            entered.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        original = self.store.heartbeat

        async def heartbeat(*args):
            if entered.is_set():
                raise OSError("fixture database unavailable")
            return await original(*args)

        with patch.object(self.store, "heartbeat", side_effect=heartbeat):
            with self.assertRaises(ExecutionLeaseLostError) as raised:
                await asyncio.wait_for(self.supervise(operation), 2)
        self.assertIsInstance(raised.exception.__cause__, OSError)
        self.assertTrue(cancelled.is_set())

    async def test_external_cancellation_waits_for_operation_cleanup(self):
        entered, cancelled = asyncio.Event(), asyncio.Event()

        async def operation():
            entered.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        task = asyncio.create_task(self.supervise(operation))
        try:
            await asyncio.wait_for(entered.wait(), 2)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            self.assertTrue(cancelled.is_set())
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def test_healthy_operation_result_and_error_are_preserved(self):
        async def success():
            return {"answer": 42}

        async def failure():
            raise ValueError("fixture adapter error")

        self.assertEqual(await self.supervise(success), {"answer": 42})
        with self.assertRaisesRegex(ValueError, "fixture adapter error"):
            await self.supervise(failure)

    async def test_operation_may_return_an_existing_awaitable(self):
        future = asyncio.get_running_loop().create_future()
        future.set_result("awaitable result")
        self.assertEqual(await self.supervise(lambda: future), "awaitable result")

    async def test_nonpositive_interval_cannot_start_work(self):
        operation = AsyncMock()
        with self.assertRaises(ValueError):
            await self.supervise(operation, interval=0)
        operation.assert_not_awaited()

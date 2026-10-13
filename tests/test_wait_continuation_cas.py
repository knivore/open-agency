"""Conditional continuation transitions must not overwrite controls or leases."""
import asyncio
import tempfile
import unittest
from pathlib import Path
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.models import Base
from app.domain import Execution, ExecutionStatus
from app.runtime.native.state import InMemoryExecutionStore, SQLExecutionStore


class WaitContinuationCASTests(unittest.IsolatedAsyncioTestCase):
    async def exercise_store(self, store):
        run = Execution(id="continuation-cas", workflow_id=None, runtime_adapter_id="native",
                        status=ExecutionStatus.PAUSED, created_by="owner",
                        metadata={"child_wait_continuation": {"phase": "ready", "wait_id": "fixture"}})
        await store.save_execution(run)
        expected = (await store.get_execution(run.id)).model_copy(deep=True)
        queued = expected.model_copy(deep=True)
        queued.status = ExecutionStatus.QUEUED
        queued.metadata["child_wait_continuation"]["phase"] = "queued"
        claims = await asyncio.gather(*[store.transition_wait_execution(expected, queued) for _ in range(3)])
        self.assertEqual(sum(claims), 1)
        self.assertEqual((await store.get_execution(run.id)).status, ExecutionStatus.QUEUED)
        # A control invalidates the marker while retaining the PAUSED status.
        # Comparing status alone would wrongly permit the old ready snapshot.
        paused = expected.model_copy(deep=True)
        paused.metadata.pop("child_wait_continuation")
        await store.update_execution(paused)
        self.assertFalse(await store.transition_wait_execution(expected, queued))
        self.assertEqual((await store.get_execution(run.id)).status, ExecutionStatus.PAUSED)
        # An unrelated fresh worker heartbeat must survive a lifecycle update.
        await store.update_execution(expected.model_copy(deep=True))
        leased = (await store.get_execution(run.id)).model_copy(deep=True)
        leased.worker_id = "new-worker"
        await store.update_execution(leased)
        self.assertTrue(await store.transition_wait_execution(expected, queued))
        self.assertEqual((await store.get_execution(run.id)).worker_id, "new-worker")

    async def test_memory_claim_controls_and_lease_preservation(self):
        await self.exercise_store(InMemoryExecutionStore())

    async def test_sql_claim_controls_and_lease_preservation(self):
        with tempfile.TemporaryDirectory() as directory:
            engine = create_async_engine("sqlite+aiosqlite:///" + str(Path(directory) / "wait-cas.sqlite"))
            try:
                async with engine.begin() as connection:
                    await connection.run_sync(Base.metadata.create_all)
                await self.exercise_store(SQLExecutionStore(async_sessionmaker(engine, expire_on_commit=False)))
            finally:
                await engine.dispose()

"""Execution lease claims must be atomic and isolated from lifecycle writes."""
import asyncio
import os
import re
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from unittest.mock import patch
from uuid import uuid4

from app.core.time import utc_now
from app.db.models import Base
from app.domain import Execution, ExecutionStatus
from app.runtime.native.state import SQLExecutionStore, InMemoryExecutionStore


class SQLExecutionLeaseTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.engine = create_async_engine("sqlite+aiosqlite:///" + str(Path(self.directory.name) / "leases.sqlite"))
        async with self.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        factory = async_sessionmaker(self.engine, expire_on_commit=False)
        self.first, self.second = SQLExecutionStore(factory), SQLExecutionStore(factory)
        self.run = Execution(id="lease-fixture", workflow_id=None, runtime_adapter_id="native",
                             status=ExecutionStatus.QUEUED, created_by="owner")
        await self.first.save_execution(self.run)

    async def asyncTearDown(self):
        await self.engine.dispose()
        self.directory.cleanup()

    async def test_final_completion_preserves_a_saved_stop_or_pause(self):
        for status in (ExecutionStatus.CANCELLED, ExecutionStatus.CANCELLING, ExecutionStatus.PAUSED,
                       ExecutionStatus.WAITING_FOR_APPROVAL):
            with self.subTest(status=status):
                saved = await self.second.get_execution(self.run.id)
                saved.status = status
                saved.worker_id = "worker-one"
                saved.output_payload = {"preserved": "human checkpoint"}
                saved.metadata = {"control": status.value}
                await self.second.update_execution(saved)
                before = (await self.second.get_execution(self.run.id)).model_dump(mode="json")
                result = await self.first.complete_execution_if_running(
                    self.run.id, worker_id="worker-one", output_payload={"late": "success"}, completed_at=utc_now())
                self.assertIsNone(result)
                self.assertEqual((await self.second.get_execution(self.run.id)).model_dump(mode="json"), before)

    async def test_final_completion_cannot_commit_for_a_replacement_worker(self):
        saved = await self.second.get_execution(self.run.id)
        saved.status = ExecutionStatus.RUNNING
        saved.worker_id = "replacement"
        await self.second.update_execution(saved)
        before = (await self.second.get_execution(self.run.id)).model_dump(mode="json")
        self.assertIsNone(await self.first.complete_execution_if_running(
            self.run.id, worker_id="old-worker", output_payload={"late": "success"}, completed_at=utc_now()))
        self.assertEqual((await self.second.get_execution(self.run.id)).model_dump(mode="json"), before)

    async def test_final_completion_changes_only_result_fields_and_commits_once(self):
        saved = await self.second.get_execution(self.run.id)
        saved.status = ExecutionStatus.RUNNING
        saved.worker_id = "worker-one"
        saved.metadata = {"control": "preserve", "provenance": "fixture"}
        saved.last_heartbeat_at = utc_now()
        await self.second.update_execution(saved)
        before = await self.second.get_execution(self.run.id)
        completed_at = utc_now()
        result = await self.first.complete_execution_if_running(
            self.run.id, worker_id="worker-one", output_payload={"answer": "synthetic"}, completed_at=completed_at)
        self.assertEqual(result.status, ExecutionStatus.COMPLETED)
        saved = await self.second.get_execution(self.run.id)
        self.assertEqual(saved.output_payload, {"answer": "synthetic"})
        self.assertEqual(saved.completed_at, completed_at)
        self.assertEqual(saved.metadata, before.metadata)
        self.assertEqual(saved.worker_id, before.worker_id)
        self.assertEqual(saved.last_heartbeat_at, before.last_heartbeat_at)
        self.assertIsNone(await self.first.complete_execution_if_running(
            self.run.id, worker_id="worker-one", output_payload={"late": "second result"}, completed_at=utc_now()))
        self.assertEqual((await self.second.get_execution(self.run.id)).output_payload, {"answer": "synthetic"})

    async def test_two_stores_cannot_both_acquire_the_same_unowned_execution(self):
        # Expose the original read/read/write/write race deterministically. An
        # atomic claim does not need these preliminary snapshot reads.
        ready = asyncio.Event()
        arrivals = 0

        async def synchronized_read(original, execution_id):
            nonlocal arrivals
            current = await original(execution_id)
            arrivals += 1
            if arrivals == 2:
                ready.set()
            await asyncio.wait_for(ready.wait(), 3)
            return current

        first_read, second_read = self.first.get_execution, self.second.get_execution

        async def read_first(execution_id):
            return await synchronized_read(first_read, execution_id)

        async def read_second(execution_id):
            return await synchronized_read(second_read, execution_id)

        with patch.object(self.first, "get_execution", new=read_first), \
                patch.object(self.second, "get_execution", new=read_second):
            claims = await asyncio.gather(self.first.acquire_lock(self.run.id, "worker-one"),
                                          self.second.acquire_lock(self.run.id, "worker-two"))
        self.assertEqual(sum(claims), 1)
        saved = await self.first.get_execution(self.run.id)
        self.assertEqual(saved.worker_id, "worker-one" if claims[0] else "worker-two")

    async def test_late_heartbeat_cannot_reclaim_a_released_lease(self):
        self.assertTrue(await self.first.acquire_lock(self.run.id, "worker-one"))
        self.assertTrue(await self.first.release_lock(self.run.id, "worker-one"))
        await self.first.heartbeat(self.run.id, "worker-one")
        self.assertIsNone((await self.second.get_execution(self.run.id)).worker_id)

    async def test_heartbeat_cannot_overwrite_a_concurrent_saved_stop(self):
        self.assertTrue(await self.first.acquire_lock(self.run.id, "worker-one"))
        entered, release = asyncio.Event(), asyncio.Event()
        original_read = self.first.get_execution

        async def delayed_read(execution_id):
            snapshot = await original_read(execution_id)
            entered.set()
            await release.wait()
            return snapshot

        with patch.object(self.first, "get_execution", side_effect=delayed_read):
            heartbeat = asyncio.create_task(self.first.heartbeat(self.run.id, "worker-one"))
            try:
                await asyncio.wait_for(entered.wait(), 3)
                stopped = await self.second.get_execution(self.run.id)
                stopped.status = ExecutionStatus.CANCELLED
                stopped.metadata = {"fixture_control": "stop"}
                stopped.output_payload = {"preserved": "partial answer"}
                await self.second.update_execution(stopped)
            finally:
                release.set()
                await asyncio.wait_for(heartbeat, 3)
        saved = await self.second.get_execution(self.run.id)
        self.assertEqual(saved.status, ExecutionStatus.CANCELLED)
        self.assertEqual(saved.metadata, {"fixture_control": "stop"})
        self.assertEqual(saved.output_payload, {"preserved": "partial answer"})

    async def test_expired_owner_cannot_renew_or_release_its_successor(self):
        self.assertTrue(await self.first.acquire_lock(self.run.id, "worker-one"))
        saved = await self.first.get_execution(self.run.id)
        saved.last_heartbeat_at = utc_now() - timedelta(seconds=60)
        await self.first.update_execution(saved)
        self.assertTrue(await self.second.acquire_lock(self.run.id, "worker-two", stale_after_seconds=30))
        successor = await self.second.get_execution(self.run.id)
        await self.first.heartbeat(self.run.id, "worker-one")
        self.assertFalse(await self.first.release_lock(self.run.id, "worker-one"))
        saved = await self.second.get_execution(self.run.id)
        self.assertEqual(saved.worker_id, "worker-two")
        self.assertEqual(saved.last_heartbeat_at, successor.last_heartbeat_at)

    async def test_worker_bootstrap_rejection_cannot_fail_another_owners_execution(self):
        from types import SimpleNamespace
        from app.runtime.worker import run_execution_worker
        from app.runtime.worker_protocol import WORKER_EXIT_BOOTSTRAP_FAILED

        self.assertTrue(await self.first.acquire_lock(self.run.id, "active-owner"))
        active = await self.first.get_execution(self.run.id)
        active.status = ExecutionStatus.RUNNING
        active.output_payload = {"partial": "Keep the active owner's work"}
        active.metadata = {"authority": "active-owner"}
        await self.first.update_execution(active)
        before = (await self.first.get_execution(self.run.id)).model_dump(mode="json")
        # Both rejection paths happen before this process has authority to write.
        for adapter in ("native", "unsupported-fixture"):
            # Keep this contention case independent of slow CI timing: the
            # active owner's lease must remain fresh throughout the attempt.
            with self.subTest(adapter=adapter), patch("app.runtime.native.state.utc_now",
                                                      return_value=active.last_heartbeat_at):
                code = await run_execution_worker(
                    context=SimpleNamespace(execution_store=self.second),
                    execution_id=self.run.id, workflow_id="fixture-workflow",
                    runtime_revision_id="fixture-revision", runtime_adapter_id=adapter,
                    worker_id="rejected-worker", lock_retry_seconds=0.01,
                    lock_retry_interval_seconds=0.001,
                )
                self.assertEqual(code, WORKER_EXIT_BOOTSTRAP_FAILED)
                self.assertEqual((await self.first.get_execution(self.run.id)).model_dump(mode="json"), before)
                self.assertEqual(await self.first.list_events(self.run.id), [])

    async def test_same_owner_can_renew_but_missing_execution_is_not_created(self):
        self.assertTrue(await self.first.acquire_lock(self.run.id, "worker-one"))
        self.assertTrue(await self.first.acquire_lock(self.run.id, "worker-one"))
        self.assertFalse(await self.second.acquire_lock(self.run.id, "worker-two"))
        self.assertFalse(await self.first.acquire_lock("missing", "worker-one"))
        self.assertFalse(await self.first.release_lock("missing", "worker-one"))
        self.assertIsNone(await self.first.heartbeat("missing", "worker-one"))

    async def test_two_control_planes_dispatch_one_adapter_and_clear_both_task_handles(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        from app.runtime.control_plane import ExecutionControlPlane
        from app.runtime.native.approvals import ApprovalManager
        entered, release, claims_ready = asyncio.Event(), asyncio.Event(), asyncio.Event()
        arrivals = 0

        async def execute(execution_id):
            entered.set()
            await release.wait()
            return await self.first.get_execution(execution_id)

        runtime = SimpleNamespace(start_execution=AsyncMock(side_effect=execute))
        controls = [ExecutionControlPlane(runtime_registry=runtime, execution_store=store,
                                          approval_manager=ApprovalManager(store), worker_id=worker_id,
                                          execution_isolation_enabled=False)
                    for store, worker_id in ((self.first, "worker-one"), (self.second, "worker-two"))]

        async def gated_claim(original, *args, **kwargs):
            nonlocal arrivals
            arrivals += 1
            if arrivals == 2:
                claims_ready.set()
            await asyncio.wait_for(claims_ready.wait(), 3)
            return await original(*args, **kwargs)

        first_claim, second_claim = self.first.acquire_lock, self.second.acquire_lock

        async def claim_first(*args, **kwargs):
            return await gated_claim(first_claim, *args, **kwargs)

        async def claim_second(*args, **kwargs):
            return await gated_claim(second_claim, *args, **kwargs)

        tasks = []
        with patch.object(self.first, "acquire_lock", new=claim_first), patch.object(self.second, "acquire_lock",
                                                                                     new=claim_second):
            try:
                await asyncio.gather(*[control.dispatch_queued_continuation(self.run.id) for control in controls])
                await asyncio.wait_for(entered.wait(), 3)
                tasks = [task for control in controls for task in control._tasks.values()]
            finally:
                release.set()
                remaining = set(tasks) | {task for control in controls for task in control._tasks.values()}
                if remaining:
                    await asyncio.wait_for(asyncio.gather(*remaining), 5)
        runtime.start_execution.assert_awaited_once_with(self.run.id)
        self.assertIsNone((await self.first.get_execution(self.run.id)).worker_id)
        for control in controls:
            self.assertNotIn(self.run.id, control._tasks)

    async def test_local_control_stops_cooperative_adapter_after_lease_takeover(self):
        from types import SimpleNamespace
        from app.runtime.control_plane import ExecutionControlPlane
        from app.runtime.native.approvals import ApprovalManager
        entered, cancelled = asyncio.Event(), asyncio.Event()

        async def execute(execution_id):
            entered.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        control = ExecutionControlPlane(runtime_registry=SimpleNamespace(start_execution=execute),
                                        execution_store=self.first, approval_manager=ApprovalManager(self.first),
                                        worker_id="old-worker", execution_isolation_enabled=False,
                                        stale_after_seconds=3)
        await control.dispatch_queued_continuation(self.run.id)
        task = control._tasks[self.run.id]
        try:
            await asyncio.wait_for(entered.wait(), 3)
            self.assertTrue(await self.second.acquire_lock(self.run.id, "successor", stale_after_seconds=0))
            before = (await self.second.get_execution(self.run.id)).model_dump(mode="json")
            await asyncio.wait_for(task, 5)
            self.assertTrue(cancelled.is_set())
            self.assertEqual((await self.second.get_execution(self.run.id)).model_dump(mode="json"), before)
            self.assertEqual(await self.second.list_events(self.run.id), [])
            self.assertNotIn(self.run.id, control._tasks)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def test_failed_acquisition_clears_its_task_handle_without_releasing_foreign_owner(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        from app.runtime.control_plane import ExecutionControlPlane
        from app.runtime.native.approvals import ApprovalManager
        self.assertTrue(await self.first.acquire_lock(self.run.id, "other-worker"))
        control = ExecutionControlPlane(runtime_registry=SimpleNamespace(start_execution=AsyncMock()),
                                        execution_store=self.first, approval_manager=ApprovalManager(self.first),
                                        worker_id="worker-one", execution_isolation_enabled=False)
        with patch.object(self.first, "acquire_lock",
                          new=AsyncMock(side_effect=RuntimeError("Synthetic lease store interruption"))):
            await control.dispatch_queued_continuation(self.run.id)
            task = control._tasks[self.run.id]
            with self.assertRaisesRegex(RuntimeError, "Synthetic lease store interruption"):
                await task
        self.assertNotIn(self.run.id, control._tasks)
        self.assertEqual((await self.second.get_execution(self.run.id)).worker_id, "other-worker")


class MemoryExecutionLeaseTests(unittest.IsolatedAsyncioTestCase):
    async def test_heartbeat_cannot_claim_or_reclaim_an_unowned_execution(self):
        store = InMemoryExecutionStore()
        run = Execution(id="memory-lease", workflow_id=None, runtime_adapter_id="native")
        await store.save_execution(run)
        await store.heartbeat(run.id, "worker-one")
        self.assertIsNone((await store.get_execution(run.id)).worker_id)
        self.assertTrue(await store.acquire_lock(run.id, "worker-one"))
        self.assertTrue(await store.release_lock(run.id, "worker-one"))
        await store.heartbeat(run.id, "worker-one")
        self.assertIsNone((await store.get_execution(run.id)).worker_id)


@unittest.skipUnless(os.getenv("ENABLE_POSTGRES_LEASE_TESTS") == "1", "PostgreSQL lease trial is opt-in")
class PostgreSQLExecutionLeaseTests(SQLExecutionLeaseTests):
    """Run the same semantics against a uniquely owned temporary PG schema.

    Never create/drop application tables in public. Only the generated schema
    is disposable; no stored user runs, accounts or workflows are accessed.
    """

    async def asyncSetUp(self):
        from sqlalchemy import MetaData, Table, Column, String
        from sqlalchemy.schema import CreateSchema
        from app.core.config import get_settings
        from app.db.models import ExecutionORM, ExecutionWaitORM, ExecutionEventORM
        url = get_settings().sqlalchemy_database_url or ""
        if not url.startswith("postgresql+"):
            self.skipTest("Configured database is not PostgreSQL")
        self.schema_name = "agency_lease_trial_" + uuid4().hex
        self.root_engine = create_async_engine(url, echo=False)
        self.engine = self.root_engine.execution_options(schema_translate_map={None: self.schema_name})
        self.schema_created = False
        self.addAsyncCleanup(self.cleanup_schema)
        async with self.root_engine.begin() as connection:
            await connection.execute(CreateSchema(self.schema_name))
        self.schema_created = True
        metadata = MetaData(schema=self.schema_name)
        for name in ("workflows", "goals", "workflow_versions", "runtime_revisions"):
            Table(name, metadata, Column("id", String(64), primary_key=True))
        ExecutionORM.__table__.to_metadata(metadata, schema=self.schema_name)
        ExecutionWaitORM.__table__.to_metadata(metadata, schema=self.schema_name)
        ExecutionEventORM.__table__.to_metadata(metadata, schema=self.schema_name)
        async with self.root_engine.begin() as connection:
            await connection.run_sync(metadata.create_all)
        factory = async_sessionmaker(self.engine, expire_on_commit=False)
        self.first, self.second = SQLExecutionStore(factory), SQLExecutionStore(factory)
        self.run = Execution(id="lease-fixture", workflow_id=None, runtime_adapter_id="native",
                             status=ExecutionStatus.QUEUED, created_by="owner")
        await self.first.save_execution(self.run)

    async def asyncTearDown(self):
        # addAsyncCleanup also runs when setup fails after schema creation.
        pass

    async def cleanup_schema(self):
        from sqlalchemy.schema import DropSchema
        try:
            if self.schema_created:
                if not re.fullmatch(r"agency_lease_trial_[0-9a-f]{32}", self.schema_name):
                    raise RuntimeError("Refusing cleanup outside the generated trial schema")
                async with self.root_engine.begin() as connection:
                    await connection.execute(DropSchema(self.schema_name, cascade=True))
        finally:
            await self.root_engine.dispose()

    async def test_distinct_processes_contend_for_one_postgres_lease(self):
        import json
        import sys
        processes = []
        try:
            for worker_id in ("process-worker-one", "process-worker-two"):
                process = await asyncio.create_subprocess_exec(sys.executable, "-m", "tests.lease_claim_process",
                                                               self.schema_name, worker_id,
                                                               stdin=asyncio.subprocess.PIPE,
                                                               stdout=asyncio.subprocess.PIPE,
                                                               stderr=asyncio.subprocess.PIPE)
                processes.append(process)
            for process in processes:
                ready = await asyncio.wait_for(process.stdout.readline(), 10)
                self.assertEqual(json.loads(ready), {"ready": True})
            results = await asyncio.wait_for(
                asyncio.gather(*[process.communicate(b"claim\n") for process in processes]), 10)
            claims = []
            for process, (output, error) in zip(processes, results):
                self.assertEqual(process.returncode, 0, error.decode())
                claims.append(json.loads(output))
            self.assertEqual(sum(item["claimed"] for item in claims), 1)
            winner = next(item["worker_id"] for item in claims if item["claimed"])
            self.assertEqual((await self.first.get_execution(self.run.id)).worker_id, winner)
        finally:
            for process in processes:
                if process.returncode is None:
                    process.terminate()
                    await asyncio.wait_for(process.wait(), 5)

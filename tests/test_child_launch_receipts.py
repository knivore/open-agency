"""Child launch identity and persistence tests; no personal/live workflows."""
import unittest

from app.api.context import create_test_api_context
from app.domain import Execution, UserDefinition, WorkflowDefinition
from app.tools.executors.base import ToolExecutionContext
from app.tools.executors.workflow_tool import WorkflowToolExecutor
from app.tools.runtime.executor import ToolRuntimeExecutor


class ChildLaunchReceiptTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.context = create_test_api_context()
        await self.context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
        await self.context.execution_store.save_execution(Execution(id="parent", workflow_id="parent-workflow",
                                                                    created_by="owner", runtime_adapter_id="native"))
        await self.context.runtime_registry.register_workflow(WorkflowDefinition(id="child", name="Synthetic child",
                                                                                 entrypoint="empty",
                                                                                 metadata={"created_by": "owner"}))
        self.call = ToolExecutionContext(execution_id="parent", workflow_id="parent-workflow", task_id="parent-task",
                                         tool_call_id="saved-model-call",
                                         runtime_registry=self.context.runtime_registry,
                                         execution_store=self.context.execution_store,
                                         api_tool_runtime_executor=ToolRuntimeExecutor(context=self.context))

    async def test_reconstructed_child_call_reuses_completed_launch_instead_of_creating_another(self):
        first = await WorkflowToolExecutor()._start_child_workflow("child", {"fixture": "input"}, self.call)
        # A new executor has no Python-local cache. The parent's node/tool result
        # has not been checkpointed, so only the persisted launch can deduplicate.
        second = await WorkflowToolExecutor()._start_child_workflow("child", {"fixture": "input"}, self.call)
        self.assertEqual(first.id, second.id)
        children = [item for item in await self.context.execution_store.list_executions()
                    if item.trigger_payload.get("parent_execution_id") == "parent"]
        self.assertEqual(len(children), 1)

    async def test_reused_call_cannot_substitute_input_or_target(self):
        first = await WorkflowToolExecutor()._start_child_workflow("child", {"fixture": "original"}, self.call)
        for target, payload in [("child", {"fixture": "changed"}), ("other", {"fixture": "original"})]:
            with self.subTest(target=target, payload=payload):
                with self.assertRaisesRegex(ValueError, "does not match"):
                    await WorkflowToolExecutor()._start_child_workflow(target, payload, self.call)
        children = [item for item in await self.context.execution_store.list_executions()
                    if item.trigger_payload.get("parent_execution_id") == "parent"]
        self.assertEqual([item.id for item in children], [first.id])

    async def test_distinct_native_coordinates_do_not_borrow_previous_child(self):
        ids = []
        for node, iteration, cycle in [("node-a", 1, 1), ("node-b", 1, 1), ("node-b", 2, 1), ("node-b", 2, 2)]:
            self.call.node_id, self.call.invocation_iteration = node, iteration
            parent = await self.context.execution_store.get_execution("parent")
            parent.metadata["persistent_cycle"] = {"cycle_number": cycle}
            await self.context.execution_store.update_execution(parent)
            result = await WorkflowToolExecutor()._start_child_workflow("child", {}, self.call)
            ids.append(result.id)
        self.assertEqual(len(set(ids)), 4)

    async def test_reconstructed_active_child_is_observed_without_requeue(self):
        import asyncio
        from unittest.mock import AsyncMock, patch
        from app.domain import ExecutionStatus
        first = await WorkflowToolExecutor()._start_child_workflow("child", {}, self.call)
        first.status = ExecutionStatus.RUNNING
        first.output_payload = None
        # Runtime-owned resolutions may be added after the original input was
        # bound to the launch receipt. They do not create a new invocation.
        first.input_payload["wait_resolutions"] = {"fixture": {"status": "resolved"}}
        await self.context.execution_store.update_execution(first)
        with patch.object(self.context.control_plane, "queue_start", new=AsyncMock()) as queue:
            running = asyncio.create_task(WorkflowToolExecutor()._start_child_workflow("child", {}, self.call))
            try:
                await asyncio.sleep(0.15)
                self.assertFalse(running.done())
                queue.assert_not_awaited()
                first.status = ExecutionStatus.COMPLETED
                first.output_payload = {"persisted_fixture_output": "child finished"}
                await self.context.execution_store.update_execution(first)
                result = await asyncio.wait_for(running, 2)
                self.assertEqual(result.id, first.id)
                self.assertEqual(result.output_payload, first.output_payload)
            finally:
                if not running.done(): running.cancel()
                await asyncio.gather(running, return_exceptions=True)

    async def test_existing_protected_child_uses_original_snapshot_without_new_launch_review(self):
        from unittest.mock import AsyncMock
        from app.runtime.native.approvals import ApprovalDecision
        workflow = await self.context.workflow_repo.get("child")
        workflow.metadata["protected_execution"] = True
        await self.context.workflow_repo.save(workflow)
        self.call.approval_manager = self.context.execution_engine.approval_manager
        self.call.approval_manager.request_approval = AsyncMock(return_value=ApprovalDecision(granted=True))
        first = await WorkflowToolExecutor()._start_child_workflow("child", {}, self.call)
        workflow.description = "Edited after the original authorized launch"
        await self.context.workflow_repo.save(workflow)
        second = await WorkflowToolExecutor()._start_child_workflow("child", {}, self.call)
        self.assertEqual(first.id, second.id)
        self.call.approval_manager.request_approval.assert_awaited_once()
        self.assertIsNone(second.metadata["workflow_snapshot"]["description"])

    async def test_concurrent_registry_creators_keep_one_native_launch_and_created_event(self):
        import asyncio
        kwargs = {"goal_id": None, "child_invocation_key": "persisted-call"}
        runs = await asyncio.gather(*[self.context.runtime_registry.create_execution("child", {},
                                                                                     {"created_by": "owner",
                                                                                      "parent_execution_id": "parent"},
                                                                                     **kwargs) for _ in range(4)])
        self.assertEqual(len({run.id for run in runs}), 1)
        events = await self.context.execution_store.list_events(runs[0].id)
        self.assertEqual(len([event for event in events if event.event_type.value == "execution.created"]), 1)

    async def test_sql_create_once_survives_store_reopen_without_overwriting_active_child(self):
        import asyncio, tempfile
        from pathlib import Path
        from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
        from app.db.models import Base
        from app.runtime.native.state import SQLExecutionStore
        from app.domain import ExecutionStatus
        with tempfile.TemporaryDirectory() as directory:
            url = "sqlite+aiosqlite:///" + str(Path(directory) / "child-receipts.sqlite")
            engine = create_async_engine(url)
            try:
                async with engine.begin() as connection:
                    await connection.run_sync(Base.metadata.create_all)
                factory = async_sessionmaker(engine, expire_on_commit=False)
                candidate = Execution(id="stable-child", workflow_id=None, runtime_adapter_id="native",
                                      created_by="owner")
                claims = await asyncio.gather(
                    *[SQLExecutionStore(factory).create_execution_once(candidate.model_copy(deep=True)) for _ in
                      range(4)])
                self.assertEqual(sum(created for _, created in claims), 1)
                saved = claims[0][0]
                saved.status = ExecutionStatus.RUNNING
                saved.output_payload = {"fixture": "existing progress"}
                await SQLExecutionStore(factory).update_execution(saved)
                await engine.dispose()
                engine = create_async_engine(url)
                restored = SQLExecutionStore(async_sessionmaker(engine, expire_on_commit=False))
                existing, created = await restored.create_execution_once(candidate)
                self.assertFalse(created)
                self.assertEqual(existing.status, ExecutionStatus.RUNNING)
                self.assertEqual(existing.output_payload, {"fixture": "existing progress"})
            finally:
                await engine.dispose()

    async def test_memory_create_once_reports_existing_even_for_same_object(self):
        from app.runtime.native.state import InMemoryExecutionStore
        store = InMemoryExecutionStore()
        candidate = Execution(id="same-object", workflow_id=None, runtime_adapter_id="native")
        _, first = await store.create_execution_once(candidate)
        _, second = await store.create_execution_once(candidate)
        self.assertTrue(first)
        self.assertFalse(second)

    async def test_native_parent_reconstruction_after_sql_reopen_reuses_saved_child_result(self):
        import asyncio, tempfile
        from pathlib import Path
        from unittest.mock import AsyncMock, patch
        from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
        from app.db.models import Base
        from app.domain import (WorkflowNodeDefinition, ToolDefinition, ToolImplementationReference,
                                SecuritySettings, ExecutionStatus)
        from app.runtime.native.state import SQLExecutionStore
        from app.runtime.native.engine import ExecutionEngine
        from app.runtime.native.approvals import ApprovalManager
        from app.runtime.adapters.native_adapter import NativeRuntimeAdapter
        from app.runtime.registry import RuntimeAdapterRegistry
        from app.runtime.control_plane import ExecutionControlPlane

        def compose(store):
            approvals = ApprovalManager(store)
            native = ExecutionEngine(workflow_repository=self.context.workflow_repo,
                                     model_profile_repository=self.context.model_profile_repo, execution_store=store,
                                     model_provider_registry=self.context.llm_provider_registry,
                                     approval_manager=approvals)
            registry = RuntimeAdapterRegistry(workflow_repository=self.context.workflow_repo,
                                              model_profile_repository=self.context.model_profile_repo,
                                              execution_store=store)
            registry.register(NativeRuntimeAdapter(native))
            controls = ExecutionControlPlane(runtime_registry=registry, execution_store=store,
                                             approval_manager=approvals, execution_isolation_enabled=False)
            self.context.execution_store, self.context.runtime_registry = store, registry
            self.context.execution_engine, self.context.control_plane = native, controls
            tools = native.agent_executor.tool_executor.tool_registry
            tools.runtime_registry, tools.execution_store = registry, store
            tools.api_tool_runtime_executor = ToolRuntimeExecutor(context=self.context)
            return native, registry, controls

        echo = ToolDefinition(id="receipt-echo", name="receipt_echo", description="Synthetic persisted result",
                              input_schema={"type": "object"}, output_schema={"type": "object"},
                              implementation=ToolImplementationReference(target="tests.native_test_tools",
                                                                         callable_name="echo_tool"),
                              security=SecuritySettings(module_allowlist=["tests.native_test_tools"],
                                                        function_allowlist=["echo_tool"]))
        child = WorkflowDefinition(id="sql-child", name="SQL child", entrypoint="echo",
                                   metadata={"created_by": "owner"},
                                   tool_definitions=[echo], nodes=[
                WorkflowNodeDefinition(id="echo", name="Echo", node_type="tool", tool_id=echo.id,
                                       config={"arguments": {"text": "Original persisted child output"}})])
        parent = WorkflowDefinition(id="sql-parent", name="SQL parent", entrypoint="child",
                                    metadata={"created_by": "owner"},
                                    nodes=[WorkflowNodeDefinition(id="child", name="Child", node_type="subworkflow",
                                                                  config={"workflow_id": child.id})])
        await self.context.workflow_repo.save(child)
        await self.context.workflow_repo.save(parent)
        with tempfile.TemporaryDirectory() as directory:
            url = "sqlite+aiosqlite:///" + str(Path(directory) / "parent-resume.sqlite")
            engine = create_async_engine(url)
            try:
                async with engine.begin() as connection:
                    await connection.run_sync(Base.metadata.create_all)
                store = SQLExecutionStore(async_sessionmaker(engine, expire_on_commit=False))
                native, registry, controls = compose(store)
                run = await registry.create_execution(parent.id, {}, {"created_by": "owner"})
                result = await native.start_execution(run.id)
                if result.status == ExecutionStatus.WAITING_FOR_EVENT:
                    if controls._tasks:
                        await asyncio.gather(*list(controls._tasks.values()))
                    # Reopen the database and rebuild the runtime while the
                    # parent still has its saved child-result wait. No live
                    # parent coroutine is carried into the replacement runtime.
                    await engine.dispose()
                    engine = create_async_engine(url)
                    store = SQLExecutionStore(async_sessionmaker(engine, expire_on_commit=False))
                    native, registry, controls = compose(store)
                    from app.services.execution_waits import ExecutionWaitService
                    with patch.object(controls, "dispatch_queued_continuation",
                                      new=AsyncMock(side_effect=RuntimeError("Synthetic lost dispatcher"))):
                        interrupted = await ExecutionWaitService(self.context).wake_due_waits()
                    self.assertIn("error", interrupted["items"][0])
                    queued = await store.get_execution(run.id)
                    self.assertEqual(queued.status, ExecutionStatus.QUEUED)
                    self.assertEqual(queued.metadata["child_wait_continuation"]["phase"], "queued")
                    # Reconstruct again after the ledger has resolved and the
                    # parent is queued, before any worker was created.
                    await engine.dispose()
                    engine = create_async_engine(url)
                    store = SQLExecutionStore(async_sessionmaker(engine, expire_on_commit=False))
                    native, registry, controls = compose(store)
                    await ExecutionWaitService(self.context).wake_due_waits()
                    if controls._tasks:
                        await asyncio.gather(*list(controls._tasks.values()))
                    result = await store.get_execution(run.id)
                self.assertEqual(result.status, ExecutionStatus.COMPLETED, result.error)
                child_id = result.output_payload["node_outputs"]["child"]["execution_id"]
                if controls._tasks:
                    await asyncio.gather(*list(controls._tasks.values()))
                # Reconstruct the parent's persisted state at the launch/result
                # gap. This is an explicit crash-point fixture, not a process
                # kill or evidence of automatic recovery/scheduling.
                parent_gap = await store.get_execution(run.id)
                parent_gap.status = ExecutionStatus.QUEUED
                parent_gap.completed_at = None
                parent_gap.output_payload = None
                await store.update_execution(parent_gap)
                await engine.dispose()
                engine = create_async_engine(url)
                store = SQLExecutionStore(async_sessionmaker(engine, expire_on_commit=False))
                native, registry, controls = compose(store)
                with patch.object(controls, "queue_start", new=AsyncMock()) as queue:
                    restored = await native.start_execution(run.id)
                    queue.assert_not_awaited()
                self.assertEqual(restored.status, ExecutionStatus.COMPLETED, restored.error)
                output = restored.output_payload["node_outputs"]["child"]
                self.assertEqual(output["execution_id"], child_id)
                self.assertEqual(output["output"]["node_outputs"]["echo"]["echo"], "Original persisted child output")
                children = [item for item in await store.list_executions()
                            if item.trigger_payload.get("parent_execution_id") == run.id]
                self.assertEqual([item.id for item in children], [child_id])
            finally:
                await engine.dispose()

    async def test_registry_receipt_rejects_stopped_or_foreign_parent_before_creation(self):
        from app.domain import ExecutionStatus
        parent = await self.context.execution_store.get_execution("parent")
        for status, owner in [(ExecutionStatus.CANCELLED, "owner"), (ExecutionStatus.RUNNING, "foreign")]:
            parent.status = status
            await self.context.execution_store.update_execution(parent)
            with self.assertRaisesRegex(ValueError, "active persisted parent"):
                await self.context.runtime_registry.create_execution("child", {},
                                                                     {"created_by": owner,
                                                                      "parent_execution_id": "parent"},
                                                                     child_invocation_key="cannot-borrow")
        children = [item for item in await self.context.execution_store.list_executions()
                    if item.trigger_payload.get("parent_execution_id") == "parent"]
        self.assertEqual(children, [])

    async def test_reused_child_rejects_mismatched_saved_snapshot_revision(self):
        first = await WorkflowToolExecutor()._start_child_workflow("child", {}, self.call)
        first.metadata["workflow_snapshot"]["versioning"]["revision"] += 1
        await self.context.execution_store.update_execution(first)
        with self.assertRaisesRegex(ValueError, "snapshot identity"):
            await WorkflowToolExecutor()._start_child_workflow("child", {}, self.call)

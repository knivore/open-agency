"""Durable child wait/wake fixtures, using no live providers or personal data."""
import asyncio
import unittest

from app.api.context import create_test_api_context
from app.domain import (AgentDefinition, ExecutionStatus, ModelProfileDefinition,
                        TaskDefinition, UserDefinition, WorkflowDefinition, WorkflowNodeDefinition)
from app.llm.base import ModelResponse
from app.services.execution_waits import ExecutionWaitService


class ChildWorkflowWaitTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.context = create_test_api_context()
        await self.context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
        self.release_child = asyncio.Event()
        self.child_entered = asyncio.Event()
        release, entered = self.release_child, self.child_entered

        class FixtureModel:
            def __init__(self, profile, env): pass

            def count_tokens(self, messages, **kwargs): return 1

            async def agenerate_text(self, messages, **kwargs):
                entered.set()
                await release.wait()
                return ModelResponse(content="Saved child completion", provider="fake", model="fixture")

        self.context.llm_provider_registry.register("fake", FixtureModel)
        await self.context.runtime_registry.register_model_profile(
            ModelProfileDefinition(id="child-wait-model", name="Fixture", provider="fake", model="fixture"))
        child = WorkflowDefinition(id="wait-child", name="Wait child", entrypoint="agent",
                                   metadata={"created_by": "owner"},
                                   agent_definitions=[AgentDefinition(id="child-agent", name="Fixture",
                                                                      model_profile_id="child-wait-model")],
                                   nodes=[WorkflowNodeDefinition(id="agent", name="Child", node_type="agent",
                                                                 agent_id="child-agent")])
        parent = WorkflowDefinition(id="wait-parent", name="Wait parent", entrypoint="child",
                                    metadata={"created_by": "owner"},
                                    nodes=[WorkflowNodeDefinition(id="child", name="Child", node_type="subworkflow",
                                                                  config={"workflow_id": child.id})])
        await self.context.runtime_registry.register_workflow(child)
        await self.context.runtime_registry.register_workflow(parent)
        self.run = await self.context.runtime_registry.create_execution(parent.id, {}, {"created_by": "owner"})

    async def asyncTearDown(self):
        self.release_child.set()
        await self.context.control_plane.cancel(self.run.id)
        tasks = list(self.context.control_plane._tasks.values())
        if tasks:
            await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), 5)

    async def wait_status(self, execution_id, status):
        async with asyncio.timeout(5):
            while True:
                current = await self.context.execution_store.get_execution(execution_id)
                if current.status == status: return current
                await asyncio.sleep(0.01)

    async def test_parent_worker_suspends_and_reconciler_wakes_it_after_child_completion(self):
        controls = self.context.control_plane
        await controls.queue_start(self.run.id)
        parent_worker = controls._tasks[self.run.id]
        await asyncio.wait_for(self.child_entered.wait(), 3)
        await asyncio.wait_for(asyncio.shield(parent_worker), 2)
        parent = await self.context.execution_store.get_execution(self.run.id)
        self.assertEqual(parent.status, ExecutionStatus.WAITING_FOR_EVENT)
        self.assertIsNone(parent.worker_id)
        self.assertNotIn(parent.id, controls._tasks)
        waits = await self.context.execution_store.list_execution_waits(parent.id)
        self.assertEqual(len(waits), 1)
        self.assertEqual(waits[0].metadata["source"], "child_workflow")
        child_id = waits[0].metadata["child_execution_id"]
        self.release_child.set()
        await self.wait_status(child_id, ExecutionStatus.COMPLETED)
        await ExecutionWaitService(self.context).wake_due_waits()
        result = await self.wait_status(parent.id, ExecutionStatus.COMPLETED)
        output = result.output_payload["node_outputs"]["child"]
        self.assertEqual(output["execution_id"], child_id)
        self.assertEqual(output["output"]["final_output"], "Saved child completion")
        children = [run for run in await self.context.execution_store.list_executions()
                    if run.trigger_payload.get("parent_execution_id") == parent.id]
        self.assertEqual(len(children), 1)
        self.assertNotIn("conversation_voice_origin", children[0].metadata)

    async def suspend_parent(self):
        await self.context.control_plane.queue_start(self.run.id)
        worker = self.context.control_plane._tasks[self.run.id]
        try:
            await asyncio.wait_for(self.child_entered.wait(), 3)
        except TimeoutError:
            current = await self.context.execution_store.get_execution(self.run.id)
            self.fail(
                f"Child did not enter: parent status={current.status}, error={current.error}, metadata={current.metadata}")
        await asyncio.wait_for(asyncio.shield(worker), 2)
        waits = await self.context.execution_store.list_execution_waits(self.run.id)
        return waits[0]

    async def test_child_inherits_voice_origin_from_its_persisted_parent(self):
        self.run = await self.context.runtime_registry.create_execution(
            "wait-parent", {}, {"created_by": "owner", "type": "conversation"}, conversation_voice_origin=True,
        )
        wait = await self.suspend_parent()
        child = await self.context.execution_store.get_execution(wait.metadata["child_execution_id"])
        self.assertIs(child.metadata.get("conversation_voice_origin"), True)

    async def test_external_event_and_direct_resolution_cannot_invent_child_completion(self):
        from app.services.execution_waits import ExecutionWaitConflictError
        wait = await self.suspend_parent()
        service = ExecutionWaitService(self.context)
        result = await service.wake_event(correlation_key=wait.correlation_key, event_id="invented",
                                          event_payload={"child_status": "completed"})
        self.assertEqual(result["matched"], 0)
        with self.assertRaisesRegex(ExecutionWaitConflictError, "has not finished"):
            await service.resolve_wait(execution_id=self.run.id, wait_id=wait.id,
                                       resolution_key="invented", resolution_payload={"child_status": "completed"})
        self.assertEqual((await self.context.execution_store.get_execution(self.run.id)).status,
                         ExecutionStatus.WAITING_FOR_EVENT)

    async def test_stop_closes_wait_cancels_child_and_never_wakes_parent(self):
        from app.domain import ExecutionWaitStatus
        wait = await self.suspend_parent()
        await self.context.control_plane.cancel(self.run.id)
        self.release_child.set()
        await ExecutionWaitService(self.context).wake_due_waits()
        self.assertEqual((await self.context.execution_store.get_execution(self.run.id)).status,
                         ExecutionStatus.CANCELLED)
        self.assertEqual((await self.context.execution_store.get_execution(wait.metadata["child_execution_id"])).status,
                         ExecutionStatus.CANCELLED)
        self.assertEqual((await self.context.execution_store.get_execution_wait(wait.id)).status,
                         ExecutionWaitStatus.CANCELLED)
        self.assertNotIn(self.run.id, self.context.control_plane._tasks)

    async def test_parent_stop_closes_child_approval_and_refuses_a_late_decision(self):
        child = await self.context.workflow_repo.get("wait-child")
        task = TaskDefinition(id="child-review", name="Review first", description="Require approval before work.",
                              agent_id="child-agent", human_approval_required=True)
        child.task_definitions = [task]
        child.nodes[0].task_id = task.id
        await self.context.runtime_registry.register_workflow(child)
        controls = self.context.control_plane
        await controls.queue_start(self.run.id)
        parent_worker = controls._tasks[self.run.id]
        await self.wait_status(self.run.id, ExecutionStatus.WAITING_FOR_EVENT)
        parent_wait = (await self.context.execution_store.list_execution_waits(self.run.id))[0]
        child_id = parent_wait.metadata["child_execution_id"]
        awaiting = await self.wait_status(child_id, ExecutionStatus.WAITING_FOR_APPROVAL)
        pending = awaiting.metadata["pending_approval"]
        await controls.cancel(self.run.id)

        stopped = await self.wait_status(child_id, ExecutionStatus.CANCELLED)
        self.assertNotIn("pending_approval", stopped.metadata)
        receipt = await self.context.execution_store.get_approval_request(pending["request_id"])
        self.assertEqual(receipt["status"], "cancelled")
        self.assertFalse(await controls.approve(child_id, pending["tool_id"]))
        self.assertFalse(await controls.reject(child_id, pending["tool_id"]))
        await ExecutionWaitService(self.context).wake_due_waits()
        self.assertFalse(self.child_entered.is_set())
        await asyncio.wait_for(asyncio.shield(parent_worker), 2)
        self.assertNotIn(self.run.id, controls._tasks)

    async def test_pause_closes_wait_cancels_child_and_prevents_automatic_resume(self):
        wait = await self.suspend_parent()
        await self.context.control_plane.pause(self.run.id)
        self.release_child.set()
        await ExecutionWaitService(self.context).wake_due_waits()
        self.assertEqual((await self.context.execution_store.get_execution(self.run.id)).status, ExecutionStatus.PAUSED)
        self.assertEqual((await self.context.execution_store.get_execution(wait.metadata["child_execution_id"])).status,
                         ExecutionStatus.CANCELLED)
        self.assertNotIn(self.run.id, self.context.control_plane._tasks)

    async def test_deadline_cancels_child_and_keeps_parent_paused(self):
        from datetime import timedelta
        from app.core.time import utc_now
        from app.domain import ExecutionWaitStatus
        wait = await self.suspend_parent()
        # Give the saved wait a deadline through its persistence boundary.
        # In-memory store retains the domain object; no wall-clock sleep needed.
        wait.deadline_at = utc_now() - timedelta(seconds=1)
        await ExecutionWaitService(self.context).wake_due_waits()
        self.assertEqual((await self.context.execution_store.get_execution(self.run.id)).status, ExecutionStatus.PAUSED)
        self.assertEqual((await self.context.execution_store.get_execution(wait.metadata["child_execution_id"])).status,
                         ExecutionStatus.CANCELLED)
        self.assertEqual((await self.context.execution_store.get_execution_wait(wait.id)).status,
                         ExecutionWaitStatus.EXPIRED)

    async def test_reconciler_defers_healthy_checkpoint_writer_and_wakes_only_once(self):
        from app.core.time import utc_now
        wait = await self.suspend_parent()
        self.release_child.set()
        await self.wait_status(wait.metadata["child_execution_id"], ExecutionStatus.COMPLETED)
        parent = await self.context.execution_store.get_execution(self.run.id)
        parent.worker_id = "fixture-checkpoint-writer"
        parent.last_heartbeat_at = utc_now()
        await self.context.execution_store.update_execution(parent)
        service = ExecutionWaitService(self.context)
        result = await service.wake_due_waits()
        self.assertEqual(result["items"], [])
        parent.worker_id = None
        await self.context.execution_store.update_execution(parent)
        first = await service.wake_due_waits()
        self.assertTrue(first["items"][0]["resumed"])
        await self.wait_status(parent.id, ExecutionStatus.COMPLETED)
        second = await service.wake_due_waits()
        self.assertEqual(second["items"], [])

    async def test_changed_child_owner_does_not_wake_or_cancel_another_users_run(self):
        wait = await self.suspend_parent()
        child = await self.context.execution_store.get_execution(wait.metadata["child_execution_id"])
        child.created_by = "other-owner"
        await self.context.execution_store.update_execution(child)
        result = await ExecutionWaitService(self.context).wake_due_waits()
        self.assertIn("error", result["items"][0])
        self.assertEqual((await self.context.execution_store.get_execution(self.run.id)).status,
                         ExecutionStatus.WAITING_FOR_EVENT)
        self.assertNotEqual(child.status, ExecutionStatus.CANCELLED)

    async def test_agent_child_wait_resumes_saved_transcript_with_original_task_budget(self):
        from app.llm.base import ModelToolCall
        class ParentModel:
            def __init__(self, profile, env): pass

            def count_tokens(self, messages, **kwargs): return 1

            async def agenerate_text(self, messages, **kwargs):
                if any(message.role == "tool" and message.name == "run_workflow" for message in messages):
                    return ModelResponse(content="Parent used saved child result", provider="parent-fake",
                                         model="fixture")
                return ModelResponse(content=None, tool_calls=[ModelToolCall(id="saved-child-call", name="run_workflow",
                                                                             arguments={"workflow_id": "wait-child",
                                                                                        "input_payload": {}})],
                                     provider="parent-fake", model="fixture")

        self.context.llm_provider_registry.register("parent_fake", ParentModel)
        await self.context.runtime_registry.register_model_profile(
            ModelProfileDefinition(id="parent-model", name="Parent fixture",
                                   provider="parent-fake", model="fixture", supports_tools=True))
        parent = WorkflowDefinition(id="agent-wait-parent", name="Agent parent", entrypoint="agent",
                                    metadata={"created_by": "owner"},
                                    agent_definitions=[AgentDefinition(id="parent-agent", name="Parent",
                                                                       model_profile_id="parent-model",
                                                                       tool_ids=["agency.workflow.run"])],
                                    nodes=[WorkflowNodeDefinition(id="agent", name="Parent", node_type="agent",
                                                                  agent_id="parent-agent",
                                                                  config={"timeout_seconds": 30})])
        await self.context.runtime_registry.register_workflow(parent)
        self.run = await self.context.runtime_registry.create_execution(parent.id, {}, {"created_by": "owner"})
        wait = await self.suspend_parent()
        saved = await self.context.execution_store.get_execution(self.run.id)
        original_budget = saved.metadata["child_wait_task_budget"]
        self.assertEqual(original_budget["deadline_at"], wait.deadline_at.isoformat())
        self.assertEqual(original_budget["attempt"], 1)
        self.release_child.set()
        await self.wait_status(wait.metadata["child_execution_id"], ExecutionStatus.COMPLETED)
        await ExecutionWaitService(self.context).wake_due_waits()
        result = await self.wait_status(self.run.id, ExecutionStatus.COMPLETED)
        self.assertEqual(result.output_payload["final_output"], "Parent used saved child result")
        self.assertEqual(result.metadata["child_wait_task_budget"], original_budget)
        children = [item for item in await self.context.execution_store.list_executions()
                    if item.trigger_payload.get("parent_execution_id") == self.run.id]
        self.assertEqual(len(children), 1)

    async def test_direct_wait_cancellation_also_cancels_its_child(self):
        from app.domain import ExecutionWaitStatus
        wait = await self.suspend_parent()
        await ExecutionWaitService(self.context).resolve_wait(execution_id=self.run.id, wait_id=wait.id,
                                                              resolution_key="owner-cancel",
                                                              status=ExecutionWaitStatus.CANCELLED, resume=False)
        self.assertEqual((await self.context.execution_store.get_execution(self.run.id)).status, ExecutionStatus.PAUSED)
        self.assertEqual((await self.context.execution_store.get_execution(wait.metadata["child_execution_id"])).status,
                         ExecutionStatus.CANCELLED)

    async def test_reconciler_recovers_when_dispatch_fails_after_wait_resolution(self):
        from unittest.mock import AsyncMock, patch
        wait = await self.suspend_parent()
        self.release_child.set()
        await self.wait_status(wait.metadata["child_execution_id"], ExecutionStatus.COMPLETED)
        service = ExecutionWaitService(self.context)
        with patch.object(self.context.control_plane, "dispatch_queued_continuation",
                          new=AsyncMock(side_effect=RuntimeError("Synthetic dispatch interruption"))):
            first = await service.wake_due_waits()
        self.assertIn("error", first["items"][0])
        # A new service must complete the durable continuation, without another
        # event or another child launch, after the transient dispatch failure.
        await ExecutionWaitService(self.context).wake_due_waits()
        result = await self.wait_status(self.run.id, ExecutionStatus.COMPLETED)
        self.assertEqual(result.output_payload["node_outputs"]["child"]["execution_id"],
                         wait.metadata["child_execution_id"])

    async def interrupted_handoff(self, boundary):
        from unittest.mock import AsyncMock, patch
        wait = await self.suspend_parent()
        self.release_child.set()
        await self.wait_status(wait.metadata["child_execution_id"], ExecutionStatus.COMPLETED)
        service = ExecutionWaitService(self.context)
        target, name = ((self.context.execution_store, "resolve_execution_wait") if boundary == "before_ledger"
                        else (ExecutionWaitService, "_continue_child_wait") if boundary == "after_ledger"
        else (ExecutionWaitService, "_emit") if boundary == "ready"
        else (self.context.control_plane, "dispatch_queued_continuation"))
        with patch.object(target, name, new=AsyncMock(side_effect=RuntimeError("Synthetic handoff interruption"))):
            result = await service.wake_due_waits()
        self.assertIn("error", result["items"][0])
        return wait

    async def test_intent_recovers_interruption_before_ledger_claim(self):
        await self.interrupted_handoff("before_ledger")
        await ExecutionWaitService(self.context).wake_due_waits()
        await self.wait_status(self.run.id, ExecutionStatus.COMPLETED)

    async def test_intent_recovers_interruption_after_ledger_claim(self):
        await self.interrupted_handoff("after_ledger")
        await ExecutionWaitService(self.context).wake_due_waits()
        await self.wait_status(self.run.id, ExecutionStatus.COMPLETED)

    async def test_pause_after_resolved_ledger_invalidates_automatic_continuation(self):
        await self.interrupted_handoff("after_ledger")
        await self.context.control_plane.pause(self.run.id)
        await ExecutionWaitService(self.context).wake_due_waits()
        result = await self.context.execution_store.get_execution(self.run.id)
        self.assertEqual(result.status, ExecutionStatus.PAUSED)
        self.assertNotIn("child_wait_continuation", result.metadata)
        self.assertNotIn("active_wait", result.metadata)
        self.assertNotIn(result.id, self.context.control_plane._tasks)

    async def test_stop_after_queued_handoff_prevents_recovery_dispatch(self):
        await self.interrupted_handoff("queued")
        await self.context.control_plane.cancel(self.run.id)
        await ExecutionWaitService(self.context).wake_due_waits()
        result = await self.context.execution_store.get_execution(self.run.id)
        self.assertEqual(result.status, ExecutionStatus.CANCELLED)
        self.assertNotIn("child_wait_continuation", result.metadata)
        self.assertNotIn("active_wait", result.metadata)
        self.assertNotIn(result.id, self.context.control_plane._tasks)

    async def test_pause_wins_while_wait_resolution_is_in_flight(self):
        from unittest.mock import patch
        from app.domain import ExecutionWaitStatus
        wait = await self.suspend_parent()
        self.release_child.set()
        await self.wait_status(wait.metadata["child_execution_id"], ExecutionStatus.COMPLETED)
        entered, release = asyncio.Event(), asyncio.Event()
        original = self.context.execution_store.resolve_execution_wait

        async def delayed(wait_id, **kwargs):
            if kwargs["status"] == ExecutionWaitStatus.RESOLVED:
                entered.set()
                await release.wait()
            return await original(wait_id, **kwargs)

        with patch.object(self.context.execution_store, "resolve_execution_wait", side_effect=delayed):
            waking = asyncio.create_task(ExecutionWaitService(self.context).wake_due_waits())
            try:
                await asyncio.wait_for(entered.wait(), 3)
                await self.context.control_plane.pause(self.run.id)
            finally:
                release.set()
                await asyncio.wait_for(waking, 3)
        await ExecutionWaitService(self.context).wake_due_waits()
        result = await self.context.execution_store.get_execution(self.run.id)
        self.assertEqual(result.status, ExecutionStatus.PAUSED)
        self.assertNotIn("child_wait_continuation", result.metadata)
        self.assertNotIn("active_wait", result.metadata)
        self.assertNotIn(result.id, self.context.control_plane._tasks)

    async def test_ready_intent_recovers_when_event_append_interrupts_handoff(self):
        await self.interrupted_handoff("ready")
        result = await self.context.execution_store.get_execution(self.run.id)
        self.assertEqual(result.status, ExecutionStatus.PAUSED)
        self.assertEqual(result.metadata["child_wait_continuation"]["phase"], "ready")
        await ExecutionWaitService(self.context).wake_due_waits()
        await self.wait_status(self.run.id, ExecutionStatus.COMPLETED)

    async def test_done_worker_handle_does_not_hide_a_recoverable_queued_handoff(self):
        await self.interrupted_handoff("queued")
        stopped_worker = asyncio.create_task(asyncio.sleep(0))
        await stopped_worker
        self.context.control_plane._tasks[self.run.id] = stopped_worker
        await ExecutionWaitService(self.context).wake_due_waits()
        await self.wait_status(self.run.id, ExecutionStatus.COMPLETED)

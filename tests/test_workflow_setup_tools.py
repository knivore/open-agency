import unittest

from app.api.context import create_test_api_context
from app.domain import Execution, UserDefinition
from app.services.agent_tools import persona_system_tool_definitions, operator_system_tool_definitions, \
    goal_system_tool_definitions
from app.tools.executors.base import ToolExecutionContext
from app.tools.executors.workflow_tool import WorkflowToolExecutor
from app.tools.runtime.executor import ToolRuntimeExecutor


class WorkflowSetupToolTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.context = create_test_api_context()
        await self.context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
        await self.context.execution_store.save_execution(
            Execution(id="owned-run", workflow_id="workflow", runtime_adapter_id="native", created_by="owner"))
        self.execution_context = ToolExecutionContext(execution_id="owned-run", workflow_id="workflow",
                                                      api_tool_runtime_executor=ToolRuntimeExecutor(
                                                          context=self.context))
        self.executor = WorkflowToolExecutor()

    def _bind_child_runtime_fixture(self, runtime):
        """Keep storage/control tests independent of actual worker dispatch.

        These mocked queue receipts are not isolation or worker evidence; the
        separate isolation-routing and native-engine journeys exercise those.
        """
        from unittest.mock import AsyncMock
        self.execution_context.runtime_registry = runtime
        self.context.control_plane.queue_start = AsyncMock(side_effect=runtime.start_execution)

    async def test_workflow_list_exact_name_preserves_visibility_duplicates_and_stop(self):
        from jsonschema import ValidationError, validate
        from unittest.mock import patch
        from app.domain import WorkflowDefinition
        from app.services.agent_tools import workflow_system_tool_definitions
        from app.services.conversations.core import ConversationService

        for key, name, visible in (("a", "Field Notes", True), ("b", "Field Notes", True),
                                   ("c", "Field Notes West", True), ("d", "Personal", False)):
            await self.context.workflow_repo.save(WorkflowDefinition(
                id=key, name=name, entrypoint="manual", description="Unneeded detail",
                metadata={"visible_to_main_agent": visible}))
        tool = next(t for t in workflow_system_tool_definitions() if t.id == "agency.workflow.list")
        args = {"name": " Field NOTES "}
        service = ConversationService(self.context)

        async def lookup(arguments):
            reply = await service._execute_conversation_workflow_tool(
                profile=None, conversation_id="chat", tool=tool, arguments=arguments, origin_message_id="question")
            return reply["result"]["workflows"]

        expected = [{"id": key, "name": "Field Notes"} for key in ("a", "b")]
        self.assertCountEqual(await lookup(args), expected)
        self.assertEqual(await lookup({"name": "personal"}), [])
        self.assertEqual(await lookup({"name": "Field"}), [])
        self.assertEqual(await lookup({"name": "*"}), [])
        self.assertEqual({w["id"] for w in await lookup({})}, {"a", "b", "c"})
        validate(args, tool.input_schema)
        for invalid in ("", "  ", None, [], 1):
            with self.assertRaises(ValidationError):
                validate({"name": invalid}, tool.input_schema)

        self.execution_context.runtime_registry = self.context.runtime_registry
        result = await self.executor.aexecute(tool, args, self.execution_context)
        self.assertEqual(result["count"], 2)
        self.assertCountEqual(result["workflows"], expected)
        with patch("app.services.workflow_proposals.execution_can_propose", side_effect=[True, False]):
            blocked = await self.executor.aexecute(tool, args, self.execution_context)
        self.assertEqual(blocked["status"], "blocked")
        self.assertNotIn("workflows", blocked)

    async def test_runtime_routes_each_family_with_execution_owner(self):
        persona = next(tool for tool in persona_system_tool_definitions() if tool.id == "agency.persona.prepare")
        result = await self.executor.aexecute(persona, {"action": "create", "name": "Review assistant"},
                                              self.execution_context)
        self.assertEqual(result["persona"]["created_by_user_id"], "owner")
        operator = next(tool for tool in operator_system_tool_definitions() if tool.id == "agency.operator.prepare")
        result = await self.executor.aexecute(operator, {"action": "create", "workspace_id": "personal",
                                                         "payload": {"name": "Review", "purpose": "Review notes"}},
                                              self.execution_context)
        self.assertEqual(result["record"]["operator"]["created_by_actor_id"], "owner")
        inspector = next(tool for tool in operator_system_tool_definitions() if tool.id == "agency.operator.inspect")
        readiness = await self.executor.aexecute(inspector, {"action": "readiness", "workspace_id": "personal",
                                                             "operator_id": result["record"]["id"]},
                                                 self.execution_context)
        self.assertEqual(readiness["status"], "ok")
        self.assertFalse(readiness["modes"]["event"]["ready"])
        self.assertFalse(readiness["persisted"])
        goal = next(tool for tool in goal_system_tool_definitions() if tool.id == "agency.goal.create")
        result = await self.executor.aexecute(goal, {"objective": "Review notes"}, self.execution_context)
        self.assertEqual(result["goal"]["owner_actor"], "owner")

    async def test_schedule_tool_uses_verified_actor_for_chat_and_workflow(self):
        from app.tools.cli_discovery import list_builtin_tool_definitions
        from app.domain import GoalDefinition, GoalStatus
        schedule_tool = next(tool for tool in list_builtin_tool_definitions()
                             if tool.id == "agency.schedule.create")
        goal = await self.context.goal_repo.create(GoalDefinition(
            objective="Owner-bound schedule", status=GoalStatus.ACTIVE, owner_actor="owner"))
        schedule_payload = {
            "name": "Owner-bound trial", "workflow_id": "workflow",
            "trigger_type": "manual", "enabled": False,
            "metadata": {"goal": {"mode": "continue", "goal_id": goal.id}},
        }
        # Workflow agents derive identity from the saved execution.
        result = await self.executor.aexecute(schedule_tool, {"schedule": schedule_payload}, self.execution_context)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["schedule"]["metadata"]["schedule_owner_actor"], "owner")
        # Chat sessions carry the authenticated conversation owner explicitly.
        chat_context = ToolExecutionContext(
            execution_id="conversation-tool-trial", actor_user_id="owner",
            api_tool_runtime_executor=ToolRuntimeExecutor(context=self.context))
        result = await self.executor.aexecute(schedule_tool, {"schedule": schedule_payload}, chat_context)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["schedule"]["metadata"]["schedule_owner_actor"], "owner")
        # A workflow cannot override persisted execution identity with a field
        # supplied by a caller or model.
        self.execution_context.actor_user_id = "foreign"
        result = await self.executor.aexecute(schedule_tool, {"schedule": schedule_payload}, self.execution_context)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["schedule"]["metadata"]["schedule_owner_actor"], "owner")

    async def test_schedule_read_tools_hide_other_and_ownerless_schedules(self):
        from app.services.schedules import ScheduleService
        service = ScheduleService(self.context)
        payload = {"name": "Private", "workflow_id": "workflow", "trigger_type": "manual"}
        owned = await service.create_schedule(payload, actor="owner")
        foreign = await service.create_schedule(payload, actor="foreign")
        legacy = await service.create_schedule(payload)
        runtime = ToolRuntimeExecutor(context=self.context)
        listed = await runtime.run_async("agency.schedule.list", {}, actor="owner")
        self.assertEqual([item["id"] for item in listed.result["items"]], [owned.id])
        self.assertNotIn(foreign.id, [item["id"] for item in listed.result["items"]])
        self.assertNotIn(legacy.id, [item["id"] for item in listed.result["items"]])
        for schedule_id in (foreign.id, legacy.id):
            hidden = await runtime.run_async("agency.schedule.get", {"schedule_id": schedule_id}, actor="owner")
            self.assertEqual(hidden.result["status"], "error")

    async def test_unowned_or_wrong_workflow_cannot_use_setup_tools(self):
        tool = next(tool for tool in persona_system_tool_definitions() if tool.id == "agency.persona.prepare")
        self.execution_context.workflow_id = "foreign-workflow"
        result = await self.executor.aexecute(tool, {"action": "create", "name": "Blocked"}, self.execution_context)
        self.assertEqual(result["status"], "blocked")
        self.execution_context.workflow_id = "workflow"
        self.execution_context.execution_id = "missing-run"
        result = await self.executor.aexecute(tool, {"action": "create", "name": "Blocked"}, self.execution_context)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(await self.context.persona_repo.list(), [])

    async def test_child_run_inherits_owner_and_goal_and_is_linked(self):
        from app.services.goals import GoalService
        from app.domain import ExecutionStatus
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        await self._owned_child_definition()
        goal = await GoalService(self.context).create_goal({"objective": "Review", "owner_actor": "owner"})
        parent = await self.context.execution_store.get_execution("owned-run")
        parent.goal_id = goal.id
        parent.status = ExecutionStatus.RUNNING
        await self.context.execution_store.save_execution(parent)

        async def create(workflow_id, payload, trigger, *, goal_id):
            child = Execution(id="child-run", workflow_id=workflow_id, runtime_adapter_id="native",
                              created_by=trigger["created_by"], goal_id=goal_id, status=ExecutionStatus.COMPLETED)
            await self.context.execution_store.save_execution(child)
            return child

        runtime = SimpleNamespace(create_execution=AsyncMock(side_effect=create),
                                  start_execution=AsyncMock(side_effect=self.context.execution_store.get_execution))
        self._bind_child_runtime_fixture(runtime)
        child = await self.executor._start_child_workflow("child-workflow", {}, self.execution_context)
        self.assertEqual(child.created_by, "owner")
        self.assertEqual(child.goal_id, goal.id)
        self.assertIn(child.id, (await self.context.goal_repo.get(goal.id)).execution_ids)
        self.assertEqual(runtime.create_execution.call_args.args[2]["parent_execution_id"], parent.id)

    async def test_parent_stop_during_child_creation_prevents_start(self):
        from app.domain import ExecutionStatus
        from app.runtime.native.errors import ToolExecutionError
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch
        await self._owned_child_definition()

        async def create(workflow_id, payload, trigger, *, goal_id):
            child = Execution(id="interrupted-child", workflow_id=workflow_id, runtime_adapter_id="native",
                              created_by=trigger["created_by"])
            await self.context.execution_store.save_execution(child)
            parent = await self.context.execution_store.get_execution("owned-run")
            parent.status = ExecutionStatus.CANCELLING
            await self.context.execution_store.save_execution(parent)
            return child

        runtime = SimpleNamespace(create_execution=AsyncMock(side_effect=create), start_execution=AsyncMock())
        self._bind_child_runtime_fixture(runtime)
        with patch.object(self.context.control_plane, "cancel", new=AsyncMock()) as cancel:
            with self.assertRaises(ToolExecutionError):
                await self.executor._start_child_workflow("child-workflow", {}, self.execution_context)
        runtime.start_execution.assert_not_awaited()
        cancel.assert_awaited_once_with("interrupted-child")

    async def _owned_child_definition(self, **metadata):
        from app.domain import WorkflowDefinition
        workflow = WorkflowDefinition(id="child-workflow", name="Child", entrypoint="node",
                                      metadata={"created_by": "owner", **metadata})
        await self.context.workflow_repo.save(workflow)
        return workflow

    async def test_child_wait_is_not_returned_as_finished_work(self):
        import asyncio
        from app.domain import ExecutionStatus
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        await self._owned_child_definition()
        entered = asyncio.Event()

        async def create(workflow_id, payload, trigger, *, goal_id):
            child = Execution(id="waiting-child", workflow_id=workflow_id, runtime_adapter_id="native",
                              created_by="owner",
                              status=ExecutionStatus.WAITING_FOR_APPROVAL, trigger_payload=trigger)
            await self.context.execution_store.save_execution(child)
            return child

        async def start(execution_id):
            entered.set()
            return await self.context.execution_store.get_execution(execution_id)

        self._bind_child_runtime_fixture(SimpleNamespace(create_execution=AsyncMock(side_effect=create),
                                                         start_execution=AsyncMock(side_effect=start)))
        running = asyncio.create_task(self.executor._start_child_workflow("child-workflow", {}, self.execution_context))
        try:
            await asyncio.wait_for(entered.wait(), 2)
            await asyncio.sleep(0.05)
            self.assertFalse(running.done(), "A pending child is not completion evidence")
            child = await self.context.execution_store.get_execution("waiting-child")
            child.status = ExecutionStatus.COMPLETED
            child.output_payload = {"final_output": "verified synthetic child output"}
            await self.context.execution_store.update_execution(child)
            result = await asyncio.wait_for(running, 2)
            self.assertEqual(result.output_payload["final_output"], "verified synthetic child output")
        finally:
            if not running.done(): running.cancel()
            await asyncio.gather(running, return_exceptions=True)

    async def test_child_launch_cannot_borrow_foreign_workflow_or_actor_hint(self):
        from app.runtime.native.errors import ToolExecutionError
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        await self._owned_child_definition(created_by="other")
        runtime = SimpleNamespace(create_execution=AsyncMock(), start_execution=AsyncMock())
        self._bind_child_runtime_fixture(runtime)
        with self.assertRaises(ToolExecutionError):
            await self.executor._start_child_workflow("child-workflow", {}, self.execution_context)
        await self._owned_child_definition()
        self.execution_context.actor_user_id = "other"
        with self.assertRaises(ToolExecutionError):
            await self.executor._start_child_workflow("child-workflow", {}, self.execution_context)
        runtime.create_execution.assert_not_awaited()

    async def _waiting_child_control_trial(self, *, goal_pause=False, caller_cancel=False):
        import asyncio
        from app.domain import ExecutionStatus
        from app.domain.goals import GoalStatus
        from app.services.goals import GoalService
        from app.runtime.native.errors import ToolExecutionError
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch
        await self._owned_child_definition()
        if goal_pause:
            goal = await GoalService(self.context).create_goal(
                {"objective": "Pause synthetic child", "owner_actor": "owner"})
            parent = await self.context.execution_store.get_execution("owned-run")
            parent.goal_id = goal.id
            await self.context.execution_store.update_execution(parent)
        entered = asyncio.Event()

        async def create(workflow_id, payload, trigger, *, goal_id):
            child = Execution(id="controlled-child", workflow_id=workflow_id, runtime_adapter_id="native",
                              created_by="owner",
                              goal_id=goal_id, status=ExecutionStatus.WAITING_FOR_APPROVAL, trigger_payload=trigger)
            await self.context.execution_store.save_execution(child)
            return child

        async def start(execution_id):
            entered.set()
            return await self.context.execution_store.get_execution(execution_id)

        self._bind_child_runtime_fixture(SimpleNamespace(create_execution=AsyncMock(side_effect=create),
                                                         start_execution=AsyncMock(side_effect=start)))
        with patch.object(self.context.control_plane, "cancel", new=AsyncMock()) as cancel:
            running = asyncio.create_task(
                self.executor._start_child_workflow("child-workflow", {}, self.execution_context))
            try:
                await asyncio.wait_for(entered.wait(), 2)
                if caller_cancel:
                    running.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await running
                else:
                    if goal_pause:
                        goal.status = GoalStatus.PAUSED
                        await self.context.goal_repo.save(goal)
                    else:
                        parent = await self.context.execution_store.get_execution("owned-run")
                        parent.status = ExecutionStatus.CANCELLING
                        await self.context.execution_store.update_execution(parent)
                    with self.assertRaises(ToolExecutionError):
                        await asyncio.wait_for(running, 2)
                cancel.assert_awaited_once_with("controlled-child")
            finally:
                if not running.done(): running.cancel()
                await asyncio.gather(running, return_exceptions=True)

    async def test_parent_stop_cancels_child_while_waiting_for_human_approval(self):
        await self._waiting_child_control_trial()

    async def test_parent_goal_pause_cancels_child_while_waiting(self):
        await self._waiting_child_control_trial(goal_pause=True)

    async def test_caller_timeout_or_cancellation_requests_child_cleanup(self):
        await self._waiting_child_control_trial(caller_cancel=True)

    async def test_protected_child_requests_durable_review_before_creation(self):
        from app.runtime.native.approvals import ApprovalManager
        from app.runtime.native.errors import ExecutionApprovalSuspendedError
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        await self._owned_child_definition(protected_execution=True)
        self.execution_context.approval_manager = ApprovalManager(self.context.execution_store)
        self._bind_child_runtime_fixture(SimpleNamespace(create_execution=AsyncMock(), start_execution=AsyncMock()))
        with self.assertRaises(ExecutionApprovalSuspendedError):
            await self.executor._start_child_workflow("child-workflow", {}, self.execution_context)
        self.execution_context.runtime_registry.create_execution.assert_not_awaited()
        pending = (await self.context.execution_store.get_execution("owned-run")).metadata["pending_approval"]
        self.assertEqual(pending["tool_id"], "child-workflow:child-workflow")
        self.assertTrue(pending["payload"]["workflow_fingerprint"])

    async def test_child_ancestry_prevents_recursive_fresh_execution_budgets(self):
        from app.runtime.native.errors import ToolExecutionError
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        await self._owned_child_definition()
        parent = await self.context.execution_store.get_execution("owned-run")
        parent.trigger_payload = {"parent_execution_id": "ancestor"}
        await self.context.execution_store.update_execution(parent)
        await self.context.execution_store.save_execution(
            Execution(id="ancestor", workflow_id="child-workflow", runtime_adapter_id="native", created_by="owner"))
        runtime = SimpleNamespace(create_execution=AsyncMock(), start_execution=AsyncMock())
        self._bind_child_runtime_fixture(runtime)
        with self.assertRaisesRegex(ToolExecutionError, "Recursive"):
            await self.executor._start_child_workflow("child-workflow", {}, self.execution_context)
        runtime.create_execution.assert_not_awaited()

    async def test_actual_native_child_approval_wait_returns_only_persisted_completion(self):
        await self._actual_native_child_journey()

    async def test_actual_native_child_wait_is_cancelled_when_parent_stops(self):
        await self._actual_native_child_journey(cancel_parent=True)

    async def test_subworkflow_node_tracks_child_human_wait_until_completion(self):
        await self._actual_native_child_journey(graph_parent=True)

    async def test_subworkflow_node_stop_cancels_child_human_wait(self):
        await self._actual_native_child_journey(graph_parent=True, cancel_parent=True)

    async def _actual_native_child_journey(self, *, cancel_parent=False, graph_parent=False):
        import asyncio
        from app.domain import AgentDefinition, TaskDefinition, WorkflowDefinition, WorkflowNodeDefinition, \
            ModelProfileDefinition, ExecutionStatus
        from app.llm.base import ModelResponse
        class FixtureModel:
            def __init__(self, profile, env): pass

            def count_tokens(self, messages, **kwargs): return 1

            async def agenerate_text(self, messages, **kwargs):
                return ModelResponse(content="Actual synthetic child answer", provider="fake", model="fixture")

        self.context.llm_provider_registry.register("fake", FixtureModel)
        await self.context.runtime_registry.register_model_profile(
            ModelProfileDefinition(id="child-model", name="Fixture", provider="fake", model="fixture"))
        workflow = WorkflowDefinition(id="child-workflow", name="Child", entrypoint="node",
                                      metadata={"created_by": "owner"},
                                      agent_definitions=[AgentDefinition(id="child-agent", name="Child",
                                                                         model_profile_id="child-model")],
                                      task_definitions=[
                                          TaskDefinition(id="child-task", name="Review", description="Synthetic",
                                                         agent_id="child-agent", human_approval_required=True)],
                                      nodes=[WorkflowNodeDefinition(id="node", name="Review", node_type="task",
                                                                    task_id="child-task")])
        await self.context.runtime_registry.register_workflow(workflow)
        self.execution_context.runtime_registry = self.context.runtime_registry
        parent_id = "owned-run"
        if graph_parent:
            parent_workflow = WorkflowDefinition(id="graph-parent", name="Graph parent", entrypoint="child",
                                                 metadata={"created_by": "owner"},
                                                 nodes=[WorkflowNodeDefinition(id="child", name="Child",
                                                                               node_type="subworkflow",
                                                                               config={"workflow_id": workflow.id})])
            await self.context.runtime_registry.register_workflow(parent_workflow)
            parent = await self.context.runtime_registry.create_execution(parent_workflow.id, {},
                                                                          {"created_by": "owner"})
            parent_id = parent.id
            running = asyncio.create_task(self.context.runtime_registry.start_execution(parent_id))
        else:
            running = asyncio.create_task(
                self.executor._start_child_workflow("child-workflow", {}, self.execution_context))
        try:
            child = None
            for _ in range(100):
                children = [run for run in await self.context.execution_store.list_executions() if
                            run.trigger_payload.get("parent_execution_id") == parent_id]
                if children and children[0].status == ExecutionStatus.WAITING_FOR_APPROVAL:
                    child = children[0]
                    break
                if running.done(): await running
                await asyncio.sleep(0.05)
            self.assertIsNotNone(child)
            if graph_parent:
                suspended = await asyncio.wait_for(running, 3)
                self.assertEqual(suspended.status, ExecutionStatus.WAITING_FOR_EVENT)
            else:
                self.assertFalse(running.done())
            if cancel_parent:
                from app.runtime.native.errors import ToolExecutionError
                if graph_parent:
                    await self.context.control_plane.cancel(parent_id)
                    result = await self.context.execution_store.get_execution(parent_id)
                    self.assertEqual(result.status, ExecutionStatus.CANCELLED, result.error)
                else:
                    parent = await self.context.execution_store.get_execution(parent_id)
                    parent.status = ExecutionStatus.CANCELLING
                    await self.context.execution_store.update_execution(parent)
                    with self.assertRaises(ToolExecutionError):
                        await asyncio.wait_for(running, 3)
                self.assertEqual((await self.context.execution_store.get_execution(child.id)).status,
                                 ExecutionStatus.CANCELLED)
                return
            pending = child.metadata["pending_approval"]
            self.assertTrue(await self.context.execution_engine.approval_manager.approve(execution_id=child.id,
                                                                                         tool_id=pending["tool_id"]))
            await self.context.runtime_registry.start_execution(child.id)
            if graph_parent:
                from app.services.execution_waits import ExecutionWaitService
                await ExecutionWaitService(self.context).wake_due_waits()
                worker = self.context.control_plane._tasks.get(parent_id)
                if worker:
                    await asyncio.wait_for(asyncio.shield(worker), 3)
                result = await self.context.execution_store.get_execution(parent_id)
            else:
                result = await asyncio.wait_for(running, 3)
            self.assertEqual(result.status, ExecutionStatus.COMPLETED)
            output = result.output_payload["node_outputs"]["child"]["output"] if graph_parent else result.output_payload
            self.assertEqual(output["final_output"], "Actual synthetic child answer")
            self.assertEqual(len([run for run in await self.context.execution_store.list_executions() if
                                  run.trigger_payload.get("parent_execution_id") == parent_id]), 1)
        finally:
            if not running.done(): running.cancel()
            await asyncio.gather(running, return_exceptions=True)

    async def test_child_dispatch_without_control_plane_fails_before_creation(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch
        from app.runtime.native.errors import ToolExecutionError
        runtime = SimpleNamespace(create_execution=AsyncMock(), start_execution=AsyncMock())
        self.execution_context.runtime_registry = runtime
        with patch.object(self.context, "control_plane", None):
            with self.assertRaisesRegex(ToolExecutionError, "execution controls"):
                await self.executor._start_child_workflow("child-workflow", {}, self.execution_context)
        runtime.create_execution.assert_not_awaited()
        runtime.start_execution.assert_not_awaited()

    async def test_child_dispatch_uses_control_plane_isolation_instead_of_inline_adapter(self):
        from app.domain import ExecutionStatus
        from unittest.mock import AsyncMock, patch
        await self._owned_child_definition()
        self.execution_context.runtime_registry = self.context.runtime_registry
        self.context.control_plane.execution_isolation_enabled = True

        async def isolated_worker(execution):
            child = await self.context.execution_store.get_execution(execution.id)
            child.status = ExecutionStatus.COMPLETED
            child.output_payload = {"actual_isolated_fixture_output": "finished"}
            await self.context.execution_store.update_execution(child)
            return child

        with patch.object(self.context.control_plane, "_prepare_isolated_runtime",
                          new=AsyncMock(side_effect=isolated_worker)) as isolated, \
                patch.object(self.context.runtime_registry, "start_execution",
                             new=AsyncMock(side_effect=AssertionError("Inline adapter bypassed isolation"))) as inline:
            result = await self.executor._start_child_workflow("child-workflow", {}, self.execution_context)
            self.assertEqual(result.status, ExecutionStatus.COMPLETED)
            self.assertEqual(result.output_payload, {"actual_isolated_fixture_output": "finished"})
            isolated.assert_awaited_once()
            inline.assert_not_awaited()
            children = [run for run in await self.context.execution_store.list_executions()
                        if run.trigger_payload.get("parent_execution_id") == "owned-run"]
            self.assertEqual(len(children), 1)

    async def test_native_workflow_run_preserves_canonical_input_and_adapter(self):
        from app.domain import ExecutionStatus
        from app.services.agent_tools import workflow_system_tool_definitions
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        await self._owned_child_definition()

        async def create(workflow_id, payload, trigger, *, goal_id, runtime_adapter_id):
            child = Execution(id="canonical-input-child", workflow_id=workflow_id,
                              runtime_adapter_id=runtime_adapter_id,
                              created_by="owner", status=ExecutionStatus.COMPLETED, input_payload=payload,
                              trigger_payload=trigger)
            await self.context.execution_store.save_execution(child)
            return child

        runtime = SimpleNamespace(workflow_repository=self.context.runtime_registry.workflow_repository,
                                  create_execution=AsyncMock(side_effect=create),
                                  start_execution=AsyncMock(side_effect=self.context.execution_store.get_execution))
        self._bind_child_runtime_fixture(runtime)
        tool = next(item for item in workflow_system_tool_definitions() if item.id == "agency.workflow.run")
        result = await self.executor.aexecute(tool, {"workflow_id": "child-workflow",
                                                     "input_payload": {"prompt": "required synthetic input"},
                                                     "runtime_adapter_id": "native"}, self.execution_context)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(runtime.create_execution.call_args.args[1], {"prompt": "required synthetic input"})
        self.assertEqual(runtime.create_execution.call_args.kwargs["runtime_adapter_id"], "native")

    async def test_protected_child_change_during_review_prevents_launch(self):
        from app.runtime.native.approvals import ApprovalDecision
        from app.runtime.native.errors import ToolExecutionError
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        await self._owned_child_definition(protected_execution=True)

        async def review(**kwargs):
            await self._owned_child_definition(protected_execution=True, changed=True)
            return ApprovalDecision(granted=True)

        self.execution_context.approval_manager = SimpleNamespace(request_approval=AsyncMock(side_effect=review))
        runtime = SimpleNamespace(create_execution=AsyncMock(), start_execution=AsyncMock())
        self._bind_child_runtime_fixture(runtime)
        with self.assertRaisesRegex(ToolExecutionError, "changed"):
            await self.executor._start_child_workflow("child-workflow", {}, self.execution_context)
        runtime.create_execution.assert_not_awaited()

    async def test_child_cancel_failure_is_saved_without_private_exception_details(self):
        import asyncio
        from app.domain import ExecutionStatus
        from app.runtime.native.errors import ToolExecutionError
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch
        await self._owned_child_definition()
        entered = asyncio.Event()

        async def create(workflow_id, payload, trigger, *, goal_id):
            child = Execution(id="cleanup-failure-child", workflow_id=workflow_id, runtime_adapter_id="native",
                              created_by="owner", status=ExecutionStatus.WAITING_FOR_APPROVAL)
            await self.context.execution_store.save_execution(child)
            return child

        async def start(execution_id):
            entered.set()
            return await self.context.execution_store.get_execution(execution_id)

        self._bind_child_runtime_fixture(SimpleNamespace(create_execution=AsyncMock(side_effect=create),
                                                         start_execution=AsyncMock(side_effect=start)))
        with patch.object(self.context.control_plane, "cancel",
                          new=AsyncMock(side_effect=RuntimeError("private worker details"))):
            running = asyncio.create_task(
                self.executor._start_child_workflow("child-workflow", {}, self.execution_context))
            await asyncio.wait_for(entered.wait(), 2)
            parent = await self.context.execution_store.get_execution("owned-run")
            parent.status = ExecutionStatus.CANCELLING
            await self.context.execution_store.update_execution(parent)
            with self.assertRaisesRegex(ToolExecutionError, "could not be confirmed"):
                await asyncio.wait_for(running, 2)
        receipt = (await self.context.execution_store.get_execution("owned-run")).metadata["child_control"]
        self.assertEqual(receipt["status"], "request_failed")
        self.assertNotIn("private worker", str(receipt))

    async def test_native_parent_tool_review_resumes_and_runs_protected_child_once(self):
        await self._native_parent_child_node_journey("tool")

    async def test_subworkflow_node_runs_protected_child_and_restores_completed_output(self):
        await self._native_parent_child_node_journey("subworkflow")

    async def _native_parent_child_node_journey(self, node_type):
        from app.domain import AgentDefinition, WorkflowDefinition, WorkflowNodeDefinition, ModelProfileDefinition, \
            ExecutionStatus
        from app.llm.base import ModelResponse
        class FixtureModel:
            def __init__(self, profile, env): pass

            def count_tokens(self, messages, **kwargs): return 1

            async def agenerate_text(self, messages, **kwargs):
                return ModelResponse(content="Protected child actual output", provider="fake", model="fixture")

        self.context.llm_provider_registry.register("fake", FixtureModel)
        await self.context.runtime_registry.register_model_profile(
            ModelProfileDefinition(id="protected-model", name="Fixture", provider="fake", model="fixture"))
        child = WorkflowDefinition(id="protected-child", name="Protected child", entrypoint="agent",
                                   metadata={"created_by": "owner", "protected_execution": True},
                                   agent_definitions=[
                                       AgentDefinition(id="agent", name="Fixture", model_profile_id="protected-model")],
                                   nodes=[WorkflowNodeDefinition(id="agent", name="Agent", node_type="agent",
                                                                 agent_id="agent")])
        parent = WorkflowDefinition(id="parent-workflow", name="Parent", entrypoint="run-child",
                                    metadata={"created_by": "owner"},
                                    nodes=[WorkflowNodeDefinition(id="run-child", name="Run protected child",
                                                                  node_type=node_type,
                                                                  tool_id="agency.workflow.run" if node_type == "tool" else None,
                                                                  config=({"arguments": {"workflow_id": child.id,
                                                                                         "input_payload": {
                                                                                             "prompt": "Synthetic"}}} if node_type == "tool"
                                                                          else {"workflow_id": child.id,
                                                                                "input_payload": {
                                                                                    "prompt": "Synthetic"}}))])
        if node_type == "subworkflow":
            from app.domain import WorkflowEdgeDefinition
            # Suspend after the child has finished, then reconstruct the engine.
            # The completed child node must be restored, not launched again.
            parent.agent_definitions = [
                AgentDefinition(id="parent-agent", name="Fixture", model_profile_id="protected-model")]
            parent.nodes.append(WorkflowNodeDefinition(id="after-child", name="Review child result", node_type="agent",
                                                       agent_id="parent-agent",
                                                       config={"human_approval_required": True}))
            parent.edges.append(
                WorkflowEdgeDefinition(source_node_id="run-child", target_node_id="after-child", edge_type="success"))
        await self.context.runtime_registry.register_workflow(child)
        await self.context.runtime_registry.register_workflow(parent)
        run = await self.context.runtime_registry.create_execution(parent.id, {}, {"created_by": "owner"})
        result = await self.context.runtime_registry.start_execution(run.id)
        self.assertEqual(result.status, ExecutionStatus.WAITING_FOR_APPROVAL, result.error)
        events = await self.context.execution_store.list_events(run.id)
        self.assertNotIn("tool.call.failed", [event.event_type.value for event in events])
        reviews = []
        for _ in range(3):
            if result.status != ExecutionStatus.WAITING_FOR_APPROVAL: break
            pending = result.metadata["pending_approval"]
            reviews.append(pending["tool_id"])
            self.assertTrue(await self.context.execution_engine.approval_manager.approve(execution_id=run.id,
                                                                                         tool_id=pending["tool_id"]))
            if node_type == "subworkflow":
                from app.runtime.native.engine import ExecutionEngine
                from app.runtime.native.approvals import ApprovalManager
                restored = ExecutionEngine(workflow_repository=self.context.workflow_repo,
                                           model_profile_repository=self.context.model_profile_repo,
                                           execution_store=self.context.execution_store,
                                           model_provider_registry=self.context.llm_provider_registry,
                                           approval_manager=ApprovalManager(self.context.execution_store))
                restored.agent_executor.tool_executor.tool_registry.runtime_registry = self.context.runtime_registry
                restored.agent_executor.tool_executor.tool_registry.api_tool_runtime_executor = ToolRuntimeExecutor(
                    context=self.context)
                result = await restored.start_execution(run.id)
            else:
                result = await self.context.runtime_registry.start_execution(run.id)
        self.assertEqual(result.status, ExecutionStatus.COMPLETED, result.error)
        if node_type == "subworkflow":
            self.assertEqual(len(reviews), 2,
                             "The downstream review proves child output was checkpointed before suspension")
        self.assertIn("child-workflow:protected-child", reviews)
        children = [item for item in await self.context.execution_store.list_executions() if
                    item.trigger_payload.get("parent_execution_id") == run.id]
        self.assertEqual(len(children), 1)
        self.assertEqual(result.output_payload["node_outputs"]["run-child"]["output"]["final_output"],
                         "Protected child actual output")

    async def test_subworkflow_missing_target_fails_instead_of_silently_completing(self):
        from app.domain import WorkflowDefinition, WorkflowNodeDefinition, ExecutionStatus
        parent = WorkflowDefinition(id="missing-subworkflow", name="Missing child", entrypoint="child",
                                    metadata={"created_by": "owner"},
                                    nodes=[WorkflowNodeDefinition(id="child", name="Child", node_type="subworkflow")])
        await self.context.runtime_registry.register_workflow(parent)
        run = await self.context.runtime_registry.create_execution(parent.id, {}, {"created_by": "owner"})
        result = await self.context.runtime_registry.start_execution(run.id)
        self.assertEqual(result.status, ExecutionStatus.FAILED)
        self.assertIn("workflow_id", result.output_payload["node_outputs"]["child"]["error"])
        children = [item for item in await self.context.execution_store.list_executions()
                    if item.trigger_payload.get("parent_execution_id") == run.id]
        self.assertEqual(children, [])

    async def test_subworkflow_validation_reports_invalid_configuration_before_execution(self):
        from app.domain import WorkflowDefinition, WorkflowNodeDefinition
        from app.services.workflow_validation import WorkflowValidationService
        validator = WorkflowValidationService(self.context)
        cases = [({}, "node.subworkflow.target.invalid"),
                 ({"workflow_id": "validation-parent"}, "node.subworkflow.recursive"),
                 ({"workflow_id": "child", "input_payload": []}, "node.subworkflow.input.invalid"),
                 ({"workflow_id": "child", "runtime_adapter_id": {}}, "node.subworkflow.adapter.invalid")]
        for config, expected in cases:
            with self.subTest(expected=expected):
                workflow = WorkflowDefinition(id="validation-parent", name="Validate child", entrypoint="child",
                                              nodes=[WorkflowNodeDefinition(id="child", name="Child",
                                                                            node_type="subworkflow", config=config)])
                result = await validator.validate(workflow)
                self.assertIn(expected, [issue["code"] for issue in result.validation_errors])
        valid = WorkflowDefinition(id="validation-parent", name="Validate child", entrypoint="child",
                                   nodes=[WorkflowNodeDefinition(id="child", name="Child", node_type="subworkflow",
                                                                 config={"workflow_id": "child", "input_payload": {},
                                                                         "runtime_adapter_id": "native"})])
        result = await validator.validate(valid)
        self.assertFalse([issue for issue in result.validation_errors if issue["code"].startswith("node.subworkflow.")])

    async def test_subworkflow_failed_child_routes_to_failure_recovery(self):
        await self._subworkflow_failure_route_journey(foreign=False)

    async def test_subworkflow_foreign_target_is_blocked_and_routes_to_failure_recovery(self):
        await self._subworkflow_failure_route_journey(foreign=True)

    async def _subworkflow_failure_route_journey(self, *, foreign):
        from app.domain import (AgentDefinition, WorkflowDefinition, WorkflowNodeDefinition, WorkflowEdgeDefinition,
                                ModelProfileDefinition, ExecutionStatus, ToolDefinition, ToolImplementationReference,
                                SecuritySettings)
        class FailingModel:
            def __init__(self, profile, env): pass

            def count_tokens(self, messages, **kwargs): return 1

            async def agenerate_text(self, messages, **kwargs):
                raise RuntimeError("Synthetic child failure")

        self.context.llm_provider_registry.register("fake", FailingModel)
        await self.context.runtime_registry.register_model_profile(
            ModelProfileDefinition(id="failure-model", name="Fixture", provider="fake", model="fixture"))
        child = WorkflowDefinition(id="failure-child", name="Child failure", entrypoint="agent",
                                   metadata={"created_by": "foreign" if foreign else "owner"},
                                   agent_definitions=[AgentDefinition(id="child-agent", name="Child",
                                                                      model_profile_id="failure-model")],
                                   nodes=[WorkflowNodeDefinition(id="agent", name="Child", node_type="agent",
                                                                 agent_id="child-agent")])
        recovery = ToolDefinition(id="recover", name="recover", description="Synthetic failure recovery",
                                  input_schema={"type": "object"}, output_schema={"type": "object"},
                                  implementation=ToolImplementationReference(target="tests.native_test_tools",
                                                                             callable_name="echo_tool"),
                                  security=SecuritySettings(module_allowlist=["tests.native_test_tools"],
                                                            function_allowlist=["echo_tool"]))
        parent = WorkflowDefinition(id="failure-parent", name="Parent failure route", entrypoint="child",
                                    metadata={"created_by": "owner"},
                                    tool_definitions=[recovery], nodes=[
                WorkflowNodeDefinition(id="child", name="Child", node_type="subworkflow",
                                       config={"workflow_id": child.id}),
                WorkflowNodeDefinition(id="recovery", name="Recovery", node_type="tool", tool_id=recovery.id,
                                       config={"arguments": {"text": "Failure handled"}})],
                                    edges=[WorkflowEdgeDefinition(source_node_id="child", target_node_id="recovery",
                                                                  edge_type="failure")])
        await self.context.runtime_registry.register_workflow(child)
        await self.context.runtime_registry.register_workflow(parent)
        run = await self.context.runtime_registry.create_execution(parent.id, {}, {"created_by": "owner"})
        result = await self.context.runtime_registry.start_execution(run.id)
        self.assertEqual(result.status, ExecutionStatus.FAILED,
                         "Failure routing preserves the existing failed-run policy")
        self.assertEqual(result.output_payload["node_outputs"]["child"]["status"], "failed")
        self.assertEqual(result.output_payload["node_outputs"]["recovery"]["echo"], "Failure handled")
        children = [item for item in await self.context.execution_store.list_executions()
                    if item.trigger_payload.get("parent_execution_id") == run.id]
        self.assertEqual(len(children), 0 if foreign else 1)
        if children:
            self.assertEqual(children[0].status, ExecutionStatus.FAILED)
        saved = await self.context.workflow_repo.get(parent.id)
        self.assertIsNone(saved.nodes[0].tool_id, "Runtime adapter must not mutate the saved graph")

    async def test_agent_child_approval_restores_transcript_without_replaying_prior_tool(self):
        import json
        from app.domain import AgentDefinition, WorkflowDefinition, WorkflowNodeDefinition, ModelProfileDefinition, \
            ExecutionStatus, ToolDefinition, ToolImplementationReference, SecuritySettings
        from app.llm.base import ModelResponse, ModelToolCall
        from app.runtime.native.engine import ExecutionEngine
        from app.runtime.native.approvals import ApprovalManager
        class FixtureModel:
            def __init__(self, profile, env):
                pass

            def count_tokens(self, messages, **kwargs):
                return 1

            async def agenerate_text(self, messages, **kwargs):
                first_user = next(message for message in messages if message.role == "user")
                if json.loads(first_user.content)["workflow"] == "Child transcript fixture":
                    return ModelResponse(content="Child finished", provider="fake", model="fixture")
                if any(message.role == "tool" and message.name == "run_workflow" for message in messages):
                    return ModelResponse(content="Parent finished", provider="fake", model="fixture")
                return ModelResponse(content=None, tool_calls=[
                    ModelToolCall(id="first-effect", name="echo_step", arguments={"text": "one effect"}),
                    ModelToolCall(id="child-call", name="run_workflow",
                                  arguments={"workflow_id": "transcript-child", "input_payload": {}}),
                ], provider="fake", model="fixture")

        self.context.llm_provider_registry.register("fake", FixtureModel)
        await self.context.runtime_registry.register_model_profile(
            ModelProfileDefinition(id="transcript-model", name="Fixture", provider="fake", model="fixture",
                                   supports_tools=True))
        child = WorkflowDefinition(id="transcript-child", name="Child transcript fixture", entrypoint="agent",
                                   metadata={"created_by": "owner", "protected_execution": True},
                                   agent_definitions=[AgentDefinition(id="child-agent", name="Fixture",
                                                                      model_profile_id="transcript-model")],
                                   nodes=[WorkflowNodeDefinition(id="agent", name="Child", node_type="agent",
                                                                 agent_id="child-agent")])
        echo = ToolDefinition(id="echo-step", name="echo_step", description="Synthetic observed effect",
                              input_schema={"type": "object", "properties": {"text": {"type": "string"}},
                                            "required": ["text"]}, output_schema={"type": "object"},
                              implementation=ToolImplementationReference(target="tests.native_test_tools",
                                                                         callable_name="echo_tool"),
                              security=SecuritySettings(module_allowlist=["tests.native_test_tools"],
                                                        function_allowlist=["echo_tool"]))
        parent = WorkflowDefinition(id="transcript-parent", name="Parent transcript fixture", entrypoint="agent",
                                    metadata={"created_by": "owner"},
                                    tool_definitions=[echo], agent_definitions=[
                AgentDefinition(id="parent-agent", name="Fixture", model_profile_id="transcript-model",
                                tool_ids=[echo.id, "agency.workflow.run"])],
                                    nodes=[WorkflowNodeDefinition(id="agent", name="Parent", node_type="agent",
                                                                  agent_id="parent-agent")])
        await self.context.runtime_registry.register_workflow(child)
        await self.context.runtime_registry.register_workflow(parent)
        run = await self.context.runtime_registry.create_execution(parent.id, {}, {"created_by": "owner"})
        waiting = await self.context.runtime_registry.start_execution(run.id)
        self.assertEqual(waiting.status, ExecutionStatus.WAITING_FOR_APPROVAL, waiting.error)
        self.assertTrue(await self.context.execution_engine.approval_manager.approve(execution_id=run.id, tool_id=
        waiting.metadata["pending_approval"]["tool_id"]))
        restored = ExecutionEngine(workflow_repository=self.context.workflow_repo,
                                   model_profile_repository=self.context.model_profile_repo,
                                   execution_store=self.context.execution_store,
                                   model_provider_registry=self.context.llm_provider_registry,
                                   approval_manager=ApprovalManager(self.context.execution_store))
        restored.agent_executor.tool_executor.tool_registry.runtime_registry = self.context.runtime_registry
        restored.agent_executor.tool_executor.tool_registry.api_tool_runtime_executor = ToolRuntimeExecutor(
            context=self.context)
        result = await restored.start_execution(run.id)
        self.assertEqual(result.status, ExecutionStatus.COMPLETED, result.error)
        self.assertEqual(result.output_payload["final_output"], "Parent finished")
        events = await self.context.execution_store.list_events(run.id)
        echo_calls = [event for event in events if
                      event.event_type.value == "tool.call.completed" and event.payload["tool_id"] == echo.id]
        self.assertEqual(len(echo_calls), 1, "Nested review must not replay earlier completed tools")

    async def test_generated_package_operations_are_shared_with_workflows(self):
        from app.tools.cli_discovery import list_builtin_tool_definitions
        from unittest.mock import AsyncMock, patch
        definitions = {tool.id: tool for tool in list_builtin_tool_definitions()}
        listing = definitions["agency.tool.workspace.list"]
        with patch("app.services.generated_tool_workspace.GeneratedToolWorkspaceService.list_packages_with_registry",
                   new=AsyncMock(return_value={"packages": [], "count": 0})) as read:
            result = await self.executor.aexecute(listing, {}, self.execution_context)
            self.assertEqual(result["count"], 0)
            read.assert_awaited_once()
        scaffold = definitions["agency.tool.workspace.scaffold"]
        self.assertTrue(scaffold.security.requires_approval)
        self.assertTrue(definitions["agency.tool.workspace.publish"].security.requires_approval)
        with patch("app.services.generated_tool_workspace.GeneratedToolWorkspaceService.scaffold_package",
                   return_value={"package_id": "workflow_trial"}) as create:
            result = await self.executor.aexecute(scaffold, {"package_id": "workflow_trial", "name": "Workflow trial"},
                                                  self.execution_context)
            self.assertEqual(result["package"]["package_id"], "workflow_trial")
            create.assert_called_once()
            self.execution_context.workflow_id = "other-workflow"
            blocked = await self.executor.aexecute(scaffold, {"package_id": "blocked", "name": "Blocked"},
                                                   self.execution_context)
            self.assertEqual(blocked["status"], "blocked")
            create.assert_called_once()

    async def test_immediate_goal_stop_is_shared_owned_and_retryable(self):
        from app.domain import ExecutionStatus
        from app.services.goals import GoalService
        from app.services.goal_tools import run_goal_tool
        from unittest.mock import AsyncMock, patch
        tool = next(tool for tool in goal_system_tool_definitions() if tool.id == "agency.goal.stop")
        self.assertFalse(tool.security.requires_approval)
        self.assertIn("agent_assignable", tool.tags)
        goal = await GoalService(self.context).create_goal({"objective": "Stop trial", "owner_actor": "owner"})
        run = await self.context.execution_store.get_execution("owned-run")
        run.goal_id = goal.id
        run.status = ExecutionStatus.RUNNING
        await self.context.execution_store.save_execution(run)
        with patch.object(self.context.control_plane, "cancel", new=AsyncMock()) as cancel:
            result = await self.executor.aexecute(tool, {"goal_id": goal.id, "reason": "User stop"},
                                                  self.execution_context)
            self.assertEqual(result["goal"]["status"], "cancelled")
            cancel.assert_awaited_once_with(run.id)
            repeated = await run_goal_tool(self.context, owner_user_id="owner", tool_id=tool.id,
                                           arguments={"goal_id": goal.id})
            self.assertEqual(repeated["goal"]["status"], "cancelled")
            self.assertEqual(cancel.await_count, 2)
            foreign = await GoalService(self.context).create_goal(
                {"objective": "Foreign", "owner_actor": "someone-else"})
            denied = await self.executor.aexecute(tool, {"goal_id": foreign.id}, self.execution_context)
            self.assertEqual(denied["status"], "not_found")
            self.assertEqual(cancel.await_count, 2)

    async def test_goal_stop_api_runtime_requires_actual_owner(self):
        from app.services.goals import GoalService
        goal = await GoalService(self.context).create_goal({"objective": "Stop API trial", "owner_actor": "owner"})
        runtime = ToolRuntimeExecutor(context=self.context)
        denied = await runtime.run_async("agency.goal.stop", {"goal_id": goal.id}, actor=None)
        self.assertEqual(denied.result["status"], "blocked")
        stopped = await runtime.run_async("agency.goal.stop", {"goal_id": goal.id}, actor="owner")
        self.assertEqual(stopped.result["goal"]["status"], "cancelled")

        legacy = await GoalService(self.context).create_goal(
            {"objective": "Existing cancel trial", "owner_actor": "owner"})
        cancelled = await runtime.run_async("agency.goal.cancel", {"goal_id": legacy.id}, actor="owner")
        self.assertEqual(cancelled.result["goal"]["status"], "cancelled")

    def test_operator_resume_schema_preserves_approval_and_requires_mode(self):
        from jsonschema import Draft202012Validator
        tool = next(tool for tool in operator_system_tool_definitions() if tool.id == "agency.operator.prepare")
        self.assertTrue(tool.security.requires_approval)
        validator = Draft202012Validator(tool.input_schema)
        arguments = {"action": "resume", "workspace_id": "personal", "operator_id": "trial"}
        self.assertTrue(list(validator.iter_errors(arguments)))
        self.assertFalse(list(validator.iter_errors({**arguments, "payload": {"mode": "event"}})))
        self.assertTrue(list(validator.iter_errors({**arguments, "payload": {"mode": "event", "resume_goals": True}})))

    async def test_workflow_can_inspect_generated_package_documentation_without_import(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from app.tools.cli_discovery import list_builtin_tool_definitions
        from app.services.generated_tool_workspace import GeneratedToolWorkspaceService
        listing = next(tool for tool in list_builtin_tool_definitions() if tool.id == "agency.tool.workspace.list")
        self.assertTrue(listing.security.read_only)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            service = GeneratedToolWorkspaceService(self.context, root_path=root)
            service.scaffold_package(package_id="documentation-trial", name="Documentation trial",
                                     description="Synthetic trial", function_name="run")
            package_root = root / "documentation_trial"
            (package_root / "README.md").write_text("Reasoning: review synthetic notes only.", encoding="utf-8")
            (package_root / "tools.py").write_text(
                'raise RuntimeError("inspection must not execute code")\ndef run():\n    return {}\n', encoding="utf-8")
            with patch("app.services.generated_tool_workspace.generated_tools_root", return_value=root):
                result = await self.executor.aexecute(listing,
                                                      {"package_id": "documentation-trial", "include_details": True},
                                                      self.execution_context)
            self.assertEqual(result["status"], "ok")
            self.assertIn("Reasoning", result["package"]["readme_preview"])
            self.assertTrue(result["package"]["files"])
            self.assertFalse(result["code_executed"])
            self.assertFalse(result["runtime_tests_verified"])

    async def test_stopped_source_cannot_mutate_persona_operator_or_goal(self):
        from app.domain import ExecutionStatus
        from unittest.mock import AsyncMock, patch
        families = [
            (persona_system_tool_definitions(), "agency.persona.prepare", "app.services.persona_tools.run_persona_tool",
             {"action": "create", "name": "Blocked fixture"}),
            (operator_system_tool_definitions(), "agency.operator.prepare",
             "app.services.operator_tools.run_operator_tool", {"action": "create", "workspace_id": "personal",
                                                               "payload": {"name": "Blocked fixture",
                                                                           "purpose": "Fixture"}}),
            (goal_system_tool_definitions(), "agency.goal.create", "app.services.goal_tools.run_goal_tool",
             {"objective": "Blocked fixture"}),
        ]
        for status in (ExecutionStatus.CANCELLED, ExecutionStatus.CANCELLING, ExecutionStatus.PAUSED,
                       ExecutionStatus.COMPLETED, ExecutionStatus.FAILED):
            run = await self.context.execution_store.get_execution("owned-run")
            run.status = status
            await self.context.execution_store.update_execution(run)
            for tools, tool_id, handler, arguments in families:
                with self.subTest(status=status, tool=tool_id), patch(handler, new=AsyncMock(
                        return_value={"status": "mutation_attempted"})) as mutation:
                    result = await self.executor.aexecute(next(t for t in tools if t.id == tool_id), arguments,
                                                          self.execution_context)
                    self.assertEqual(result["status"], "blocked")
                    mutation.assert_not_awaited()

    async def test_paused_terminal_missing_or_foreign_source_goal_blocks_setup(self):
        from app.domain import ExecutionStatus, GoalDefinition, GoalStatus
        from unittest.mock import AsyncMock, patch
        await self.context.goal_repo.create(GoalDefinition(id="source-goal", objective="Fixture", owner_actor="owner"))
        run = await self.context.execution_store.get_execution("owned-run")
        run.status = ExecutionStatus.RUNNING
        run.goal_id = "source-goal"
        await self.context.execution_store.update_execution(run)
        cases = [
            {"status": GoalStatus.PAUSED}, {"status": GoalStatus.CANCELLED},
            {"status": GoalStatus.COMPLETED}, {"status": GoalStatus.ACTIVE, "owner_actor": "foreign"},
        ]
        tool = next(t for t in persona_system_tool_definitions() if t.id == "agency.persona.prepare")
        with patch("app.services.persona_tools.run_persona_tool", new=AsyncMock()) as mutation:
            for changes in cases:
                await self.context.goal_repo.update("source-goal", {"completed_at": None, **changes})
                result = await self.executor.aexecute(tool, {"action": "create", "name": "Blocked fixture"},
                                                      self.execution_context)
                self.assertEqual(result["status"], "blocked")
            run.goal_id = "missing-goal"
            await self.context.execution_store.update_execution(run)
            self.assertEqual((await self.executor.aexecute(tool, {"action": "create", "name": "Blocked fixture"},
                                                           self.execution_context))["status"], "blocked")
            mutation.assert_not_awaited()

    async def test_narrowing_controls_remain_available_from_stopped_owned_source(self):
        from app.domain import ExecutionStatus, GoalDefinition, GoalStatus
        from unittest.mock import AsyncMock, patch
        await self.context.goal_repo.create(
            GoalDefinition(id="source-goal", objective="Fixture", owner_actor="owner", status=GoalStatus.PAUSED))
        run = await self.context.execution_store.get_execution("owned-run")
        run.status = ExecutionStatus.CANCELLED
        run.goal_id = "source-goal"
        await self.context.execution_store.update_execution(run)
        self.execution_context.actor_user_id = "forged"
        tool = next(t for t in goal_system_tool_definitions() if t.id == "agency.goal.stop")
        with patch.object(self.context.control_plane, "cancel", new=AsyncMock()):
            result = await self.executor.aexecute(tool, {"goal_id": "source-goal"}, self.execution_context)
        self.assertEqual(result["goal"]["status"], "cancelled")
        control = next(t for t in operator_system_tool_definitions() if t.id == "agency.operator.control")
        with patch("app.services.operator_tools.run_operator_tool",
                   new=AsyncMock(return_value={"status": "ok"})) as handler:
            for action in ("pause", "stop"):
                result = await self.executor.aexecute(control, {"action": action, "workspace_id": "personal",
                                                                "operator_id": "fixture"}, self.execution_context)
                self.assertEqual(result["status"], "ok")
                self.assertEqual(handler.call_args.kwargs["owner_user_id"], "owner")
            self.execution_context.workflow_id = "foreign-workflow"
            self.assertEqual((await self.executor.aexecute(control, {"action": "stop", "workspace_id": "personal",
                                                                     "operator_id": "fixture"},
                                                           self.execution_context))["status"], "blocked")
            self.assertEqual(handler.await_count, 2)

    async def test_native_persona_approval_does_not_resume_a_paused_source_goal(self):
        from app.domain import ExecutionStatus, GoalDefinition, GoalStatus, WorkflowDefinition
        from app.runtime.native.approvals import ApprovalManager
        from app.runtime.native.tool_executor import ToolExecutor
        from app.runtime.native.state import NativeExecutionState
        from app.runtime.native.events import ExecutionEventEmitter
        from app.runtime.native.errors import ExecutionApprovalSuspendedError
        await self.context.goal_repo.create(
            GoalDefinition(id="source-goal", objective="Fixture", owner_actor="owner", status=GoalStatus.ACTIVE))
        run = await self.context.execution_store.get_execution("owned-run")
        run.goal_id = "source-goal"
        run.status = ExecutionStatus.RUNNING
        await self.context.execution_store.update_execution(run)
        manager = ApprovalManager(self.context.execution_store)
        executor = ToolExecutor(manager)
        executor.tool_registry.api_tool_runtime_executor = ToolRuntimeExecutor(context=self.context)
        workflow = WorkflowDefinition(id="workflow", name="Fixture", entrypoint="unused")
        state = NativeExecutionState(execution_id=run.id, workflow_id=workflow.id)
        emitter = ExecutionEventEmitter(self.context.execution_store)
        args = {"action": "create", "name": "Never saved after pause"}
        with self.assertRaises(ExecutionApprovalSuspendedError):
            await executor.execute(workflow, state, emitter, tool_id="agency.persona.prepare", arguments=args)
        await self.context.goal_repo.update("source-goal", {"status": GoalStatus.PAUSED})
        self.assertTrue(
            await manager.approve(execution_id=run.id, tool_id="agency.persona.prepare", reason="Synthetic fixture"))
        # The worker resumes the persisted run, but must not resume its goal.
        run = await self.context.execution_store.get_execution(run.id)
        run.status = ExecutionStatus.RUNNING
        await self.context.execution_store.update_execution(run)
        result = await executor.execute(workflow, state, emitter, tool_id="agency.persona.prepare", arguments=args)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(await self.context.persona_repo.list(), [])
        self.assertEqual((await self.context.goal_repo.get("source-goal")).status, GoalStatus.PAUSED)

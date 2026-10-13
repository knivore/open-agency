import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.api.context import create_test_api_context
from app.domain import Conversation, Execution, ExecutionStatus, GoalDefinition, GoalStatus, ModelProfileDefinition, \
    UserDefinition, WorkflowDefinition
from app.domain.operators import OperatorEvaluation
from app.services.goal_automation import inspect_goal_automation
from app.services.operators import OperatorService
from app.tools.cli_discovery import list_builtin_tool_definitions
from app.tools.executors.base import ToolExecutionContext
from app.tools.executors.workflow_tool import WorkflowToolExecutor
from app.tools.runtime.executor import ToolRuntimeExecutor


class GoalAutomationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.context = create_test_api_context()
        await self.context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
        self.goal = await self.context.goal_repo.create(
            GoalDefinition(id="goal", objective="Review fictional notes", owner_actor="owner"))
        await self.context.model_profile_repo.save(
            ModelProfileDefinition(id="model", name="Fixture", provider="fake", model="fake"))
        await self.context.workflow_repo.save(WorkflowDefinition(id="workflow", name="Fixture", entrypoint="n",
                                                                 metadata={"created_by": "owner",
                                                                           "visible_to_main_agent": True}))
        self.service = OperatorService(self.context.operator_repo, context=self.context)
        self.owner = {"actor_id": "owner", "workspace_id": "personal"}

    async def inspect(self):
        self.goal = await self.context.goal_repo.get("goal")
        return await inspect_goal_automation(self.context, self.goal, owner_user_id="owner")

    async def operator(self, automatic=False, activate=True):
        plan = {"workflow_id": "workflow", "goal_id": "goal", "input": {"notes": "fictional"}, "max_runs": 1}
        record = await self.service.create(
            {"workspace_id": "personal", "name": "Review", "purpose": "Review fictional notes",
             "default_model_profile_id": "model", "standing_order": {"instructions": "Review fictional notes"},
             "resource_bindings": [{"resource_type": "workflow", "resource_id": "workflow", "role": "review"}],
             "autonomy_policy": {"auto_dispatch_workflow": automatic,
                                 **({"workflow_dispatch": plan} if automatic else {})}}, actor_id="owner")
        await self.service.link_goal(record.id, "goal", **self.owner)
        await self.service.create_trigger(record.id, {"trigger_type": "event", "metadata": {"event_type": "fixture"}},
                                          **self.owner)
        return await self.service.activate_event_operator(record.id, **self.owner,
                                                          approved_dispatch_plan=plan if automatic else None) if activate else await self.context.operator_repo.get(
            record.id)

    async def test_saved_plan_does_not_imply_pursuit_and_inspection_does_not_mutate(self):
        await self.context.goal_repo.update("goal", {
            "metadata": {"active_plan": {"steps": [{"status": "ready", "action": "review"}]}}})
        before = await self.context.goal_repo.get("goal")
        result = await self.inspect()
        self.assertEqual(result["state"], "automation_not_configured")
        self.assertFalse(result["pursuit_configured"])
        self.assertFalse(result["persisted"])
        self.assertEqual(await self.context.goal_repo.get("goal"), before)
        self.assertEqual(await self.context.operator_repo.list(), [])

    async def test_owned_reciprocal_runs_only_and_saved_running_status_is_not_liveness(self):
        for run_id, actor, goal_id in (("owned", "owner", "goal"), ("foreign", "other", "goal"),
                                       ("stale", "owner", "other-goal")):
            await self.context.execution_store.save_execution(
                Execution(id=run_id, workflow_id="workflow", runtime_adapter_id="native",
                          created_by=actor, goal_id=goal_id, status=ExecutionStatus.RUNNING))
        await self.context.goal_repo.update("goal", {"execution_ids": ["foreign", "stale", "missing"]})
        result = await self.inspect()
        self.assertEqual(result["state"], "execution_records_present")
        self.assertEqual([item["execution_id"] for item in result["execution_records"]], ["owned"])
        self.assertFalse(result["execution_records"][0]["listed_on_goal"])
        self.assertFalse(result["background_activity_verified"])
        self.assertFalse(result["completion_verified"])
        for item in result["execution_records"]:
            self.assertNotIn("input_payload", item)

    async def test_active_advisory_operator_is_not_workflow_pursuit(self):
        record = await self.operator()
        before = await self.context.operator_repo.get(record.id)
        result = await self.inspect()
        self.assertFalse(result["pursuit_configured"])
        self.assertTrue(result["operators"][0]["evaluation_only"])
        self.assertEqual(await self.context.operator_repo.get(record.id), before)

    async def test_reviewed_fixed_plan_is_configuration_not_execution_proof(self):
        record = await self.operator(automatic=True)
        result = await self.inspect()
        self.assertEqual(result["state"], "operator_configured")
        self.assertTrue(result["pursuit_configured"])
        self.assertFalse(result["background_activity_verified"])
        self.assertEqual(result["operators"][0]["automatic_runs_remaining"], 1)
        self.assertNotIn("fictional", str(result["operators"]))
        record.evaluations.append(OperatorEvaluation(request_id="used", payload_summary="fixture", status="completed",
                                                     dispatch_source="automatic"))
        await self.context.operator_repo.save(record)
        exhausted = await self.inspect()
        self.assertFalse(exhausted["pursuit_configured"])
        self.assertEqual(exhausted["operators"][0]["automatic_runs_remaining"], 0)

    async def test_draft_ungranted_plan_and_paused_goal_do_not_claim_pursuit(self):
        await self.operator(automatic=True, activate=False)
        result = await self.inspect()
        self.assertFalse(result["pursuit_configured"])
        self.assertIsNotNone(result["operators"][0]["dispatch_blocker"])
        await self.context.goal_repo.update("goal", {"status": GoalStatus.PAUSED.value})
        paused = await self.inspect()
        self.assertEqual(paused["state"], "stopped_or_terminal")
        self.assertFalse(paused["pursuit_configured"])

    async def test_uncertain_operator_work_is_not_replayed_or_claimed_live(self):
        record = await self.operator(automatic=True)
        record.evaluations.append(
            OperatorEvaluation(request_id="uncertain", payload_summary="fixture", status="running"))
        await self.context.operator_repo.save(record)
        before = await self.context.operator_repo.get(record.id)
        result = await self.inspect()
        self.assertEqual(result["state"], "uncertain_operator_work")
        self.assertFalse(result["background_activity_verified"])
        self.assertEqual(await self.context.operator_repo.get(record.id), before)

    async def test_foreign_owner_rejected_before_reading_execution_or_operator_data(self):
        with patch.object(type(self.context.execution_store), "list_executions", new=AsyncMock()) as executions:
            with self.assertRaisesRegex(LookupError, "Owned goal"):
                await inspect_goal_automation(self.context, self.goal, owner_user_id="other")
            executions.assert_not_awaited()
        response = await ToolRuntimeExecutor(context=self.context).run_async("agency.goal.get", {"goal_id": "goal",
                                                                                                 "include_automation": True},
                                                                             actor="other")
        self.assertEqual(response.result["status"], "error")
        self.assertNotIn("Review fictional", str(response.result))

    async def test_shared_chat_and_workflow_routes_return_same_owner_snapshot(self):
        tool = next(item for item in list_builtin_tool_definitions() if item.id == "agency.goal.get")
        args = {"goal_id": "goal", "include_automation": True}
        self.context.tool_service.tool_registry.validate_input(tool, args)
        from app.services.conversations.core import ConversationService
        await self.context.conversation_repo.create(Conversation(id="chat", created_by_user_id="owner"))
        with patch.object(ConversationService, "_resolve_main_profile",
                          new=AsyncMock(return_value=SimpleNamespace(policy={}))):
            chat = await ConversationService(self.context)._execute_conversation_persona_tool(
                conversation_id="chat", tool=tool, arguments=args)
        await self.context.execution_store.save_execution(
            Execution(id="run", workflow_id="workflow", runtime_adapter_id="native", created_by="owner"))
        workflow = await WorkflowToolExecutor().aexecute(tool, args, ToolExecutionContext(execution_id="run",
                                                                                          workflow_id="workflow",
                                                                                          actor_user_id="spoofed",
                                                                                          api_tool_runtime_executor=ToolRuntimeExecutor(
                                                                                              context=self.context)))
        self.assertEqual(chat["automation"], workflow["automation"])
        self.assertEqual(workflow["automation"]["state"], "automation_not_configured")

    async def test_changed_plan_does_not_reuse_previous_activation_grant(self):
        record = await self.operator(automatic=True)
        record.operator.autonomy_policy["workflow_dispatch"]["input"] = {"notes": "changed"}
        await self.context.operator_repo.save(record)
        result = await self.inspect()
        self.assertFalse(result["pursuit_configured"])
        self.assertIsNotNone(result["operators"][0]["dispatch_blocker"])
        self.assertNotIn("changed", str(result))

    async def test_timer_scheduler_disabled_is_not_configured_pursuit(self):
        record = await self.operator(automatic=True)
        from app.domain.operators import OperatorTrigger
        from app.core.time import utc_now
        from datetime import timedelta
        record.triggers = [OperatorTrigger(operator_id=record.id, trigger_type="heartbeat", interval_seconds=60,
                                           next_fire_at=utc_now() + timedelta(seconds=60))]
        await self.context.operator_repo.save(record)
        with patch("app.services.goal_automation.get_settings",
                   return_value=SimpleNamespace(workflow_scheduler_enabled=False)):
            result = await self.inspect()
        self.assertFalse(result["pursuit_configured"])
        self.assertTrue(result["operators"][0]["automatic_dispatch_configured"])

    async def test_foreign_operator_link_is_hidden(self):
        record = await self.operator()
        record.operator.created_by_actor_id = "other"
        await self.context.operator_repo.save(record)
        result = await self.inspect()
        self.assertEqual(result["operators"], [])
        self.assertEqual(result["operator_count"], 0)

    async def test_paused_execution_needs_inspection_not_duplicate_setup(self):
        await self.context.execution_store.save_execution(
            Execution(id="paused", workflow_id="workflow", runtime_adapter_id="native",
                      created_by="owner", goal_id="goal", status=ExecutionStatus.PAUSED))
        result = await self.inspect()
        self.assertEqual(result["state"], "execution_records_present")
        self.assertEqual(result["active_execution_record_count"], 0)
        self.assertEqual(result["nonterminal_execution_record_count"], 1)

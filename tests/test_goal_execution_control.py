import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.api.context import create_test_api_context
from app.domain import ExecutionStatus
from app.services.goals import GoalService


class GoalExecutionControlTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.context = create_test_api_context()
        self.service = GoalService(self.context)
        self.goal = await self.service.create_goal({"objective": "Set up my assistant", "owner_actor": "user-1"})

    async def test_cancel_forwards_to_own_active_executions_only(self):
        executions = [
            SimpleNamespace(created_by="user-1", id="run-1", goal_id=self.goal.id, status=ExecutionStatus.RUNNING),
            SimpleNamespace(created_by="user-1", id="run-2", goal_id="other", status=ExecutionStatus.RUNNING),
            SimpleNamespace(created_by="user-1", id="run-3", goal_id=self.goal.id, status=ExecutionStatus.COMPLETED)]
        with patch.object(self.context.execution_store, "list_executions",
                          new=AsyncMock(return_value=executions)), patch.object(self.context.control_plane, "cancel",
                                                                                new=AsyncMock()) as cancel:
            result = await self.service.cancel_goal(self.goal.id)
        cancel.assert_awaited_once_with("run-1")
        self.assertEqual(result.status.value, "cancelled")
        self.assertEqual(result.metadata["execution_control"]["requested_execution_ids"], ["run-1"])

    async def test_stop_ignores_foreign_and_ownerless_runs_even_when_linked(self):
        self.goal = await self.service.update_goal(self.goal.id, {"execution_ids": ["foreign-legacy", "ownerless"]})
        executions = [
            SimpleNamespace(id="foreign-direct", goal_id=self.goal.id, created_by="other-user",
                            status=ExecutionStatus.RUNNING),
            SimpleNamespace(id="foreign-legacy", goal_id=None, created_by="other-user", status=ExecutionStatus.RUNNING),
            SimpleNamespace(id="ownerless", goal_id=None, created_by=None, status=ExecutionStatus.RUNNING),
            SimpleNamespace(id="owned", goal_id=self.goal.id, created_by="user-1", status=ExecutionStatus.RUNNING),
        ]
        for action in ("pause", "cancel"):
            with patch.object(self.context.execution_store, "list_executions",
                              new=AsyncMock(return_value=executions)), patch.object(self.context.control_plane, action,
                                                                                    new=AsyncMock()) as control:
                result = await self.service._control_goal_executions(self.goal, action=action)
            control.assert_awaited_once_with("owned")
            self.assertEqual(result.metadata["execution_control"]["requested_execution_ids"], ["owned"])
            self.assertEqual(result.metadata["execution_control"]["skipped_unowned_count"], 3)
            self.assertEqual(result.metadata["execution_control"]["status"], "partial_failure")

    async def test_pause_forwards_without_resuming_previously_paused_runs(self):
        executions = [
            SimpleNamespace(created_by="user-1", id="run-1", goal_id=self.goal.id, status=ExecutionStatus.RUNNING),
            SimpleNamespace(created_by="user-1", id="run-2", goal_id=self.goal.id, status=ExecutionStatus.PAUSED)]
        with patch.object(self.context.execution_store, "list_executions",
                          new=AsyncMock(return_value=executions)), patch.object(self.context.control_plane, "pause",
                                                                                new=AsyncMock()) as pause:
            result = await self.service.pause_goal(self.goal.id)
        pause.assert_awaited_once_with("run-1")
        self.assertEqual(result.status.value, "paused")
        with patch.object(self.context.control_plane, "resume", new=AsyncMock()) as resume:
            await self.service.resume_goal(self.goal.id)
        resume.assert_not_called()

    async def test_one_control_failure_does_not_prevent_other_cancellations(self):
        executions = [SimpleNamespace(created_by="user-1", id=key, goal_id=self.goal.id, status=ExecutionStatus.RUNNING)
                      for key in ["bad", "good"]]
        with patch.object(self.context.execution_store, "list_executions",
                          new=AsyncMock(return_value=executions)), patch.object(self.context.control_plane, "cancel",
                                                                                new=AsyncMock(side_effect=[RuntimeError(
                                                                                        "private runtime details"),
                                                                                                           None])) as cancel:
            result = await self.service.cancel_goal(self.goal.id)
        self.assertEqual(cancel.await_count, 2)
        report = result.metadata["execution_control"]
        self.assertEqual(report["status"], "partial_failure")
        self.assertEqual(report["failed_execution_ids"], ["bad"])
        self.assertNotIn("private runtime details", str(report))

    async def test_legacy_link_does_not_cancel_another_goals_execution(self):
        await self.service.update_goal(self.goal.id, {"execution_ids": ["foreign", "legacy"]})
        executions = [
            SimpleNamespace(created_by="user-1", id="foreign", goal_id="other", status=ExecutionStatus.RUNNING),
            SimpleNamespace(created_by="user-1", id="legacy", goal_id=None, status=ExecutionStatus.RUNNING)]
        with patch.object(self.context.execution_store, "list_executions",
                          new=AsyncMock(return_value=executions)), patch.object(self.context.control_plane, "cancel",
                                                                                new=AsyncMock()) as cancel:
            await self.service.cancel_goal(self.goal.id)
        cancel.assert_awaited_once_with("legacy")

    async def test_general_status_update_controls_running_work(self):
        execution = SimpleNamespace(created_by="user-1", id="run-direct", goal_id=self.goal.id,
                                    status=ExecutionStatus.RUNNING)
        for status, action in (("paused", "pause"), ("cancelled", "cancel")):
            with patch.object(self.context.execution_store, "list_executions",
                              new=AsyncMock(return_value=[execution])), patch.object(self.context.control_plane, action,
                                                                                     new=AsyncMock()) as control:
                result = await self.service.update_goal(self.goal.id, {"status": status})
            control.assert_awaited_once_with("run-direct")
            self.assertEqual(result.metadata["execution_control"]["action"], action)

    async def test_metadata_updates_do_not_repeat_stop_requests(self):
        await self.service.pause_goal(self.goal.id)
        with patch.object(self.context.control_plane, "pause", new=AsyncMock()) as control:
            await self.service.update_goal(self.goal.id, {"metadata": {"note": "reviewed"}})
        control.assert_not_awaited()


class GoalPlanToolSchemaTests(unittest.TestCase):
    def test_plan_tools_describe_and_validate_executable_actions(self):
        import jsonschema
        from app.tools.system_specs import GOAL_SYSTEM_TOOL_SPECS
        for spec in GOAL_SYSTEM_TOOL_SPECS:
            if spec['name'] not in {'plan_goal', 'replan_goal'}:
                continue
            schema = spec['input_schema']
            payload = {'goal_id': 'goal-1', 'reason': 'setup', 'plan': {'steps': [{'action': 'evaluate_evidence'}]}}
            jsonschema.validate(payload, schema)
            payload['plan']['steps'] = [{'kind': 'evaluate_evidence'}]
            with self.assertRaises(jsonschema.ValidationError):
                jsonschema.validate(payload, schema)
            payload['plan']['steps'] = [{'action': 'invented_action'}]
            with self.assertRaises(jsonschema.ValidationError):
                jsonschema.validate(payload, schema)

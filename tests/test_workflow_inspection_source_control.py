import unittest
from unittest.mock import patch

from app.api.context import create_test_api_context
from app.domain import Execution, ExecutionStatus, GoalDefinition, GoalStatus, WorkflowDefinition
from app.services.agent_tools import workflow_system_tool_definitions
from app.tools.executors.base import ToolExecutionContext
from app.tools.executors.workflow_tool import WorkflowToolExecutor
from app.tools.runtime.executor import ToolRuntimeExecutor


class WorkflowInspectionSourceControlTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.context = create_test_api_context()
        self.source = Execution(id="source", workflow_id="parent", runtime_adapter_id="native",
                                created_by="owner", status=ExecutionStatus.RUNNING)
        await self.context.execution_store.save_execution(self.source)
        await self.context.workflow_repo.save(WorkflowDefinition(id="target", name="Synthetic target",
                                                                 entrypoint="node",
                                                                 metadata={"visible_to_main_agent": True,
                                                                           "created_by": "owner"}))
        self.execution_context = ToolExecutionContext(execution_id=self.source.id, workflow_id="parent",
                                                      api_tool_runtime_executor=ToolRuntimeExecutor(
                                                          context=self.context),
                                                      runtime_registry=self.context.runtime_registry,
                                                      execution_store=self.context.execution_store)
        self.tools = {tool.id: tool for tool in workflow_system_tool_definitions()}
        self.executor = WorkflowToolExecutor()

    async def call(self, operation):
        return await self.executor.aexecute(self.tools["agency.workflow." + operation],
                                            {"workflow_id": "target"} if operation == "get" else {},
                                            self.execution_context)

    async def test_cancelled_paused_terminal_and_waiting_sources_cannot_inspect(self):
        for status in ExecutionStatus:
            if status in {ExecutionStatus.CREATED, ExecutionStatus.QUEUED, ExecutionStatus.RUNNING}:
                continue
            self.source.status = status
            await self.context.execution_store.update_execution(self.source)
            for operation in ("get", "list"):
                with self.subTest(status=status, operation=operation):
                    result = await self.call(operation)
                    self.assertEqual(result["status"], "blocked")
                    self.assertNotIn("workflow", result)
                    self.assertNotIn("workflows", result)

    async def test_active_owned_sources_retain_inspection(self):
        for status in (ExecutionStatus.CREATED, ExecutionStatus.QUEUED, ExecutionStatus.RUNNING):
            self.source.status = status
            await self.context.execution_store.update_execution(self.source)
            for operation in ("get", "list"):
                with self.subTest(status=status, operation=operation):
                    self.assertEqual((await self.call(operation))["status"], "ok")

    async def test_missing_unowned_and_mismatched_sources_are_blocked(self):
        for execution_id, workflow_id, owner in (("missing", "parent", "owner"),
                                                 ("source", "other", "owner"), ("source", "parent", None)):
            self.execution_context.execution_id = execution_id
            self.execution_context.workflow_id = workflow_id
            self.source.created_by = owner
            await self.context.execution_store.update_execution(self.source)
            for operation in ("get", "list"):
                with self.subTest(execution_id=execution_id, workflow_id=workflow_id, owner=owner, operation=operation):
                    self.assertEqual((await self.call(operation))["status"], "blocked")

    async def test_paused_terminal_foreign_or_missing_linked_goal_blocks_inspection(self):
        for index, (status, owner) in enumerate(((GoalStatus.PAUSED, "owner"),
                                                 (GoalStatus.CANCELLED, "owner"), (GoalStatus.ACTIVE, "foreign"))):
            goal = GoalDefinition(id=f"goal-{index}", objective="Synthetic fixture",
                                  owner_actor=owner, status=status)
            await self.context.goal_repo.create(goal)
            self.source.goal_id = goal.id
            await self.context.execution_store.update_execution(self.source)
            for operation in ("get", "list"):
                self.assertEqual((await self.call(operation))["status"], "blocked")
        self.source.goal_id = "missing-goal"
        await self.context.execution_store.update_execution(self.source)
        self.assertEqual((await self.call("get"))["status"], "blocked")

    async def test_stop_or_owner_change_during_repository_read_withholds_result(self):
        for changed_field, changed_value in (("status", ExecutionStatus.CANCELLED), ("created_by", "foreign")):
            for operation, method in (("get", "get_workflow"), ("list", "list")):
                self.source.status = ExecutionStatus.RUNNING
                self.source.created_by = "owner"
                await self.context.execution_store.update_execution(self.source)
                repository = self.context.runtime_registry.workflow_repository
                original = getattr(repository, method)

                async def change_source_during_read(*args, **kwargs):
                    result = await original(*args, **kwargs)
                    setattr(self.source, changed_field, changed_value)
                    await self.context.execution_store.update_execution(self.source)
                    return result

                with self.subTest(field=changed_field, operation=operation), patch.object(repository, method,
                                                                                          new=change_source_during_read):
                    result = await self.call(operation)
                    self.assertEqual(result["status"], "blocked")
                    self.assertNotIn("workflow", result)
                    self.assertNotIn("workflows", result)

    async def test_unavailable_application_context_fails_closed(self):
        self.execution_context.api_tool_runtime_executor = None
        for operation in ("get", "list"):
            self.assertEqual((await self.call(operation))["status"], "blocked")

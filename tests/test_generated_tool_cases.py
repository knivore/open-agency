"""Owned, approved generated-tool test cases retain source-specific evidence."""
import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.api.context import create_test_api_context
from app.domain import UserDefinition, Execution
from app.domain.goals import GoalDefinition
from app.services.generated_tool_workspace import GeneratedToolWorkspaceService
from app.tools.cli_discovery import list_builtin_tool_definitions
from app.tools.executors.base import ToolExecutionContext
from app.tools.executors.workflow_tool import WorkflowToolExecutor
from app.tools.runtime.executor import ToolRuntimeExecutor


class GeneratedToolCaseTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.context = create_test_api_context()
        await self.context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
        await self.context.goal_repo.save(
            GoalDefinition(id="goal", objective="Verify supplied synthetic cases", owner_actor="owner"))
        await self.context.execution_store.save_execution(
            Execution(id="parent", workflow_id="workflow", runtime_adapter_id="native", created_by="owner"))
        self.execution_context = ToolExecutionContext(execution_id="parent", workflow_id="workflow",
                                                      api_tool_runtime_executor=ToolRuntimeExecutor(
                                                          context=self.context))
        self.executor = WorkflowToolExecutor()
        self.tool = next(item for item in list_builtin_tool_definitions() if item.id == "agency.tool.workspace.test")
        self.service = GeneratedToolWorkspaceService(self.context, root_path=self.root)
        self.service.scaffold_package(package_id="case_trial", name="Case trial", description="Synthetic",
                                      function_name="run")
        self.root_patch = patch("app.tools.generated_python.generated_tools_root", return_value=self.root)
        self.root_patch.start()

    async def asyncTearDown(self):
        self.root_patch.stop()
        self.temp.cleanup()

    async def publish(self, source):
        (self.root / "case_trial" / "tools.py").write_text(source, encoding="utf-8")
        return await self.service.publish_tool(package_id="case_trial", tool_id="generated.case_trial",
                                               name="case_trial",
                                               description="Synthetic", callable_name="run",
                                               input_schema={"type": "object"}, output_schema={"type": "object"})

    async def invoke(self, cases, **kwargs):
        return await self.executor.aexecute(self.tool,
                                            {"tool_id": "generated.case_trial", "goal_id": "goal", "cases": cases,
                                             **kwargs}, self.execution_context)

    async def test_case_evidence_keeps_owner_goal_parent_and_source_without_rewriting_definition(self):
        target = await self.publish(
            'def run(value, tool_context=None):\n    return {"value": value, "actor": tool_context.actor_user_id}\n')
        self.assertTrue(self.tool.security.requires_approval)
        result = await self.invoke(
            [{"input": {"value": "synthetic"}, "expected_output": {"value": "synthetic", "actor": "owner"}}])
        self.assertEqual(result["status"], "passed", result)
        self.assertTrue(result["runtime_tests_verified"])
        self.assertFalse(result["registry_evidence_updated"])
        run = await self.context.execution_store.get_execution(result["results"][0]["execution_id"])
        self.assertEqual(run.created_by, "owner")
        self.assertEqual(run.goal_id, "goal")
        self.assertEqual(run.trigger_payload["parent_execution_id"], "parent")
        self.assertTrue(run.metadata["generated_test_case"]["passed"])
        self.assertEqual(run.metadata["generated_source"], result["evidence"]["source_validation"])
        self.assertIn(run.id, (await self.context.goal_repo.get("goal")).execution_ids)
        events = await self.context.execution_store.list_events(run.id)
        self.assertEqual(events[-1].event_type.value, "execution.completed")
        self.assertEqual(events[-1].payload["batch_id"], run.metadata["generated_test_case"]["batch_id"])
        self.assertEqual((await self.context.tool_repo.get(target.id)).model_dump(mode="json"),
                         target.model_dump(mode="json"))

    async def inspect(self, goal_id="goal"):
        tool = next(item for item in list_builtin_tool_definitions() if item.id == "agency.tool.workspace.verify")
        self.assertTrue(tool.security.read_only)
        self.assertFalse(tool.security.requires_approval)
        self.assertIn("agent_assignable", tool.tags)
        return await self.executor.aexecute(tool, {"tool_id": "generated.case_trial", "goal_id": goal_id},
                                            self.execution_context)

    async def test_equipped_inspector_requires_complete_batch_and_current_source_contract(self):
        target = await self.publish('def run(value):\n    return {"value": value}\n')
        untested = await self.inspect()
        self.assertFalse(untested["runtime_tests_verified"])
        self.assertTrue(untested["source_snapshot_current"])
        await self.invoke([{"input": {"value": "one"}, "expected_output": {"value": "one"}},
                           {"input": {"value": "two"}, "expected_output": {"value": "two"}}])
        checked = await self.inspect()
        self.assertTrue(checked["runtime_tests_verified"], checked)
        self.assertFalse(checked["code_executed"])
        self.assertNotIn("expected_output", str(checked))
        self.assertNotIn("input_payload", str(checked))
        changed = target.model_copy(update={"output_schema": {"type": "object", "required": ["new"]}})
        await self.context.tool_repo.save(changed)
        self.assertFalse((await self.inspect())["runtime_tests_verified"])
        await self.context.tool_repo.save(target)
        (self.root / "case_trial" / "tools.py").write_text('def run(value):\n    return {}\n')
        altered = await self.inspect()
        self.assertFalse(altered["source_snapshot_current"])
        self.assertFalse(altered["runtime_tests_verified"])

    async def test_inspector_does_not_promote_one_pass_in_failed_batch_or_foreign_evidence(self):
        await self.publish('def run(value):\n    return {"value": value}\n')
        await self.invoke([{"input": {"value": "ok"}, "expected_output": {"value": "ok"}},
                           {"input": {"value": "bad"}, "expected_output": {"value": "wrong"}}])
        checked = await self.inspect()
        self.assertFalse(checked["runtime_tests_verified"])
        self.assertFalse(checked["latest_matching_batch"]["passed"])
        await self.context.goal_repo.save(GoalDefinition(id="foreign", objective="Other", owner_actor="other"))
        self.assertEqual((await self.inspect("foreign"))["status"], "not_found")

    async def test_name_lookup_uses_only_owned_linked_case_evidence(self):
        target = await self.publish('def run(value):\n    return {"value": value}\n')
        case = {"input": {"value": "sample"}, "expected_output": {"value": "sample"}}
        result = await self.invoke([case])
        execution_ids = result["evidence"]["execution_ids"]
        await self.context.goal_repo.save(GoalDefinition(id="foreign", objective="Foreign evidence",
                                                        owner_actor="other", execution_ids=execution_ids))
        tool = next(item for item in list_builtin_tool_definitions() if item.id == "agency.tool.workspace.verify")
        args = {"candidate_name": "CASE trial"}
        exact = await self.executor.aexecute(tool, args, self.execution_context)
        self.assertEqual(exact, await self.inspect())
        self.assertTrue(exact["runtime_tests_verified"])
        self.assertNotIn("sample", str(exact))
        self.assertEqual(await self.executor.aexecute(tool, {"candidate_name": "case"}, self.execution_context), exact)
        foreign = await self.executor.aexecute(tool, {**args, "goal_id": "foreign"}, self.execution_context)
        self.assertEqual(foreign["status"], "not_found")
        await self.context.goal_repo.save(GoalDefinition(id="second", objective="Second trial", owner_actor="owner"))
        from app.services.generated_tool_tools import test_generated_tool
        await test_generated_tool(self.context, {"tool_id": target.id, "goal_id": "second", "cases": [case]},
                                  owner_user_id="owner")
        ambiguous = await self.executor.aexecute(tool, {"candidate_name": "case"}, self.execution_context)
        self.assertEqual(ambiguous["status"], "ambiguous")
        self.assertEqual({item["goal_id"] for item in ambiguous["matches"]}, {"goal", "second"})
        self.assertNotIn("runtime_tests_verified", ambiguous)

    async def test_inspector_cross_checks_all_batch_members_and_preserves_historical_cases(self):
        await self.publish('def run():\n    return {"value": True}\n')
        result = await self.invoke(
            [{"input": {}, "expected_output": {"value": True}}, {"input": {}, "expected_output": {"value": True}}])
        self.assertTrue((await self.inspect())["runtime_tests_verified"])
        run = await self.context.execution_store.get_execution(result["results"][1]["execution_id"])
        run.metadata.pop("generated_test_batch")
        await self.context.execution_store.update_execution(run)
        self.assertFalse((await self.inspect())["runtime_tests_verified"])
        run = await self.context.execution_store.get_execution(result["results"][0]["execution_id"])
        run.metadata.pop("generated_test_batch")
        await self.context.execution_store.update_execution(run)
        legacy = await self.inspect()
        self.assertFalse(legacy["runtime_tests_verified"])
        self.assertEqual(legacy["historical_test_execution_count"], 2)

    async def test_malformed_batch_members_are_not_promoted_to_verification(self):
        await self.publish('def run():\n    return {}\n')
        result = await self.invoke([{"input": {}, "expected_output": {}}])
        run = await self.context.execution_store.get_execution(result["results"][0]["execution_id"])
        run.metadata["generated_test_batch"]["execution_ids"] = [{"invalid": "member"}]
        await self.context.execution_store.update_execution(run)
        self.assertFalse((await self.inspect())["runtime_tests_verified"])

    async def test_read_only_inspection_does_not_import_generated_package(self):
        await self.publish('def run():\n    return {}\n')
        with patch("app.tools.generated_python.load_registered_generated_module",
                   side_effect=AssertionError("must not execute")):
            self.assertEqual((await self.inspect())["status"], "ok")

    async def test_failed_assertion_and_foreign_goal_do_not_claim_verification(self):
        await self.publish('def run():\n    return {"value": True}\n')
        store = self.context.execution_store
        updates = []
        original_update = store.update_execution

        async def track_status(execution):
            updates.append(execution.status.value)
            return await original_update(execution)

        with patch.object(store, "update_execution", side_effect=track_status):
            result = await self.invoke([{"input": {}, "expected_output": {"value": 1}}])
        self.assertFalse(result["runtime_tests_verified"])
        run = await store.get_execution(result["results"][0]["execution_id"])
        self.assertEqual(run.status.value, "failed")
        self.assertNotIn("completed", updates)
        events = await store.list_events(run.id)
        self.assertEqual([event.event_type.value for event in events[-2:]],
                         ["tool.call.completed", "execution.failed"])
        self.assertEqual(events[-1].payload["tool_id"], "generated.case_trial")
        self.assertTrue(events[-1].payload["output_schema_valid"])
        self.assertEqual(events[-1].payload["error"], run.error)
        self.assertEqual(events[-1].payload["batch_id"], run.metadata["generated_test_case"]["batch_id"])
        await self.context.goal_repo.save(GoalDefinition(id="foreign", objective="Other", owner_actor="other"))
        blocked = await self.executor.aexecute(self.tool, {"tool_id": "generated.case_trial", "goal_id": "foreign",
                                                           "cases": [{"input": {}, "expected_output": {}}]},
                                               self.execution_context)
        self.assertEqual(blocked["status"], "not_found")

    async def test_goal_stop_discards_late_output_and_prevents_next_case(self):
        from app.services.goals import GoalService
        await self.publish(
            'import asyncio\nasync def run():\n    await asyncio.sleep(0.3)\n    return {"value": "done"}\n')
        call = asyncio.create_task(self.invoke(
            [{"input": {}, "expected_output": {"value": "done"}}, {"input": {}, "expected_output": {"value": "done"}}]))
        async with asyncio.timeout(5):
            while True:
                goal = await self.context.goal_repo.get("goal")
                if goal.execution_ids:
                    break
                await asyncio.sleep(0.01)
        await GoalService(self.context).cancel_goal("goal")
        result = await call
        self.assertFalse(result["runtime_tests_verified"])
        self.assertEqual(len(result["results"]), 1)
        run = await self.context.execution_store.get_execution(goal.execution_ids[0])
        self.assertEqual(run.status.value, "cancelled")
        self.assertIsNone(run.output_payload)

    async def test_deadline_retains_failed_run_and_stops_case_batch(self):
        await self.publish('import asyncio\nasync def run():\n    await asyncio.sleep(3)\n    return {}\n')
        result = await self.invoke([{"input": {}, "expected_output": {}}, {"input": {}, "expected_output": {}}],
                                   max_runtime_seconds=1)
        self.assertFalse(result["runtime_tests_verified"])
        self.assertEqual(len(result["results"]), 1)
        run = await self.context.execution_store.get_execution(result["results"][0]["execution_id"])
        self.assertEqual(run.status.value, "failed")
        self.assertIn("deadline", run.error.lower())

    async def test_new_agent_grants_require_current_batch_and_approval_rechecks_source(self):
        from types import SimpleNamespace
        from app.domain import AgentDefinition, Conversation
        from app.services.conversations.core import ConversationService, ConversationApprovalStateError
        target = await self.publish('def run():\n    return {}\n')
        await self.context.agent_repo.save(
            AgentDefinition(id="recipient", name="Recipient", instructions="Keep", tool_ids=[]))
        await self.context.conversation_repo.create(
            Conversation(id="grant-chat", created_by_user_id="owner", channel_type="api"))
        service = ConversationService(self.context)
        profile = SimpleNamespace(id="profile", agent_id="main", policy={})
        request = {"agent_id": "recipient", "patch": {"add_tool_ids": [target.id]}, "tool_test_goal_id": "goal"}
        blocked = await service._create_agent_update_proposal(profile=profile, conversation_id="grant-chat",
                                                              origin_message_id="request", request=request)
        self.assertNotIn("approval_request", blocked)
        await self.invoke([{"input": {}, "expected_output": {}}])
        proposal = await service._create_agent_update_proposal(profile=profile, conversation_id="grant-chat",
                                                               origin_message_id="request", request=request)
        self.assertIn("approval_request", proposal, proposal)
        self.assertEqual(proposal["approval_request"]["metadata"]["tool_test_goal_id"], "goal")
        self.assertEqual((await self.context.agent_repo.get("recipient")).tool_ids, [])
        source = self.root / "case_trial" / "tools.py"
        source.write_text('def run():\n    return {"changed":True}\n')
        with self.assertRaisesRegex(ConversationApprovalStateError, "passing batch"):
            await service.approve_request(proposal["approval_request"]["id"], actor_user_id="owner", reason="Review")
        self.assertEqual((await self.context.agent_repo.get("recipient")).tool_ids, [])
        source.write_text('def run():\n    return {}\n')
        approved = await service.approve_request(proposal["approval_request"]["id"], actor_user_id="owner",
                                                 reason="Review current evidence")
        self.assertEqual(approved["approval_request"]["status"], "approved")
        saved = await self.context.agent_repo.get("recipient")
        self.assertEqual(saved.tool_ids, [target.id])
        self.assertEqual(saved.instructions, "Keep")

    async def test_assignment_gate_preserves_existing_grants_and_rejects_foreign_evidence(self):
        from app.services.agent_tool_assignments import validate_added_tools
        target = await self.publish('def run():\n    return {}\n')
        await validate_added_tools(self.context.tool_repo, [target.id], [target.id])
        with self.assertRaisesRegex(ValueError, "tool_test_goal_id"):
            await validate_added_tools(self.context.tool_repo, [], [target.id])
        await self.invoke([{"input": {}, "expected_output": {}}])
        with self.assertRaisesRegex(ValueError, "passing batch"):
            await validate_added_tools(self.context.tool_repo, [], [target.id], context=self.context,
                                       owner_user_id="other", test_goal_id="goal")

    async def test_workflow_gate_covers_new_recipients_and_inline_contract_changes(self):
        from app.domain import AgentDefinition, WorkflowDefinition
        from app.services.agent_tool_assignments import validate_workflow_generated_grants
        target = await self.publish('def run():\n    return {}\n')
        workflow = WorkflowDefinition(id="adoption", name="Adoption", entrypoint="n",
                                      agent_definitions=[AgentDefinition(id="a", name="A", tool_ids=[target.id])],
                                      tool_definitions=[target])
        with self.assertRaisesRegex(ValueError, "tool_test_goal_id"):
            await validate_workflow_generated_grants(self.context, None, workflow, owner_user_id="owner")
        await self.invoke([{"input": {}, "expected_output": {}}])
        added = await validate_workflow_generated_grants(self.context, None, workflow,
                                                         owner_user_id="owner", test_goal_id="goal")
        self.assertEqual(added, [target.id])
        self.assertEqual(
            await validate_workflow_generated_grants(self.context, workflow, workflow, owner_user_id="owner"), [])
        moved = workflow.model_copy(
            update={"agent_definitions": [AgentDefinition(id="b", name="B", tool_ids=[target.id])]})
        with self.assertRaisesRegex(ValueError, "tool_test_goal_id"):
            await validate_workflow_generated_grants(self.context, workflow, moved, owner_user_id="owner")
        changed = target.model_copy(update={"input_schema": {"type": "object", "required": ["new"]}})
        mismatch = workflow.model_copy(update={"tool_definitions": [changed]})
        with self.assertRaisesRegex(ValueError, "registered contract"):
            await validate_workflow_generated_grants(self.context, workflow, mismatch,
                                                     owner_user_id="owner", test_goal_id="goal")

    async def test_existing_generated_grant_cannot_bypass_review_with_inline_target_replacement(self):
        from app.domain import AgentDefinition, WorkflowDefinition
        from app.services.agent_tool_assignments import validate_workflow_generated_grants
        target = await self.publish('def run():\n    return {}\n')
        await self.invoke([{"input": {}, "expected_output": {}}])
        workflow = WorkflowDefinition(id="replacement", name="Replacement", entrypoint="n",
                                      agent_definitions=[AgentDefinition(id="a", name="A", tool_ids=[target.id])],
                                      tool_definitions=[target])
        replacement = target.model_copy(update={"implementation": target.implementation.model_copy(
            update={"target": "app.tools.implementations.other.run"})})
        proposed = workflow.model_copy(update={"tool_definitions": [replacement]})
        for current in (workflow, workflow.model_copy(update={"tool_definitions": []})):
            with self.assertRaisesRegex(ValueError, "registered contract"):
                await validate_workflow_generated_grants(self.context, current, proposed,
                                                         owner_user_id="owner", test_goal_id="goal")

    async def test_workflow_create_review_records_and_rechecks_generated_adoption_evidence(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        from app.domain import AgentDefinition, WorkflowDefinition, Conversation
        from app.services.conversations.core import ConversationService, ConversationApprovalStateError
        target = await self.publish('def run():\n    return {}\n')
        await self.invoke([{"input": {}, "expected_output": {}}])
        await self.context.conversation_repo.create(
            Conversation(id="workflow-grant-chat", created_by_user_id="owner", channel_type="api"))
        workflow = WorkflowDefinition(id="reviewed-adoption", name="Reviewed adoption", entrypoint="n",
                                      nodes=[{"id": "n", "name": "Review", "node_type": "task", "task_id": "t",
                                              "agent_id": "a"}],
                                      agent_definitions=[AgentDefinition(id="a", name="A", tool_ids=[target.id])],
                                      task_definitions=[
                                          {"id": "t", "name": "Task", "description": "Review synthetic input",
                                           "agent_id": "a"}],
                                      tool_definitions=[target])
        service = ConversationService(self.context)
        profile = SimpleNamespace(id="profile", agent_id="main", policy={}, default_model_profile_id=None)
        # Domain validation/repair is covered by the workflow proposal module;
        # keep this test focused on the real review and persistence boundaries.
        with patch.object(ConversationService, "_repair_workflow_until_valid",
                          new=AsyncMock(return_value=(workflow, {}))):
            proposal = await service._create_workflow_create_proposal(profile=profile,
                                                                      conversation_id="workflow-grant-chat",
                                                                      origin_message_id="request", request={
                    "workflow": workflow.model_dump(mode="json"), "tool_test_goal_id": "goal"})
        self.assertIn("approval_request", proposal, proposal)
        metadata = proposal["approval_request"]["metadata"]
        self.assertEqual(metadata["generated_tool_additions"], [target.id])
        self.assertEqual(metadata["tool_test_goal_id"], "goal")
        source = self.root / "case_trial" / "tools.py"
        source.write_text('def run():\n    return {"changed":True}\n')
        with self.assertRaisesRegex(ConversationApprovalStateError, "passing batch"):
            await service.approve_request(proposal["approval_request"]["id"], actor_user_id="owner", reason="Review")
        self.assertIsNone(await self.context.workflow_repo.get(workflow.id))
        source.write_text('def run():\n    return {}\n')
        result = await service.approve_request(proposal["approval_request"]["id"], actor_user_id="owner",
                                               reason="Review matching source")
        self.assertEqual(result["workflow"]["id"], workflow.id)
        self.assertEqual((await self.context.workflow_repo.get(workflow.id)).agent_definitions[0].tool_ids, [target.id])

    async def test_test_runtime_limit_applies_to_entire_batch(self):
        await self.publish('import asyncio\nasync def run():\n    await asyncio.sleep(0.6)\n    return {}\n')
        result = await self.invoke([{"input": {}, "expected_output": {}}, {"input": {}, "expected_output": {}}],
                                   max_runtime_seconds=1)
        self.assertFalse(result["runtime_tests_verified"])
        self.assertEqual(len(result["results"]), 2)
        self.assertTrue(result["results"][0]["passed"])
        self.assertFalse(result["results"][1]["passed"])
        self.assertFalse((await self.inspect())["runtime_tests_verified"])

    async def test_chat_inspector_uses_conversation_owner_with_shared_evidence_handler(self):
        from types import SimpleNamespace
        from app.domain import Conversation
        from app.services.conversations.core import ConversationService
        await self.publish('def run():\n    return {}\n')
        await self.invoke([{"input": {}, "expected_output": {}}])
        service = ConversationService(self.context)
        await self.context.conversation_repo.create(
            Conversation(id="inspection-chat", created_by_user_id="owner", channel_type="api"))
        tool = next(item for item in list_builtin_tool_definitions() if item.id == "agency.tool.workspace.verify")
        result = await service._execute_conversation_tool_management_tool(
            profile=SimpleNamespace(policy={}), conversation_id="inspection-chat", tool=tool,
            arguments={"tool_id": "generated.case_trial", "goal_id": "goal"}, origin_message_id="inspection-request")
        self.assertTrue(result["result"]["runtime_tests_verified"])
        await self.context.conversation_repo.create(
            Conversation(id="foreign-chat", created_by_user_id="other", channel_type="api"))
        await self.context.user_repo.save(UserDefinition(id="other", email="other@example.test"))
        blocked = await service._execute_conversation_tool_management_tool(
            profile=SimpleNamespace(policy={}), conversation_id="foreign-chat", tool=tool,
            arguments={"tool_id": "generated.case_trial", "goal_id": "goal"}, origin_message_id="inspection-request")
        self.assertEqual(blocked["result"]["status"], "not_found")

    async def test_sql_foreign_keys_retain_standalone_goal_linked_cases(self):
        from sqlalchemy import event
        from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
        from app.db.models import Base
        from app.db.repositories.domain_sql import SQLGoalRepository
        from app.runtime.native.state import SQLExecutionStore
        from app.runtime.native.events import ExecutionEventEmitter
        from app.services.generated_tool_tools import test_generated_tool
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")

        @event.listens_for(engine.sync_engine, "connect")
        def enable_constraints(connection, record):
            connection.execute("PRAGMA foreign_keys=ON")

        try:
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
            factory = async_sessionmaker(engine, expire_on_commit=False)
            self.context.goal_repo = SQLGoalRepository(factory)
            await self.context.goal_repo.save(GoalDefinition(id="goal", objective="SQL fixture", owner_actor="owner"))
            store = SQLExecutionStore(factory)
            self.context.execution_store = store
            self.context.tool_service.execution_store = store
            self.context.tool_service.emitter = ExecutionEventEmitter(store)
            await self.publish('def run(value):\n    return {"value": value}\n')
            result = await test_generated_tool(self.context, {"tool_id": "generated.case_trial", "goal_id": "goal",
                                                              "cases": [{"input": {"value": "fixture"},
                                                                         "expected_output": {"value": "fixture"}},
                                                                        {"input": {"value": ""},
                                                                         "expected_output": {"value": ""}}]},
                                               owner_user_id="owner")
            self.assertEqual(result["status"], "passed", result)
            goal = await SQLGoalRepository(factory).get("goal")
            self.assertEqual(len(goal.execution_ids), 2)
            for execution_id in goal.execution_ids:
                run = await SQLExecutionStore(factory).get_execution(execution_id)
                self.assertIsNone(run.workflow_id)
                self.assertEqual(run.created_by, "owner")
                self.assertEqual(run.goal_id, "goal")
                self.assertEqual(run.status.value, "completed")
                self.assertTrue(await store.list_events(run.id))
            # A fresh SQL repository/context can read batch verification; it
            # is not held only in the testing worker's in-memory return value.
            from app.services.generated_tool_tools import inspect_generated_tool_verification
            self.context.goal_repo = SQLGoalRepository(factory)
            self.context.execution_store = SQLExecutionStore(factory)
            inspected = await inspect_generated_tool_verification(self.context,
                                                                  {"tool_id": "generated.case_trial",
                                                                   "goal_id": "goal"}, owner_user_id="owner")
            self.assertTrue(inspected["runtime_tests_verified"], inspected)
            # Null is intentional; fabricated non-null IDs must still fail.
            from sqlalchemy.exc import IntegrityError
            with self.assertRaises(IntegrityError):
                await store.save_execution(Execution(id="invalid", workflow_id="missing", runtime_adapter_id="native"))
        finally:
            await engine.dispose()

    async def test_stopped_parent_cannot_scaffold_package(self):
        from app.domain import ExecutionStatus
        run = await self.context.execution_store.get_execution("parent")
        run.status = ExecutionStatus.CANCELLED
        await self.context.execution_store.update_execution(run)
        tool = next(t for t in list_builtin_tool_definitions() if t.id == "agency.tool.workspace.scaffold")
        result = await self.executor.aexecute(tool, {"package_id": "blocked_package", "name": "Blocked",
                                                     "description": "Fixture", "function_name": "run"},
                                              self.execution_context)
        self.assertEqual(result["status"], "blocked")
        self.assertFalse((self.root / "blocked_package").exists())

    async def test_all_workspace_operations_reject_paused_source_goal_before_service_creation(self):
        from app.domain import ExecutionStatus
        from app.domain.goals import GoalStatus
        await self.context.goal_repo.save(
            GoalDefinition(id="pursuit", objective="Fixture", owner_actor="owner", status=GoalStatus.PAUSED))
        parent = await self.context.execution_store.get_execution("parent")
        parent.status = ExecutionStatus.RUNNING
        parent.goal_id = "pursuit"
        await self.context.execution_store.update_execution(parent)
        tools = {t.id: t for t in list_builtin_tool_definitions()}
        calls = {
            "list": {},
            "verify": {"tool_id": "generated.case_trial", "goal_id": "goal"},
            "test": {"tool_id": "generated.case_trial", "goal_id": "goal",
                     "cases": [{"input": {}, "expected_output": {}}]},
            "scaffold": {"package_id": "blocked_package", "name": "Blocked", "description": "Fixture",
                         "function_name": "run"},
            "publish": {"package_id": "case_trial", "tool_id": "generated.blocked", "name": "Blocked",
                        "description": "Fixture", "callable_name": "run", "input_schema": {"type": "object"},
                        "output_schema": {"type": "object"}},
        }
        with patch("app.services.generated_tool_tools.GeneratedToolWorkspaceService",
                   side_effect=AssertionError("Workspace must not be opened")):
            for action, arguments in calls.items():
                result = await self.executor.aexecute(tools["agency.tool.workspace." + action], arguments,
                                                      self.execution_context)
                self.assertEqual(result["status"], "blocked", action)
        self.assertFalse((self.root / "blocked_package").exists())
        self.assertIsNone(await self.context.tool_repo.get("generated.blocked"))
        self.assertEqual((await self.context.goal_repo.get("goal")).execution_ids, [])

    async def interrupt_running_trial(self, *, pause_source_goal):
        from app.domain import ExecutionStatus
        from app.domain.goals import GoalStatus
        from unittest.mock import AsyncMock
        await self.publish('def run():\n    return {"value":"done"}\n')
        parent = await self.context.execution_store.get_execution("parent")
        parent.status = ExecutionStatus.RUNNING
        if pause_source_goal:
            await self.context.goal_repo.save(
                GoalDefinition(id="pursuit", objective="Fixture", owner_actor="owner", status=GoalStatus.ACTIVE))
            parent.goal_id = "pursuit"
        await self.context.execution_store.update_execution(parent)
        started, cancelled = asyncio.Event(), asyncio.Event()

        async def hold(*args, **kwargs):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        with patch.object(self.context.tool_service.tool_registry, "execute",
                          new=AsyncMock(side_effect=hold)) as operation:
            call = asyncio.create_task(self.invoke([{"input": {}, "expected_output": {"value": "done"}},
                                                    {"input": {}, "expected_output": {"value": "done"}}]))
            async with asyncio.timeout(3):
                await started.wait()
            if pause_source_goal:
                await self.context.goal_repo.update("pursuit", {"status": GoalStatus.PAUSED})
            else:
                parent.status = ExecutionStatus.CANCELLED
                await self.context.execution_store.update_execution(parent)
            async with asyncio.timeout(3):
                result = await call
            self.assertEqual(operation.await_count, 1)
        self.assertTrue(cancelled.is_set())
        self.assertFalse(result["runtime_tests_verified"])
        self.assertEqual(len(result["results"]), 1)
        self.assertTrue(result["results"][0]["cancelled"])
        run = await self.context.execution_store.get_execution(result["results"][0]["execution_id"])
        self.assertEqual(run.status, ExecutionStatus.CANCELLED)
        self.assertIsNone(run.output_payload)
        self.assertFalse(run.metadata["generated_test_batch"]["passed"])
        if pause_source_goal:
            self.assertEqual((await self.context.goal_repo.get("pursuit")).status, GoalStatus.PAUSED)

    async def test_parent_stop_cancels_trial_and_prevents_next_case(self):
        await self.interrupt_running_trial(pause_source_goal=False)

    async def test_parent_goal_pause_cancels_trial_and_prevents_next_case(self):
        await self.interrupt_running_trial(pause_source_goal=True)

    async def test_direct_trial_cannot_borrow_an_ownerless_parent(self):
        from app.domain import ExecutionStatus
        from app.tools.service import ToolTestFailure
        from unittest.mock import AsyncMock
        target = await self.publish('def run():\n    return {}\n')
        await self.context.execution_store.save_execution(
            Execution(id="ownerless", workflow_id="workflow", runtime_adapter_id="native",
                      status=ExecutionStatus.RUNNING))
        with patch.object(self.context.tool_service.tool_registry, "execute", new=AsyncMock()) as operation:
            with self.assertRaises(ToolTestFailure) as stopped:
                await self.context.tool_service.test_tool(target, {}, actor_user_id=None,
                                                          parent_execution_id="ownerless")
            operation.assert_not_awaited()
        run = await self.context.execution_store.get_execution(stopped.exception.execution_id)
        self.assertEqual(run.status, ExecutionStatus.CANCELLED)
        self.assertIsNone(run.output_payload)

    async def test_parent_stop_discards_thread_result_without_claiming_thread_termination(self):
        import threading
        from app.domain import ExecutionStatus
        from unittest.mock import AsyncMock
        await self.publish('def run():\n    return {"value":"late"}\n')
        started, release, finished = threading.Event(), threading.Event(), threading.Event()

        def worker():
            started.set()
            release.wait(3)
            finished.set()
            return {"value": "late"}

        async def threaded(*args, **kwargs):
            return await asyncio.to_thread(worker)

        with patch.object(self.context.tool_service.tool_registry, "execute", new=AsyncMock(side_effect=threaded)):
            call = asyncio.create_task(self.invoke([{"input": {}, "expected_output": {"value": "late"}}]))
            try:
                self.assertTrue(await asyncio.to_thread(started.wait, 2))
                parent = await self.context.execution_store.get_execution("parent")
                parent.status = ExecutionStatus.CANCELLED
                await self.context.execution_store.update_execution(parent)
                async with asyncio.timeout(2):
                    result = await call
                self.assertFalse(finished.is_set())
                self.assertFalse(result["runtime_tests_verified"])
                child_id = result["results"][0]["execution_id"]
            finally:
                release.set()
                await asyncio.gather(call, return_exceptions=True)
                await asyncio.to_thread(finished.wait, 2)
        child = await self.context.execution_store.get_execution(child_id)
        self.assertEqual(child.status, ExecutionStatus.CANCELLED)
        self.assertIsNone(child.output_payload)

    async def runtime_call(self, tool, *, owner="owner", execution_id="chat-fixture", workflow_id=None):
        return await self.context.tool_service.tool_registry.execute(tool, {},
                                                                     execution_id=execution_id, workflow_id=workflow_id,
                                                                     actor_user_id=owner)

    async def test_runtime_rejects_registered_tool_without_owned_passing_batch(self):
        from app.runtime.native.errors import ToolExecutionError
        target = await self.publish('def run():\n    return {"value":"untested"}\n')
        with self.assertRaisesRegex(ToolExecutionError, "passing batch"):
            await self.runtime_call(target)

    async def test_runtime_republished_revision_needs_new_tests_and_rejects_stale_definition(self):
        from app.runtime.native.errors import ToolExecutionError
        old = await self.publish('def run():\n    return {"value":"old"}\n')
        tested = await self.invoke([{"input": {}, "expected_output": {"value": "old"}}])
        self.assertTrue(tested["runtime_tests_verified"], tested)
        self.assertEqual(await self.runtime_call(old), {"value": "old"})
        new = await self.publish('def run():\n    return {"value":"new"}\n')
        with self.assertRaisesRegex(ToolExecutionError, "passing batch"):
            await self.runtime_call(new)
        tested = await self.invoke([{"input": {}, "expected_output": {"value": "new"}}])
        self.assertTrue(tested["runtime_tests_verified"], tested)
        with self.assertRaisesRegex(ToolExecutionError, "registered contract"):
            await self.runtime_call(old)
        self.assertEqual(await self.runtime_call(new), {"value": "new"})

    async def test_runtime_cannot_borrow_foreign_evidence_or_actor_hint(self):
        from app.runtime.native.errors import ToolExecutionError
        await self.context.user_repo.save(UserDefinition(id="other", email="other@example.test"))
        target = await self.publish('def run():\n    return {}\n')
        self.assertTrue((await self.invoke([{"input": {}, "expected_output": {}}]))["runtime_tests_verified"])
        with self.assertRaisesRegex(ToolExecutionError, "passing batch"):
            await self.runtime_call(target, owner="other")
        with self.assertRaisesRegex(ToolExecutionError, "owner"):
            await self.runtime_call(target, owner="other", execution_id="parent", workflow_id="workflow")

    async def test_runtime_workflow_resolves_persisted_owner_and_obeys_stop(self):
        from app.domain import ExecutionStatus
        from app.runtime.native.errors import ToolExecutionError
        target = await self.publish('def run():\n    return {}\n')
        self.assertTrue((await self.invoke([{"input": {}, "expected_output": {}}]))["runtime_tests_verified"])
        self.assertEqual(await self.runtime_call(target, owner=None, execution_id="parent", workflow_id="workflow"), {})
        parent = await self.context.execution_store.get_execution("parent")
        parent.status = ExecutionStatus.CANCELLED
        await self.context.execution_store.update_execution(parent)
        with self.assertRaisesRegex(ToolExecutionError, "source"):
            await self.runtime_call(target, owner=None, execution_id="parent", workflow_id="workflow")

    async def test_runtime_does_not_accept_verification_for_concurrently_changed_contract(self):
        from app.runtime.native.errors import ToolExecutionError
        from unittest.mock import AsyncMock
        target = await self.publish('def run():\n    return {}\n')
        with patch("app.services.generated_tool_tools.inspect_generated_tool_verification",
                   new=AsyncMock(
                       return_value={"runtime_tests_verified": True, "contract_fingerprint": "another-revision"})):
            with self.assertRaisesRegex(ToolExecutionError, "passing batch"):
                await self.runtime_call(target)

    async def test_runtime_test_marker_without_exact_source_cannot_skip_evidence(self):
        from app.domain import ExecutionStatus
        from app.runtime.native.errors import ToolExecutionError
        target = await self.publish('def run():\n    return {}\n')
        await self.context.execution_store.save_execution(
            Execution(id="pretend-test", workflow_id=None, runtime_adapter_id="native",
                      status=ExecutionStatus.RUNNING, created_by="owner",
                      metadata={"mode": "tool_test", "tool_id": target.id}))
        with self.assertRaisesRegex(ToolExecutionError, "test source"):
            await self.runtime_call(target, execution_id="pretend-test")

    async def test_runtime_fails_closed_without_application_evidence_context(self):
        from app.tools.registry import ToolRegistry
        from app.runtime.native.errors import ToolExecutionError
        target = await self.publish('def run():\n    return {}\n')
        with self.assertRaisesRegex(ToolExecutionError, "evidence context"):
            await ToolRegistry().execute(target, {}, execution_id="unknown", actor_user_id="owner")

    async def test_equipped_native_agent_requires_current_case_evidence_after_republish(self):
        await self.equipped_native_agent_journey()

    async def test_standalone_agent_node_inherits_owned_generated_evidence_and_equipment_pin(self):
        await self.equipped_native_agent_journey(agent_node=True)

    async def equipped_native_agent_journey(self, *, agent_node=False):
        from app.domain import (AgentDefinition, TaskDefinition, WorkflowDefinition,
                                WorkflowNodeDefinition, ModelProfileDefinition, MemorySettings, ExecutionStatus)
        from app.llm.base import ModelResponse, ModelToolCall
        class FixtureModel:
            def __init__(self, profile, env):
                pass

            def count_tokens(self, messages, **kwargs):
                return 1

            async def agenerate_text(self, messages, **kwargs):
                if any(message.role == "tool" for message in messages):
                    return ModelResponse(content="Synthetic result retained", provider="fake", model="fixture")
                return ModelResponse(content=None, tool_calls=[ModelToolCall(id="fixture-call",
                                                                             name="case_trial", arguments={})],
                                     provider="fake", model="fixture")

        self.context.llm_provider_registry.register("fake", FixtureModel)
        await self.context.runtime_registry.register_model_profile(ModelProfileDefinition(
            id="fixture-model", name="Fixture", provider="fake", model="fixture", supports_tools=True))
        target = await self.publish('def run():\n    return {"value":"first"}\n')
        agent = AgentDefinition(id="fixture-agent", name="Fixture", instructions="Call the synthetic tool",
                                model_profile_id="fixture-model", tool_ids=[target.id],
                                memory=MemorySettings(enabled=False))
        task = TaskDefinition(id="fixture-task", name="Fixture", description="Call synthetic tool", agent_id=agent.id)
        workflow = WorkflowDefinition(id="fixture-workflow", name="Fixture", entrypoint="node",
                                      agent_definitions=[agent], task_definitions=[task], tool_definitions=[target],
                                      nodes=[WorkflowNodeDefinition(id="node", name="Fixture", node_type="task",
                                                                    task_id=task.id, agent_id=agent.id)],
                                      metadata={"created_by": "owner"})
        if agent_node:
            workflow.task_definitions = []
            workflow.nodes = [
                WorkflowNodeDefinition(id="node", name="Standalone", node_type="agent", agent_id=agent.id)]
        engine = self.context.execution_engine
        await engine.register_workflow(workflow)

        async def run_workflow():
            run = await engine.create_execution(workflow.id, {}, {"created_by": "owner"})
            return await engine.start_execution(run.id)

        rejected = await run_workflow()
        self.assertEqual(rejected.status, ExecutionStatus.FAILED, rejected.error)
        self.assertIn("passing batch", rejected.error)
        tested = await self.invoke([{"input": {}, "expected_output": {"value": "first"}}])
        self.assertTrue(tested["runtime_tests_verified"], tested)
        from app.services.agent_tool_assignments import validate_workflow_generated_grants
        await validate_workflow_generated_grants(self.context, None, workflow, owner_user_id="owner",
                                                 test_goal_id="goal")
        await engine.register_workflow(workflow)
        completed = await run_workflow()
        self.assertEqual(completed.status, ExecutionStatus.COMPLETED, completed.error)
        events = await self.context.execution_store.list_events(completed.id)
        outputs = [event.payload["output"] for event in events if event.event_type.value == "tool.call.completed"]
        self.assertEqual(outputs, [{"value": "first"}])
        upgraded = await self.publish('def run():\n    return {"value":"second"}\n')
        workflow.tool_definitions = [upgraded]
        await engine.register_workflow(workflow)
        rejected_upgrade = await run_workflow()
        self.assertEqual(rejected_upgrade.status, ExecutionStatus.FAILED, rejected_upgrade.error)
        self.assertIn("passing batch", rejected_upgrade.error)
        if agent_node:
            self.assertTrue(
                (await self.invoke([{"input": {}, "expected_output": {"value": "second"}}]))["runtime_tests_verified"])
            still_old_pin = await run_workflow()
            self.assertEqual(still_old_pin.status, ExecutionStatus.FAILED)
            self.assertIn("equipped revision", still_old_pin.error)

    async def create_generated_chat_review(self, target, arguments=None):
        from types import SimpleNamespace
        from app.domain import Conversation
        from app.services.conversations.core import ConversationService
        await self.context.conversation_repo.save(
            Conversation(id="review-chat", created_by_user_id="owner", channel_type="api"))
        from app.domain import AgentDefinition
        from app.services.generated_tool_tools import generated_tool_contract_fingerprint
        await self.context.agent_repo.save(AgentDefinition(id="fixture-agent", name="Fixture", tool_ids=[target.id],
                                                           metadata={"generated_tool_grants": {
                                                               target.id: generated_tool_contract_fingerprint(
                                                                   target)}}))
        chat = ConversationService(self.context)
        review = await chat._create_tool_execution_approval(
            profile=SimpleNamespace(id="fixture-profile", agent_id="fixture-agent"),
            conversation_id="review-chat", tool=target, arguments=arguments or {}, tool_call_id="fixture-review",
            origin_message_id=None)
        return chat, review["approval_request"]["id"]

    async def test_chat_publication_review_rejects_a_changed_candidate_source(self):
        from app.services.conversations.core import ConversationApprovalStateError
        from app.services.generated_tool_tools import WORKSPACE_APPROVAL_FINGERPRINT
        from app.services.generated_tool_workspace import GeneratedToolWorkspaceError

        tool = next(t for t in list_builtin_tool_definitions() if t.id == "agency.tool.workspace.publish")
        await self.context.tool_repo.save(tool)
        path = self.root / "case_trial" / "tools.py"
        path.write_text('def run():\n    return {"value": "reviewed"}\n', encoding="utf-8")
        arguments = {"package_id": "case_trial", "tool_id": "generated.case_trial", "name": "case_trial",
                     "description": "Candidate", "callable_name": "run",
                     "input_schema": {"type": "object"}, "output_schema": {"type": "object"}}
        with patch("app.services.generated_tool_workspace.generated_tools_root", return_value=self.root):
            chat, review_id = await self.create_generated_chat_review(tool, arguments)
            pending = await self.context.conversation_approval_repo.get(review_id)
            self.assertIn(WORKSPACE_APPROVAL_FINGERPRINT, pending.metadata)
            path.write_text('def run():\n    return {"value": "edited"}\n', encoding="utf-8")
            with self.assertRaisesRegex(ConversationApprovalStateError, "source or contract changed"):
                await chat.approve_request(review_id, actor_user_id="owner", reason="Check exact candidate source")
            with self.assertRaisesRegex(GeneratedToolWorkspaceError, "source or contract changed"):
                await self.service.publish_tool(expected_fingerprint=pending.metadata[WORKSPACE_APPROVAL_FINGERPRINT],
                                                **arguments)
        self.assertIsNone(await self.context.tool_repo.get(arguments["tool_id"]))

    async def test_chat_case_review_rejects_republication_of_the_target(self):
        from app.services.conversations.core import ConversationApprovalStateError
        from app.services.generated_tool_tools import WORKSPACE_APPROVAL_FINGERPRINT, test_generated_tool

        original = await self.publish('def run():\n    return {"value": "reviewed"}\n')
        await self.context.tool_repo.save(self.tool)
        arguments = {
            "tool_id": original.id, "goal_id": "goal",
            "cases": [{"input": {}, "expected_output": {"value": "reviewed"}}],
        }
        chat, review_id = await self.create_generated_chat_review(self.tool, arguments)
        await self.publish('def run():\n    return {"value": "edited"}\n')
        with self.assertRaisesRegex(ConversationApprovalStateError, "source or contract changed"):
            await chat.approve_request(review_id, actor_user_id="owner", reason="Check exact case-test target")
        saved = await self.context.conversation_approval_repo.get(review_id)
        self.assertEqual(saved.status.value, "pending")
        outcome = await test_generated_tool(self.context, arguments, owner_user_id="owner",
                                            expected_fingerprint=saved.metadata[WORKSPACE_APPROVAL_FINGERPRINT])
        self.assertEqual(outcome["status"], "blocked")
        self.assertEqual((await self.context.goal_repo.get("goal")).execution_ids, [])

    async def test_native_case_review_reuses_only_the_reviewed_target(self):
        from app.domain import ExecutionStatus, WorkflowDefinition
        from app.runtime.native.approvals import ApprovalManager
        from app.runtime.native.errors import ExecutionApprovalSuspendedError, ToolExecutionError
        from app.runtime.native.events import ExecutionEventEmitter
        from app.runtime.native.state import NativeExecutionState
        from app.runtime.native.tool_executor import ToolExecutor
        from app.services.generated_tool_tools import WORKSPACE_APPROVAL_FINGERPRINT

        store = self.context.execution_store
        workflow = WorkflowDefinition(id="workflow", name="Case review", entrypoint="unused", tool_definitions=[self.tool])
        arguments = {"tool_id": "generated.case_trial", "goal_id": "goal",
                     "cases": [{"input": {}, "expected_output": {"value": "reviewed"}}]}
        emitter = ExecutionEventEmitter(store)
        for source_changed in (False, True):
            with self.subTest(source_changed=source_changed):
                await self.publish('def run():\n    return {"value": "reviewed"}\n')
                parent = Execution(id=f"workspace-case-{source_changed}", workflow_id=workflow.id,
                                   runtime_adapter_id="native", status=ExecutionStatus.RUNNING, created_by="owner")
                await store.save_execution(parent)
                state = NativeExecutionState(execution_id=parent.id, workflow_id=workflow.id)
                manager = ApprovalManager(store)
                request_executor = ToolExecutor(manager)
                request_executor.tool_registry = self.context.tool_service.tool_registry
                with self.assertRaises(ExecutionApprovalSuspendedError):
                    await request_executor.execute(workflow, state, emitter, tool_id=self.tool.id, arguments=arguments)
                review = (await store.list_approval_requests(parent.id))[0]
                self.assertIn(WORKSPACE_APPROVAL_FINGERPRINT, review["request_payload"]["approval_metadata"])
                if source_changed:
                    await self.publish('def run():\n    return {"value": "edited"}\n')
                self.assertTrue(await manager.approve(execution_id=parent.id, tool_id=self.tool.id))
                resumed = await store.get_execution(parent.id)
                resumed.status = ExecutionStatus.RUNNING
                await store.update_execution(resumed)
                restored = ToolExecutor(ApprovalManager(store))
                restored.tool_registry = self.context.tool_service.tool_registry
                if source_changed:
                    with self.assertRaisesRegex(ToolExecutionError, "source or contract changed"):
                        await restored.execute(workflow, state, emitter, tool_id=self.tool.id, arguments=arguments)
                else:
                    result = await restored.execute(workflow, state, emitter, tool_id=self.tool.id, arguments=arguments)
                    self.assertTrue(result["runtime_tests_verified"], result)

    async def test_chat_generated_approval_cannot_execute_republished_and_retested_code(self):
        from fastapi import BackgroundTasks
        from app.services.conversations.core import ConversationApprovalStateError
        target = await self.publish('def run():\n    return {"value":"reviewed"}\n')
        self.assertTrue(
            (await self.invoke([{"input": {}, "expected_output": {"value": "reviewed"}}]))["runtime_tests_verified"])
        chat, review_id = await self.create_generated_chat_review(target)
        await self.publish('def run():\n    return {"value":"replacement"}\n')
        self.assertTrue(
            (await self.invoke([{"input": {}, "expected_output": {"value": "replacement"}}]))["runtime_tests_verified"])
        with self.assertRaisesRegex(ConversationApprovalStateError, "reviewed revision"):
            await chat.approve_request(review_id, actor_user_id="owner", reason="Synthetic review",
                                       background_tasks=BackgroundTasks())
        saved = await self.context.conversation_approval_repo.get(review_id)
        self.assertEqual(saved.status.value, "pending")

    async def test_chat_generated_approval_executes_unchanged_reviewed_revision(self):
        from fastapi import BackgroundTasks
        from app.services.generated_tool_tools import GENERATED_APPROVAL_FINGERPRINT
        target = await self.publish('def run():\n    return {"value":"reviewed"}\n')
        self.assertTrue(
            (await self.invoke([{"input": {}, "expected_output": {"value": "reviewed"}}]))["runtime_tests_verified"])
        chat, review_id = await self.create_generated_chat_review(target)
        saved = await self.context.conversation_approval_repo.get(review_id)
        self.assertIn(GENERATED_APPROVAL_FINGERPRINT, saved.metadata)
        result = await chat.approve_request(review_id, actor_user_id="owner", reason="Synthetic review",
                                            background_tasks=BackgroundTasks())
        self.assertEqual(result["tool_result"], {"value": "reviewed"})

    async def test_chat_legacy_generated_review_requires_fresh_approval(self):
        from fastapi import BackgroundTasks
        from app.services.conversations.core import ConversationApprovalStateError
        from app.services.generated_tool_tools import GENERATED_APPROVAL_FINGERPRINT
        target = await self.publish('def run():\n    return {}\n')
        chat, review_id = await self.create_generated_chat_review(target)
        saved = await self.context.conversation_approval_repo.get(review_id)
        metadata = dict(saved.metadata)
        metadata.pop(GENERATED_APPROVAL_FINGERPRINT, None)
        await self.context.conversation_approval_repo.update(review_id, {"metadata": metadata})
        with self.assertRaisesRegex(ConversationApprovalStateError, "reviewed revision"):
            await chat.approve_request(review_id, actor_user_id="owner", reason="Synthetic review",
                                       background_tasks=BackgroundTasks())

    async def test_chat_rechecks_generated_revision_at_approved_dispatch(self):
        from fastapi import BackgroundTasks
        from unittest.mock import AsyncMock
        target = await self.publish('def run():\n    return {}\n')
        chat, review_id = await self.create_generated_chat_review(target)
        accepted = await self.context.conversation_approval_repo.update(review_id, {"status": "approved"})
        await self.publish('def run():\n    return {"value":"changed after acceptance"}\n')
        with patch.object(self.context.tool_service.tool_registry, "execute", new=AsyncMock()) as dispatch:
            result = await chat._execute_approved_tool_uncontrolled(accepted, background_tasks=BackgroundTasks())
            dispatch.assert_not_awaited()
        self.assertEqual(result["tool_result"]["status"], "error")
        self.assertIn("reviewed revision", result["tool_result"]["error"])

    async def native_generated_review_fixture(self):
        from app.domain import WorkflowDefinition, ExecutionStatus
        from app.runtime.native.approvals import ApprovalManager
        from app.runtime.native.tool_executor import ToolExecutor
        from app.runtime.native.state import NativeExecutionState
        from app.runtime.native.events import ExecutionEventEmitter
        from app.runtime.native.errors import ExecutionApprovalSuspendedError
        target = await self.publish('def run():\n    return {"value":"reviewed"}\n')
        target.security.requires_approval = True
        await self.context.tool_repo.save(target)
        tested = await self.invoke([{"input": {}, "expected_output": {"value": "reviewed"}}])
        self.assertTrue(tested["runtime_tests_verified"], tested)
        parent = await self.context.execution_store.get_execution("parent")
        parent.status = ExecutionStatus.RUNNING
        await self.context.execution_store.update_execution(parent)
        workflow = WorkflowDefinition(id="workflow", name="Synthetic review", entrypoint="unused",
                                      tool_definitions=[target])
        state = NativeExecutionState(execution_id="parent", workflow_id="workflow")
        emitter = ExecutionEventEmitter(self.context.execution_store)
        manager = ApprovalManager(self.context.execution_store)
        executor = ToolExecutor(manager)
        executor.tool_registry = self.context.tool_service.tool_registry
        with self.assertRaises(ExecutionApprovalSuspendedError):
            await executor.execute(workflow, state, emitter, tool_id=target.id, arguments={})
        return target, workflow, state, emitter, manager

    async def test_native_generated_approval_survives_manager_recreation_for_same_revision(self):
        from app.domain import ExecutionStatus
        from app.runtime.native.approvals import ApprovalManager
        from app.runtime.native.tool_executor import ToolExecutor
        from app.services.generated_tool_tools import GENERATED_APPROVAL_FINGERPRINT
        target, workflow, state, emitter, manager = await self.native_generated_review_fixture()
        requests = await self.context.execution_store.list_approval_requests("parent")
        self.assertIn(GENERATED_APPROVAL_FINGERPRINT, requests[0]["request_payload"]["approval_metadata"])
        self.assertTrue(await manager.approve(execution_id="parent", tool_id=target.id))
        parent = await self.context.execution_store.get_execution("parent")
        parent.status = ExecutionStatus.RUNNING
        await self.context.execution_store.update_execution(parent)
        restored = ToolExecutor(ApprovalManager(self.context.execution_store))
        restored.tool_registry = self.context.tool_service.tool_registry
        self.assertEqual(await restored.execute(workflow, state, emitter, tool_id=target.id, arguments={}),
                         {"value": "reviewed"})

    async def reject_changed_native_review(self, *, removes_approval):
        from app.domain import ExecutionStatus
        from app.runtime.native.approvals import ApprovalManager
        from app.runtime.native.tool_executor import ToolExecutor
        from app.runtime.native.errors import ToolExecutionError
        from app.services.generated_tool_tools import test_generated_tool
        from unittest.mock import AsyncMock
        target, workflow, state, emitter, manager = await self.native_generated_review_fixture()
        upgraded = await self.publish('def run():\n    return {"value":"replacement"}\n')
        upgraded.security.requires_approval = not removes_approval
        await self.context.tool_repo.save(upgraded)
        tested = await test_generated_tool(self.context,
                                           {"tool_id": target.id, "goal_id": "goal",
                                            "cases": [{"input": {}, "expected_output": {"value": "replacement"}}]},
                                           owner_user_id="owner")
        self.assertTrue(tested["runtime_tests_verified"], tested)
        workflow.tool_definitions = [upgraded]
        self.assertTrue(await manager.approve(execution_id="parent", tool_id=target.id))
        parent = await self.context.execution_store.get_execution("parent")
        parent.status = ExecutionStatus.RUNNING
        await self.context.execution_store.update_execution(parent)
        restored = ToolExecutor(ApprovalManager(self.context.execution_store))
        restored.tool_registry = self.context.tool_service.tool_registry
        with patch.object(restored.tool_registry, "execute", new=AsyncMock()) as dispatch:
            with self.assertRaisesRegex(ToolExecutionError, "reviewed revision"):
                await restored.execute(workflow, state, emitter, tool_id=target.id, arguments={})
            dispatch.assert_not_awaited()
        self.assertEqual(len(await self.context.execution_store.list_approval_requests("parent")), 1)

    async def test_native_generated_approval_rejects_retested_replacement(self):
        await self.reject_changed_native_review(removes_approval=False)

    async def test_native_generated_approval_cannot_be_bypassed_by_removing_review_requirement(self):
        await self.reject_changed_native_review(removes_approval=True)

    async def test_generated_chat_review_cannot_be_replaced_with_ordinary_target(self):
        from fastapi import BackgroundTasks
        from app.services.conversations.core import ConversationApprovalStateError
        target = await self.publish('def run():\n    return {}\n')
        chat, review_id = await self.create_generated_chat_review(target)
        changed = target.model_copy(deep=True)
        changed.implementation.target = "tests.native_test_tools"
        changed.tags = []
        await self.context.tool_repo.save(changed)
        with self.assertRaisesRegex(ConversationApprovalStateError, "reviewed revision"):
            await chat.approve_request(review_id, actor_user_id="owner", reason="Synthetic review",
                                       background_tasks=BackgroundTasks())

    async def test_saved_agent_grant_does_not_follow_retested_registry_upgrade(self):
        from app.domain import AgentDefinition
        from app.services.generated_tool_tools import generated_tool_contract_fingerprint
        from app.runtime.native.errors import ToolExecutionError
        old = await self.publish('def run():\n    return {"value":"approved"}\n')
        await self.invoke([{"input": {}, "expected_output": {"value": "approved"}}])
        await self.context.agent_repo.save(AgentDefinition(id="pinned-agent", name="Pinned", tool_ids=[old.id],
                                                           metadata={"generated_tool_grants": {
                                                               old.id: generated_tool_contract_fingerprint(old)}}))
        new = await self.publish('def run():\n    return {"value":"unreviewed"}\n')
        await self.invoke([{"input": {}, "expected_output": {"value": "unreviewed"}}])
        with self.assertRaisesRegex(ToolExecutionError, "equipped revision"):
            await self.context.tool_service.tool_registry.execute(new, {}, execution_id="chat-grant",
                                                                  actor_user_id="owner", agent_id="pinned-agent")

    async def agent_assignment_review(self, target, *, initialize=False):
        from app.domain import AgentDefinition, Conversation
        from app.services.conversations.core import ConversationService
        from types import SimpleNamespace
        if initialize:
            await self.context.agent_repo.save(
                AgentDefinition(id="grant-worker", name="Worker", metadata={"fixture": "preserve"}))
            await self.context.conversation_repo.save(
                Conversation(id="grant-chat", created_by_user_id="owner", channel_type="api"))
        chat = ConversationService(self.context)
        proposal = await chat._create_agent_update_proposal(
            profile=SimpleNamespace(id="main-profile", agent_id="main", policy={}), conversation_id="grant-chat",
            origin_message_id="grant-origin",
            request={"agent_id": "grant-worker", "patch": {"add_tool_ids": [target.id]},
                     "tool_test_goal_id": "goal"})
        self.assertIn("approval_request", proposal, proposal)
        return chat, proposal["approval_request"]

    async def test_reviewed_agent_grant_can_refresh_only_through_new_assignment_approval(self):
        await self.reviewed_agent_grant_refresh_journey()

    async def reviewed_agent_grant_refresh_journey(self):
        from fastapi import BackgroundTasks
        from app.runtime.native.errors import ToolExecutionError
        from app.services.generated_tool_tools import generated_tool_contract_fingerprint
        old = await self.publish('def run():\n    return {"value":"old"}\n')
        await self.invoke([{"input": {}, "expected_output": {"value": "old"}}])
        chat, approval = await self.agent_assignment_review(old, initialize=True)
        self.assertEqual(approval["proposed_payload"]["agent"]["metadata"]["generated_tool_grants"][old.id],
                         generated_tool_contract_fingerprint(old))
        await chat.approve_request(approval["id"], actor_user_id="owner", reason="Synthetic assignment",
                                   background_tasks=BackgroundTasks())

        async def call(tool):
            return await self.context.tool_service.tool_registry.execute(tool, {}, execution_id="grant-chat-run",
                                                                         actor_user_id="owner", agent_id="grant-worker")

        self.assertEqual(await call(old), {"value": "old"})
        new = await self.publish('def run():\n    return {"value":"new"}\n')
        await self.invoke([{"input": {}, "expected_output": {"value": "new"}}])
        chat, refresh = await self.agent_assignment_review(new)
        with self.assertRaisesRegex(ToolExecutionError, "equipped revision"):
            await call(new)
        await chat.approve_request(refresh["id"], actor_user_id="owner", reason="Synthetic refresh",
                                   background_tasks=BackgroundTasks())
        self.assertEqual(await call(new), {"value": "new"})
        self.assertEqual((await self.context.agent_repo.get("grant-worker")).metadata["fixture"], "preserve")

    async def test_pending_agent_assignment_cannot_adopt_new_retested_revision(self):
        from fastapi import BackgroundTasks
        from app.services.conversations.core import ConversationApprovalStateError
        old = await self.publish('def run():\n    return {"value":"old"}\n')
        await self.invoke([{"input": {}, "expected_output": {"value": "old"}}])
        chat, approval = await self.agent_assignment_review(old, initialize=True)
        await self.publish('def run():\n    return {"value":"new"}\n')
        await self.invoke([{"input": {}, "expected_output": {"value": "new"}}])
        with self.assertRaisesRegex(ConversationApprovalStateError, "equipped revision"):
            await chat.approve_request(approval["id"], actor_user_id="owner", reason="Stale review",
                                       background_tasks=BackgroundTasks())
        self.assertEqual((await self.context.agent_repo.get("grant-worker")).tool_ids, [])
        self.assertEqual((await self.context.conversation_approval_repo.get(approval["id"])).status.value, "pending")

    async def test_unrelated_agent_edit_cannot_forge_or_refresh_generated_pin(self):
        from app.domain import AgentDefinition
        from app.services.agent_tool_assignments import prepare_generated_grants
        from app.services.generated_tool_tools import generated_tool_contract_fingerprint
        old = await self.publish('def run():\n    return {}\n')
        await self.invoke([{"input": {}, "expected_output": {}}])
        current = AgentDefinition(id="a", name="A", tool_ids=[old.id],
                                  metadata={
                                      "generated_tool_grants": {old.id: generated_tool_contract_fingerprint(old)}})
        new = await self.publish('def run():\n    return {"value":"new"}\n')
        forged = current.model_copy(update={"description": "Unrelated", "metadata": {
            "generated_tool_grants": {new.id: generated_tool_contract_fingerprint(new)}}})
        normalized = await prepare_generated_grants(self.context, current, forged, owner_user_id="owner")
        self.assertEqual(normalized.metadata["generated_tool_grants"], current.metadata["generated_tool_grants"])
        removed = await prepare_generated_grants(self.context, current,
                                                 current.model_copy(update={"tool_ids": []}), owner_user_id="owner")
        self.assertNotIn("generated_tool_grants", removed.metadata)

    async def test_direct_generated_tool_node_retains_its_own_equipped_revision(self):
        from app.domain import WorkflowDefinition, WorkflowNodeDefinition, ExecutionStatus
        from app.services.agent_tool_assignments import validate_workflow_generated_grants
        old = await self.publish('def run():\n    return {"value":"old"}\n')
        await self.invoke([{"input": {}, "expected_output": {"value": "old"}}])
        workflow = WorkflowDefinition(id="node-workflow", name="Synthetic node", entrypoint="tool-node",
                                      tool_definitions=[old], nodes=[
                WorkflowNodeDefinition(id="tool-node", name="Tool", node_type="tool", tool_id=old.id)])
        await validate_workflow_generated_grants(self.context, None, workflow, owner_user_id="owner",
                                                 test_goal_id="goal")
        self.assertIn(old.id, workflow.nodes[0].metadata["generated_tool_grants"])
        engine = self.context.execution_engine
        await engine.register_workflow(workflow)

        async def run():
            execution = await engine.create_execution(workflow.id, {}, {"created_by": "owner"})
            return await engine.start_execution(execution.id)

        completed = await run()
        self.assertEqual(completed.status, ExecutionStatus.COMPLETED, completed.error)
        self.assertEqual(completed.output_payload["node_outputs"]["tool-node"], {"value": "old"})
        events = await self.context.execution_store.list_events(completed.id)
        self.assertEqual(sum(event.event_type.value == "tool.call.completed" for event in events), 1)
        new = await self.publish('def run():\n    return {"value":"new"}\n')
        await self.invoke([{"input": {}, "expected_output": {"value": "new"}}])
        workflow.tool_definitions = [new]
        await engine.register_workflow(workflow)
        rejected = await run()
        self.assertEqual(rejected.status, ExecutionStatus.FAILED, rejected.error)
        self.assertIn("equipped revision", rejected.error)

    async def test_workflow_task_pin_cannot_borrow_refreshed_agent_pin(self):
        from app.domain import AgentDefinition, TaskDefinition, WorkflowDefinition
        from app.services.generated_tool_tools import generated_tool_contract_fingerprint
        from app.runtime.native.approvals import ApprovalManager
        from app.runtime.native.tool_executor import ToolExecutor
        from app.runtime.native.state import NativeExecutionState
        from app.runtime.native.events import ExecutionEventEmitter
        from app.runtime.native.errors import ToolExecutionError
        old = await self.publish('def run():\n    return {}\n')
        old_metadata = {"generated_tool_grants": {old.id: generated_tool_contract_fingerprint(old)}}
        new = await self.publish('def run():\n    return {"value":"new"}\n')
        await self.invoke([{"input": {}, "expected_output": {"value": "new"}}])
        new_metadata = {"generated_tool_grants": {new.id: generated_tool_contract_fingerprint(new)}}
        workflow = WorkflowDefinition(id="workflow", name="Fixture", entrypoint="unused", tool_definitions=[new],
                                      agent_definitions=[
                                          AgentDefinition(id="a", name="A", tool_ids=[new.id], metadata=new_metadata)],
                                      task_definitions=[
                                          TaskDefinition(id="t", name="T", description="Fixture", agent_id="a",
                                                         tool_ids=[new.id], metadata=old_metadata)])
        state = NativeExecutionState(execution_id="parent", workflow_id="workflow", current_agent_id="a",
                                     current_task_id="t")
        executor = ToolExecutor(ApprovalManager(self.context.execution_store))
        executor.tool_registry = self.context.tool_service.tool_registry
        emitter = ExecutionEventEmitter(self.context.execution_store)
        with self.assertRaisesRegex(ToolExecutionError, "equipped revision"):
            await executor.execute(workflow, state, emitter, tool_id=new.id, arguments={})
        workflow.task_definitions[0].tool_ids = []
        self.assertEqual(await executor.execute(workflow, state, emitter, tool_id=new.id, arguments={}),
                         {"value": "new"})

    async def test_pending_catalog_workflow_grant_cannot_follow_retested_registry_revision(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        from fastapi import BackgroundTasks
        from app.domain import AgentDefinition, WorkflowDefinition, Conversation
        from app.services.conversations.core import ConversationService, ConversationApprovalStateError
        old = await self.publish('def run():\n    return {"value":"old"}\n')
        await self.invoke([{"input": {}, "expected_output": {"value": "old"}}])
        await self.context.conversation_repo.save(
            Conversation(id="catalog-review", created_by_user_id="owner", channel_type="api"))
        workflow = WorkflowDefinition(id="catalog-grant", name="Catalog grant", entrypoint="n",
                                      nodes=[{"id": "n", "name": "Task", "node_type": "task", "task_id": "t",
                                              "agent_id": "a"}],
                                      task_definitions=[
                                          {"id": "t", "name": "Task", "description": "Fixture", "agent_id": "a"}],
                                      agent_definitions=[AgentDefinition(id="a", name="A", tool_ids=[old.id])])
        service = ConversationService(self.context)
        with patch.object(ConversationService, "_repair_workflow_until_valid",
                          new=AsyncMock(return_value=(workflow, {}))):
            proposal = await service._create_workflow_create_proposal(
                profile=SimpleNamespace(id="main", agent_id="main", policy={}, default_model_profile_id=None),
                conversation_id="catalog-review", origin_message_id="request",
                request={"workflow": workflow.model_dump(mode="json"), "tool_test_goal_id": "goal"})
        self.assertIn("approval_request", proposal, proposal)
        await self.publish('def run():\n    return {"value":"new"}\n')
        await self.invoke([{"input": {}, "expected_output": {"value": "new"}}])
        with self.assertRaisesRegex(ConversationApprovalStateError, "equipped revision"):
            await service.approve_request(proposal["approval_request"]["id"], actor_user_id="owner",
                                          reason="Stale catalog review", background_tasks=BackgroundTasks())
        self.assertIsNone(await self.context.workflow_repo.get(workflow.id))

    async def test_legacy_unpinned_agent_requires_reviewed_migration_before_runtime(self):
        from app.domain import AgentDefinition, Conversation
        from app.runtime.native.errors import ToolExecutionError
        from fastapi import BackgroundTasks
        target = await self.publish('def run():\n    return {}\n')
        await self.invoke([{"input": {}, "expected_output": {}}])
        await self.context.agent_repo.save(AgentDefinition(id="grant-worker", name="Legacy", tool_ids=[target.id]))
        await self.context.conversation_repo.save(
            Conversation(id="grant-chat", created_by_user_id="owner", channel_type="api"))

        async def call():
            return await self.context.tool_service.tool_registry.execute(target, {}, execution_id="legacy-chat",
                                                                         actor_user_id="owner", agent_id="grant-worker")

        with self.assertRaisesRegex(ToolExecutionError, "equipped revision"):
            await call()
        chat, review = await self.agent_assignment_review(target)
        await chat.approve_request(review["id"], actor_user_id="owner", reason="Synthetic legacy migration",
                                   background_tasks=BackgroundTasks())
        self.assertEqual(await call(), {})

    async def direct_node_fixture(self, *, goal_linked=False, deadline=False):
        from app.domain import WorkflowDefinition, WorkflowNodeDefinition
        from app.domain.goals import GoalStatus
        from app.services.agent_tool_assignments import validate_workflow_generated_grants
        target = await self.publish('def run():\n    return {"value":"node"}\n')
        await self.invoke([{"input": {}, "expected_output": {"value": "node"}}])
        workflow = WorkflowDefinition(id="controlled-node", name="Controlled node", entrypoint="node",
                                      tool_definitions=[target], nodes=[
                WorkflowNodeDefinition(id="node", name="Node", node_type="tool", tool_id=target.id)],
                                      metadata={"runtime_governance": {
                                          "execution_policy": {"max_runtime_seconds": 1}}} if deadline else {})
        await validate_workflow_generated_grants(self.context, None, workflow, owner_user_id="owner",
                                                 test_goal_id="goal")
        engine = self.context.execution_engine
        await engine.register_workflow(workflow)
        run = await engine.create_execution(workflow.id, {}, {"created_by": "owner"})
        if goal_linked:
            await self.context.goal_repo.save(
                GoalDefinition(id="node-goal", objective="Fixture", owner_actor="owner", status=GoalStatus.ACTIVE))
            run.goal_id = "node-goal"
            await self.context.execution_store.update_execution(run)
        return engine, workflow, run

    async def interrupt_direct_node(self, *, goal_pause=False, deadline=False):
        from app.domain import ExecutionStatus
        from app.domain.goals import GoalStatus
        from unittest.mock import AsyncMock
        engine, workflow, run = await self.direct_node_fixture(goal_linked=goal_pause, deadline=deadline)
        started, cancelled = asyncio.Event(), asyncio.Event()

        async def hold(*args, **kwargs):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        registry = engine.agent_executor.tool_executor.tool_registry
        with patch.object(registry, "execute", new=AsyncMock(side_effect=hold)):
            worker = asyncio.create_task(engine.start_execution(run.id))
            try:
                async with asyncio.timeout(3):
                    await started.wait()
                if goal_pause:
                    await self.context.goal_repo.update("node-goal", {"status": GoalStatus.PAUSED})
                elif not deadline:
                    await engine.cancel_execution(run.id)
                async with asyncio.timeout(3):
                    result = await worker
            finally:
                if not worker.done():
                    worker.cancel()
                await asyncio.gather(worker, return_exceptions=True)
        self.assertTrue(cancelled.is_set())
        expected = ExecutionStatus.FAILED if deadline else ExecutionStatus.PAUSED if goal_pause else ExecutionStatus.CANCELLED
        self.assertEqual(result.status, expected, result.error)
        self.assertNotEqual((result.output_payload or {}).get("node_outputs", {}).get("node"), {"value": "node"})
        events = await self.context.execution_store.list_events(run.id)
        self.assertFalse(any(event.event_type.value == "tool.call.completed" for event in events))

    async def test_direct_tool_node_stop_cancels_cooperative_operation(self):
        await self.interrupt_direct_node()

    async def test_direct_tool_node_goal_pause_cancels_cooperative_operation(self):
        await self.interrupt_direct_node(goal_pause=True)

    async def test_direct_tool_node_obeys_workflow_runtime_deadline(self):
        await self.interrupt_direct_node(deadline=True)

    async def test_direct_tool_node_approval_resume_preserves_completed_node_checkpoint(self):
        from app.domain import WorkflowNodeDefinition, WorkflowEdgeDefinition, ExecutionStatus
        from app.services.generated_tool_tools import test_generated_tool
        from app.services.agent_tool_assignments import validate_workflow_generated_grants
        from app.runtime.native.approvals import ApprovalManager
        from app.runtime.native.engine import ExecutionEngine
        from app.tools.runtime.executor import ToolRuntimeExecutor
        engine, workflow, unused = await self.direct_node_fixture()
        second = await self.service.publish_tool(package_id="case_trial", tool_id="generated.review_node",
                                                 name="Review node", description="Fixture", callable_name="run",
                                                 input_schema={"type": "object"},
                                                 output_schema={"type": "object"}, security={"requires_approval": True})
        result = await test_generated_tool(self.context,
                                           {"tool_id": second.id, "goal_id": "goal",
                                            "cases": [{"input": {}, "expected_output": {"value": "node"}}]},
                                           owner_user_id="owner")
        self.assertTrue(result["runtime_tests_verified"], result)
        workflow.tool_definitions.append(second)
        workflow.nodes.append(WorkflowNodeDefinition(id="review", name="Review", node_type="tool", tool_id=second.id))
        workflow.edges = [WorkflowEdgeDefinition(source_node_id="node", target_node_id="review")]
        await validate_workflow_generated_grants(self.context, None, workflow, owner_user_id="owner",
                                                 test_goal_id="goal")
        await engine.register_workflow(workflow)
        run = await engine.create_execution(workflow.id, {}, {"created_by": "owner"})
        waiting = await engine.start_execution(run.id)
        self.assertEqual(waiting.status, ExecutionStatus.WAITING_FOR_APPROVAL, waiting.error)
        self.assertEqual(waiting.output_payload["node_outputs"], {"node": {"value": "node"}})
        manager = ApprovalManager(self.context.execution_store)
        self.assertTrue(await manager.approve(execution_id=run.id, tool_id=second.id))
        restored = ExecutionEngine(workflow_repository=self.context.workflow_repo,
                                   model_profile_repository=self.context.model_profile_repo,
                                   execution_store=self.context.execution_store,
                                   model_provider_registry=self.context.llm_provider_registry,
                                   approval_manager=ApprovalManager(self.context.execution_store))
        restored.agent_executor.tool_executor.tool_registry.api_tool_runtime_executor = ToolRuntimeExecutor(
            context=self.context)
        completed = await restored.start_execution(run.id)
        self.assertEqual(completed.status, ExecutionStatus.COMPLETED, completed.error)
        self.assertEqual(completed.output_payload["node_outputs"],
                         {"node": {"value": "node"}, "review": {"value": "node"}})
        events = await self.context.execution_store.list_events(run.id)
        outputs = [event.payload["tool_id"] for event in events if event.event_type.value == "tool.call.completed"]
        self.assertEqual(outputs, ["generated.case_trial", "generated.review_node"])

    async def test_reviewed_agent_grant_refresh_persists_after_sql_reopen(self):
        from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
        from app.db.models import Base
        from app.db.repositories.domain_sql import SQLAgentRepository
        from app.services.generated_tool_tools import generated_tool_contract_fingerprint
        url = "sqlite+aiosqlite:///" + str(self.root / "agent-grants.sqlite")
        engine = create_async_engine(url)
        try:
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
            self.context.agent_repo = SQLAgentRepository(async_sessionmaker(engine, expire_on_commit=False))
            await self.reviewed_agent_grant_refresh_journey()
            await engine.dispose()
            engine = create_async_engine(url)
            self.context.agent_repo = SQLAgentRepository(async_sessionmaker(engine, expire_on_commit=False))
            saved = await self.context.agent_repo.get("grant-worker")
            target = await self.context.tool_repo.get("generated.case_trial")
            self.assertEqual(saved.metadata["generated_tool_grants"][target.id],
                             generated_tool_contract_fingerprint(target))
            result = await self.context.tool_service.tool_registry.execute(target, {},
                                                                           execution_id="sql-restored-grant",
                                                                           actor_user_id="owner", agent_id=saved.id)
            self.assertEqual(result, {"value": "new"})
        finally:
            await engine.dispose()

    async def test_direct_tool_node_uses_fixed_configured_arguments(self):
        from app.domain import WorkflowDefinition, WorkflowNodeDefinition, ExecutionStatus
        from app.services.agent_tool_assignments import validate_workflow_generated_grants
        target = await self.publish('def run(value):\n    return {"value":value}\n')
        await self.invoke([{"input": {"value": "case"}, "expected_output": {"value": "case"}}])
        workflow = WorkflowDefinition(id="fixed-node", name="Fixed arguments", entrypoint="node",
                                      tool_definitions=[target],
                                      nodes=[WorkflowNodeDefinition(id="node", name="Node", node_type="tool",
                                                                    tool_id=target.id,
                                                                    config={"arguments": {"value": "configured"}})])
        await validate_workflow_generated_grants(self.context, None, workflow, owner_user_id="owner",
                                                 test_goal_id="goal")
        engine = self.context.execution_engine
        await engine.register_workflow(workflow)
        run = await engine.create_execution(workflow.id, {}, {"created_by": "owner"})
        completed = await engine.start_execution(run.id)
        self.assertEqual(completed.status, ExecutionStatus.COMPLETED, completed.error)
        self.assertEqual(completed.output_payload["final_output"], {"value": "configured"})

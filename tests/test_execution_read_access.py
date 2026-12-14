import unittest
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.api.context import create_test_api_context
from app.core.time import utc_now
from app.domain import Execution, ExecutionEvent, ExecutionEventType, ExecutionStatus, WorkflowDefinition, UserDefinition
from app.services.agent_tools import SYSTEM_EXECUTION_GET_TOOL_ID, SYSTEM_EXECUTION_EVENTS_TOOL_ID, \
    SYSTEM_EXECUTION_PAUSE_TOOL_ID
from app.services.conversations.core import ConversationService
from app.services.conversations.transcript import bounded_execution_evidence
from app.services.execution_access import can_read_execution
from app.services.workflows import WorkflowService
from app.tools.runtime.executor import ToolRuntimeExecutor


class ExecutionReadAccessTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.context = create_test_api_context()
        self.workflow = WorkflowDefinition(id="owned-workflow", name="Owned", entrypoint="entry", nodes=[], edges=[],
                                           metadata={"owner_ids": ["owner"]})
        await self.context.workflow_repo.create(self.workflow)
        self.run = Execution(id="scheduled-run", workflow_id=self.workflow.id, runtime_adapter_id="native",
                             created_by="scheduler", status=ExecutionStatus.FAILED)
        await self.context.execution_store.save_execution(self.run)

    async def test_scheduled_run_visible_to_workflow_owner_but_not_foreign_user(self):
        self.assertTrue(await can_read_execution(self.context, self.run, "owner"))
        self.assertFalse(await can_read_execution(self.context, self.run, "foreign"))
        self.assertFalse(await can_read_execution(self.context, self.run, None))
        self.assertFalse(await can_read_execution(self.context, None, "owner"))

    async def test_admin_role_is_resolved_from_persisted_active_user(self):
        await self.context.user_repo.save(UserDefinition(id="admin", email="admin@example.test", roles=["admin"]))
        self.assertTrue(await can_read_execution(self.context, self.run, "admin"))
        await self.context.user_repo.update("admin", {"status": "disabled"})
        self.assertFalse(await can_read_execution(self.context, self.run, "admin"))

    async def test_chat_read_succeeds_without_expanding_mutation_or_foreign_access(self):
        service = ConversationService(self.context)
        read = await service._execute_conversation_execution_tool(tool=SimpleNamespace(id=SYSTEM_EXECUTION_GET_TOOL_ID),
                                                                  arguments={"execution_id": self.run.id},
                                                                  owner_user_id="owner")
        self.assertEqual(read["result"]["status"], "ok")
        events = await service._execute_conversation_execution_tool(
            tool=SimpleNamespace(id=SYSTEM_EXECUTION_EVENTS_TOOL_ID), arguments={"execution_id": self.run.id},
            owner_user_id="owner")
        self.assertEqual(events["result"]["status"], "ok")
        for tool_id, owner in ((SYSTEM_EXECUTION_PAUSE_TOOL_ID, "owner"), (SYSTEM_EXECUTION_GET_TOOL_ID, "foreign")):
            result = await service._execute_conversation_execution_tool(tool=SimpleNamespace(id=tool_id),
                                                                        arguments={"execution_id": self.run.id},
                                                                        owner_user_id=owner)
            self.assertEqual(result["result"]["status"], "error")
        self.assertEqual((await self.context.execution_store.get_execution(self.run.id)).status, ExecutionStatus.FAILED)

    async def test_monitor_and_draft_tools_enforce_persisted_workflow_access(self):
        for user in (
                UserDefinition(id="owner", email="owner@example.test"),
                UserDefinition(id="admin", email="admin@example.test", roles=["admin"]),
                UserDefinition(id="foreign", email="foreign@example.test"),
                UserDefinition(id="disabled", email="disabled@example.test", roles=["admin"], status="disabled"),
        ):
            await self.context.user_repo.save(user)
        executor = ToolRuntimeExecutor(context=self.context)
        arguments = {"workflow_id": self.workflow.id}
        with patch.object(WorkflowService, "workflow_monitoring_events", new=AsyncMock(return_value={
                "findings": [{"id": "saved-monitor-finding"}],
        })) as history:
            for actor in ("owner", "admin"):
                result = await executor.run_async("agency.workflow.monitoring.events", arguments, actor=actor)
                self.assertEqual(result.result["status"], "ok")
                self.assertEqual(result.result["findings"][0]["id"], "saved-monitor-finding")
            for actor in ("foreign", "disabled", "unknown", None):
                result = await executor.run_async("agency.workflow.monitoring.events", arguments, actor=actor)
                self.assertEqual(result.result["status"], "error")
                self.assertNotIn("findings", result.result)
            self.assertEqual(history.await_count, 2)

        draft = {"workflow_id": self.workflow.id, "title": "Review outcome", "summary": "Retain a draft."}
        denied = await executor.run_async("agency.workflow.improvement-proposal.create", draft, actor="foreign")
        self.assertEqual(denied.result["status"], "error")
        allowed = await executor.run_async("agency.workflow.improvement-proposal.create", draft, actor="owner")
        self.assertEqual(allowed.result["proposal"]["status"], "draft")
        patch_request = {"workflow_id": self.workflow.id, "proposal_id": allowed.result["proposal"]["id"],
                         "patch": {"validation_plan": "Repeat the failing case and a passing holdout."}}
        denied = await executor.run_async("agency.workflow.improvement-proposal.update", patch_request, actor="foreign")
        self.assertEqual(denied.result["status"], "error")
        updated = await executor.run_async("agency.workflow.improvement-proposal.update", patch_request, actor="owner")
        self.assertEqual(updated.result["proposal"]["validation_plan"], patch_request["patch"]["validation_plan"])

    async def test_monitor_tool_can_read_latest_findings_without_approval_history(self):
        await self.context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
        now = utc_now()
        for index in range(2):
            await self.context.execution_store.save_event(ExecutionEvent(
                execution_id=self.run.id, workflow_id=self.workflow.id, id=f"finding-{index}", sequence=index + 1,
                event_type=ExecutionEventType.MONITOR_FINDING_CREATED, timestamp=now + timedelta(seconds=index),
            ))
        tool = ToolRuntimeExecutor(context=self.context)
        recent = await tool.run_async("agency.workflow.monitoring.events", {
            "workflow_id": self.workflow.id, "findings_limit": 1,
        }, actor="owner")
        self.assertEqual([item["id"] for item in recent.result["findings"]], ["finding-1"])
        self.assertEqual(recent.result["count"], 1)
        self.assertEqual(recent.result["total_count"], 2)
        self.assertNotIn("approval_controls", recent.result)
        full = await tool.run_async("agency.workflow.monitoring.events", {"workflow_id": self.workflow.id}, actor="owner")
        self.assertEqual([item["id"] for item in full.result["findings"]], ["finding-0", "finding-1"])
        self.assertIn("approval_controls", full.result)

    def test_run_evidence_replay_is_bounded_and_explicit_without_changing_store_payload(self):
        import json
        payload = {"status": "ok", "items": [{"sequence": i, "payload": {"log": "x" * 100000}} for i in range(100)]}
        bounded = bounded_execution_evidence("list_execution_events", payload)
        self.assertTrue(bounded["evidence_truncated"])
        self.assertLess(len(json.dumps(bounded)), 30000)
        self.assertEqual(bounded["evidence"]["items"][0]["sequence"], 0)
        self.assertEqual(len(payload["items"][0]["payload"]["log"]), 100000)
        self.assertIs(bounded_execution_evidence("update_workflow", payload), payload)
        self.assertEqual(
            bounded_execution_evidence("get_execution", {"status": "error", "error": "Denied"}),
            {"status": "error", "error": "Denied"})

import unittest
from types import SimpleNamespace

from app.api.context import create_test_api_context
from app.domain import Execution, ExecutionStatus, WorkflowDefinition, UserDefinition
from app.services.agent_tools import SYSTEM_EXECUTION_GET_TOOL_ID, SYSTEM_EXECUTION_EVENTS_TOOL_ID, \
    SYSTEM_EXECUTION_PAUSE_TOOL_ID
from app.services.conversations.core import ConversationService
from app.services.conversations.transcript import bounded_execution_evidence
from app.services.execution_access import can_read_execution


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

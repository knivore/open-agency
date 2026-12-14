from __future__ import annotations

import unittest
from unittest.mock import patch

from app.api.context import create_test_api_context
from app.domain import (
    Conversation, Execution, ExecutionStatus, SecuritySettings, ToolDefinition, ToolImplementationReference,
    UserDefinition, WorkflowDefinition,
)
from app.runtime.native.errors import ExecutionApprovalSuspendedError
from app.services.main_agent_approvals import MainAgentDelegatedApprovals


class MainAgentDelegatedApprovalTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.context = create_test_api_context()
        self.owner = await self.context.user_repo.create(UserDefinition(id="owner", email="owner@example.test"))
        self.other = await self.context.user_repo.create(UserDefinition(id="other", email="other@example.test"))
        self.workflow = await self.context.workflow_repo.create(WorkflowDefinition(
            id="inventory", name="Inventory", entrypoint="inspect",
            metadata={"owner_ids": [self.owner.id], "workspace_id": "stock"},
        ))
        self.chat = await self.context.conversation_repo.create(Conversation(
            id="inventory-chat", title="Inventory", created_by_user_id=self.owner.id, workspace_id="stock",
        ))
        self.tool = ToolDefinition(
            id="inventory.read", name="Inventory lookup", description="Read inventory",
            input_schema={"type": "object"}, output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=SecuritySettings(read_only=True, requires_approval=True),
        )
        self.approvals = MainAgentDelegatedApprovals(self.context)
        self.manager = self.context.execution_engine.approval_manager
        self.meta = {"tool_id": self.tool.id, "tool_name": self.tool.name, "tool_type": self.tool.tool_type.value,
                     "read_only": True, "risk_labels": ["read_only", "requires_approval"]}

    async def run_request(self, execution_id: str, *, owner_id="owner", chat_id="inventory-chat", metadata=None):
        await self.context.execution_store.save_execution(Execution(
            id=execution_id, workflow_id=self.workflow.id, runtime_adapter_id="native",
            status=ExecutionStatus.RUNNING, created_by=owner_id,
            trigger_type="conversation" if chat_id else "manual",
            trigger_payload={"conversation_id": chat_id} if chat_id else {},
            metadata={"workflow_snapshot": self.workflow.model_dump(mode="json")},
        ))
        return await self.manager.request_approval(
            execution_id=execution_id, tool_id=self.tool.id, payload={"value": "not for the notice"},
            approval_metadata=metadata if metadata is not None else self.meta,
        )

    async def test_default_workflow_delegation_writes_one_receipt_without_call_arguments(self) -> None:
        decision = await self.run_request("inventory-review")
        self.assertTrue(decision.granted)
        request, = await self.context.execution_store.list_approval_requests("inventory-review")
        self.assertEqual(request["responded_by"], "main_agent")
        self.assertEqual(request["response_payload"]["reason"], decision.reason)
        await self.approvals.notify(execution_id="inventory-review", request_id=request["id"], decision=decision)
        notice, = await self.context.conversation_message_repo.list_by_conversation(self.chat.id)
        self.assertIn("I approved Inventory lookup", notice.plain_text)
        self.assertIn("read-only", notice.content["reason"])
        self.assertEqual(notice.content["tool_name"], "Inventory lookup")
        self.assertEqual(notice.content["workflow_name"], "Inventory")
        self.assertEqual(notice.execution_id, "inventory-review")
        self.assertNotIn("not for the notice", str(notice.model_dump()))
        current = await self.context.execution_store.get_execution("inventory-review")
        self.assertEqual(current.status, ExecutionStatus.RUNNING)

    async def test_other_owner_or_mutating_tool_waits_for_human(self) -> None:
        for exec_id, owner_id, meta in (
            ("foreign", self.other.id, self.meta),
            ("mutating", self.owner.id, {**self.meta, "risk_labels": ["read_only", "mutation"]}),
            ("unclassified", self.owner.id, {**self.meta, "read_only": False}),
        ):
            with self.subTest(exec_id=exec_id), self.assertRaises(ExecutionApprovalSuspendedError):
                await self.run_request(exec_id, owner_id=owner_id, metadata=meta)
        self.assertEqual(await self.context.conversation_message_repo.list_by_conversation(self.chat.id), [])

    async def test_explicit_workflow_opt_out_prevents_delegation(self) -> None:
        await self.context.workflow_repo.save(self.workflow.model_copy(update={"metadata": {
            **self.workflow.metadata, "main_agent_monitoring": {"delegate_hitl_to_main_agent": False},
        }}))
        with self.assertRaises(ExecutionApprovalSuspendedError):
            await self.run_request("manual-review")

    async def test_standalone_approvals_go_to_the_owners_private_inbox(self) -> None:
        await self.run_request("standalone", chat_id=None)
        inbox, = [item for item in await self.context.conversation_repo.list() if item.title == "JARVIS approvals"]
        self.assertEqual((inbox.created_by_user_id, inbox.workspace_id), (self.owner.id, "stock"))
        receipt, = await self.context.conversation_message_repo.list_by_conversation(inbox.id)
        self.assertEqual(receipt.execution_id, "standalone")

    async def test_conversation_read_requires_local_owner_and_honors_instance_switch(self) -> None:
        notice = await self.approvals.approve_conversation_read(
            conversation_id=self.chat.id, tool=self.tool, call_id="read-call",
        )
        self.assertIsNotNone(notice)
        self.assertEqual(notice.metadata["resolved_by"], "main_agent")
        with patch("app.services.main_agent_approvals.get_settings") as settings:
            settings.return_value.main_agent_delegated_approvals_enabled = False
            self.assertIsNone(await self.approvals.approve_conversation_read(
                conversation_id=self.chat.id, tool=self.tool, call_id="disabled-call",
            ))

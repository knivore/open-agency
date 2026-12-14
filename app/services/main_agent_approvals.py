"""Policy-backed delegated approvals and owner-visible receipts."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from uuid import NAMESPACE_URL, uuid5

from app.core.config import get_settings
from app.domain import (
    Conversation, ConversationMessage, ConversationMessageType, ConversationRole, ConversationStatus,
    Execution, ToolDefinition, ToolType, UserStatus, WorkflowDefinition,
)
from app.runtime.native.approvals import ApprovalDecision
from app.services.execution_access import workflow_owned_by
from app.tools.risk import risk_labels_for_contract_run, risk_labels_for_tool_definition

if TYPE_CHECKING:
    from app.api.context import ApiContext


_READ_APPROVAL_LABELS = {"read_only", "requires_approval", "sandbox_required", "memory", "graph", "context_pack"}


def _eligible_read(approval: dict[str, Any], tool_id: str) -> bool:
    labels = set(approval.get("risk_labels") or [])
    contract_labels = set(risk_labels_for_contract_run(tool_id))
    return (
        get_settings().main_agent_delegated_approvals_enabled
        and approval.get("tool_id") == tool_id and approval.get("read_only") is True
        and approval.get("tool_type") in {ToolType.PYTHON_FUNCTION.value, ToolType.SQL_QUERY.value}
        and not approval.get("local_privileged_execution") and not approval.get("connector_binding")
        and "read_only" in labels and labels | contract_labels <= _READ_APPROVAL_LABELS
    )


def delegated_read_approvals_enabled(workflow: WorkflowDefinition) -> bool:
    monitoring = workflow.metadata.get("main_agent_monitoring")
    explicit = monitoring.get("delegate_hitl_to_main_agent") if isinstance(monitoring, dict) else None
    return get_settings().main_agent_delegated_approvals_enabled and explicit is not False


@dataclass(slots=True)
class MainAgentDelegatedApprovals:
    context: ApiContext

    async def decide(
            self, *, execution_id: str, tool_id: str, payload: dict[str, Any], approval_metadata: dict[str, Any],
    ) -> ApprovalDecision | None:
        if not _eligible_read(approval_metadata, tool_id):
            return None
        execution = await self.context.execution_store.get_execution(execution_id)
        if execution is None or not execution.created_by:
            return None
        workflow = await self.context.workflow_repo.get(execution.workflow_id)
        if not workflow_owned_by(workflow, execution.created_by) or not delegated_read_approvals_enabled(workflow):
            return None
        owner = await self.context.user_repo.get(execution.created_by)
        if owner is None or owner.status != UserStatus.ACTIVE:
            return None
        # A launch snapshot cannot carry a grant into a different workspace.
        snapshot = execution.metadata.get("workflow_snapshot") or {}
        workspace_id = workflow.metadata.get("workspace_id")
        if snapshot.get("metadata", {}).get("workspace_id") != workspace_id:
            return None
        return ApprovalDecision(
            granted=True,
            reason="The tool is configured as read-only, and this workflow permits delegated read approvals.",
            metadata={
                "mode": "delegated",
                "delegate": "main_agent",
                "policy": "workflow_read_approval",
                "workflow_id": workflow.id,
                "workflow_name": workflow.name,
                "workspace_id": workspace_id,
                "tool_id": tool_id,
                "tool_name": approval_metadata.get("tool_name") or tool_id,
                "agent_id": approval_metadata.get("agent_id"),
                "task_id": approval_metadata.get("task_id"),
                "risk_labels": sorted(approval_metadata["risk_labels"]),
                "risk_gate": "read_only",
            },
        )

    async def approve_conversation_read(
            self, *, conversation_id: str, tool: ToolDefinition, call_id: str,
    ) -> ConversationMessage | None:
        labels = risk_labels_for_tool_definition(tool)
        if not _eligible_read({
            "tool_id": tool.id,
            "tool_type": tool.tool_type.value,
            "read_only": tool.security.read_only and (tool.tool_type != ToolType.SQL_QUERY or tool.security.read_only_sql),
            "risk_labels": labels,
            "connector_binding": tool.security.connector_bindings,
        }, tool.id):
            return None
        conversation = await self.context.conversation_repo.get(conversation_id)
        if (not conversation or conversation.status != ConversationStatus.OPEN or not conversation.created_by_user_id
                or conversation.channel_type.value not in {"web", "api"}
                or conversation.metadata.get("delegate_read_approvals") is False):
            return None
        owner = await self.context.user_repo.get(conversation.created_by_user_id)
        if owner is None or owner.status != UserStatus.ACTIVE:
            return None
        identity = str(uuid5(NAMESPACE_URL, f"open-agency:delegated-conversation-read:{conversation.id}:{call_id}"))
        return await self._publish_receipt(
            conversation, receipt_id=identity, tool_id=tool.id, tool_name=tool.display_name or tool.name,
            reason="The tool is configured as read-only and is available in this conversation's scope.",
        )

    async def _destination(self, execution: Execution, workspace_id: str | None) -> Conversation | None:
        owner_id = execution.created_by
        owner = await self.context.user_repo.get(owner_id) if owner_id else None
        if owner is None or owner.status != UserStatus.ACTIVE:
            return None
        repo = self.context.conversation_repo
        conversation_id = execution.trigger_payload.get("conversation_id")
        if execution.trigger_type == "conversation" and isinstance(conversation_id, str):
            conversation = await repo.get(conversation_id)
            if (conversation and conversation.status == ConversationStatus.OPEN
                    and conversation.created_by_user_id == owner_id and conversation.workspace_id == workspace_id):
                return conversation
        inbox_id = str(uuid5(NAMESPACE_URL, f"open-agency:delegated-approval-inbox:{owner_id}:{workspace_id}"))
        conversation = await repo.get(inbox_id)
        if conversation is None:
            try:
                conversation = await repo.create(Conversation(
                    id=inbox_id, title="JARVIS approvals", created_by_user_id=owner_id, workspace_id=workspace_id,
                    metadata={"source": "delegated_approval_inbox"},
                ))
            except Exception:
                # A concurrent first approval may have opened this same inbox.
                conversation = await repo.get(inbox_id)
                if conversation is None:
                    raise
        if (conversation.created_by_user_id == owner_id and conversation.workspace_id == workspace_id
                and conversation.status == ConversationStatus.OPEN):
            return conversation
        return None

    async def notify(self, *, execution_id: str, request_id: str, decision: ApprovalDecision) -> None:
        metadata = decision.metadata or {}
        if metadata.get("policy") != "workflow_read_approval":
            return
        execution = await self.context.execution_store.get_execution(execution_id)
        if execution is None:
            return
        conversation = await self._destination(execution, metadata.get("workspace_id"))
        if conversation is None:
            return
        await self._publish_receipt(
            conversation, receipt_id=request_id, tool_id=metadata["tool_id"], tool_name=metadata["tool_name"],
            reason=decision.reason, execution=execution, workflow_name=metadata.get("workflow_name"),
        )

    async def _publish_receipt(
            self, conversation: Conversation, *, receipt_id: str, tool_id: str, tool_name: str,
            reason: str, execution: Execution | None = None, workflow_name: str | None = None,
    ) -> ConversationMessage:
        name = " ".join(tool_name.split())[:100]
        text = f"I approved {name}. {reason}"
        metadata = {"source": "delegated_approval", "resolved_by": "main_agent"}
        if execution is not None:
            metadata["native_approval_request_id"] = receipt_id
        message, created = await self.context.conversation_message_repo.create_once(ConversationMessage(
            id=f"delegated-approval:{receipt_id}", conversation_id=conversation.id,
            role=ConversationRole.ASSISTANT, message_type=ConversationMessageType.APPROVAL_RESULT,
            plain_text=text, execution_id=execution.id if execution else None,
            content={"status": "approved", "reason": reason, "summary": text, "tool_id": tool_id, "tool_name": name,
                     "workflow_id": execution.workflow_id if execution else None, "workflow_name": workflow_name},
            metadata=metadata,
        ))
        if created:
            from app.services.conversations.core import ConversationService

            await self.context.conversation_event_broker.publish(
                conversation.id, ConversationService(self.context).serialize_message_event(message),
            )
        return message

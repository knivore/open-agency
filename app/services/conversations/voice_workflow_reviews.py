"""Expose pending execution reviews for an authorized conversation voice turn."""

from dataclasses import dataclass

from app.api.context import ApiContext
from app.domain import ConversationMessage, ConversationMessageType, ConversationRole, Execution, ExecutionStatus
from app.services.agent_tools import SYSTEM_COMMAND_RUN_TOOL_ID
from app.services.conversation_turn_control import turn_stopped
from app.services.execution_waits import ExecutionWaitService


def is_voice_origin(message: ConversationMessage | None, conversation_id: str) -> bool:
    return bool(message and message.conversation_id == conversation_id and message.role == ConversationRole.USER
                and message.message_type == ConversationMessageType.USER_TEXT
                and message.metadata.get("input_modality") == "voice")


def _workflow_name(execution: Execution) -> str | None:
    snapshot = execution.metadata.get("workflow_snapshot")
    name = snapshot.get("name") if isinstance(snapshot, dict) else None
    if not isinstance(name, str):
        return None
    title = " ".join(name.split()).rstrip(".!?")
    return title if 0 < len(title) <= 100 else None


def spoken_workflow_result(execution: Execution, summary: str) -> str:
    """Use the saved launch name and keep the exact result or failure details."""
    name = _workflow_name(execution)
    if not name:
        return summary
    # An initial "Workflow" can sound like "work for". Move the label
    # behind the name only on the system's standard completion notice.
    prefix = f"Workflow '{name}' {execution.status.value}."
    if not summary.startswith(prefix):
        return summary
    title = name if name.casefold().endswith(" workflow") else f"{name} workflow"
    return f"The {title} {execution.status.value}." + summary[len(prefix):]


def _review_prompt(root: Execution, execution: Execution, tool_id: str | None) -> str:
    root_name = _workflow_name(root)
    child_name = _workflow_name(execution) if execution.id != root.id else None
    name = root_name or child_name
    if name is None:
        return "A workflow step needs approval. Open the workflow run to review it."

    action = "a terminal command" if tool_id == SYSTEM_COMMAND_RUN_TOOL_ID else "a workflow action"
    if root_name and child_name and child_name != root_name:
        action = f"{action} in {child_name}"
    return f"Approval requested. {name} is waiting for {action}. Open Workflow Runs to review it."


@dataclass(frozen=True)
class VoiceWorkflowReview:
    execution_id: str
    prompt: str


async def pending_voice_workflow_reviews(
        context: ApiContext, *, owner: str | None, conversation_id: str, origin_id: str,
) -> dict[str, VoiceWorkflowReview]:
    if not owner or await turn_stopped(context, conversation_id, f"turn:{origin_id}"):
        return {}

    store = context.execution_store
    waits = ExecutionWaitService(context)
    roots = await store.list_conversation_turn_executions(
        owner=owner, conversation_id=conversation_id, origin_message_id=origin_id,
    )
    executions = [(root, root) for root in roots]
    seen = set()
    reviews = {}
    while executions:
        root, execution = executions.pop()
        if execution.id in seen:
            continue
        seen.add(execution.id)
        if execution.status == ExecutionStatus.WAITING_FOR_EVENT:
            child = await waits.pending_child_execution(execution)
            if child is not None:
                executions.append((root, child))
        elif execution.status == ExecutionStatus.WAITING_FOR_APPROVAL:
            pending = execution.metadata.get("pending_approval")
            if isinstance(pending, dict) and isinstance(request_id := pending.get("request_id"), str):
                approval = await store.get_approval_request(request_id)
                if (approval and approval.get("status") == "pending" and approval.get("execution_id") == execution.id
                        and approval.get("tool_id") == pending.get("tool_id")):
                    reviews[request_id] = VoiceWorkflowReview(
                        execution.id, _review_prompt(root, execution, pending.get("tool_id")),
                    )
    # Stop can land while reading the wait and approval records.
    return reviews if not await turn_stopped(context, conversation_id, f"turn:{origin_id}") else {}

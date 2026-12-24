"""Read persisted approval receipts without opening a new model or tool round."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from app.domain import (
    ApprovalRequest, ApprovalStatus, Conversation, ConversationMessage, ConversationMessageType, ConversationRole,
)
from app.observability.redaction import Redactor
from app.services.conversation_turn_control import approval_turn_id

if TYPE_CHECKING:
    from app.api.context import ApiContext


SAVED_RESULT_PHRASE = "read the saved result"
SAVED_RESULT_REQUEST = re.compile(r"(?:please\s+)?read(?:\s+back)?\s+the\s+saved?\s+(?:tool\s+)?results?[.!?]*", re.I)
RECEIPT_ID_KEY = "assistant_continuation_result_id"


def execution_receipt(tool_id: str | None, call_id: str, result: object) -> dict:
    """Describe this invocation only. A returned payload may just acknowledge queued work."""
    data = result if isinstance(result, dict) else {}
    status = str(data.get("status") or "").strip().lower()
    exit_code = data.get("exit_code", data.get("returncode"))
    if (status in {"error", "failed", "failure"} or data.get("success") is False
            or (tool_id == "agency.command.run" and type(exit_code) is int and exit_code != 0)):
        status = "failed"
    elif not re.fullmatch(r"[a-z][a-z0-9_-]{0,47}", status):
        status = "returned"
    return {"source": "tool", "operation": tool_id, "call_id": call_id, "status": status}


async def approved_tool_receipt(context: ApiContext, approval: ApprovalRequest) -> ConversationMessage | None:
    """Verify the exact stored result against the decision and its original turn."""
    if approval.status != ApprovalStatus.APPROVED or approval.metadata.get("action") != "tool_execution":
        return None
    payload = approval.proposed_payload or {}
    tool_id, call_id = payload.get("tool_id"), payload.get("tool_call_id")
    turn_id = await approval_turn_id(context, approval)
    if (not all(isinstance(value, str) and value for value in (tool_id, call_id, turn_id))
            or tool_id != approval.target_id):
        return None

    def matches(message: ConversationMessage) -> bool:
        return (message.conversation_id == approval.conversation_id
                and message.role == ConversationRole.TOOL and message.message_type == ConversationMessageType.TOOL_RESULT
                and message.tool_call_id == call_id and message.metadata.get("turn_id") == turn_id
                and message.content.get("tool_id") == tool_id and isinstance(message.content.get("result"), dict))

    receipt_id = approval.metadata.get(RECEIPT_ID_KEY)
    if isinstance(receipt_id, str) and receipt_id:
        message = await context.conversation_message_repo.get(receipt_id)
        return message if message is not None and matches(message) else None
    # Decisions saved before the indexed receipt reference retain the tool call and turn IDs.
    history = await context.conversation_message_repo.list_by_conversation(approval.conversation_id)
    matches_in_history = [message for message in history if matches(message)]
    return matches_in_history[0] if len(matches_in_history) == 1 else None


async def recent_failed_receipt(
        context: ApiContext, origin: ConversationMessage,
) -> tuple[ApprovalRequest, ConversationMessage] | None:
    conversation = await context.conversation_repo.get(origin.conversation_id)
    if conversation is None or not conversation.created_by_user_id:
        return None
    recent = await context.conversation_message_repo.list_recent_by_conversation(origin.conversation_id, limit=24)
    index = next((index for index, item in enumerate(recent) if item.id == origin.id), None)
    if index is None:
        return None
    previous = next((item for item in reversed(recent[:index]) if item.role == ConversationRole.ASSISTANT
                     and item.message_type == ConversationMessageType.ASSISTANT_TEXT), None)
    if previous is None:
        return None
    return await failed_receipt_for_notice(context, conversation, previous)


async def failed_receipt_for_notice(
        context: ApiContext, conversation: Conversation, notice: ConversationMessage,
) -> tuple[ApprovalRequest, ConversationMessage] | None:
    previous_receipt = notice.metadata.get("saved_tool_result_id")
    if notice.metadata.get("error") != "approval_continuation_failed" and previous_receipt is None:
        return None
    approval_id = notice.metadata.get("approval_request_id")
    approval = await context.conversation_approval_repo.get(approval_id) if isinstance(approval_id, str) else None
    if (approval is None or approval.conversation_id != conversation.id
            or approval.approved_by_user_id != conversation.created_by_user_id
            or approval.metadata.get("assistant_continuation_status") != "failed"):
        return None
    receipt = await approved_tool_receipt(context, approval)
    if receipt is None:
        return None
    if previous_receipt is not None:
        if previous_receipt != receipt.id:
            return None
    elif notice.metadata.get("turn_id") != receipt.metadata.get("turn_id"):
        return None
    return approval, receipt


def speak_saved_tool_result(receipt: ConversationMessage) -> str:
    result = receipt.content["result"]
    error = str(result.get("status", "")).casefold() in {"error", "failed", "denied", "blocked"}
    fields = ("error", "message", "stderr") if error else ("summary", "text", "stdout", "message")
    text = next((result[key].strip() for key in fields
                 if isinstance(result.get(key), str) and result[key].strip()), "")
    if text and len(text) <= 360:
        label_check = re.sub(r"(?i)\b(api|access|refresh|auth)\s+(key|token)\b", r"\1_\2", text)
        _, matches = Redactor().redact_text(label_check)
        if not matches:
            return f"Saved tool result. {' '.join(text.split())}"
    if error:
        return "The saved tool result reports an error. The details are in this conversation."
    return "The tool result is saved in this conversation. You can open the receipt for its details."

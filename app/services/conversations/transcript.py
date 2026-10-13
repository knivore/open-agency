"""Render stored conversation records as provider-safe model transcripts.

This module is pure: storage, tool execution, approvals and Stop remain in the
conversation service. Full stored records are never modified by replay bounds.
"""
from __future__ import annotations

import json
import re
from typing import Any

from app.domain import ConversationMessage, ConversationMessageType, ConversationRole
from app.llm.base import ModelMessage, ModelToolCall
from app.tools.names import make_tool_call_name


TURN_STOP_CLAIM_RE = re.compile(
    r"\b(?:this|current)\s+(?:(?:assistant|agency)\s+)?turn\s+(?:(?:is|was|has been)\s+"
    r"(?:stopped|cancelled|canceled|ended|finished)|(?:ended|finished)\s+before)\b|"
    r"\b(?:conversation|turn)\s+(?:is|was|has been)\s+interrupted\s+by\s+(?:a\s+)?stop\b", re.IGNORECASE)
TOOL_INTERFACE_DEFERRAL_RE = re.compile(
    r"\b(?:cannot|can['’]t|unable|no longer)\b[\s\S]{0,500}"
    r"\btool(?:[- ]execution)?\s+(?:interface|access)\b[^.!?\n]{0,160}"
    r"\b(?:replaced|changed|unavailable|not available|disabled|missing)\b|"
    r"\b(?:call|turn|request|interface)\b[^.!?\n]{0,100}\bfinal[- ]only\b", re.IGNORECASE)


def display_message_payload(message: ConversationMessage) -> dict[str, Any]:
    """Bound legacy prompt-echo errors for display without changing stored data."""
    payload = message.model_dump(mode="json")
    text = message.plain_text or ""
    if (message.role == ConversationRole.ASSISTANT and message.message_type == ConversationMessageType.ASSISTANT_TEXT
            and text.startswith("I could not reach the configured LLM for this main agent.") and len(text) > 8000):
        detail = ("This request exceeded the model input limit." if "input_too_large" in text[-4096:]
                  else "The configured model did not return a response.")
        safe = detail + " The oversized legacy diagnostic is omitted from display; its stored record is retained."
        payload.update(plain_text=safe, content={"text": safe},
                       metadata={**payload["metadata"], "legacy_provider_error_omitted": True})
    return payload


def build_model_messages(
        *,
        instructions: str | None,
        history: list[ConversationMessage],
) -> list[ModelMessage]:
    messages: list[ModelMessage] = []
    pending_tool_call_ids: set[str] = set()
    delayed_messages: list[ConversationMessage] = []

    def append_plain_message(item: ConversationMessage) -> None:
        # Stop markers are durable control-plane records, not instructions
        # for the next user request. Enforcement reads the exact turn marker
        # separately; replaying old notices as system messages can make a
        # later, authorized setup request appear to be cancelled as well.
        if (item.role == ConversationRole.SYSTEM and item.message_type == ConversationMessageType.SYSTEM_NOTE
                and item.id.startswith("turn-stop:")):
            return
        # The matching assistant acknowledgement is control output as well.
        # Retain completed tool receipts, but do not let an old cancelled turn
        # tell the model that a later, independently authorized turn was stopped.
        if (item.role == ConversationRole.ASSISTANT
                and item.metadata.get("assistant_turn_status") == "cancelled"):
            return
        if item.role not in {ConversationRole.USER, ConversationRole.ASSISTANT, ConversationRole.SYSTEM}:
            return
        if item.plain_text is None:
            return
        if (item.role == ConversationRole.ASSISTANT and item.metadata.get("turn_id")
                and (TURN_STOP_CLAIM_RE.search(item.plain_text) or TOOL_INTERFACE_DEFERRAL_RE.search(item.plain_text))
                and re.search(r"\b(?:cannot|can['’]t|unable|interrupted|blocked|instead of letting)\b",
                              item.plain_text, re.IGNORECASE)):
            # Historical control refusals are not current runtime state. Their
            # stored records and actual completed tool receipts remain intact.
            return
        if item.role == ConversationRole.ASSISTANT and _is_synthetic_direct_reply(item.plain_text):
            return
        messages.append(ModelMessage(role=item.role.value, content=item.plain_text))

    if instructions:
        messages.append(ModelMessage(role="system", content=instructions))
    for item in history:
        if item.message_type == ConversationMessageType.TOOL_CALL:
            if not item.tool_call_id or not isinstance(item.content, dict):
                continue
            tool_name = item.content.get("tool_name")
            tool_call_name_value = item.content.get("tool_call_name")
            arguments = item.content.get("arguments")
            if not isinstance(arguments, dict):
                arguments = {}
            if tool_name:
                pending_tool_call_ids.add(item.tool_call_id)
                messages.append(
                    ModelMessage(
                        role="assistant",
                        content=None,
                        tool_calls=[
                            ModelToolCall(
                                id=item.tool_call_id,
                                name=(
                                    tool_call_name_value
                                    if isinstance(tool_call_name_value, str) and tool_call_name_value.strip()
                                    else make_tool_call_name(str(tool_name))
                                ),
                                arguments=arguments,
                            )
                        ],
                    )
                )
            continue
        if item.message_type == ConversationMessageType.TOOL_RESULT:
            tool_name = item.content.get("tool_name") if isinstance(item.content, dict) else None
            tool_call_name_value = item.content.get("tool_call_name") if isinstance(item.content, dict) else None
            tool_result = item.content.get("result") if isinstance(item.content, dict) else None
            if tool_name and tool_result is not None and item.tool_call_id in pending_tool_call_ids:
                messages.append(
                    ModelMessage(
                        role="tool",
                        content=json.dumps(bounded_execution_evidence(tool_name, tool_result), separators=(",", ":"), default=str),
                        name=(
                            tool_call_name_value
                            if isinstance(tool_call_name_value, str) and tool_call_name_value.strip()
                            else make_tool_call_name(str(tool_name))
                        ),
                        tool_call_id=item.tool_call_id,
                    )
                )
                pending_tool_call_ids.discard(item.tool_call_id)
                if not pending_tool_call_ids and delayed_messages:
                    # Approval/proposal messages can be persisted before the terminal tool result;
                    # delay them so provider replay still keeps tool_call -> tool_result adjacent.
                    for delayed in delayed_messages:
                        append_plain_message(delayed)
                    delayed_messages = []
            continue
        if pending_tool_call_ids:
            delayed_messages.append(item)
            continue
        append_plain_message(item)
    for delayed in delayed_messages:
        append_plain_message(delayed)
    return messages

def bounded_execution_evidence(tool_name: str, result: Any) -> Any:
    """Bound run evidence in provider replay, including already stored large results.

    Full records remain in the run UI/store. Explicit markers tell the agent to
    request narrower event filters rather than treat an excerpt as a complete run.
    """
    if tool_name not in {"get_execution", "list_execution_events", "list_execution_artifacts"}:
        return result
    remaining = 24_000
    omitted = False

    def excerpt(value, depth=0):
        nonlocal remaining, omitted
        if remaining <= 0 or depth > 12:
            omitted = True
            return "[Evidence omitted: request a narrower run/event scope.]"
        if isinstance(value, str):
            limit = min(4_000, remaining)
            remaining -= min(len(value), limit)
            if len(value) > limit:
                omitted = True
                return value[:limit] + " [truncated]"
            return value
        if isinstance(value, dict):
            bounded = {}
            for index, (key, child) in enumerate(value.items()):
                if index >= 80 or remaining <= 0:
                    omitted = True
                    bounded["_omitted"] = "Request a narrower run/event scope."
                    break
                remaining -= len(str(key)) + 8
                bounded[key] = excerpt(child, depth + 1)
            return bounded
        if isinstance(value, list):
            bounded = []
            for index, child in enumerate(value):
                if index >= 40 or remaining <= 0:
                    omitted = True
                    bounded.append({"_omitted": "More items available; use after_sequence and filters."})
                    break
                remaining -= 8
                bounded.append(excerpt(child, depth + 1))
            return bounded
        remaining -= len(str(value)) + 8
        return value

    bounded = excerpt(result)
    return {"evidence": bounded, "evidence_truncated": True,
            "notice": "Partial run evidence. Full records are retained; use narrow task/event filters and after_sequence."} if omitted else bounded

def _is_synthetic_direct_reply(text: str) -> bool:
    cleaned = " ".join(text.strip().split())
    return cleaned.startswith(
        "I could not reach the configured LLM for this main agent."
    ) or cleaned.startswith("I received your message:")


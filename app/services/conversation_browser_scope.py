"""Stable managed-browser ownership across calls in one conversation."""
from uuid import uuid4


def conversation_browser_execution_id(conversation_id: str) -> str:
    return f"conversation-browser-{conversation_id}"


def conversation_tool_execution_id(conversation_id: str, tool_id: str) -> str:
    if tool_id.startswith("agency.browser."):
        return conversation_browser_execution_id(conversation_id)
    return f"conversation-tool-{uuid4()}"

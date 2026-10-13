"""Durable, cooperative Stop for a single assistant turn.

The marker is addressed by primary key so polling does not scan chat history.
It fences future steps; cancelling an await does not undo external side effects
or terminate a Python thread already executing a synchronous tool.
"""
from __future__ import annotations

import asyncio
import hashlib

from app.domain import ConversationMessage, ConversationMessageType, ConversationRole

STOP_PREFIX = "turn-stop:"
_ACTIVE: dict[tuple[str, str], set[asyncio.Task]] = {}


class ConversationTurnStopped(Exception):
    pass


def marker_id(conversation_id: str, turn_id: str) -> str:
    return STOP_PREFIX + hashlib.sha256(f"{conversation_id}:{turn_id}".encode()).hexdigest()[:48]


async def turn_stopped(context, conversation_id: str, turn_id: str | None) -> bool:
    return bool(turn_id and await context.conversation_message_repo.get(marker_id(conversation_id, turn_id)))


async def require_turn_running(context, conversation_id: str, turn_id: str | None) -> None:
    if await turn_stopped(context, conversation_id, turn_id):
        raise ConversationTurnStopped("Assistant turn was stopped by the user")


async def approval_turn_id(context, approval) -> str | None:
    turn_id = approval.metadata.get("turn_id")
    if turn_id:
        return turn_id
    origin = await context.conversation_message_repo.get(approval.origin_message_id)
    if origin is None or origin.conversation_id != approval.conversation_id:
        return None
    if origin.role == ConversationRole.USER and origin.message_type == ConversationMessageType.USER_TEXT:
        return f"turn:{origin.id}"
    return origin.metadata.get("turn_id")


async def stop_turn(context, *, conversation_id: str, origin_message_id: str) -> dict:
    origin = await context.conversation_message_repo.get(origin_message_id)
    if (origin is None or origin.conversation_id != conversation_id
            or origin.role != ConversationRole.USER or origin.message_type != ConversationMessageType.USER_TEXT):
        raise ValueError("User message for this conversation was not found")
    turn_id = f"turn:{origin.id}"
    key = marker_id(conversation_id, turn_id)
    if await context.conversation_message_repo.get(key) is None:
        marker = ConversationMessage(id=key, conversation_id=conversation_id,
                                     role=ConversationRole.SYSTEM, message_type=ConversationMessageType.SYSTEM_NOTE,
                                     plain_text="Stop requested for this assistant turn. Completed actions are retained.",
                                     content={
                                         "text": "Stop requested for this assistant turn. Completed actions are retained."},
                                     metadata={"turn_id": turn_id, "assistant_turn_control": "stop_requested",
                                               "origin_message_id": origin.id})
        try:
            await context.conversation_message_repo.create(marker)
        except Exception:
            # Concurrent requests may insert the same immutable marker. Do not
            # hide a persistence failure unless the marker is actually saved.
            if await context.conversation_message_repo.get(key) is None:
                raise
        await context.conversation_event_broker.publish(conversation_id,
                                                        {"id": marker.id, "conversation_id": conversation_id,
                                                         "event_type": "message.created",
                                                         "occurred_at": marker.created_at.isoformat(),
                                                         "message": marker.model_dump(mode="json")})
    tasks = list(_ACTIVE.get((conversation_id, turn_id), ()))
    for task in tasks:
        task.cancel()
    return {"status": "stop_requested", "turn_id": turn_id,
            "local_tasks_signalled": len(tasks), "completed_actions_retained": True}


async def run_stoppable(context, conversation_id: str, turn_id: str, operation):
    async def run():
        await require_turn_running(context, conversation_id, turn_id)
        return await operation()

    async def watch():
        while True:
            await asyncio.sleep(1)
            await require_turn_running(context, conversation_id, turn_id)

    task = asyncio.create_task(run())
    watcher = asyncio.create_task(watch())
    key = (conversation_id, turn_id)
    _ACTIVE.setdefault(key, set()).add(task)
    try:
        done, _ = await asyncio.wait({task, watcher}, return_when=asyncio.FIRST_COMPLETED)
        if watcher in done:
            await watcher  # Stop or a persistence failure fences the operation.
        result = await task
        await require_turn_running(context, conversation_id, turn_id)
        return result
    except asyncio.CancelledError:
        if await turn_stopped(context, conversation_id, turn_id):
            raise ConversationTurnStopped("Assistant turn was stopped by the user") from None
        raise  # Shutdown/interruption must not be misreported as user Stop.
    finally:
        _ACTIVE[key].discard(task)
        if not _ACTIVE[key]:
            _ACTIVE.pop(key, None)
        task.cancel()
        watcher.cancel()
        await asyncio.gather(task, watcher, return_exceptions=True)

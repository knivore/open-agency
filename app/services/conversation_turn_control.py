"""Durable, cooperative Stop for a single assistant turn.

The marker is addressed by primary key so polling does not scan chat history.
It fences future steps; cancelling an await does not undo external side effects
or terminate a Python thread already executing a synchronous tool.
"""
from __future__ import annotations

import asyncio
import hashlib
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from app.domain import ConversationMessage, ConversationMessageType, ConversationRole

STOP_PREFIX = "turn-stop:"
_ACTIVE: dict[tuple[str, str], set[asyncio.Task]] = {}
_FOREGROUND: set[asyncio.Task] = set()
_BACKGROUND_INFERENCE: set[asyncio.Task] = set()
APPROVAL_FOLLOWUP: ContextVar[str | None] = ContextVar("approval_followup", default=None)
SCHEDULED_INFERENCE: ContextVar[Callable[[], None] | None] = ContextVar("scheduled_inference", default=None)


class ConversationTurnStopped(Exception):
    pass


class BackgroundInferenceDeferred(Exception):
    """An interactive turn needs the local model."""


def conversation_turn_active() -> bool:
    loop = asyncio.get_running_loop()
    return _foreground_turn_active() or any(
        task.get_loop() is loop and not task.done() for tasks in _ACTIVE.values() for task in tasks
    )


def _foreground_turn_active() -> bool:
    loop = asyncio.get_running_loop()
    return any(task.get_loop() is loop and not task.done() for task in _FOREGROUND)


@contextmanager
def foreground_input() -> Iterator[None]:
    """Prioritize committed input until dispatch. The socket can outlive many turns."""
    task = asyncio.current_task()
    if task is None or task in _FOREGROUND:
        yield
        return
    _FOREGROUND.add(task)
    try:
        yield
    finally:
        _FOREGROUND.discard(task)


def track_foreground_response(task: asyncio.Task) -> None:
    """Cover the async handoff, including time spent claiming a queued recording."""
    _FOREGROUND.add(task)
    task.add_done_callback(_FOREGROUND.discard)


def background_inference_active() -> bool:
    loop = asyncio.get_running_loop()
    return any(task.get_loop() is loop and not task.done() for task in _BACKGROUND_INFERENCE)


async def run_background_inference(operation, *, interactive_active=conversation_turn_active):
    """Cancel only the model request when an interactive turn needs the runner."""
    if interactive_active():
        raise BackgroundInferenceDeferred
    request = asyncio.create_task(operation())
    _BACKGROUND_INFERENCE.add(request)
    try:
        while not request.done() and not interactive_active():
            await asyncio.wait({request}, timeout=0.1)
        if not request.done():
            raise BackgroundInferenceDeferred
        return await request
    finally:
        if not request.done():
            request.cancel()
        try:
            await asyncio.gather(request, return_exceptions=True)
        finally:
            _BACKGROUND_INFERENCE.discard(request)


async def run_when_foreground_idle(operation, *, check_running: Callable[[], None] | None = None):
    """Retry only inference. A stopped schedule must exit even while voice stays busy."""
    def foreground_busy():
        if check_running is not None:
            check_running()
        return _foreground_turn_active()

    while True:
        while foreground_busy():
            await asyncio.sleep(0.1)
        try:
            result = await run_background_inference(operation, interactive_active=foreground_busy)
        except BackgroundInferenceDeferred:
            continue
        if check_running is not None:
            check_running()
        return result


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


async def require_stop_origin(context, conversation_id: str, origin_message_id: str) -> ConversationMessage:
    origin = await context.conversation_message_repo.get(origin_message_id)
    if (origin is None or origin.conversation_id != conversation_id
            or origin.role != ConversationRole.USER or origin.message_type != ConversationMessageType.USER_TEXT):
        raise ValueError("User message for this conversation was not found")
    return origin


async def stop_turn(context, *, conversation_id: str, origin_message_id: str) -> dict:
    origin = await require_stop_origin(context, conversation_id, origin_message_id)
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
        marker, inserted = await context.conversation_message_repo.create_once(marker)
        if inserted:
            await context.conversation_event_broker.publish(conversation_id,
                                                            {"id": marker.id, "conversation_id": conversation_id,
                                                             "event_type": "message.created",
                                                             "occurred_at": marker.created_at.isoformat(),
                                                             "message": marker.model_dump(mode="json")})
    tasks = list(_ACTIVE.get((conversation_id, turn_id), ()))
    signalled = sum(task.cancel() for task in tasks if not task.cancelling())
    from app.services.conversations.core import ConversationService

    await ConversationService(context).cancel_pending_approvals_for_turn(conversation_id, turn_id)
    stopped_executions = []
    conversation = await context.conversation_repo.get(conversation_id)
    if conversation and conversation.created_by_user_id:
        executions = await context.execution_store.list_conversation_turn_executions(
            owner=conversation.created_by_user_id, conversation_id=conversation_id, origin_message_id=origin.id,
        )
        for execution in executions:
            await context.control_plane.cancel(execution.id)
            stopped_executions.append(execution.id)
    return {"status": "stop_requested", "turn_id": turn_id,
            "local_tasks_signalled": signalled, "workflow_execution_ids": stopped_executions,
            "completed_actions_retained": True}


async def run_stoppable(context, conversation_id: str, turn_id: str, operation, *, foreground: bool = False):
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
    if foreground:
        _FOREGROUND.add(task)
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
        _FOREGROUND.discard(task)
        _ACTIVE[key].discard(task)
        if not _ACTIVE[key]:
            _ACTIVE.pop(key, None)
        task.cancel()
        watcher.cancel()
        await asyncio.gather(task, watcher, return_exceptions=True)

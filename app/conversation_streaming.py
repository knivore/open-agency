"""In-process pub/sub broker for per-conversation streaming events."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class ConversationEventBroker:
    _subscriptions: dict[str, set[asyncio.Queue[dict[str, Any]]]] = field(default_factory=dict)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    _model_loads: dict[str, dict[str, Any]] = field(default_factory=dict, init=False)

    async def publish(self, conversation_id: str, event: dict[str, Any]) -> None:
        async with self._lock:
            # A new chat can start inference before its event stream connects.
            # Retain only the loading indicator until that turn advances or stops.
            if (event.get("event_type") == "assistant.summary" and event.get("turn_id")
                    and (event.get("metadata") or {}).get("phase") == "model_loading"):
                self._model_loads[conversation_id] = event
            elif (loading := self._model_loads.get(conversation_id)) and loading["turn_id"] == event.get("turn_id"):
                del self._model_loads[conversation_id]
            subscribers = list(self._subscriptions.get(conversation_id, set()))
        for queue in subscribers:
            await queue.put(event)

    async def subscribe(self, conversation_id: str) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        async with self._lock:
            self._subscriptions.setdefault(conversation_id, set()).add(queue)
            if loading := self._model_loads.get(conversation_id):
                queue.put_nowait(loading)
        return queue

    async def unsubscribe(self, conversation_id: str, queue: asyncio.Queue[dict[str, Any]]) -> None:
        async with self._lock:
            subscribers = self._subscriptions.get(conversation_id)
            if not subscribers:
                return
            subscribers.discard(queue)
            if not subscribers:
                self._subscriptions.pop(conversation_id, None)

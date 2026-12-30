from __future__ import annotations

from datetime import datetime

from sqlalchemy import select

from app.core.time import ensure_utc

from app.db.models import ConversationMessageORM, ConversationORM
from app.domain import ApprovalRequest, Conversation, ConversationMessage
from app.domain.conversations import DAILY_WORKFLOW_GRANT_KEY, VOICE_DISPATCH_STATUS, protected_learning_grant_metadata
from .catalog import InMemoryCatalogRepository
from .sql import SQLAlchemyRepository


class ConversationRepository(SQLAlchemyRepository[ConversationORM]):
    def __init__(self, session):
        super().__init__(session, ConversationORM)


class ConversationMessageRepository(SQLAlchemyRepository[ConversationMessageORM]):
    def __init__(self, session):
        super().__init__(session, ConversationMessageORM)

    async def list_by_conversation(self, conversation_id: str) -> list[ConversationMessageORM]:
        result = await self.session.execute(
            select(ConversationMessageORM)
            .where(ConversationMessageORM.conversation_id == conversation_id)
            .order_by(ConversationMessageORM.created_at.asc(), ConversationMessageORM.id.asc())
        )
        return list(result.scalars().all())

    async def find_by_external_message_id(
            self,
            conversation_id: str,
            external_message_id: str,
    ) -> ConversationMessageORM | None:
        result = await self.session.execute(
            select(ConversationMessageORM).where(
                ConversationMessageORM.conversation_id == conversation_id,
                ConversationMessageORM.external_message_id == external_message_id,
            )
        )
        return result.scalar_one_or_none()


class InMemoryConversationRepository(InMemoryCatalogRepository[Conversation]):
    def __init__(self):
        super().__init__(Conversation)

    async def create(self, item: Conversation) -> Conversation:
        return await super().create(item.model_copy(update={"metadata": protected_learning_grant_metadata(item.metadata)}))

    async def save(self, item: Conversation) -> Conversation:
        current = self._items.get(item.id) or {}
        same_scope = (item.created_by_user_id == current.get("created_by_user_id")
                      and item.workspace_id == current.get("workspace_id") and item.status.value == "open")
        metadata = protected_learning_grant_metadata(item.metadata, current.get("metadata") if same_scope else None)
        return await super().save(item.model_copy(update={"metadata": metadata}))

    async def set_daily_workflow_grant(self, conversation: Conversation, grant: dict | None) -> bool:
        current = await self.get(conversation.id)
        if (current is None or current.created_by_user_id != conversation.created_by_user_id
                or current.workspace_id != conversation.workspace_id or (grant is not None and current.status.value != "open")
                or current.metadata.get(DAILY_WORKFLOW_GRANT_KEY) != conversation.metadata.get(DAILY_WORKFLOW_GRANT_KEY)):
            return False
        metadata = protected_learning_grant_metadata(current.metadata)
        if grant is not None:
            metadata[DAILY_WORKFLOW_GRANT_KEY] = grant
        self._items[conversation.id]["metadata"] = metadata
        return True

    async def list(self, *, include_deleted: bool = False) -> list[Conversation]:
        items = await super().list(include_deleted=include_deleted)
        return sorted(items, key=lambda item: (item.updated_at, item.id), reverse=True)

    async def daily_review_conversations(self, owner_id: str) -> list[Conversation]:
        return [item for item in await self.list()
                if item.created_by_user_id == owner_id and item.main_agent_profile_id]


class InMemoryConversationMessageRepository(InMemoryCatalogRepository[ConversationMessage]):
    def __init__(self):
        super().__init__(ConversationMessage)

    async def create_once(self, item: ConversationMessage) -> tuple[ConversationMessage, bool]:
        # Both memory operations run without suspending the event loop.
        existing = await self.get(item.id)
        if existing is not None:
            return existing, False
        return await self.create(item), True

    async def claim_queued_voice_dispatch(self, origin: ConversationMessage) -> bool:
        current = await self.get(origin.id)
        if current is None or current.conversation_id != origin.conversation_id or not current.has_queued_voice_dispatch():
            return False
        self._items[origin.id]["metadata"] = {**current.metadata, VOICE_DISPATCH_STATUS: "started"}
        return True

    async def list_queued_voice_dispatches(self) -> list[ConversationMessage]:
        return [item for item in await self.list() if item.has_queued_voice_dispatch()]

    async def list(self, *, include_deleted: bool = False) -> list[ConversationMessage]:
        items = await super().list(include_deleted=include_deleted)
        # The in-memory store preserves insertion order. A coarse Windows
        # clock can give a tool call and its result the same timestamp. Keep
        # that order on ties instead of sorting correlated messages by UUID.
        return sorted(items, key=lambda item: item.created_at)

    async def list_by_conversation(self, conversation_id: str) -> list[ConversationMessage]:
        items = await self.list()
        return [item for item in items if item.conversation_id == conversation_id]

    async def page_daily_evidence(
            self, conversation_id: str, *, start: datetime, end: datetime, types: set[str],
            after: tuple[datetime, str] | None, limit: int,
    ) -> list[tuple[datetime, ConversationMessage]]:
        items = await self.list_by_conversation(conversation_id)
        rows = [(ensure_utc(datetime.fromisoformat(self._items[item.id]["_updated_at"])), item)
                for item in items if start <= ensure_utc(item.created_at) <= end and item.message_type.value in types]
        rows.sort(key=lambda row: (row[0], row[1].id))
        return [(observed_at, item) for observed_at, item in rows
                if after is None or (observed_at, item.id) > after][:limit]

    async def list_recent_by_conversation(
            self,
            conversation_id: str,
            *,
            limit: int,
    ) -> list[ConversationMessage]:
        items = await self.list_by_conversation(conversation_id)
        return items[-limit:]

    async def find_by_external_message_id(
            self,
            conversation_id: str,
            external_message_id: str,
    ) -> ConversationMessage | None:
        for item in await self.list_by_conversation(conversation_id):
            if item.external_message_id == external_message_id:
                return item
        return None


class InMemoryConversationApprovalRequestRepository(InMemoryCatalogRepository[ApprovalRequest]):
    def __init__(self, messages: InMemoryConversationMessageRepository | None = None):
        super().__init__(ApprovalRequest)
        self.messages = messages

    async def list_pending_monitor_updates(self) -> list[ApprovalRequest]:
        return [
            item for item in await self.list()
            if item.status.value == "pending" and item.approval_type.value == "workflow_update"
            and item.metadata.get("source") == "main_agent_monitor"
            and item.metadata.get("action") == "workflow_update"
        ]

    async def has_pending_monitor_request(self, conversation_id: str, key: str) -> bool:
        return any(
            row["conversation_id"] == conversation_id and row["status"] == "pending"
            and row["metadata"].get("source") == "main_agent_monitor"
            and row["metadata"].get("proposal_noise_key") == key
            for row in self._items.values()
        )

    async def create_monitor_request_once(self, item: ApprovalRequest) -> ApprovalRequest | None:
        if await self.has_pending_monitor_request(item.conversation_id, item.metadata["proposal_noise_key"]):
            return None
        return await self.create(item)

    async def resolve_pending(
            self, approval_id: str, patch: dict, *, stop_marker_id: str | None = None,
    ) -> ApprovalRequest | None:
        if stop_marker_id and self.messages is not None and await self.messages.get(stop_marker_id) is not None:
            return None
        current = self._items.get(approval_id)
        if not current or current.get("_deleted_at") or current.get("status") != "pending":
            return None
        return await self.update(approval_id, patch)

    async def list(self, *, include_deleted: bool = False) -> list[ApprovalRequest]:
        items = await super().list(include_deleted=include_deleted)
        return sorted(items, key=lambda item: (item.created_at, item.id))

    async def list_pending_continuations(self, *, limit: int = 20) -> list[ApprovalRequest]:
        return [item for item in await self.list()
                if item.status.value == "approved"
                and item.metadata.get("assistant_continuation_status") == "pending"][:limit]

    async def transition_continuation(self, approval_id: str, expected_status: str, status: str) -> bool:
        current = self._items.get(approval_id)
        if (not current or current.get("_deleted_at") or current.get("status") != "approved"
                or current.get("metadata", {}).get("assistant_continuation_status") != expected_status):
            return False
        # No await between comparison and write; competing background/recovery
        # callers cannot both claim this pending follow-up in the memory store.
        current["metadata"] = {**current.get("metadata", {}), "assistant_continuation_status": status}
        return True

    async def list_by_conversation(self, conversation_id: str) -> list[ApprovalRequest]:
        items = await self.list()
        return [item for item in items if item.conversation_id == conversation_id]

"""Owner authorization for standalone workflow outcomes in a conversation review."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, ValidationError

from app.core.time import ensure_utc, utc_now
from app.domain import Conversation, ConversationStatus, UserDefinition, UserStatus
from app.domain.conversations import DAILY_WORKFLOW_GRANT_KEY
from app.services.execution_access import workflow_owned_by
from app.services.memory import MemoryPermissionError, MemoryPolicyError

if TYPE_CHECKING:
    from app.api.context import ApiContext


class DailyWorkflowGrant(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    workflow_id: str
    owner_id: str
    workspace_id: str | None
    granted_at: datetime

    @classmethod
    def from_conversation(cls, conversation: Conversation) -> DailyWorkflowGrant | None:
        raw = conversation.metadata.get(DAILY_WORKFLOW_GRANT_KEY)
        if not isinstance(raw, dict) or conversation.status != ConversationStatus.OPEN:
            return None
        try:
            grant = cls.model_validate(raw)
        except ValidationError:
            return None
        if grant.owner_id != conversation.created_by_user_id or grant.workspace_id != conversation.workspace_id:
            return None
        return grant

    def matches_snapshot(self, metadata: dict) -> bool:
        owners = metadata.get("owner_ids")
        return metadata.get("workspace_id") == self.workspace_id and (
            metadata.get("created_by") == self.owner_id or isinstance(owners, list) and self.owner_id in owners
        )


async def active_daily_workflow_grant(context: ApiContext, conversation: Conversation) -> DailyWorkflowGrant | None:
    grant = DailyWorkflowGrant.from_conversation(conversation)
    if grant is None:
        return None
    owner = await context.user_repo.get(grant.owner_id)
    workflow = await context.workflow_repo.get(grant.workflow_id)
    if owner is None or owner.status != UserStatus.ACTIVE or workflow is None or not grant.matches_snapshot(workflow.metadata):
        return None
    return grant


async def owner_grant_conversation(context: ApiContext, conversation_id: str, user: UserDefinition) -> Conversation:
    conversation = await context.conversation_repo.get(conversation_id)
    if conversation is None or conversation.created_by_user_id != user.id or user.status != UserStatus.ACTIVE:
        raise MemoryPermissionError("The conversation is unavailable to this owner.")
    return conversation


async def set_daily_workflow_grant(
        context: ApiContext, conversation_id: str, user: UserDefinition, workflow_id: str | None,
) -> DailyWorkflowGrant | None:
    conversation = await owner_grant_conversation(context, conversation_id, user)
    grant = None
    if workflow_id is not None:
        workflow = await context.workflow_repo.get(workflow_id)
        if not workflow_owned_by(workflow, user.id) or workflow.metadata.get("workspace_id") != conversation.workspace_id:
            raise MemoryPermissionError("Select a workflow you own in this conversation's workspace.")
        grant = DailyWorkflowGrant.from_conversation(conversation)
        if grant is not None and grant.workflow_id == workflow.id:
            return grant
        grant = DailyWorkflowGrant(
            id=str(uuid4()), workflow_id=workflow.id, owner_id=user.id, workspace_id=conversation.workspace_id,
            granted_at=ensure_utc(utc_now()),
        )
    raw = grant.model_dump(mode="json") if grant is not None else None
    if not await context.conversation_repo.set_daily_workflow_grant(conversation, raw):
        raise MemoryPolicyError("The conversation or its grant changed. Reload it and try again.")
    return grant

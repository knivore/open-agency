"""Domain contracts for durable memory records and memory scoping."""

from __future__ import annotations

from datetime import date
from datetime import datetime, timezone
from enum import Enum
from pydantic import Field, model_validator
from typing import Any
from uuid import NAMESPACE_URL, uuid4, uuid5

from .credentials import DomainModel


WORKSPACE_GOAL_REVIEW_SOURCE = "workspace_goal_review"


def daily_summary_id(conversation_id: str, day: date) -> str:
    return str(uuid5(NAMESPACE_URL, f"open-agency:daily-summary:{conversation_id}:{day}"))


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class MemoryScope(str, Enum):
    USER = "user"
    WORKSPACE = "workspace"
    CONVERSATION = "conversation"
    WORKFLOW = "workflow"
    GLOBAL = "global"


class MemoryType(str, Enum):
    FACT = "fact"
    PREFERENCE = "preference"
    DAILY_SUMMARY = "daily_summary"
    CONTEXT_PACK = "context_pack"
    DECISION = "decision"
    TASK_COMMITMENT = "task_commitment"
    ARCHIVE = "archive"
    RUN_SUMMARY = "run_summary"
    WORKFLOW_LESSON = "workflow_lesson"


class MemoryStatus(str, Enum):
    ACTIVE = "active"
    SUPERSEDED = "superseded"
    ARCHIVED = "archived"


class MemoryRecord(DomainModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    scope: MemoryScope
    content: str
    summary: str | None = None
    tags: list[str] = Field(default_factory=list)
    sensitive: bool = False
    created_by_user_id: str | None = None
    workspace_id: str | None = None
    conversation_id: str | None = None
    workflow_id: str | None = None
    agent_id: str | None = None
    source: str | None = None
    memory_type: MemoryType | None = None
    status: MemoryStatus = MemoryStatus.ACTIVE
    importance: int = 50
    summary_date: date | None = None
    archived_window_start: datetime | None = None
    archived_window_end: datetime | None = None
    source_conversation_id: str | None = None
    source_execution_id: str | None = None
    supersedes_memory_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    embedding: list[float] | None = None
    embedding_model_profile_id: str | None = None
    embedding_model: str | None = None
    embedding_dimensions: int | None = None
    embedded_at: datetime | None = None
    last_used_at: datetime | None = None
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

    @property
    def is_generated_daily_summary(self) -> bool:
        return bool(self.source == "daily_summary_job" and self.memory_type == MemoryType.DAILY_SUMMARY
                    and self.source_conversation_id and self.summary_date
                    and self.id == daily_summary_id(self.source_conversation_id, self.summary_date))

    @model_validator(mode="after")
    def validate_scope_binding(self) -> "MemoryRecord":
        if not self.content.strip():
            raise ValueError("Memory content cannot be empty.")
        if not 0 <= self.importance <= 100:
            raise ValueError("Memory importance must be between 0 and 100.")
        if self.scope == MemoryScope.USER and not self.created_by_user_id:
            raise ValueError("User-scoped memory requires created_by_user_id.")
        if self.scope == MemoryScope.WORKSPACE and not self.workspace_id:
            raise ValueError("Workspace-scoped memory requires workspace_id.")
        if self.scope == MemoryScope.CONVERSATION and not self.conversation_id:
            raise ValueError("Conversation-scoped memory requires conversation_id.")
        if self.scope == MemoryScope.WORKFLOW and not self.workflow_id:
            raise ValueError("Workflow-scoped memory requires workflow_id.")
        if self.source == WORKSPACE_GOAL_REVIEW_SOURCE and (
                self.scope != MemoryScope.USER or self.conversation_id is not None or self.source_conversation_id is not None
                or self.summary_date is None or self.archived_window_start is None or self.archived_window_end is None):
            raise ValueError("A workspace goal review requires an owner and a dated window.")
        if self.memory_type == MemoryType.DAILY_SUMMARY:
            if self.summary_date is None:
                raise ValueError("Daily-summary memory requires summary_date.")
            if not self.source_conversation_id:
                raise ValueError("Daily-summary memory requires source_conversation_id.")
            if self.archived_window_start is None or self.archived_window_end is None:
                raise ValueError("Daily-summary memory requires archived window timestamps.")
        if (
                self.archived_window_start is not None
                and self.archived_window_end is not None
                and self.archived_window_end < self.archived_window_start
        ):
            raise ValueError("Memory archived_window_end must be greater than or equal to archived_window_start.")
        return self

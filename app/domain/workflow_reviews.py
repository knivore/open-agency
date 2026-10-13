"""Durable review work and structured, evidence-backed supervisor decisions."""
from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal
from uuid import uuid4

from app.core.time import utc_now


class WorkflowReviewJob(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    workflow_id: str
    execution_id: str
    source_event_id: str
    source_kind: str
    status: str = "queued"
    attempts: int = 0
    available_at: datetime = Field(default_factory=utc_now)
    lease_token: str | None = None
    lease_until: datetime | None = None
    error: str | None = None
    result: dict = Field(default_factory=dict)
    # Use source occurrence time when enqueuing so downtime backlogs cannot outrank recent issues.
    created_at: datetime = Field(default_factory=utc_now)


class TaskImprovement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: str
    instructions: str = Field(min_length=1, max_length=8000)
    expected_output: str = Field(min_length=1, max_length=4000)


class WorkflowReviewDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    outcome: Literal["passed", "needs_review", "failed"]
    diagnosis: str = Field(min_length=1, max_length=4000)
    confidence: Literal["low", "medium", "high"]
    evidence_event_ids: list[str] = Field(min_length=1, max_length=30)
    task_changes: list[TaskImprovement] = Field(default_factory=list, max_length=4)
    lesson: str = Field(default="", max_length=4000)
    applicable_conditions: str = Field(default="", max_length=2000)
    validation_plan: str = Field(min_length=1, max_length=4000)
    expected_benefit: str = Field(default="", max_length=2000)

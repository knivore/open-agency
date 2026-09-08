"""Domain records for outbound webhook delivery auditing and subscriptions."""

from __future__ import annotations

from datetime import datetime
from pydantic import Field, field_validator
from typing import Any
from uuid import uuid4

from app.core.time import utc_now
from .credentials import DomainModel


class OutboundWebhookAttempt(DomainModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    event_id: str | None = None
    target: str
    url_hash: str
    idempotency_key: str | None = None
    request_payload_sha256: str
    response_status: int | None = None
    response_body_preview: str | None = None
    attempt_no: int
    status: str
    error_message: str | None = None
    created_at: datetime = Field(default_factory=utc_now)


WORKFLOW_WEBHOOK_EVENT_TYPES = frozenset({
    "execution.completed", "execution.failed", "execution.cancelled",
})


class WorkflowWebhookEndpoint(DomainModel):
    """A workflow-owned callback target; signing material stays in the secret store."""

    id: str = Field(default_factory=lambda: f"wh_{uuid4().hex}")
    workflow_id: str
    owner_user_id: str
    name: str
    url: str
    events: list[str] = Field(default_factory=lambda: ["execution.completed", "execution.failed"])
    enabled: bool = True
    include_output: bool = True
    signing_secret_ref: str | None = None
    consecutive_failures: int = Field(default=0, ge=0)
    disabled_at: datetime | None = None
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    @field_validator("events")
    @classmethod
    def validate_events(cls, value: list[str]) -> list[str]:
        normalized = list(dict.fromkeys(item.strip() for item in value if item and item.strip()))
        invalid = sorted(set(normalized).difference(WORKFLOW_WEBHOOK_EVENT_TYPES))
        if invalid:
            raise ValueError(f"Unsupported workflow webhook events: {', '.join(invalid)}")
        if not normalized:
            raise ValueError("At least one workflow webhook event is required")
        return normalized


class WorkflowWebhookDelivery(DomainModel):
    """One durable, at-least-once delivery attempt sequence for an execution event."""

    id: str = Field(default_factory=lambda: f"whd_{uuid4().hex}")
    endpoint_id: str
    execution_id: str
    event_id: str
    event_type: str
    status: str = "queued"
    attempt_count: int = Field(default=0, ge=0)
    response_status: int | None = None
    error_message: str | None = None
    next_attempt_at: datetime | None = None
    delivered_at: datetime | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

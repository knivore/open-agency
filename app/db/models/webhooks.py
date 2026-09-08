"""SQLAlchemy models for outbound webhook delivery attempts."""

from __future__ import annotations

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.models.common import JSON_VARIANT, TimestampMixin, utcnow


class WorkflowWebhookEndpointORM(TimestampMixin, Base):
    __tablename__ = "workflow_webhook_endpoints"
    __table_args__ = (
        Index("ix_workflow_webhook_endpoints_workflow_id", "workflow_id"),
        Index("ix_workflow_webhook_endpoints_owner_user_id", "owner_user_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflows.id", ondelete="CASCADE"), nullable=False)
    owner_user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    events_json: Mapped[list] = mapped_column(JSON_VARIANT, default=list)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    include_output: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    signing_secret_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    disabled_at: Mapped[object | None] = mapped_column(DateTime(timezone=True), nullable=True)


class WorkflowWebhookDeliveryORM(TimestampMixin, Base):
    __tablename__ = "workflow_webhook_deliveries"
    __table_args__ = (
        UniqueConstraint("endpoint_id", "event_id", name="uq_workflow_webhook_deliveries_endpoint_event"),
        Index("ix_workflow_webhook_deliveries_execution_id", "execution_id"),
        Index("ix_workflow_webhook_deliveries_status", "status"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    endpoint_id: Mapped[str] = mapped_column(ForeignKey("workflow_webhook_endpoints.id", ondelete="CASCADE"), nullable=False)
    execution_id: Mapped[str] = mapped_column(ForeignKey("executions.id", ondelete="CASCADE"), nullable=False)
    event_id: Mapped[str] = mapped_column(ForeignKey("execution_events.id", ondelete="CASCADE"), nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    response_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    next_attempt_at: Mapped[object | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[object | None] = mapped_column(DateTime(timezone=True), nullable=True)
    payload_json: Mapped[dict] = mapped_column(JSON_VARIANT, default=dict)


class OutboundWebhookAttemptORM(Base):
    __tablename__ = "outbound_webhook_attempts"
    __table_args__ = (
        Index("ix_outbound_webhook_attempts_event_id", "event_id"),
        Index("ix_outbound_webhook_attempts_target", "target"),
        Index("ix_outbound_webhook_attempts_status", "status"),
        Index("ix_outbound_webhook_attempts_created_at", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    event_id: Mapped[str | None] = mapped_column(
        ForeignKey("execution_events.id", ondelete="SET NULL"),
        nullable=True,
    )
    target: Mapped[str] = mapped_column(String(128), nullable=False)
    url_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    request_payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    response_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    response_body_preview: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempt_no: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(64), nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[object] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    event = relationship("ExecutionEventORM")

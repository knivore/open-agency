"""add durable workflow webhook subscriptions

Revision ID: 20260901_0001_workflow_webhook_subscriptions
Revises: 20260714_0001_onecli_setup_verification
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql

revision: str = "20260901_0001_workflow_webhook_subscriptions"
down_revision: str | None = "20260714_0001_onecli_setup_verification"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def _json_type() -> sa.types.TypeEngine:
    return postgresql.JSONB(astext_type=sa.Text()) if op.get_bind().dialect.name == "postgresql" else sa.JSON()


def upgrade() -> None:
    inspector = inspect(op.get_bind())
    execution_columns = {column["name"] for column in inspector.get_columns("executions")}
    execution_indexes = {index["name"] for index in inspector.get_indexes("executions")}
    if "idempotency_key" not in execution_columns:
        op.add_column("executions", sa.Column("idempotency_key", sa.String(255), nullable=True))
    if "uq_executions_workflow_owner_idempotency" not in execution_indexes:
        op.create_index(
            "uq_executions_workflow_owner_idempotency",
            "executions",
            ["workflow_id", "created_by", "idempotency_key"],
            unique=True,
        )
    if inspector.has_table("workflow_webhook_endpoints"):
        endpoint_columns = {column["name"] for column in inspector.get_columns("workflow_webhook_endpoints")}
        if "signing_secret_ref" not in endpoint_columns:
            op.add_column("workflow_webhook_endpoints", sa.Column("signing_secret_ref", sa.String(255), nullable=True))
        if "secret_encrypted" in endpoint_columns:
            op.alter_column("workflow_webhook_endpoints", "secret_encrypted", existing_type=sa.Text(), nullable=True)
    else:
        op.create_table(
            "workflow_webhook_endpoints",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("workflow_id", sa.String(64), sa.ForeignKey("workflows.id", ondelete="CASCADE"), nullable=False),
            sa.Column("owner_user_id", sa.String(64), nullable=False),
            sa.Column("name", sa.String(255), nullable=False),
            sa.Column("url", sa.Text(), nullable=False),
            sa.Column("events_json", _json_type(), nullable=False),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("include_output", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("signing_secret_ref", sa.String(255), nullable=True),
            sa.Column("consecutive_failures", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("disabled_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_workflow_webhook_endpoints_workflow_id", "workflow_webhook_endpoints", ["workflow_id"])
    if not inspector.has_table("workflow_webhook_deliveries"):
        op.create_table(
            "workflow_webhook_deliveries",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("endpoint_id", sa.String(64), sa.ForeignKey("workflow_webhook_endpoints.id", ondelete="CASCADE"), nullable=False),
            sa.Column("execution_id", sa.String(64), sa.ForeignKey("executions.id", ondelete="CASCADE"), nullable=False),
            sa.Column("event_id", sa.String(64), sa.ForeignKey("execution_events.id", ondelete="CASCADE"), nullable=False),
            sa.Column("event_type", sa.String(64), nullable=False),
            sa.Column("status", sa.String(32), nullable=False, server_default="queued"),
            sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("response_status", sa.Integer(), nullable=True),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("payload_json", _json_type(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("endpoint_id", "event_id", name="uq_workflow_webhook_deliveries_endpoint_event"),
        )
        op.create_index("ix_workflow_webhook_deliveries_execution_id", "workflow_webhook_deliveries", ["execution_id"])
        op.create_index("ix_workflow_webhook_deliveries_status", "workflow_webhook_deliveries", ["status"])


def downgrade() -> None:
    inspector = inspect(op.get_bind())
    if inspector.has_table("workflow_webhook_deliveries"):
        op.drop_table("workflow_webhook_deliveries")
    if inspector.has_table("workflow_webhook_endpoints"):
        op.drop_table("workflow_webhook_endpoints")
    execution_indexes = {index["name"] for index in inspector.get_indexes("executions")}
    if "uq_executions_workflow_owner_idempotency" in execution_indexes:
        op.drop_index("uq_executions_workflow_owner_idempotency", table_name="executions")
    execution_columns = {column["name"] for column in inspector.get_columns("executions")}
    if "idempotency_key" in execution_columns:
        op.drop_column("executions", "idempotency_key")

"""Persist the round-robin position of a workspace daily review."""

import sqlalchemy as sa
from alembic import op


revision = "20261213_0002_workspace_review"
down_revision = "20261213_0001_message_cursor"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "workspace_daily_reviews",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("after_conversation_id", sa.String(64)),
        sa.Column("queued_conversations", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade():
    op.drop_table("workspace_daily_reviews")

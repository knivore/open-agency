"""Keep desk conversations separate from main assistant sessions and learning."""

import sqlalchemy as sa
from alembic import op


revision = "20261229_0001_agent_chat"
down_revision = "20261214_0001_daily_retention"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "agent_chat_turns",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner_id", sa.String(64), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("agent_id", sa.String(512), nullable=False),
        sa.Column("workflow_id", sa.String(512)),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("reply", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_agent_chat_thread", "agent_chat_turns", ["owner_id", "agent_id", "workflow_id", "id"])


def downgrade():
    op.drop_table("agent_chat_turns")

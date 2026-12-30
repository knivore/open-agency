"""Link a saved desk assignment to exactly one run."""

import sqlalchemy as sa
from alembic import op


revision = "20261229_0002_desk_tasks"
down_revision = "20261229_0001_agent_chat"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("agent_chat_turns", sa.Column("execution_id", sa.String(64)))
    op.create_index("ix_agent_chat_execution", "agent_chat_turns", ["execution_id"], unique=True)


def downgrade():
    op.drop_index("ix_agent_chat_execution", table_name="agent_chat_turns")
    op.drop_column("agent_chat_turns", "execution_id")

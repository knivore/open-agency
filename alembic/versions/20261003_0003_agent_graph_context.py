"""Persist agent graph context settings across repository reloads."""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "20261003_0003_graph_context"
down_revision = "20261003_0002_tool_executions"
branch_labels = None
depends_on = None

# Frozen domain defaults keep old rows conservative and approval baselines exact.
DEFAULT_SETTINGS = '{"enabled":false,"auto_retrieval_enabled":null,"subagent_steering_enabled":null,"coding_agent_resume_enabled":null,"default_intent":null,"default_budget":null,"include_memories":true,"include_events":false,"include_raw_graph":false,"max_records":null,"config":{}}'


def upgrade():
    op.add_column("agents", sa.Column("graph_context_json",
                                      sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
                                      nullable=False, server_default=sa.literal(DEFAULT_SETTINGS)))
    # Add/backfill first, then remove the default; SQLite must recreate the table.
    with op.batch_alter_table("agents") as batch:
        batch.alter_column("graph_context_json", server_default=None)


def downgrade():
    with op.batch_alter_table("agents") as batch:
        batch.drop_column("graph_context_json")

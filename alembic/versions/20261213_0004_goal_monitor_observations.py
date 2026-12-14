"""Keep monitor-authored goal observations separate from editable goal metadata."""

import sqlalchemy as sa
from alembic import op


revision = "20261213_0004_goal_observations"
down_revision = "20261213_0003_review_control"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "goal_monitor_observations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("goal_id", sa.String(64), sa.ForeignKey("goals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(255), nullable=False),
        sa.Column("workspace_id", sa.String(255)),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("category", sa.String(100), nullable=False),
        sa.Column("severity", sa.String(20), nullable=False),
        sa.Column("status", sa.String(64), nullable=False),
    )
    op.create_index("ix_goal_monitor_observations_scope", "goal_monitor_observations",
                    ["owner_id", "workspace_id", "recorded_at", "id"])


def downgrade():
    op.drop_table("goal_monitor_observations")

"""Index the daily window used to discover goal review scopes."""

from alembic import op


revision = "20261213_0005_goal_window"
down_revision = "20261213_0004_goal_observations"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index("ix_goal_monitor_observations_recorded_at", "goal_monitor_observations", ["recorded_at"])


def downgrade():
    op.drop_index("ix_goal_monitor_observations_recorded_at", table_name="goal_monitor_observations")

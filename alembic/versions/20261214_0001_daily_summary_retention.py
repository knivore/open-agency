"""Remember which generated daily summaries were deleted without retaining their content."""

import sqlalchemy as sa
from alembic import op


revision = "20261214_0001_daily_retention"
down_revision = "20261213_0005_goal_window"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "daily_summary_retention",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("deleted", sa.Boolean(), nullable=False),
    )


def downgrade():
    op.drop_table("daily_summary_retention")

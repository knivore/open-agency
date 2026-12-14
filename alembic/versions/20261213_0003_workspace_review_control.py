"""Persist owner Stop and Resume for a dated workspace review."""

import sqlalchemy as sa
from alembic import op


revision = "20261213_0003_review_control"
down_revision = "20261213_0002_workspace_review"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "workspace_daily_review_controls",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("stopped", sa.Boolean(), nullable=False),
    )


def downgrade():
    op.drop_table("workspace_daily_review_controls")

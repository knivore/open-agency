"""Durable main-agent workflow review queue."""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "20261003_0001_workflow_reviews"
down_revision = "20260928_0002_tool_metadata"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("workflow_review_jobs",
                    sa.Column("id", sa.String(64), primary_key=True),
                    sa.Column("workflow_id", sa.String(64), nullable=False),
                    sa.Column("execution_id", sa.String(64), nullable=False),
                    sa.Column("source_event_id", sa.String(64), nullable=False),
                    sa.Column("source_kind", sa.String(100), nullable=False),
                    sa.Column("status", sa.String(32), nullable=False),
                    sa.Column("attempts", sa.Integer(), nullable=False),
                    sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
                    sa.Column("lease_token", sa.String(64)),
                    sa.Column("lease_until", sa.DateTime(timezone=True)),
                    sa.Column("error", sa.Text()),
                    sa.Column("result", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False),
                    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
                    sa.UniqueConstraint("source_event_id", name="uq_workflow_review_source_event"))
    op.create_index("ix_workflow_review_due", "workflow_review_jobs", ["status", "available_at"])


def downgrade():
    op.drop_table("workflow_review_jobs")

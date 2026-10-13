"""Allow standalone tool execution evidence without a fabricated workflow."""
import sqlalchemy as sa

from alembic import op

revision = "20261003_0002_tool_executions"
down_revision = "20261003_0001_workflow_reviews"
branch_labels = None
depends_on = None


def upgrade():
    # SQLite requires table recreation; PostgreSQL uses its normal ALTER path.
    with op.batch_alter_table("executions") as batch:
        batch.alter_column("workflow_id", existing_type=sa.String(64), nullable=True)


def downgrade():
    # Preserve audit evidence: never delete trials or invent workflows to downgrade.
    if op.get_bind().execute(sa.text("SELECT 1 FROM executions WHERE workflow_id IS NULL LIMIT 1")).first():
        raise RuntimeError("Standalone execution evidence exists; archive it before downgrading this schema")
    with op.batch_alter_table("executions") as batch:
        batch.alter_column("workflow_id", existing_type=sa.String(64), nullable=False)

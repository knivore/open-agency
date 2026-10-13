"""Add durable operator setup aggregates."""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "20260928_0001_operators"
down_revision = "20260901_0001_workflow_webhook_subscriptions"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("operators",
                    sa.Column("id", sa.String(64), primary_key=True),
                    sa.Column("workspace_id", sa.String(255), nullable=False),
                    sa.Column("owner_actor_id", sa.String(255), nullable=False),
                    sa.Column("revision", sa.Integer(), nullable=False),
                    sa.Column("payload", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False))
    op.create_index("ix_operators_workspace_id", "operators", ["workspace_id"])
    op.create_index("ix_operators_owner_actor_id", "operators", ["owner_actor_id"])


def downgrade():
    op.drop_table("operators")

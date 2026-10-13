"""Preserve tool assignment tags and generated-source provenance in SQL."""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "20260928_0002_tool_metadata"
down_revision = "20260928_0001_operators"
branch_labels = None
depends_on = None


def upgrade():
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    # Existing tools have no retained provenance; do not fabricate validation.
    op.add_column("tools", sa.Column("tags_json", json_type, nullable=False, server_default=sa.text("'[]'")))
    op.add_column("tools", sa.Column("framework_hints_json", json_type, nullable=False, server_default=sa.text("'{}'")))


def downgrade():
    op.drop_column("tools", "framework_hints_json")
    op.drop_column("tools", "tags_json")

"""Track when conversation evidence becomes visible to daily review."""

import sqlalchemy as sa
from alembic import op


revision = "20261213_0001_message_cursor"
down_revision = "20261003_0003_graph_context"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("conversation_messages", sa.Column("observed_at", sa.DateTime(timezone=True)))
    messages = sa.table("conversation_messages", sa.column("observed_at"), sa.column("created_at"))
    op.execute(messages.update().values(observed_at=messages.c.created_at))
    with op.batch_alter_table("conversation_messages") as batch:
        batch.alter_column("observed_at", existing_type=sa.DateTime(timezone=True), nullable=False,
                           server_default=sa.func.now())
        batch.create_index("ix_conversation_messages_observed", ["conversation_id", "observed_at", "id"])


def downgrade():
    with op.batch_alter_table("conversation_messages") as batch:
        batch.drop_index("ix_conversation_messages_observed")
        batch.drop_column("observed_at")

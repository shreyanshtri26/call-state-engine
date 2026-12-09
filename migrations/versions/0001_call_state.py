"""Initial event log and current call state schema."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001_call_state"
down_revision = None
branch_labels = None
depends_on = None

json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "webhook_events",
        sa.Column("event_id", sa.String(length=255), primary_key=True),
        sa.Column("call_id", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("metadata", json_type, nullable=False, server_default=sa.text("'{}'")),
        sa.Column("payload_hash", sa.String(length=64), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_webhook_events_call_id", "webhook_events", ["call_id"])
    op.create_index("ix_webhook_events_call_timestamp", "webhook_events", ["call_id", "timestamp"])

    op.create_table(
        "call_states",
        sa.Column("call_id", sa.String(length=255), primary_key=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("event_id", sa.String(length=255), nullable=False),
        sa.Column("status_rank", sa.Integer(), nullable=False),
        sa.Column("metadata", json_type, nullable=False, server_default=sa.text("'{}'")),
        sa.Column("event_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_call_states_status", "call_states", ["status"])


def downgrade() -> None:
    op.drop_index("ix_call_states_status", table_name="call_states")
    op.drop_table("call_states")
    op.drop_index("ix_webhook_events_call_timestamp", table_name="webhook_events")
    op.drop_index("ix_webhook_events_call_id", table_name="webhook_events")
    op.drop_table("webhook_events")

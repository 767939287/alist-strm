"""task ignore/copy flags and webhook events

Revision ID: 0004_task_flags_webhook_events
Revises: 0003_dir_cache
Create Date: 2026-12-12
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0004_task_flags_webhook_events"
down_revision = "0003_dir_cache"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("task") as batch:
        batch.add_column(sa.Column("ignore_dirs", sa.String(length=1024), nullable=False, server_default=""))
        batch.add_column(sa.Column("copy_enabled", sa.Boolean(), nullable=False, server_default=sa.true()))

    op.create_table(
        "webhook_event",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("payload", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("result", sa.Text(), nullable=False, server_default="{}"),
    )


def downgrade() -> None:
    op.drop_table("webhook_event")
    with op.batch_alter_table("task") as batch:
        batch.drop_column("copy_enabled")
        batch.drop_column("ignore_dirs")

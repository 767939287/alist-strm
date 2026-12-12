"""dir cache for mtime based incremental scanning

Revision ID: 0003_dir_cache
Revises: 0002_task_unique_local_name
Create Date: 2026-12-12
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0003_dir_cache"
down_revision = "0002_task_unique_local_name"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "dir_cache",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("task_id", sa.Integer(), sa.ForeignKey("task.id", ondelete="CASCADE"), nullable=False),
        sa.Column("path", sa.String(length=1024), nullable=False),
        sa.Column("mtime", sa.Float(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now()),
        sa.UniqueConstraint("task_id", "path", name="uq_dir_cache_task_path"),
    )
    op.create_index("ix_dir_cache_task_id", "dir_cache", ["task_id"])


def downgrade() -> None:
    op.drop_index("ix_dir_cache_task_id", table_name="dir_cache")
    op.drop_table("dir_cache")

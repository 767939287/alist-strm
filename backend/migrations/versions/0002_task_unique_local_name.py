"""unique output directory per task

Revision ID: 0002_task_unique_local_name
Revises: 0001_init
Create Date: 2026-12-12
"""

from __future__ import annotations

from alembic import op

revision = "0002_task_unique_local_name"
down_revision = "0001_init"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_task_local_name", "task", ["local_name"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_task_local_name", table_name="task")

"""initial schema

Revision ID: 0001_init
Revises:
Create Date: 2026-12-12
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0001_init"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("username", sa.String(length=64), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_user_username", "user", ["username"], unique=True)

    op.create_table(
        "storage",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("driver", sa.String(length=32), nullable=False, server_default="openlist"),
        sa.Column("config_json", sa.JSON(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_storage_name", "storage", ["name"], unique=True)

    op.create_table(
        "task",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("storage_id", sa.Integer(), sa.ForeignKey("storage.id", ondelete="CASCADE"), nullable=False),
        sa.Column("remote_path", sa.String(length=1024), nullable=False),
        sa.Column("local_name", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("cron", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("mode", sa.String(length=16), nullable=False, server_default="incremental"),
        sa.Column("mtime_check", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("keep_nfo", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("refresh_before_scan", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("delay_min", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("delay_max", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("plugin_json", sa.JSON(), nullable=False),
        sa.Column("last_run_id", sa.Integer(), nullable=True),
        sa.Column("next_run_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_task_name", "task", ["name"], unique=True)
    op.create_index("ix_task_storage_id", "task", ["storage_id"])

    op.create_table(
        "task_run",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("task_id", sa.Integer(), sa.ForeignKey("task.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("stats_json", sa.JSON(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
    )
    op.create_index("ix_task_run_task_id", "task_run", ["task_id"])

    op.create_table(
        "setting",
        sa.Column("key", sa.String(length=64), primary_key=True),
        sa.Column("value", sa.Text(), nullable=False, server_default=""),
    )

    op.create_table(
        "plugin",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("config_json", sa.JSON(), nullable=False),
        sa.Column("scope", sa.String(length=16), nullable=False, server_default="global"),
        sa.Column("task_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_plugin_key", "plugin", ["key"], unique=True)


def downgrade() -> None:
    op.drop_table("plugin")
    op.drop_table("setting")
    op.drop_table("task_run")
    op.drop_table("task")
    op.drop_table("storage")
    op.drop_table("user")

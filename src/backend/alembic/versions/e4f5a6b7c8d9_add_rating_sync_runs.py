"""add persisted external rating sync runs

Revision ID: e4f5a6b7c8d9
Revises: d4e5f6a7b8c9
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e4f5a6b7c8d9"
down_revision: Union[str, Sequence[str], None] = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "rating_sync_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("admin_id", sa.Integer(), nullable=True),
        sa.Column("checked", sa.Integer(), server_default="0", nullable=False),
        sa.Column("updated", sa.Integer(), server_default="0", nullable=False),
        sa.Column("not_found", sa.Integer(), server_default="0", nullable=False),
        sa.Column("errors", sa.Integer(), server_default="0", nullable=False),
        sa.Column("status", sa.String(length=20), server_default="completed", nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["admin_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_rating_sync_runs_id", "rating_sync_runs", ["id"], unique=False)
    op.create_index("ix_rating_sync_runs_admin_id", "rating_sync_runs", ["admin_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_rating_sync_runs_admin_id", table_name="rating_sync_runs")
    op.drop_index("ix_rating_sync_runs_id", table_name="rating_sync_runs")
    op.drop_table("rating_sync_runs")

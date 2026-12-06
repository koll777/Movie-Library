"""add manual OMDb lookup value to movies

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d4e5f6a7b8c9"
down_revision: Union[str, Sequence[str], None] = "c3d4e5f6a7b8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("movies", sa.Column("omdb_lookup", sa.String(length=255), nullable=True))


def downgrade() -> None:
    op.drop_column("movies", "omdb_lookup")

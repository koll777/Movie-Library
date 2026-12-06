"""add external movie rating metadata

Revision ID: b2c3d4e5f6
Revises: a1b2c3d4e5f6
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "b2c3d4e5f6"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("movies", sa.Column("external_rating", sa.Float(), nullable=True))
    op.add_column("movies", sa.Column("external_rating_source", sa.String(50), nullable=True))
    op.add_column("movies", sa.Column("external_rating_url", sa.String(500), nullable=True))
    op.add_column("movies", sa.Column("external_rating_votes", sa.String(50), nullable=True))
    op.add_column("movies", sa.Column("external_rating_updated_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("movies", "external_rating_updated_at")
    op.drop_column("movies", "external_rating_votes")
    op.drop_column("movies", "external_rating_url")
    op.drop_column("movies", "external_rating_source")
    op.drop_column("movies", "external_rating")

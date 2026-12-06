"""fix invalid poster URLs in seeded movies

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c3d4e5f6a7b8"
down_revision: Union[str, Sequence[str], None] = "b2c3d4e5f6"
branch_labels = None
depends_on = None


POSTER_URLS = (
    (
        "https://image.tmdb.org/t/p/w500/1QUvT7Hq6f3lD3l0p5i8v9mP7zA.jpg",
        "https://image.tmdb.org/t/p/w500/w7WxNbb0mcWpwDMd3pJA7LQRfnt.jpg",
    ),
    (
        "https://image.tmdb.org/t/p/w500/9NX9LFuQUtH9pR1zRJuXQq4iQv.jpg",
        "https://image.tmdb.org/t/p/w500/9E2y5Q7WlCVNEhP5GiVTjhEhx1o.jpg",
    ),
    (
        "https://image.tmdb.org/t/p/w500/saHP97rTPS5eLmrLQEcANmJRSll.jpg",
        "https://image.tmdb.org/t/p/w500/Cw4hIUIAmSYfK9QfaUW5igp9La.jpg",
    ),
)


def _replace_poster_urls(replacements: tuple[tuple[str, str], ...]) -> None:
    for old_url, new_url in replacements:
        op.execute(
            sa.text(
                "UPDATE movies SET poster_url = :new_url WHERE poster_url = :old_url"
            ).bindparams(
                sa.bindparam("new_url", value=new_url, type_=sa.String()),
                sa.bindparam("old_url", value=old_url, type_=sa.String()),
            )
        )


def upgrade() -> None:
    _replace_poster_urls(POSTER_URLS)


def downgrade() -> None:
    _replace_poster_urls(tuple((new, old) for old, new in POSTER_URLS))

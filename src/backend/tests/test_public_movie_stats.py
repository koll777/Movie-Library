import os
from types import SimpleNamespace

os.environ.setdefault("DB_HOST", "localhost")
os.environ.setdefault("DB_PORT", "5433")
os.environ.setdefault("DB_NAME", "kinoteka")
os.environ.setdefault("DB_USER", "postgres")
os.environ.setdefault("POSTGRES_PASSWORD", "test-password")
os.environ.setdefault("JWT_SECRET_KEY", "test-jwt-secret")

from app.main import serialize_movies_with_rating_stats


class FakeQuery:
    def __init__(self, rows):
        self.rows = rows

    def filter(self, *_args):
        return self

    def group_by(self, *_args):
        return self

    def all(self):
        return self.rows


class FakeDatabase:
    def __init__(self, rows):
        self.rows = rows

    def query(self, *_columns):
        return FakeQuery(self.rows)


def _movie(movie_id):
    return SimpleNamespace(
        id=movie_id,
        title=f"Movie {movie_id}",
        description=None,
        release_year=2020,
        director=None,
        poster_url=None,
        external_rating=None,
        external_rating_source=None,
        external_rating_url=None,
        external_rating_votes=None,
        external_rating_updated_at=None,
        genres=[],
    )


def test_movie_serialization_includes_aggregated_user_ratings():
    movies = [_movie(1), _movie(2)]
    db = FakeDatabase([(1, 8.25, 2)])

    result = serialize_movies_with_rating_stats(db, movies)

    assert result[0]["average_rating"] == 8.2
    assert result[0]["ratings_count"] == 2
    assert result[1]["average_rating"] is None
    assert result[1]["ratings_count"] == 0


def test_movie_stats_helper_handles_empty_list():
    assert serialize_movies_with_rating_stats(FakeDatabase([]), []) == []

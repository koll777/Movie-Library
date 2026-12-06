import os
from datetime import datetime, timezone

os.environ.setdefault("DB_HOST", "localhost")
os.environ.setdefault("DB_PORT", "5433")
os.environ.setdefault("DB_NAME", "kinoteka")
os.environ.setdefault("DB_USER", "postgres")
os.environ.setdefault("POSTGRES_PASSWORD", "test-password")
os.environ.setdefault("JWT_SECRET_KEY", "test-jwt-secret")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import Genre, Movie, Rating, User


@pytest.fixture
def catalog_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_session = sessionmaker(bind=engine, autoflush=False)
    db = test_session()
    user = User(username="viewer", email="viewer@example.com", password_hash="hashed")
    drama = Genre(name="Drama")
    action = Genre(name="Action")
    db.add_all([user, drama, action])
    db.flush()

    films = [
        Movie(title="Film One", release_year=2000, genres=[drama]),
        Movie(title="Film Two", release_year=2000, genres=[drama]),
        Movie(title="Film Three", release_year=2020, genres=[action]),
    ]
    db.add_all(films)
    db.flush()
    db.add_all([
        Rating(user_id=user.id, movie_id=films[0].id, score=9, created_at=datetime.now(timezone.utc)),
        Rating(user_id=user.id, movie_id=films[1].id, score=6, created_at=datetime.now(timezone.utc)),
        Rating(user_id=user.id, movie_id=films[2].id, score=10, created_at=datetime.now(timezone.utc)),
    ])
    db.commit()
    db.close()

    def override_get_db():
        session = test_session()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_catalog_combines_server_filters_and_pagination(catalog_client):
    response = catalog_client.get(
        "/catalog",
        params={
            "search": "Film",
            "genre": "Drama",
            "year": 2000,
            "min_rating": 8,
            "sort": "rating",
            "limit": 1,
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 1
    assert payload["limit"] == 1
    assert payload["items"][0]["title"] == "Film One"
    assert payload["items"][0]["average_rating"] == 9.0


def test_catalog_sorts_and_reports_total_across_pages(catalog_client):
    first_page = catalog_client.get("/catalog", params={"sort": "newest", "limit": 1})
    second_page = catalog_client.get(
        "/catalog",
        params={"sort": "newest", "limit": 1, "offset": 1},
    )

    assert first_page.status_code == second_page.status_code == 200
    assert first_page.json()["total"] == 3
    assert first_page.json()["items"][0]["title"] == "Film Three"
    assert second_page.json()["items"][0]["title"] == "Film Two"

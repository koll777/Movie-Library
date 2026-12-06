
from sqlalchemy import (
    Column,
    Integer,
    String,
    Text,
    ForeignKey,
    CheckConstraint,
    UniqueConstraint,
    Table,
    Boolean,
    DateTime,
    Float,
)
from sqlalchemy.orm import relationship
from datetime import datetime, timezone

from app.database import Base


# Промежуточная таблица для связи фильмов и жанров
movie_genres = Table(
    "movie_genres",
    Base.metadata,
    Column(
        "movie_id",
        Integer,
        ForeignKey("movies.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "genre_id",
        Integer,
        ForeignKey("genres.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)


# Пользователи
class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'admin')", name="check_user_role"),
    )

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50))
    email = Column(String(100), unique=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(20), nullable=False, default="user", server_default="user")
    is_active = Column(Boolean, nullable=False, default=True, server_default="true")
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default="now()",
    )

    ratings = relationship("Rating", back_populates="user")
    favorites = relationship("Favorite", back_populates="user")


# Фильмы
class Movie(Base):
    __tablename__ = "movies"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(255), nullable=False)
    description = Column(Text)
    release_year = Column(Integer)
    director = Column(String(150))
    poster_url = Column(String(500))
    omdb_lookup = Column(String(255), nullable=True)
    external_rating = Column(Float, nullable=True)
    external_rating_source = Column(String(50), nullable=True)
    external_rating_url = Column(String(500), nullable=True)
    external_rating_votes = Column(String(50), nullable=True)
    external_rating_updated_at = Column(DateTime(timezone=True), nullable=True)

    ratings = relationship("Rating", back_populates="movie")
    favorites = relationship("Favorite", back_populates="movie")

    genres = relationship(
        "Genre",
        secondary=movie_genres,
        back_populates="movies",
    )


# Жанры
class Genre(Base):
    __tablename__ = "genres"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), unique=True, nullable=False)

    movies = relationship(
        "Movie",
        secondary=movie_genres,
        back_populates="genres",
    )


# Оценки фильмов
class Rating(Base):
    __tablename__ = "ratings"

    __table_args__ = (
        CheckConstraint("score >= 1 AND score <= 10", name="check_score"),
        UniqueConstraint("user_id", "movie_id", name="unique_user_movie_rating"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    movie_id = Column(Integer, ForeignKey("movies.id"), nullable=False)
    score = Column(Integer, nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default="now()",
    )

    user = relationship("User", back_populates="ratings")
    movie = relationship("Movie", back_populates="ratings")


# Избранное
class Favorite(Base):
    __tablename__ = "favorites"

    __table_args__ = (
        UniqueConstraint("user_id", "movie_id", name="unique_user_movie_favorite"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    movie_id = Column(Integer, ForeignKey("movies.id"), nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default="now()",
    )

    user = relationship("User", back_populates="favorites")
    movie = relationship("Movie", back_populates="favorites")


class AdminAuditLog(Base):
    __tablename__ = "admin_audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    admin_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    action = Column(String(50), nullable=False, index=True)
    entity_type = Column(String(50), nullable=False, index=True)
    entity_id = Column(Integer, nullable=True)
    details = Column(Text, nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default="now()",
        index=True,
    )

    admin = relationship("User")


class RatingSyncRun(Base):
    __tablename__ = "rating_sync_runs"

    id = Column(Integer, primary_key=True, index=True)
    admin_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    checked = Column(Integer, nullable=False, default=0)
    updated = Column(Integer, nullable=False, default=0)
    not_found = Column(Integer, nullable=False, default=0)
    errors = Column(Integer, nullable=False, default=0)
    status = Column(String(20), nullable=False, default="completed")
    started_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    finished_at = Column(DateTime(timezone=True), nullable=True)

    admin = relationship("User")

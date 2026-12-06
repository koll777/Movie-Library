import json
import os
from datetime import datetime, timedelta, timezone
from threading import Lock
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, joinedload, selectinload

from app.admin_schemas import AdminUserUpdate, RoleUpdate, StatusUpdate
from app.database import get_db
from app.models import (
    AdminAuditLog,
    Favorite,
    Genre,
    Movie,
    Rating,
    RatingSyncRun,
    User,
)
from app.schemas import GenreCreate, MovieCreate, MovieUpdate
from app.security import require_admin
from app.rating_parser import fetch_external_rating, RatingProviderError


router = APIRouter(prefix="/admin", tags=["Admin"])
_rating_sync_lock = Lock()


def add_audit(
    db: Session,
    admin: User,
    action: str,
    entity_type: str,
    entity_id: int | None,
    details: dict | None = None,
) -> None:
    db.add(AdminAuditLog(
        admin_id=admin.id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details=json.dumps(details, ensure_ascii=False) if details else None,
    ))


def commit_or_rollback(db: Session) -> None:
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Конфликт данных или ошибка базы данных",
        )


@router.get("/dashboard")
def dashboard(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    now = datetime.now(timezone.utc)
    average = db.query(func.avg(Rating.score)).scalar()
    popular_movies = (
        db.query(Movie.id, Movie.title, func.count(Rating.id).label("count"))
        .join(Rating, Rating.movie_id == Movie.id)
        .group_by(Movie.id, Movie.title)
        .order_by(func.count(Rating.id).desc(), Movie.id)
        .limit(10)
        .all()
    )
    top_rated = (
        db.query(Movie.id, Movie.title, func.avg(Rating.score).label("average"), func.count(Rating.id).label("count"))
        .join(Rating, Rating.movie_id == Movie.id)
        .group_by(Movie.id, Movie.title)
        .having(func.count(Rating.id) >= 1)
        .order_by(func.avg(Rating.score).desc(), func.count(Rating.id).desc(), Movie.id)
        .limit(10)
        .all()
    )
    popular_genres = (
        db.query(Genre.id, Genre.name, func.count(Movie.id).label("count"))
        .join(Genre.movies)
        .group_by(Genre.id, Genre.name)
        .order_by(func.count(Movie.id).desc(), Genre.id)
        .limit(10)
        .all()
    )
    movies_by_year = (
        db.query(Movie.release_year, func.count(Movie.id))
        .filter(Movie.release_year.is_not(None))
        .group_by(Movie.release_year)
        .order_by(Movie.release_year)
        .all()
    )
    recent_users = (
        db.query(User)
        .order_by(User.created_at.desc(), User.id.desc())
        .limit(5)
        .all()
    )
    recent_logs = (
        db.query(AdminAuditLog)
        .order_by(AdminAuditLog.created_at.desc(), AdminAuditLog.id.desc())
        .limit(8)
        .all()
    )

    return {
        "users": db.query(func.count(User.id)).scalar() or 0,
        "admins": db.query(func.count(User.id)).filter(User.role == "admin").scalar() or 0,
        "active_users": db.query(func.count(User.id)).filter(User.is_active.is_(True)).scalar() or 0,
        "blocked_users": db.query(func.count(User.id)).filter(User.is_active.is_(False)).scalar() or 0,
        "movies": db.query(func.count(Movie.id)).scalar() or 0,
        "genres": db.query(func.count(Genre.id)).scalar() or 0,
        "ratings": db.query(func.count(Rating.id)).scalar() or 0,
        "favorites": db.query(func.count(Favorite.id)).scalar() or 0,
        "average_rating": round(float(average), 2) if average is not None else None,
        "new_users_7_days": db.query(func.count(User.id)).filter(User.created_at >= now - timedelta(days=7)).scalar() or 0,
        "new_users_30_days": db.query(func.count(User.id)).filter(User.created_at >= now - timedelta(days=30)).scalar() or 0,
        "movies_by_year": [{"year": year, "count": count} for year, count in movies_by_year],
        "popular_movies": [{"id": movie_id, "title": title, "ratings_count": count} for movie_id, title, count in popular_movies],
        "top_rated_movies": [{"id": movie_id, "title": title, "average_rating": round(float(avg), 2), "ratings_count": count} for movie_id, title, avg, count in top_rated],
        "popular_genres": [{"id": genre_id, "name": name, "movies_count": count} for genre_id, name, count in popular_genres],
        "recent_users": [
            {
                "id": user.id,
                "username": user.username,
                "email": user.email,
                "role": user.role,
                "created_at": user.created_at,
            }
            for user in recent_users
        ],
        "recent_actions": [
            {
                "id": log.id,
                "action": log.action,
                "entity_type": log.entity_type,
                "entity_id": log.entity_id,
                "created_at": log.created_at,
            }
            for log in recent_logs
        ],
    }


@router.get("/users")
def list_users(
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    search: str | None = None,
    email: str | None = None,
    role: Literal["user", "admin"] | None = None,
    status_filter: Literal["active", "blocked"] | None = Query(default=None, alias="status"),
    sort: Literal["id", "created_at"] = "created_at",
    order: Literal["asc", "desc"] = "desc",
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    query = db.query(User)
    if search:
        query = query.filter(
            or_(
                User.username.ilike(f"%{search}%"),
                User.email.ilike(f"%{search}%"),
            )
        )
    if email:
        query = query.filter(User.email.ilike(f"%{email}%"))
    if role:
        query = query.filter(User.role == role)
    if status_filter:
        query = query.filter(User.is_active.is_(status_filter == "active"))

    total = query.order_by(None).count()
    sort_column = User.id if sort == "id" else User.created_at
    query = query.order_by(sort_column.desc() if order == "desc" else sort_column.asc())
    users = query.offset((page - 1) * size).limit(size).all()
    items = [
        {
            "id": user.id,
            "username": user.username,
            "email": user.email,
            "role": user.role,
            "is_active": user.is_active,
            "created_at": user.created_at,
        }
        for user in users
    ]
    return {"items": items, "total": total, "page": page, "size": size}


@router.get("/users/{user_id}")
def get_user(
    user_id: int,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    ratings = (
        db.query(Rating)
        .options(selectinload(Rating.movie))
        .filter(Rating.user_id == user.id)
        .order_by(Rating.created_at.desc(), Rating.id.desc())
        .limit(10)
        .all()
    )
    recent_favorites = (
        db.query(Favorite)
        .options(joinedload(Favorite.movie))
        .filter(Favorite.user_id == user.id)
        .order_by(Favorite.created_at.desc(), Favorite.id.desc())
        .limit(10)
        .all()
    )
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "role": user.role,
        "is_active": user.is_active,
        "created_at": user.created_at,
        "ratings_count": db.query(func.count(Rating.id)).filter(Rating.user_id == user.id).scalar() or 0,
        "favorites_count": db.query(func.count(Favorite.id)).filter(Favorite.user_id == user.id).scalar() or 0,
        "recent_ratings": [
            {
                "id": rating.id,
                "movie_id": rating.movie_id,
                "movie_title": rating.movie.title,
                "score": rating.score,
                "created_at": rating.created_at,
            }
            for rating in ratings
        ],
        "recent_favorites": [
            {
                "id": favorite.id,
                "movie_id": favorite.movie_id,
                "movie_title": favorite.movie.title,
                "created_at": favorite.created_at,
            }
            for favorite in recent_favorites
        ],
    }


@router.patch("/users/{user_id}")
def update_user(
    user_id: int,
    data: AdminUserUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    if data.username is not None:
        if db.query(User).filter(
            func.lower(User.username) == data.username.lower(),
            User.id != user_id,
        ).first():
            raise HTTPException(status_code=409, detail="Имя пользователя уже занято")
        user.username = data.username
    if data.email is not None:
        if db.query(User).filter(
            func.lower(User.email) == data.email.lower(),
            User.id != user_id,
        ).first():
            raise HTTPException(status_code=409, detail="Email уже занято")
        user.email = data.email
    add_audit(db, admin, "update", "user", user.id, {"changed": [k for k, v in data.model_dump(exclude_unset=True).items()]})
    commit_or_rollback(db)
    db.refresh(user)
    return {"id": user.id, "username": user.username, "email": user.email, "role": user.role, "is_active": user.is_active, "created_at": user.created_at}


def ensure_not_last_admin(db: Session, user: User) -> None:
    if user.role == "admin":
        admins = (
            db.query(User.id)
            .filter(User.role == "admin")
            .order_by(User.id)
            .with_for_update()
            .all()
        )
        if len(admins) <= 1:
            raise HTTPException(status_code=409, detail="Нельзя изменить роль или статус последнего администратора")


def ensure_not_self(admin: User, target: User) -> None:
    if admin.id == target.id:
        raise HTTPException(status_code=409, detail="Нельзя изменить или удалить собственную учётную запись через админ-панель")


@router.patch("/users/{user_id}/role")
def change_role(
    user_id: int,
    data: RoleUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    if data.role != user.role:
        ensure_not_self(admin, user)
    if data.role == "admin" and user.role != "admin":
        user.role = "admin"
    elif data.role == "user" and user.role == "admin":
        ensure_not_last_admin(db, user)
        user.role = "user"
    add_audit(db, admin, "change_role", "user", user.id, {"role": data.role})
    commit_or_rollback(db)
    db.refresh(user)
    return {"id": user.id, "username": user.username, "email": user.email, "role": user.role, "is_active": user.is_active, "created_at": user.created_at}


@router.patch("/users/{user_id}/status")
def change_status(
    user_id: int,
    data: StatusUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    if not data.is_active and user.is_active:
        ensure_not_self(admin, user)
    if not data.is_active and user.role == "admin":
        ensure_not_last_admin(db, user)
    user.is_active = data.is_active
    add_audit(db, admin, "block" if not data.is_active else "unblock", "user", user.id)
    commit_or_rollback(db)
    db.refresh(user)
    return {"id": user.id, "username": user.username, "email": user.email, "role": user.role, "is_active": user.is_active, "created_at": user.created_at}


@router.delete("/users/{user_id}", status_code=204)
def delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    ensure_not_self(admin, user)
    ensure_not_last_admin(db, user)
    add_audit(db, admin, "delete", "user", user.id)
    db.query(Rating).filter(Rating.user_id == user.id).delete(synchronize_session=False)
    db.query(Favorite).filter(Favorite.user_id == user.id).delete(synchronize_session=False)
    db.delete(user)
    commit_or_rollback(db)
    return None


def serialize_movie(db: Session, movie: Movie) -> dict:
    average = db.query(func.avg(Rating.score)).filter(Rating.movie_id == movie.id).scalar()
    ratings_count = db.query(func.count(Rating.id)).filter(Rating.movie_id == movie.id).scalar() or 0
    favorites_count = db.query(func.count(Favorite.id)).filter(Favorite.movie_id == movie.id).scalar() or 0
    return {
        "id": movie.id,
        "title": movie.title,
        "description": movie.description,
        "release_year": movie.release_year,
        "director": movie.director,
        "poster_url": movie.poster_url,
        "omdb_lookup": movie.omdb_lookup,
        "genres": [{"id": genre.id, "name": genre.name} for genre in movie.genres],
        "average_rating": round(float(average), 2) if average is not None else None,
        "ratings_count": ratings_count,
        "favorites_count": favorites_count,
        "external_rating": float(movie.external_rating) if movie.external_rating is not None else None,
        "external_rating_source": movie.external_rating_source,
        "external_rating_url": movie.external_rating_url,
        "external_rating_votes": movie.external_rating_votes,
        "external_rating_updated_at": movie.external_rating_updated_at,
    }


@router.get("/movies")
def list_movies(
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    search: str | None = None,
    genre: str | None = None,
    year: int | None = Query(default=None, ge=1),
    sort: Literal["id", "title", "release_year"] = "id",
    order: Literal["asc", "desc"] = "asc",
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    query = db.query(Movie).options(selectinload(Movie.genres))
    if search:
        query = query.filter(Movie.title.ilike(f"%{search}%"))
    if genre:
        query = query.filter(Movie.genres.any(Genre.name.ilike(f"%{genre}%")))
    if year:
        query = query.filter(Movie.release_year == year)
    total = query.order_by(None).count()
    sort_column = {"id": Movie.id, "title": Movie.title, "release_year": Movie.release_year}[sort]
    query = query.order_by(sort_column.desc() if order == "desc" else sort_column.asc())
    movies = query.offset((page - 1) * size).limit(size).all()
    return {"items": [serialize_movie(db, movie) for movie in movies], "total": total, "page": page, "size": size}


@router.get("/movies/{movie_id}")
def get_admin_movie(
    movie_id: int,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    movie = db.query(Movie).options(selectinload(Movie.genres)).filter(Movie.id == movie_id).first()
    if not movie:
        raise HTTPException(status_code=404, detail="Фильм не найден")
    return serialize_movie(db, movie)


@router.post("/movies", status_code=201)
def create_admin_movie(
    data: MovieCreate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    genres = db.query(Genre).filter(Genre.id.in_(data.genre_ids)).all() if data.genre_ids else []
    if len(genres) != len(set(data.genre_ids)):
        raise HTTPException(status_code=404, detail="Один или несколько жанров не найдены")
    movie = Movie(
        title=data.title,
        description=data.description,
        release_year=data.release_year,
        director=data.director,
        poster_url=data.poster_url,
        omdb_lookup=data.omdb_lookup,
        genres=genres,
    )
    db.add(movie)
    db.flush()
    add_audit(db, admin, "create", "movie", movie.id)
    commit_or_rollback(db)
    db.refresh(movie)
    movie = db.query(Movie).options(selectinload(Movie.genres)).filter(Movie.id == movie.id).first()
    return serialize_movie(db, movie)


@router.put("/movies/{movie_id}")
def update_admin_movie(
    movie_id: int,
    data: MovieUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    movie = db.query(Movie).options(selectinload(Movie.genres)).filter(Movie.id == movie_id).first()
    if not movie:
        raise HTTPException(status_code=404, detail="Фильм не найден")
    genres = db.query(Genre).filter(Genre.id.in_(data.genre_ids)).all() if data.genre_ids else []
    if len(genres) != len(set(data.genre_ids)):
        raise HTTPException(status_code=404, detail="Один или несколько жанров не найдены")
    movie.title = data.title
    movie.description = data.description
    movie.release_year = data.release_year
    movie.director = data.director
    movie.poster_url = data.poster_url
    if "omdb_lookup" in data.model_fields_set:
        movie.omdb_lookup = data.omdb_lookup
    movie.genres = genres
    add_audit(db, admin, "update", "movie", movie.id)
    commit_or_rollback(db)
    db.refresh(movie)
    return serialize_movie(db, movie)


@router.delete("/movies/{movie_id}", status_code=204)
def delete_admin_movie(
    movie_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    movie = db.query(Movie).filter(Movie.id == movie_id).first()
    if not movie:
        raise HTTPException(status_code=404, detail="Фильм не найден")
    add_audit(db, admin, "delete", "movie", movie.id)
    db.query(Rating).filter(Rating.movie_id == movie_id).delete(synchronize_session=False)
    db.query(Favorite).filter(Favorite.movie_id == movie_id).delete(synchronize_session=False)
    db.delete(movie)
    commit_or_rollback(db)
    return None


@router.get("/genres")
def list_admin_genres(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    rows = (
        db.query(Genre.id, Genre.name, func.count(Movie.id).label("movies_count"))
        .outerjoin(Genre.movies)
        .group_by(Genre.id, Genre.name)
        .order_by(Genre.id)
        .all()
    )
    return [{"id": genre_id, "name": name, "movies_count": count} for genre_id, name, count in rows]


@router.post("/genres", status_code=201)
def create_admin_genre(
    data: GenreCreate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    existing = db.query(Genre).filter(func.lower(Genre.name) == data.name.lower()).first()
    if existing:
        raise HTTPException(status_code=409, detail="Жанр с таким названием уже существует")
    genre = Genre(name=data.name)
    db.add(genre)
    db.flush()
    add_audit(db, admin, "create", "genre", genre.id)
    commit_or_rollback(db)
    db.refresh(genre)
    return {"id": genre.id, "name": genre.name, "movies_count": 0}


@router.put("/genres/{genre_id}")
def update_admin_genre(
    genre_id: int,
    data: GenreCreate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    genre = db.query(Genre).filter(Genre.id == genre_id).first()
    if not genre:
        raise HTTPException(status_code=404, detail="Жанр не найден")
    existing = db.query(Genre).filter(func.lower(Genre.name) == data.name.lower(), Genre.id != genre_id).first()
    if existing:
        raise HTTPException(status_code=409, detail="Жанр с таким названием уже существует")
    genre.name = data.name
    add_audit(db, admin, "update", "genre", genre.id)
    commit_or_rollback(db)
    db.refresh(genre)
    count = db.query(func.count(Movie.id)).join(Genre.movies).filter(Genre.id == genre.id).scalar() or 0
    return {"id": genre.id, "name": genre.name, "movies_count": count}


@router.delete("/genres/{genre_id}", status_code=204)
def delete_admin_genre(
    genre_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    genre = db.query(Genre).filter(Genre.id == genre_id).first()
    if not genre:
        raise HTTPException(status_code=404, detail="Жанр не найден")
    movies_count = db.query(func.count(Movie.id)).join(Genre.movies).filter(Genre.id == genre_id).scalar() or 0
    if movies_count:
        raise HTTPException(
            status_code=409,
            detail=f"Жанр используется в {movies_count} фильмах. Сначала снимите его с фильмов.",
        )
    add_audit(db, admin, "delete", "genre", genre.id)
    db.delete(genre)
    commit_or_rollback(db)
    return None


@router.get("/ratings")
def list_ratings(
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    score: int | None = Query(default=None, ge=1, le=10),
    search: str | None = None,
    sort: Literal["id", "created_at"] = "id",
    order: Literal["asc", "desc"] = "desc",
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    query = (
        db.query(Rating)
        .options(joinedload(Rating.user), joinedload(Rating.movie))
        .join(Rating.user)
        .join(Rating.movie)
    )
    if score is not None:
        query = query.filter(Rating.score == score)
    if search:
        query = query.filter(or_(User.username.ilike(f"%{search}%"), User.email.ilike(f"%{search}%"), Movie.title.ilike(f"%{search}%")))
    total = query.order_by(None).count()
    sort_column = Rating.id if sort == "id" else Rating.created_at
    query = query.order_by(sort_column.desc() if order == "desc" else sort_column.asc())
    ratings = query.offset((page - 1) * size).limit(size).all()
    items = [
        {
            "id": rating.id,
            "score": rating.score,
            "created_at": rating.created_at,
            "user": {"id": rating.user.id, "username": rating.user.username, "email": rating.user.email},
            "movie": {"id": rating.movie.id, "title": rating.movie.title},
        }
        for rating in ratings
    ]
    return {"items": items, "total": total, "page": page, "size": size}


@router.get("/ratings/{rating_id}")
def get_rating(
    rating_id: int,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    rating = db.query(Rating).filter(Rating.id == rating_id).first()
    if not rating:
        raise HTTPException(status_code=404, detail="Оценка не найдена")
    return {
        "id": rating.id,
        "score": rating.score,
        "created_at": rating.created_at,
        "user": {"id": rating.user.id, "username": rating.user.username, "email": rating.user.email},
        "movie": {"id": rating.movie.id, "title": rating.movie.title},
    }


@router.delete("/ratings/{rating_id}", status_code=204)
def delete_rating(
    rating_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    rating = db.query(Rating).filter(Rating.id == rating_id).first()
    if not rating:
        raise HTTPException(status_code=404, detail="Оценка не найдена")
    add_audit(db, admin, "delete", "rating", rating.id)
    db.delete(rating)
    commit_or_rollback(db)
    return None


@router.get("/favorites")
def list_favorites(
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    user_search: str | None = Query(default=None, alias="user"),
    movie_search: str | None = Query(default=None, alias="movie"),
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    query = (
        db.query(Favorite)
        .options(joinedload(Favorite.user), joinedload(Favorite.movie))
        .join(Favorite.user)
        .join(Favorite.movie)
    )
    if user_search:
        query = query.filter(or_(User.username.ilike(f"%{user_search}%"), User.email.ilike(f"%{user_search}%")))
    if movie_search:
        query = query.filter(Movie.title.ilike(f"%{movie_search}%"))
    total = query.order_by(None).count()
    favorites = query.order_by(Favorite.id.desc()).offset((page - 1) * size).limit(size).all()
    items = [
        {
            "id": favorite.id,
            "created_at": favorite.created_at,
            "user": {"id": favorite.user.id, "username": favorite.user.username, "email": favorite.user.email},
            "movie": {"id": favorite.movie.id, "title": favorite.movie.title},
        }
        for favorite in favorites
    ]
    return {"items": items, "total": total, "page": page, "size": size}


@router.get("/favorites/statistics")
def favorite_statistics(
    limit: int = Query(default=10, ge=1, le=100),
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    rows = (
        db.query(Movie.id, Movie.title, func.count(Favorite.id).label("count"))
        .join(Favorite, Favorite.movie_id == Movie.id)
        .group_by(Movie.id, Movie.title)
        .order_by(func.count(Favorite.id).desc(), Movie.id)
        .limit(limit)
        .all()
    )
    return [{"id": movie_id, "title": title, "favorites_count": count} for movie_id, title, count in rows]


@router.get("/analytics/roles")
def analytics_roles(db: Session = Depends(get_db), _admin: User = Depends(require_admin)):
    rows = db.query(User.role, func.count(User.id)).group_by(User.role).order_by(User.role).all()
    return [{"role": role, "count": count} for role, count in rows]


@router.get("/analytics/user-registrations")
def analytics_registrations(
    days: int = Query(default=30, ge=1, le=365),
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    start = datetime.now(timezone.utc) - timedelta(days=days)
    rows = (
        db.query(func.date(User.created_at), func.count(User.id))
        .filter(User.created_at >= start)
        .group_by(func.date(User.created_at))
        .order_by(func.date(User.created_at))
        .all()
    )
    return [{"date": str(day), "count": count} for day, count in rows]


@router.get("/analytics/movies-by-year")
def analytics_movies_by_year(db: Session = Depends(get_db), _admin: User = Depends(require_admin)):
    rows = db.query(Movie.release_year, func.count(Movie.id)).filter(Movie.release_year.is_not(None)).group_by(Movie.release_year).order_by(Movie.release_year).all()
    return [{"year": year, "count": count} for year, count in rows]


@router.get("/analytics/movies-by-genre")
def analytics_movies_by_genre(db: Session = Depends(get_db), _admin: User = Depends(require_admin)):
    rows = db.query(Genre.name, func.count(Movie.id)).join(Genre.movies).group_by(Genre.id, Genre.name).order_by(func.count(Movie.id).desc()).all()
    return [{"genre": name, "count": count} for name, count in rows]


@router.get("/analytics/popular-movies")
def analytics_popular_movies(limit: int = Query(default=10, ge=1, le=100), db: Session = Depends(get_db), _admin: User = Depends(require_admin)):
    rows = db.query(Movie.id, Movie.title, func.count(Rating.id)).join(Rating, Rating.movie_id == Movie.id).group_by(Movie.id, Movie.title).order_by(func.count(Rating.id).desc(), Movie.id).limit(limit).all()
    return [{"id": movie_id, "title": title, "ratings_count": count} for movie_id, title, count in rows]


@router.get("/analytics/rating-distribution")
def analytics_rating_distribution(db: Session = Depends(get_db), _admin: User = Depends(require_admin)):
    rows = db.query(Rating.score, func.count(Rating.id)).group_by(Rating.score).order_by(Rating.score).all()
    return [{"score": score, "count": count} for score, count in rows]


@router.get("/analytics/favorite-movies")
def analytics_favorite_movies(limit: int = Query(default=10, ge=1, le=100), db: Session = Depends(get_db), _admin: User = Depends(require_admin)):
    return favorite_statistics(limit=limit, db=db, _admin=_admin)


@router.get("/audit-logs")
def list_audit_logs(
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    admin_id: int | None = None,
    action: str | None = None,
    entity_type: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    query = db.query(AdminAuditLog)
    if admin_id is not None:
        query = query.filter(AdminAuditLog.admin_id == admin_id)
    if action:
        query = query.filter(AdminAuditLog.action == action)
    if entity_type:
        query = query.filter(AdminAuditLog.entity_type == entity_type)
    if date_from:
        query = query.filter(AdminAuditLog.created_at >= date_from)
    if date_to:
        query = query.filter(AdminAuditLog.created_at <= date_to)
    total = query.order_by(None).count()
    logs = query.order_by(AdminAuditLog.created_at.desc(), AdminAuditLog.id.desc()).offset((page - 1) * size).limit(size).all()
    items = []
    for log in logs:
        items.append({
            "id": log.id,
            "admin_id": log.admin_id,
            "admin": {"id": log.admin.id, "username": log.admin.username, "email": log.admin.email} if log.admin else None,
            "action": log.action,
            "entity_type": log.entity_type,
            "entity_id": log.entity_id,
            "details": log.details,
            "created_at": log.created_at,
        })
    return {"items": items, "total": total, "page": page, "size": size}


@router.get("/rating-sync/status")
def rating_sync_status(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    latest = db.query(RatingSyncRun).order_by(RatingSyncRun.started_at.desc(), RatingSyncRun.id.desc()).first()
    running = not _rating_sync_lock.acquire(blocking=False)
    if running:
        pass
    else:
        _rating_sync_lock.release()
    if latest is None:
        return {
            "running": running,
            "latest": None,
        }
    return {
        "running": running,
        "latest": {
            "id": latest.id,
            "checked": latest.checked,
            "updated": latest.updated,
            "not_found": latest.not_found,
            "errors": latest.errors,
            "status": latest.status,
            "started_at": latest.started_at,
            "finished_at": latest.finished_at,
        },
    }


@router.post("/ratings/sync")
def sync_external_ratings(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Update external ratings for all movies; failures for individual titles do not stop the batch."""
    if not _rating_sync_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Массовое обновление оценок уже выполняется")
    sync_run = RatingSyncRun(admin_id=admin.id, status="running")
    db.add(sync_run)
    db.commit()
    db.refresh(sync_run)
    try:
        movies = db.query(Movie).order_by(Movie.id).all()
        results = {"checked": 0, "updated": 0, "not_found": 0, "errors": []}
        for movie in movies:
            results["checked"] += 1
            try:
                external = fetch_external_rating(movie.title, movie.release_year, movie.omdb_lookup)
                if external is None:
                    results["not_found"] += 1
                    continue
                if external.get("rating") is not None:
                    movie.external_rating = external["rating"]
                    movie.external_rating_source = external["source"]
                    movie.external_rating_url = external["url"]
                    movie.external_rating_votes = external.get("votes")
                movie.external_rating_updated_at = external["updated_at"]
                if external.get("poster_url"):
                    movie.poster_url = external["poster_url"]
                results["updated"] += 1
            except RatingProviderError as exc:
                results["errors"].append({"movie_id": movie.id, "title": movie.title, "error": str(exc)})
                if not exc.fatal:
                    continue
                break
            except Exception:
                results["errors"].append({"movie_id": movie.id, "title": movie.title, "error": "Ошибка обработки оценки"})
        sync_run.checked = results["checked"]
        sync_run.updated = results["updated"]
        sync_run.not_found = results["not_found"]
        sync_run.errors = len(results["errors"])
        sync_run.status = "completed"
        sync_run.finished_at = datetime.now(timezone.utc)
        add_audit(db, admin, "sync_external_ratings", "movie", None, results)
        commit_or_rollback(db)
        return results
    except Exception:
        sync_run.status = "failed"
        sync_run.finished_at = datetime.now(timezone.utc)
        db.commit()
        raise
    finally:
        _rating_sync_lock.release()


@router.post("/movies/{movie_id}/sync-rating")
def sync_one_external_rating(
    movie_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    movie = db.query(Movie).filter(Movie.id == movie_id).first()
    if movie is None:
        raise HTTPException(status_code=404, detail="Фильм не найден")
    try:
        external = fetch_external_rating(movie.title, movie.release_year, movie.omdb_lookup)
    except RatingProviderError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    if external is None:
        year = f" ({movie.release_year})" if movie.release_year else ""
        raise HTTPException(
            status_code=404,
            detail=(
                f"OMDb не нашёл точное совпадение для «{movie.title}»{year}. "
                "Оценка и постер не изменены. Проверьте оригинальное название и год фильма."
            ),
        )
    if external.get("rating") is not None:
        movie.external_rating = external["rating"]
        movie.external_rating_source = external["source"]
        movie.external_rating_url = external["url"]
        movie.external_rating_votes = external.get("votes")
    movie.external_rating_updated_at = external["updated_at"]
    if external.get("poster_url"):
        movie.poster_url = external["poster_url"]
    add_audit(db, admin, "sync_external_rating", "movie", movie.id, {"source": external["source"], "rating": external["rating"]})
    commit_or_rollback(db)
    return serialize_movie(db, movie)

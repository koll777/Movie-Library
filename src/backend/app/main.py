import logging
import os
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, Depends, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, or_, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.database import engine, get_db
from app.models import User, Movie, Genre, Rating, Favorite, AdminAuditLog
from app.schemas import (
    UserCreate,
    UserResponse,
    UserLogin,
    PasswordChange,
    PasswordChangeResponse,
    TokenResponse,
    MovieCreate,
    MovieUpdate,
    MovieResponse,
    GenreCreate,
    GenreResponse,
    RatingCreate,
    RatingResponse,
    FavoriteCreate,
    UserProfileUpdate,
)
from app.security import (
    hash_password,
    verify_password,
    create_access_token,
    get_current_user,
    require_admin,
)
from app.admin_router import router as admin_router


logger = logging.getLogger(__name__)


openapi_tags = [
    {"name": "Authentication", "description": "Регистрация и вход пользователей."},
    {"name": "Users", "description": "Профиль и настройки текущего пользователя."},
    {"name": "Movies", "description": "Каталог фильмов, поиск и фильтрация."},
    {"name": "Genres", "description": "Каталог жанров."},
    {"name": "Favorites", "description": "Избранные фильмы текущего пользователя."},
    {"name": "Ratings", "description": "Оценки текущего пользователя."},
    {"name": "System", "description": "Состояние приложения и базы данных."},
    {"name": "Admin", "description": "Административное управление и аналитика."},
]

@asynccontextmanager
async def lifespan(_app: FastAPI):
    startup_seed_catalog()
    yield


app = FastAPI(title="Кинотека", openapi_tags=openapi_tags, lifespan=lifespan)
app.include_router(admin_router)


def add_admin_audit(
    db: Session,
    admin: User,
    action: str,
    entity_type: str,
    entity_id: int,
) -> None:
    db.add(AdminAuditLog(
        admin_id=admin.id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
    ))


def is_configured_admin(email: str) -> bool:
    configured_email = os.getenv("ADMIN_EMAIL", "").strip()
    return bool(configured_email and configured_email.lower() == email.lower())


def serialize_movies_with_rating_stats(db: Session, movies: list[Movie]) -> list[dict]:
    if not movies:
        return []
    movie_ids = [movie.id for movie in movies]
    stats = {
        movie_id: (float(average), count)
        for movie_id, average, count in db.query(
            Rating.movie_id,
            func.avg(Rating.score),
            func.count(Rating.id),
        )
        .filter(Rating.movie_id.in_(movie_ids))
        .group_by(Rating.movie_id)
        .all()
    }
    results = []
    for movie in movies:
        data = MovieResponse.model_validate(movie).model_dump()
        average, count = stats.get(movie.id, (None, 0))
        data["average_rating"] = round(average, 1) if average is not None else None
        data["ratings_count"] = count
        results.append(data)
    return results


def startup_seed_catalog():
    try:
        from app.seed import seed_data
        seed_data()
    except Exception:
        logger.exception("Не удалось выполнить предзаполнение каталога")
    try:
        admin_email = os.getenv("ADMIN_EMAIL")
        if admin_email:
            from app.database import SessionLocal
            db = SessionLocal()
            try:
                user = db.query(User).filter(
                    func.lower(User.email) == admin_email.strip().lower()
                ).first()
                if user and user.role != "admin":
                    user.role = "admin"
                    db.commit()
            finally:
                db.close()
    except Exception:
        logger.exception("Не удалось назначить администратора из ADMIN_EMAIL")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5500",
        "http://localhost:5500",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/", tags=["System"])
def home():
    return {
        "message": "Кинотека работает!"
    }

@app.get("/movies", response_model=list[MovieResponse], tags=["Movies"])
def get_movies(
    search: str | None = None,
    genre: str | None = None,
    year: int | None = Query(default=None, gt=0),
    limit: int = Query(default=10, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    query = db.query(Movie).options(selectinload(Movie.genres))

    if search is not None:
        query = query.filter(Movie.title.ilike(f"%{search}%"))

    if genre is not None:
        query = query.filter(Movie.genres.any(Genre.name == genre))

    if year is not None:
        query = query.filter(Movie.release_year == year)

    movies = query.order_by(Movie.id).offset(offset).limit(limit).all()

    return serialize_movies_with_rating_stats(db, movies)


@app.get("/catalog", tags=["Movies"])
def get_catalog(
    search: str | None = Query(default=None, max_length=255),
    genre: str | None = Query(default=None, max_length=100),
    year: int | None = Query(default=None, gt=0),
    min_rating: float | None = Query(default=None, ge=1, le=10),
    sort: Literal["popular", "recent", "rating", "newest", "title"] = "recent",
    limit: int = Query(default=12, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    rating_stats = (
        db.query(
            Rating.movie_id.label("movie_id"),
            func.avg(Rating.score).label("average_rating"),
            func.count(Rating.id).label("ratings_count"),
        )
        .group_by(Rating.movie_id)
        .subquery()
    )
    query = (
        db.query(Movie)
        .outerjoin(rating_stats, rating_stats.c.movie_id == Movie.id)
        .options(selectinload(Movie.genres))
    )

    if search:
        query = query.filter(Movie.title.ilike(f"%{search.strip()}%"))
    if genre:
        query = query.filter(Movie.genres.any(Genre.name == genre))
    if year is not None:
        query = query.filter(Movie.release_year == year)
    if min_rating is not None:
        query = query.filter(rating_stats.c.average_rating >= min_rating)

    total = query.order_by(None).count()
    if sort == "popular":
        query = query.order_by(func.coalesce(rating_stats.c.ratings_count, 0).desc(), Movie.id.desc())
    elif sort == "rating":
        query = query.order_by(func.coalesce(rating_stats.c.average_rating, 0).desc(), Movie.id.desc())
    elif sort == "newest":
        query = query.order_by(Movie.release_year.desc().nullslast(), Movie.id.desc())
    elif sort == "title":
        query = query.order_by(func.lower(Movie.title), Movie.id)
    else:
        query = query.order_by(Movie.id.desc())

    movies = query.offset(offset).limit(limit).all()
    return {
        "items": serialize_movies_with_rating_stats(db, movies),
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@app.get("/movies/{movie_id}", response_model=MovieResponse, tags=["Movies"])
def get_movie(movie_id: int, db: Session = Depends(get_db)):
    movie = db.query(Movie).options(
        selectinload(Movie.genres)
    ).filter(Movie.id == movie_id).first()

    if movie is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Фильм не найден"
        )

    return serialize_movies_with_rating_stats(db, [movie])[0]


@app.get("/movies/{movie_id}/similar", response_model=list[MovieResponse], tags=["Movies"])
def get_similar_movies(movie_id: int, db: Session = Depends(get_db)):
    movie = db.query(Movie).options(selectinload(Movie.genres)).filter(Movie.id == movie_id).first()
    if movie is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Фильм не найден")
    genre_ids = [genre.id for genre in movie.genres]
    if not genre_ids:
        return []
    movies = (
        db.query(Movie)
        .join(Movie.genres)
        .options(selectinload(Movie.genres))
        .filter(Movie.id != movie_id, Genre.id.in_(genre_ids))
        .distinct(Movie.id)
        .order_by(Movie.id.desc())
        .limit(8)
        .all()
    )
    return serialize_movies_with_rating_stats(db, movies)


@app.post(
    "/movies",
    response_model=MovieResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Movies"],
)
def create_movie(
    movie_data: MovieCreate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    genres = []
    if movie_data.genre_ids:
        genres = db.query(Genre).filter(
            Genre.id.in_(movie_data.genre_ids)
        ).all()

        if len(genres) != len(movie_data.genre_ids):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Один или несколько жанров не найдены"
            )

    new_movie = Movie(
        title=movie_data.title,
        description=movie_data.description,
        release_year=movie_data.release_year,
        director=movie_data.director,
        poster_url=movie_data.poster_url,
        omdb_lookup=movie_data.omdb_lookup,
        genres=genres,
    )

    db.add(new_movie)
    db.flush()
    add_admin_audit(db, admin, "create", "movie", new_movie.id)
    db.commit()
    db.refresh(new_movie)

    return new_movie


@app.put("/movies/{movie_id}", response_model=MovieResponse, tags=["Movies"])
def update_movie(
    movie_id: int,
    movie_data: MovieUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    movie = db.query(Movie).options(
        selectinload(Movie.genres)
    ).filter(Movie.id == movie_id).first()

    if movie is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Фильм не найден"
        )

    genres = []
    if movie_data.genre_ids:
        genres = db.query(Genre).filter(
            Genre.id.in_(movie_data.genre_ids)
        ).all()

        if len(genres) != len(movie_data.genre_ids):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Один или несколько жанров не найдены"
            )

    movie.title = movie_data.title
    movie.description = movie_data.description
    movie.release_year = movie_data.release_year
    movie.director = movie_data.director
    movie.poster_url = movie_data.poster_url
    if "omdb_lookup" in movie_data.model_fields_set:
        movie.omdb_lookup = movie_data.omdb_lookup
    movie.genres = genres
    add_admin_audit(db, admin, "update", "movie", movie.id)
    db.commit()
    db.refresh(movie)

    return movie


@app.delete(
    "/movies/{movie_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Movies"],
)
def delete_movie(
    movie_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
) -> None:
    movie = db.query(Movie).filter(Movie.id == movie_id).first()

    if movie is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Фильм не найден"
        )

    add_admin_audit(db, admin, "delete", "movie", movie.id)
    db.query(Rating).filter(Rating.movie_id == movie_id).delete(synchronize_session=False)
    db.query(Favorite).filter(Favorite.movie_id == movie_id).delete(synchronize_session=False)
    db.delete(movie)
    db.commit()


@app.get("/genres", response_model=list[GenreResponse], tags=["Genres"])
def get_genres(db: Session = Depends(get_db)):
    genres = db.query(Genre).order_by(Genre.id).all()
    return genres


@app.get("/genres/{genre_id}", response_model=GenreResponse, tags=["Genres"])
def get_genre(genre_id: int, db: Session = Depends(get_db)):
    genre = db.query(Genre).filter(Genre.id == genre_id).first()

    if genre is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Жанр не найден"
        )

    return genre


@app.post(
    "/genres",
    response_model=GenreResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Genres"],
)
def create_genre(
    genre_data: GenreCreate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    existing_genre = db.query(Genre).filter(
        Genre.name == genre_data.name
    ).first()

    if existing_genre is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Жанр с таким названием уже существует"
        )

    new_genre = Genre(name=genre_data.name)
    db.add(new_genre)
    db.flush()
    add_admin_audit(db, admin, "create", "genre", new_genre.id)
    db.commit()
    db.refresh(new_genre)

    return new_genre


@app.delete(
    "/genres/{genre_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Genres"],
)
def delete_genre(
    genre_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
) -> None:
    genre = db.query(Genre).options(
        selectinload(Genre.movies)
    ).filter(Genre.id == genre_id).first()

    if genre is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Жанр не найден"
        )
    movies_count = (
        db.query(func.count(Movie.id))
        .join(Genre.movies)
        .filter(Genre.id == genre_id)
        .scalar()
        or 0
    )
    if movies_count:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Жанр используется фильмами. Сначала снимите его с фильмов.",
        )
    add_admin_audit(db, admin, "delete", "genre", genre.id)
    db.delete(genre)
    db.commit()


@app.get("/db-check", tags=["System"])
def db_check():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))

        return {
            "message": "PostgreSQL подключен успешно!"
        }

    except SQLAlchemyError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="База данных временно недоступна"
        )


@app.post(
    "/users/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Authentication"],
)
def register_user(
    user_data: UserCreate,
    db: Session = Depends(get_db)
):
    existing_user = db.query(User).filter(
        or_(
            func.lower(User.email) == user_data.email.lower(),
            func.lower(User.username) == user_data.username.lower(),
        )
    ).first()

    if existing_user:
        raise HTTPException(
            status_code=400,
            detail="Пользователь с таким email или именем уже существует"
        )

    new_user = User(
        username=user_data.username,
        email=user_data.email,
        password_hash=hash_password(user_data.password),
        role="admin" if is_configured_admin(user_data.email) else "user",
        is_active=True,
    )

    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    return new_user


@app.post("/users/login", response_model=TokenResponse, tags=["Authentication"])
def login_user(
    login_data: UserLogin,
    db: Session = Depends(get_db)
):
    user = db.query(User).filter(
        func.lower(User.email) == login_data.email.lower()
    ).first()

    if user is None or not verify_password(
        login_data.password,
        user.password_hash
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверный email или пароль",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Пользователь заблокирован",
        )
    if user.role != "admin" and is_configured_admin(user.email):
        user.role = "admin"
        db.commit()
        db.refresh(user)

    return TokenResponse(access_token=create_access_token(user.id))


@app.put(
    "/users/me/password",
    response_model=PasswordChangeResponse,
    tags=["Users"],
)
def change_password(
    password_data: PasswordChange,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(
        password_data.current_password,
        current_user.password_hash,
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Неверный текущий пароль",
        )

    if verify_password(
        password_data.new_password,
        current_user.password_hash,
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Новый пароль должен отличаться от текущего",
        )

    current_user.password_hash = hash_password(password_data.new_password)
    db.commit()

    return PasswordChangeResponse(message="Пароль успешно изменён")


@app.get("/users/me", response_model=UserResponse, tags=["Users"])
def get_current_user_profile(
    current_user: User = Depends(get_current_user)
):
    return current_user


@app.patch("/users/me", response_model=UserResponse, tags=["Users"])
def update_current_user_profile(
    profile_data: UserProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    existing_username = db.query(User).filter(
        func.lower(User.username) == profile_data.username.lower(),
        User.id != current_user.id,
    ).first()
    if existing_username:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Имя пользователя уже занято")
    existing_email = db.query(User).filter(
        func.lower(User.email) == str(profile_data.email).lower(),
        User.id != current_user.id,
    ).first()
    if existing_email:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email уже занят")
    current_user.username = profile_data.username
    current_user.email = str(profile_data.email)
    db.commit()
    db.refresh(current_user)
    return current_user


@app.get("/users/me/stats", tags=["Users"])
def get_current_user_stats(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    average = db.query(func.avg(Rating.score)).filter(Rating.user_id == current_user.id).scalar()
    ratings_count = db.query(func.count(Rating.id)).filter(Rating.user_id == current_user.id).scalar() or 0
    favorites_count = db.query(func.count(Favorite.id)).filter(Favorite.user_id == current_user.id).scalar() or 0
    latest_rating = (
        db.query(Rating)
        .options(joinedload(Rating.movie))
        .filter(Rating.user_id == current_user.id)
        .order_by(Rating.created_at.desc(), Rating.id.desc())
        .first()
    )
    return {
        "ratings_count": ratings_count,
        "favorites_count": favorites_count,
        "average_rating": round(float(average), 1) if average is not None else None,
        "latest_rating": (
            {
                "id": latest_rating.id,
                "score": latest_rating.score,
                "movie_id": latest_rating.movie_id,
                "movie_title": latest_rating.movie.title,
                "created_at": latest_rating.created_at,
            }
            if latest_rating
            else None
        ),
    }

@app.get("/ratings", response_model=list[RatingResponse], tags=["Ratings"])
def get_ratings(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    return db.query(Rating).filter(
        Rating.user_id == current_user.id
    ).order_by(Rating.id).all()


@app.post(
    "/ratings",
    response_model=RatingResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Ratings"],
)
def create_rating(
    rating_data: RatingCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    movie = db.query(Movie).filter(
        Movie.id == rating_data.movie_id
    ).first()

    if movie is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Фильм не найден"
        )

    existing_rating = db.query(Rating).filter(
        Rating.user_id == current_user.id,
        Rating.movie_id == rating_data.movie_id
    ).first()

    if existing_rating:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Вы уже оценили этот фильм"
        )

    new_rating = Rating(
        user_id=current_user.id,
        movie_id=rating_data.movie_id,
        score=rating_data.score
    )

    db.add(new_rating)
    db.commit()
    db.refresh(new_rating)

    return new_rating


@app.put("/ratings/{rating_id}", response_model=RatingResponse, tags=["Ratings"])
def update_rating(
    rating_id: int,
    rating_data: RatingCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    rating = db.query(Rating).filter(
        Rating.id == rating_id,
        Rating.user_id == current_user.id
    ).first()

    if rating is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Оценка не найдена"
        )

    rating.score = rating_data.score

    db.commit()
    db.refresh(rating)

    return rating


@app.delete(
    "/ratings/{rating_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Ratings"],
)
def delete_rating(
    rating_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    rating = db.query(Rating).filter(
        Rating.id == rating_id,
        Rating.user_id == current_user.id
    ).first()

    if rating is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Оценка не найдена"
        )

    db.delete(rating)
    db.commit()
    
@app.get("/favorites", response_model=list[MovieResponse], tags=["Favorites"])
def get_favorites(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    movies = (
        db.query(Movie)
        .join(Favorite, Favorite.movie_id == Movie.id)
        .options(selectinload(Movie.genres))
        .filter(Favorite.user_id == current_user.id)
        .order_by(Favorite.id)
        .all()
    )
    return serialize_movies_with_rating_stats(db, movies)


@app.post(
    "/favorites",
    response_model=MovieResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Favorites"],
)
def add_favorite(
    favorite_data: FavoriteCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    movie = db.query(Movie).filter(
        Movie.id == favorite_data.movie_id
    ).first()

    if movie is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Фильм не найден"
        )

    existing_favorite = db.query(Favorite).filter(
        Favorite.user_id == current_user.id,
        Favorite.movie_id == favorite_data.movie_id
    ).first()

    if existing_favorite:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Фильм уже добавлен в избранное"
        )

    new_favorite = Favorite(
        user_id=current_user.id,
        movie_id=favorite_data.movie_id
    )

    db.add(new_favorite)
    db.commit()

    movie = db.query(Movie).options(
        selectinload(Movie.genres)
    ).filter(
        Movie.id == favorite_data.movie_id
    ).first()
    return serialize_movies_with_rating_stats(db, [movie])[0]


@app.delete(
    "/favorites/{movie_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Favorites"],
)
def delete_favorite(
    movie_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    favorite = db.query(Favorite).filter(
        Favorite.user_id == current_user.id,
        Favorite.movie_id == movie_id
    ).first()

    if favorite is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Фильм не найден в избранном"
        )

    db.delete(favorite)
    db.commit()
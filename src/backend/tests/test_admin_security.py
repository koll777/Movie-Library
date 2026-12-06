import os

os.environ.setdefault("DB_HOST", "localhost")
os.environ.setdefault("DB_PORT", "5433")
os.environ.setdefault("DB_NAME", "kinoteka")
os.environ.setdefault("DB_USER", "postgres")
os.environ.setdefault("POSTGRES_PASSWORD", "test-password")
os.environ.setdefault("JWT_SECRET_KEY", "test-jwt-secret")

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.admin_schemas import AdminUserUpdate, RoleUpdate
from app.admin_router import (
    _rating_sync_lock,
    ensure_not_last_admin,
    ensure_not_self,
    sync_external_ratings,
)
from app.schemas import MovieCreate, UserCreate, UserLogin, UserProfileUpdate
from app.security import require_admin
from app.main import login_user, register_user


def test_require_admin_rejects_regular_user():
    user = SimpleNamespace(role="user")
    with pytest.raises(HTTPException) as error:
        require_admin(user)
    assert error.value.status_code == 403


def test_require_admin_accepts_admin():
    user = SimpleNamespace(role="admin")
    assert require_admin(user) is user


def test_admin_cannot_disable_or_delete_own_account():
    admin = SimpleNamespace(id=7)
    with pytest.raises(HTTPException) as error:
        ensure_not_self(admin, SimpleNamespace(id=7))
    assert error.value.status_code == 409

    ensure_not_self(admin, SimpleNamespace(id=8))


def test_profile_update_normalizes_name_and_email():
    profile = UserProfileUpdate(
        username="  Movie Fan  ",
        email="MOVIEFAN@EXAMPLE.COM",
    )
    assert profile.username == "Movie Fan"
    assert str(profile.email) == "moviefan@example.com"


def test_last_admin_cannot_be_demoted_or_blocked():
    class LockedAdminQuery:
        def filter(self, *_conditions):
            return self

        def order_by(self, *_columns):
            return self

        def with_for_update(self):
            return self

        def all(self):
            return [(1,)]

    class FakeDatabase:
        def query(self, *_columns):
            return LockedAdminQuery()

    with pytest.raises(HTTPException) as error:
        ensure_not_last_admin(FakeDatabase(), SimpleNamespace(role="admin"))
    assert error.value.status_code == 409


def test_bulk_rating_sync_rejects_a_concurrent_run():
    _rating_sync_lock.acquire()
    try:
        with pytest.raises(HTTPException) as error:
            sync_external_ratings(db=None, admin=None)
        assert error.value.status_code == 409
    finally:
        _rating_sync_lock.release()


def test_registration_schema_cannot_set_role():
    data = UserCreate(
        username="test_user",
        email="test@example.com",
        password="password123",
        role="admin",
    )
    assert not hasattr(data, "role")


def test_role_schema_accepts_only_supported_roles():
    assert RoleUpdate(role="user").role == "user"
    assert RoleUpdate(role="admin").role == "admin"
    with pytest.raises(ValueError):
        RoleUpdate(role="owner")


def test_user_and_movie_names_are_trimmed_and_cannot_be_blank():
    user = UserCreate(
        username="  Movie Fan  ",
        email="TEST@EXAMPLE.COM",
        password="password123",
    )
    assert user.username == "Movie Fan"
    assert user.email == "test@example.com"
    assert MovieCreate(title="  The Matrix  ").title == "The Matrix"

    with pytest.raises(ValueError):
        UserCreate(username="   ", email="test@example.com", password="password123")
    with pytest.raises(ValueError):
        MovieCreate(title="   ")


def test_admin_user_updates_normalize_names_and_email():
    data = AdminUserUpdate(username="  Movie Fan  ", email="ADMIN@EXAMPLE.COM")
    assert data.username == "Movie Fan"
    assert data.email == "admin@example.com"

    with pytest.raises(ValueError):
        AdminUserUpdate(username="   ")


class EmptyQuery:
    def __init__(self, user=None):
        self.user = user

    def filter(self, *_conditions):
        return self

    def first(self):
        return self.user


class FakeDatabase:
    def __init__(self, user=None):
        self.user = user
        self.commits = 0

    def query(self, *_models):
        return EmptyQuery(self.user)

    def add(self, user):
        self.added_user = user

    def commit(self):
        self.commits += 1

    def refresh(self, _user):
        pass


def test_registration_grants_admin_to_configured_email(monkeypatch):
    monkeypatch.setenv("ADMIN_EMAIL", "admin@example.com")
    monkeypatch.setattr("app.main.hash_password", lambda _password: "hashed")
    db = FakeDatabase()

    register_user(
        UserCreate(
            username="admin",
            email="ADMIN@EXAMPLE.COM",
            password="password123",
        ),
        db,
    )

    assert db.added_user.role == "admin"


def test_registration_keeps_other_users_as_regular_users(monkeypatch):
    monkeypatch.setenv("ADMIN_EMAIL", "admin@example.com")
    monkeypatch.setattr("app.main.hash_password", lambda _password: "hashed")
    db = FakeDatabase()

    register_user(
        UserCreate(
            username="regular",
            email="user@example.com",
            password="password123",
        ),
        db,
    )

    assert db.added_user.role == "user"


def test_login_promotes_existing_configured_account(monkeypatch):
    user = SimpleNamespace(
        id=1,
        email="admin@example.com",
        password_hash="hashed",
        role="user",
        is_active=True,
    )
    db = FakeDatabase(user)
    monkeypatch.setenv("ADMIN_EMAIL", "ADMIN@example.com")
    monkeypatch.setattr("app.main.verify_password", lambda _password, _hashed: True)
    monkeypatch.setattr("app.main.create_access_token", lambda _user_id: "token")

    result = login_user(UserLogin(email=user.email, password="password123"), db)

    assert result.access_token == "token"
    assert user.role == "admin"
    assert db.commits == 1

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
from app.schemas import MovieCreate, UserCreate
from app.security import require_admin


def test_require_admin_rejects_regular_user():
    user = SimpleNamespace(role="user")
    with pytest.raises(HTTPException) as error:
        require_admin(user)
    assert error.value.status_code == 403


def test_require_admin_accepts_admin():
    user = SimpleNamespace(role="admin")
    assert require_admin(user) is user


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

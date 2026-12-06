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

from app.admin_schemas import RoleUpdate
from app.schemas import UserCreate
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

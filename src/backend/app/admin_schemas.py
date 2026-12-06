from datetime import datetime
from typing import Any

from pydantic import BaseModel, EmailStr, Field, field_validator


class AdminUserUpdate(BaseModel):
    username: str | None = Field(default=None, min_length=3, max_length=50)
    email: EmailStr | None = Field(default=None, max_length=100)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: EmailStr | None) -> EmailStr | None:
        return value.lower() if value is not None else None

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Имя пользователя не должно быть пустым")
        return value


class RoleUpdate(BaseModel):
    role: str

    @field_validator("role")
    @classmethod
    def validate_role(cls, value: str) -> str:
        if value not in {"user", "admin"}:
            raise ValueError("Допустимые роли: user или admin")
        return value


class StatusUpdate(BaseModel):
    is_active: bool


class AuditLogResponse(BaseModel):
    id: int
    admin_id: int | None
    admin: dict[str, Any] | None = None
    action: str
    entity_type: str
    entity_id: int | None
    details: str | None
    created_at: datetime

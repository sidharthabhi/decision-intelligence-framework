import re
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.schemas.common import Name


class UserCreate(BaseModel):
    full_name: Name
    email: EmailStr
    password: str

    @field_validator("password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        errors = []
        if len(v) < 8:
            errors.append("at least 8 characters")
        if not re.search(r"[A-Z]", v):
            errors.append("one uppercase letter")
        if not re.search(r"[0-9]", v):
            errors.append("one number")
        if not re.search(r'[!@#$%^&*(),.?":{}|<>]', v):
            errors.append("one special character")
        if len(v.encode("utf-8")) > 72:
            errors.append("at most 72 bytes")
        if errors:
            raise ValueError("Password must contain: " + ", ".join(errors))
        return v


class UserLogin(BaseModel):
    email: EmailStr
    password: str = Field(max_length=256)


class UserResponse(BaseModel):
    id:         int
    full_name:  str
    email:      str
    is_active:  bool
    role:       str
    created_at: datetime

    model_config = {"from_attributes": True}


class Token(BaseModel):
    access_token:  str
    refresh_token: str
    token_type:    str = "bearer"


class TokenRefresh(BaseModel):
    refresh_token: str = Field(max_length=2000)


class UserUpdate(BaseModel):
    full_name: Optional[Name] = None

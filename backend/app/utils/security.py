"""Password hashing (bcrypt) and JWT handling (PyJWT).

Replaces passlib + python-jose, which are unmaintained. Hashes created by
the old passlib setup are standard bcrypt ($2b$) hashes, so existing users
can still log in.
"""
from datetime import UTC, datetime, timedelta
from typing import Optional
from uuid import uuid4

import bcrypt
import jwt

from app.config import settings

BCRYPT_MAX_BYTES = 72


# ── password ──────────────────────────────────────────────────────────────────

def get_password_hash(password: str) -> str:
    pw = password.encode("utf-8")
    if len(pw) > BCRYPT_MAX_BYTES:
        raise ValueError("Password is too long (max 72 bytes)")
    return bcrypt.hashpw(pw, bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    pw = plain.encode("utf-8")
    if len(pw) > BCRYPT_MAX_BYTES:
        return False
    try:
        return bcrypt.checkpw(pw, hashed.encode("utf-8"))
    except ValueError:
        return False


# Checked when the email is unknown, so that a login takes equally long either
# way and the response time doesn't reveal who has an account.
DUMMY_HASH = get_password_hash(uuid4().hex)


# ── tokens ────────────────────────────────────────────────────────────────────

def _create_token(data: dict, expires: timedelta, token_type: str) -> str:
    now = datetime.now(UTC)
    payload = {**data, "iat": now, "exp": now + expires, "type": token_type}
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_token_pair(user_id: int, sid: Optional[str] = None) -> dict:
    """Access + refresh token of one login. Both carry the same session id, so
    logging out ends both."""
    data = {"sub": str(user_id), "sid": sid or uuid4().hex}
    return {
        "access_token":  create_access_token(data),
        "refresh_token": create_refresh_token(data),
    }


def create_access_token(data: dict) -> str:
    return _create_token(
        data, timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES), "access"
    )


def create_refresh_token(data: dict) -> str:
    return _create_token(
        data, timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS), "refresh"
    )


def decode_token(token: str) -> Optional[dict]:
    try:
        return jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
            options={"require": ["exp", "sub", "sid", "type"]},
        )
    except jwt.PyJWTError:
        return None

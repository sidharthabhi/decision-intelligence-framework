from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.session import RevokedSession
from app.models.user import User
from app.schemas.user import Token, TokenRefresh, UserCreate, UserLogin, UserResponse, UserUpdate
from app.utils.dependencies import get_current_user, security
from app.utils.ratelimit import failed_login, login_limit, signup_limit
from app.utils.security import (
    DUMMY_HASH,
    create_token_pair,
    decode_token,
    get_password_hash,
    verify_password,
)

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])


@router.post(
    "/signup",
    response_model=Token,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(signup_limit.by_ip)],
)
def signup(data: UserCreate, db: Session = Depends(get_db)):
    email = data.email.lower()
    # check duplicate email (case-insensitive)
    if db.query(User).filter(func.lower(User.email) == email).first():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered",
        )

    user = User(
        full_name=data.full_name,
        email=email,
        hashed_password=get_password_hash(data.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    return Token(**create_token_pair(user.id))


@router.post("/login", response_model=Token, dependencies=[Depends(login_limit.by_ip)])
def login(data: UserLogin, db: Session = Depends(get_db)):
    email = data.email.lower()
    failed_login.check(email)
    user = db.query(User).filter(func.lower(User.email) == email).first()

    password_ok = verify_password(data.password, user.hashed_password if user else DUMMY_HASH)
    if not user or not password_ok:
        failed_login.hit(email)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated",
        )

    return Token(**create_token_pair(user.id))


@router.post("/refresh", response_model=Token)
def refresh(body: TokenRefresh, db: Session = Depends(get_db)):
    payload = decode_token(body.refresh_token)

    if not payload or payload.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token",
        )

    user_id = payload.get("sub")
    user = db.get(User, int(user_id)) if user_id and str(user_id).isdigit() else None
    if not user or not user.is_active or db.get(RevokedSession, payload["sid"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has ended. Please log in again.",
        )
    return Token(**create_token_pair(user.id, sid=payload["sid"]))


@router.post("/logout")
def logout(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db),
):
    """End this login: its access and refresh tokens stop working."""
    payload = decode_token(credentials.credentials)
    if payload:
        now = datetime.now(UTC)
        db.query(RevokedSession).filter(RevokedSession.expires_at < now).delete(synchronize_session=False)
        # no token of this session can outlive the longer of the two lifetimes
        lifetime = max(
            timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
            timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        )
        db.merge(RevokedSession(sid=payload["sid"], expires_at=now + lifetime))
        db.commit()
    return {"message": "Logged out successfully."}


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)):
    return current_user


@router.put("/me", response_model=UserResponse)
def update_me(
    data: UserUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if data.full_name:
        current_user.full_name = data.full_name
    db.commit()
    db.refresh(current_user)
    return current_user

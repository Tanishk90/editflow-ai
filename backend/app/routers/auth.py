from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import Project, User
from app.schemas import (
    AuthResponse,
    LoginRequest,
    RetentionUpdateRequest,
    SignUpRequest,
    UserOut,
)
from app.security import create_access_token, get_current_user, hash_password, verify_password
from app.services.billing import ensure_user_subscription, get_subscription_summary


router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/signup", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def signup(payload: SignUpRequest, db: Session = Depends(get_db)):
    email = payload.email.lower().strip()
    existing = db.scalar(select(User).where(User.email == email))
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists")

    role = "admin" if email == settings.ADMIN_EMAIL.lower().strip() else "user"
    user = User(
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role=role,
        retention_days=settings.DEFAULT_RETENTION_DAYS,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    ensure_user_subscription(db, user)
    token = create_access_token(user.id, user.role)
    return AuthResponse(access_token=token, user=UserOut.model_validate(user))


@router.post("/login", response_model=AuthResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    email = payload.email.lower().strip()
    user = db.scalar(select(User).where(User.email == email))
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled")

    ensure_user_subscription(db, user)
    token = create_access_token(user.id, user.role)
    return AuthResponse(access_token=token, user=UserOut.model_validate(user))


@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {
        "user": UserOut.model_validate(user),
        "subscription": get_subscription_summary(db, user),
    }


@router.patch("/retention", response_model=UserOut)
def update_retention(
    payload: RetentionUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user.retention_days = payload.retention_days
    projects = db.scalars(
        select(Project).where(Project.user_id == user.id, Project.deleted_at.is_(None))
    ).all()
    for proj in projects:
        proj.expires_at = proj.created_at + timedelta(days=payload.retention_days)
    db.commit()
    db.refresh(user)
    return UserOut.model_validate(user)

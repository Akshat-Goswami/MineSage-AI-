import hashlib
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import current_user, refresh_cookie
from app.core.config import get_settings
from app.core.security import create_access_token, hash_password, new_refresh_token, refresh_expiry, verify_password
from app.db.session import get_db
from app.models.entities import Organization, User
from app.models.tokens import RefreshToken
from app.schemas.auth import LoginIn, RegisterIn, TokenOut, UserOut
from app.services.audit import record

router = APIRouter(prefix="/auth", tags=["auth"])


def issue_refresh(db: Session, user: User, response: Response):
    raw, hashed = new_refresh_token()
    db.add(RefreshToken(user_id=user.id, token_hash=hashed, expires_at=refresh_expiry()))
    response.set_cookie("minesage_refresh", raw, httponly=True, secure=get_settings().cookie_secure, samesite="lax", path="/api/v1/auth", max_age=get_settings().refresh_token_days * 86400)


def out_user(user: User):
    return UserOut(id=user.id, email=user.email, full_name=user.full_name, role=user.role, organization_id=user.organization_id, organization_name=user.organization.name)


@router.post("/register", response_model=TokenOut, status_code=201)
def register(data: RegisterIn, response: Response, db: Session = Depends(get_db)):
    email = data.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "An account with this email already exists")
    organization = Organization(name=data.organization_name)
    db.add(organization)
    db.flush()
    user = User(organization_id=organization.id, email=email, full_name=data.full_name, password_hash=hash_password(data.password), role="mining_company")
    db.add(user)
    db.flush()
    issue_refresh(db, user, response)
    record(db, user, "user.registered", "user", str(user.id))
    db.commit()
    return TokenOut(access_token=create_access_token(str(user.id), user.role), user=out_user(user))


@router.post("/login", response_model=TokenOut)
def login(data: LoginIn, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == data.email.lower()))
    if not user or not verify_password(data.password, user.password_hash) or not user.is_active:
        raise HTTPException(401, "Email or password is incorrect")
    issue_refresh(db, user, response)
    record(db, user, "auth.login", "user", str(user.id))
    db.commit()
    return TokenOut(access_token=create_access_token(str(user.id), user.role), user=out_user(user))


@router.post("/refresh", response_model=TokenOut)
def refresh(request: Request, response: Response, db: Session = Depends(get_db)):
    raw = refresh_cookie(request)
    if not raw:
        raise HTTPException(401, "Refresh token required")
    token = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hashlib.sha256(raw.encode()).hexdigest()).with_for_update())
    now = datetime.now(timezone.utc)
    if not token:
        raise HTTPException(401, "Refresh token is invalid or expired")
    expires_at = token.expires_at
    if expires_at and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if token.revoked_at:
        user = db.get(User, token.user_id)
        if user:
            active_tokens = db.scalars(select(RefreshToken).where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))).all()
            for active_token in active_tokens:
                active_token.revoked_at = now
            record(db, user, "auth.refresh_reuse_detected", "user", str(user.id))
            db.commit()
        raise HTTPException(401, "Refresh token is invalid or expired")
    if expires_at <= now:
        raise HTTPException(401, "Refresh token is invalid or expired")
    token.revoked_at = now
    user = db.get(User, token.user_id)
    if not user or not user.is_active:
        raise HTTPException(401, "User is unavailable")
    issue_refresh(db, user, response)
    record(db, user, "auth.refresh", "user", str(user.id))
    db.commit()
    return TokenOut(access_token=create_access_token(str(user.id), user.role), user=out_user(user))


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    raw = refresh_cookie(request)
    if raw:
        token = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hashlib.sha256(raw.encode()).hexdigest()))
        if token and not token.revoked_at:
            token.revoked_at = datetime.now(timezone.utc)
            user = db.get(User, token.user_id)
            if user:
                record(db, user, "auth.logout", "user", str(user.id))
            db.commit()
    response.delete_cookie("minesage_refresh", path="/api/v1/auth", httponly=True, secure=get_settings().cookie_secure, samesite="lax")


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return out_user(user)

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
import jwt
from uuid import UUID

from app.db.session import get_db
from app.models.entities import User
from app.core.config import get_settings

bearer = HTTPBearer(auto_error=False)


def current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> User:
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    try:
        payload = jwt.decode(credentials.credentials, get_settings().secret_key, algorithms=["HS256"])
        if payload.get("type") != "access":
            raise ValueError("wrong token type")
        user = db.get(User, UUID(payload["sub"]))
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid or expired access token") from None
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="User is unavailable")
    return user


def require_roles(*roles: str):
    def dependency(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        return user
    return dependency


def refresh_cookie(request: Request) -> str | None:
    return request.cookies.get("minesage_refresh")

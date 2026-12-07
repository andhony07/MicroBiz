"""FastAPI dependencies for authentication, authorization, and active store resolution."""

import uuid
from typing import Callable

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.exceptions import AuthenticationError, AuthorizationError, NotFoundError
from app.core.security import decode_token
from app.models.auth import User, UserSession
from app.models.store import Store

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Validate Bearer JWT access token, check session revocation, and return User."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AuthenticationError("Missing authentication token")

    try:
        payload = decode_token(credentials.credentials)
    except jwt.PyJWTError as exc:
        raise AuthenticationError("Invalid or expired authentication token") from exc

    if payload.get("type") != "access":
        raise AuthenticationError("Invalid token type")

    jti = payload.get("jti")
    sub = payload.get("sub")
    if not jti or not sub:
        raise AuthenticationError("Malformed token")

    session = db.scalar(select(UserSession).where(UserSession.jti == jti))
    if session and session.revoked_at is not None:
        raise AuthenticationError("Session has been revoked")

    user = db.scalar(
        select(User)
        .options(joinedload(User.role))
        .where(
            User.id == uuid.UUID(sub),
            User.is_active.is_(True),
            User.deleted_at.is_(None),
        )
    )
    if not user:
        raise AuthenticationError("User not found or inactive")

    request.state.current_jti = jti
    return user


def require_role(*allowed_roles: str) -> Callable[[User], User]:
    """Dependency factory enforcing RBAC role membership."""

    def _checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role.name not in allowed_roles:
            raise AuthorizationError(
                f"Role '{current_user.role.name}' is not authorized for this action"
            )
        return current_user

    return _checker


def get_owner_store(
    current_user: User = Depends(require_role("owner")),
    db: Session = Depends(get_db),
) -> Store:
    """Return the active store owned by the current user."""
    store = db.scalar(
        select(Store).where(Store.owner_id == current_user.id, Store.deleted_at.is_(None))
    )
    if not store:
        raise NotFoundError("Store profile not configured yet")
    return store

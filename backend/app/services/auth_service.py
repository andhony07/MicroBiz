"""Authentication, lockout tracking, JWT session management, and RBAC."""

import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.core.exceptions import AuthenticationError, AuthorizationError
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.models.auth import Role, User, UserSession
from app.schemas.auth import TokenResponse
from app.services.audit_service import record_audit_event


def authenticate_user(
    db: Session,
    *,
    email: str,
    password: str,
    ip_address: Optional[str] = None,
    user_agent: Optional[str] = None,
) -> tuple[User, TokenResponse]:
    """Authenticate a user with lockout protection and issue access + refresh tokens."""
    settings = get_settings()
    now = datetime.now(timezone.utc)

    user = db.scalar(
        select(User)
        .options(joinedload(User.role))
        .where(User.email == email.lower().strip(), User.deleted_at.is_(None))
    )
    if not user or not user.is_active:
        record_audit_event(
            db,
            action="auth.login.failed",
            resource_type="user",
            ip_address=ip_address,
            user_agent=user_agent,
            details={"email": email.lower().strip(), "reason": "unknown_or_inactive"},
            commit=True,
        )
        raise AuthenticationError("Invalid email or password")

    if user.locked_until:
        locked_until = (
            user.locked_until.replace(tzinfo=timezone.utc)
            if user.locked_until.tzinfo is None
            else user.locked_until
        )
        if locked_until > now:
            record_audit_event(
                db,
                action="auth.login.locked",
                resource_type="user",
                resource_id=str(user.id),
                user_id=user.id,
                ip_address=ip_address,
                user_agent=user_agent,
                details={"locked_until": locked_until.isoformat()},
                commit=True,
            )
            raise AuthenticationError(
                "Account temporarily locked due to repeated failed login attempts."
            )

    if not verify_password(password, user.password_hash):
        user.failed_login_attempts += 1
        if user.failed_login_attempts >= settings.auth_max_failed_attempts:
            user.locked_until = now + timedelta(minutes=settings.auth_lockout_minutes)
        record_audit_event(
            db,
            action="auth.login.failed",
            resource_type="user",
            resource_id=str(user.id),
            user_id=user.id,
            ip_address=ip_address,
            user_agent=user_agent,
            details={"attempts": user.failed_login_attempts},
            commit=False,
        )
        db.commit()
        raise AuthenticationError("Invalid email or password")

    # Reset lockout on success
    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_login_at = now

    access_token, access_jti, access_exp = create_access_token(
        subject=str(user.id), role=user.role.name
    )
    refresh_token, refresh_jti, refresh_exp = create_refresh_token(
        subject=str(user.id), role=user.role.name
    )

    db.add(
        UserSession(
            user_id=user.id,
            jti=access_jti,
            token_type="access",
            expires_at=access_exp,
        )
    )
    db.add(
        UserSession(
            user_id=user.id,
            jti=refresh_jti,
            token_type="refresh",
            expires_at=refresh_exp,
        )
    )
    record_audit_event(
        db,
        action="auth.login.success",
        resource_type="user",
        resource_id=str(user.id),
        user_id=user.id,
        ip_address=ip_address,
        user_agent=user_agent,
        details={"role": user.role.name},
        commit=False,
    )
    db.commit()
    db.refresh(user)

    return user, TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=settings.access_token_expire_minutes * 60,
    )


def refresh_user_tokens(db: Session, *, refresh_token: str) -> TokenResponse:
    """Rotate refresh token and issue a new access/refresh pair."""
    settings = get_settings()
    try:
        payload = decode_token(refresh_token)
    except jwt.PyJWTError as exc:
        raise AuthenticationError("Invalid or expired refresh token") from exc

    if payload.get("type") != "refresh":
        raise AuthenticationError("Invalid token type")

    jti = payload.get("jti")
    sub = payload.get("sub")
    if not jti or not sub:
        raise AuthenticationError("Malformed token")

    session = db.scalar(select(UserSession).where(UserSession.jti == jti))
    if not session or session.revoked_at is not None:
        raise AuthenticationError("Session has been revoked")

    user = db.scalar(
        select(User)
        .options(joinedload(User.role))
        .where(User.id == uuid.UUID(sub), User.is_active.is_(True), User.deleted_at.is_(None))
    )
    if not user:
        raise AuthenticationError("User not found or inactive")

    # Revoke old refresh token (rotation)
    session.revoked_at = datetime.now(timezone.utc)

    new_access, new_access_jti, access_exp = create_access_token(
        subject=str(user.id), role=user.role.name
    )
    new_refresh, new_refresh_jti, refresh_exp = create_refresh_token(
        subject=str(user.id), role=user.role.name
    )
    db.add(
        UserSession(
            user_id=user.id, jti=new_access_jti, token_type="access", expires_at=access_exp
        )
    )
    db.add(
        UserSession(
            user_id=user.id, jti=new_refresh_jti, token_type="refresh", expires_at=refresh_exp
        )
    )
    db.commit()

    return TokenResponse(
        access_token=new_access,
        refresh_token=new_refresh,
        expires_in=settings.access_token_expire_minutes * 60,
    )


def revoke_session_by_jti(db: Session, *, jti: str, user_id: uuid.UUID) -> None:
    """Revoke a specific token session."""
    session = db.scalar(
        select(UserSession).where(UserSession.jti == jti, UserSession.user_id == user_id)
    )
    if session and session.revoked_at is None:
        session.revoked_at = datetime.now(timezone.utc)
        db.commit()


def revoke_all_user_sessions(db: Session, *, user_id: uuid.UUID) -> int:
    """Revoke all active sessions for a user."""
    now = datetime.now(timezone.utc)
    sessions = db.scalars(
        select(UserSession).where(
            UserSession.user_id == user_id, UserSession.revoked_at.is_(None)
        )
    ).all()
    for s in sessions:
        s.revoked_at = now
    db.commit()
    return len(sessions)


def change_user_password(
    db: Session, *, user: User, current_password: str, new_password: str
) -> None:
    """Verify current password, update hash, and revoke existing sessions."""
    if not verify_password(current_password, user.password_hash):
        raise AuthorizationError("Current password is incorrect")
    user.password_hash = hash_password(new_password)
    record_audit_event(
        db,
        action="auth.password.changed",
        resource_type="user",
        resource_id=str(user.id),
        user_id=user.id,
        commit=False,
    )
    db.commit()
    revoke_all_user_sessions(db, user_id=user.id)


def ensure_owner_role_and_user(
    db: Session, *, email: str, password: str, full_name: str
) -> User:
    """Idempotently ensure default roles and initial owner account exist."""
    owner_role = db.scalar(select(Role).where(Role.name == "owner"))
    if not owner_role:
        owner_role = Role(
            name="owner",
            description="Store Owner with full administrative access",
            permissions={"all": True},
        )
        db.add(owner_role)
        db.flush()

    staff_role = db.scalar(select(Role).where(Role.name == "staff"))
    if not staff_role:
        db.add(
            Role(
                name="staff",
                description="Store cashier/staff with read & QR display permissions",
                permissions={"qr:read": True, "transactions:read": True},
            )
        )
        db.flush()

    user = db.scalar(select(User).where(User.email == email.lower().strip()))
    if not user:
        user = User(
            email=email.lower().strip(),
            full_name=full_name,
            password_hash=hash_password(password),
            role_id=owner_role.id,
            is_active=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
    else:
        db.commit()
    return user

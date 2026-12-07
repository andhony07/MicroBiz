"""Authentication, token refresh, and session management endpoints."""

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.auth import User
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    RefreshRequest,
    TokenResponse,
    UserOut,
)
from app.services.auth_service import (
    authenticate_user,
    change_user_password,
    refresh_user_tokens,
    revoke_all_user_sessions,
    revoke_session_by_jti,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Authenticate owner/staff and return JWT access + refresh tokens."""
    ip = request.client.host if request.client else None
    ua = request.headers.get("user-agent")
    _, tokens = authenticate_user(
        db,
        email=payload.email,
        password=payload.password,
        ip_address=ip,
        user_agent=ua,
    )
    return tokens


@router.post("/refresh", response_model=TokenResponse)
def refresh(
    payload: RefreshRequest,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Rotate refresh token and issue new access/refresh tokens."""
    return refresh_user_tokens(db, refresh_token=payload.refresh_token)


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)) -> UserOut:
    """Return currently authenticated user profile."""
    return UserOut.model_validate(current_user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Revoke the current access token session."""
    jti = getattr(request.state, "current_jti", None)
    if jti:
        revoke_session_by_jti(db, jti=jti, user_id=current_user.id)


@router.post("/revoke-all")
def revoke_all(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    """Revoke all active sessions for the current user."""
    count = revoke_all_user_sessions(db, user_id=current_user.id)
    return {"revoked_sessions": count}


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    payload: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Change user password and revoke all existing sessions."""
    change_user_password(
        db,
        user=current_user,
        current_password=payload.current_password,
        new_password=payload.new_password,
    )

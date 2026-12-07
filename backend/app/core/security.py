"""Security utilities: password hashing, JWT tokens, Fernet encryption, secret redaction."""

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import bcrypt
import jwt
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings


def hash_password(plain_password: str) -> str:
    """Hash a password using bcrypt with a generated salt."""
    salt = bcrypt.gensalt(rounds=12)
    hashed = bcrypt.hashpw(plain_password.encode("utf-8"), salt)
    return hashed.decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against its bcrypt hash."""
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            password_hash.encode("utf-8"),
        )
    except (ValueError, TypeError):
        return False


def create_access_token(
    subject: str,
    role: str,
    expires_delta: Optional[timedelta] = None,
) -> tuple[str, str, datetime]:
    """Create a signed JWT access token. Returns (token, jti, expires_at)."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=settings.access_token_expire_minutes))
    jti = str(uuid.uuid4())
    payload = {
        "sub": subject,
        "role": role,
        "type": "access",
        "jti": jti,
        "iat": now,
        "exp": expire,
    }
    token = jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)
    return token, jti, expire


def create_refresh_token(
    subject: str,
    role: str,
    expires_delta: Optional[timedelta] = None,
) -> tuple[str, str, datetime]:
    """Create a signed JWT refresh token. Returns (token, jti, expires_at)."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(days=settings.refresh_token_expire_days))
    jti = str(uuid.uuid4())
    payload = {
        "sub": subject,
        "role": role,
        "type": "refresh",
        "jti": jti,
        "iat": now,
        "exp": expire,
    }
    token = jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)
    return token, jti, expire


def decode_token(token: str) -> dict[str, Any]:
    """Decode and verify a JWT token. Raises jwt.PyJWTError on failure."""
    settings = get_settings()
    return jwt.decode(
        token,
        settings.secret_key,
        algorithms=[settings.jwt_algorithm],
    )


def encrypt_secret(plaintext: str) -> str:
    """Encrypt a sensitive configuration value using Fernet symmetric encryption."""
    if not plaintext:
        return ""
    settings = get_settings()
    fernet = Fernet(settings.encryption_key.encode("utf-8"))
    return fernet.encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str) -> str:
    """Decrypt a Fernet-encrypted configuration value."""
    if not ciphertext:
        return ""
    settings = get_settings()
    fernet = Fernet(settings.encryption_key.encode("utf-8"))
    try:
        return fernet.decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Unable to decrypt secret with configured ENCRYPTION_KEY") from exc


def redact_secret(value: Optional[str], visible_chars: int = 4) -> str:
    """Return a masked representation of a secret for safe UI/API display."""
    if not value:
        return ""
    if len(value) <= visible_chars:
        return "*" * len(value)
    return ("*" * (len(value) - visible_chars)) + value[-visible_chars:]

"""Immutable audit logging service."""

import uuid
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.core.logging import SENSITIVE_KEYS
from app.models.qr_report_audit import AuditLog


def _sanitize_details(details: dict[str, Any]) -> dict[str, Any]:
    sanitized: dict[str, Any] = {}
    for k, v in details.items():
        if any(s in k.lower() for s in SENSITIVE_KEYS):
            sanitized[k] = "[REDACTED]"
        elif isinstance(v, dict):
            sanitized[k] = _sanitize_details(v)
        else:
            sanitized[k] = v
    return sanitized


def record_audit_event(
    db: Session,
    *,
    action: str,
    resource_type: str,
    resource_id: Optional[str] = None,
    store_id: Optional[uuid.UUID] = None,
    user_id: Optional[uuid.UUID] = None,
    ip_address: Optional[str] = None,
    user_agent: Optional[str] = None,
    details: Optional[dict[str, Any]] = None,
    commit: bool = False,
) -> AuditLog:
    """Create an immutable audit log entry."""
    entry = AuditLog(
        store_id=store_id,
        user_id=user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        ip_address=ip_address,
        user_agent=user_agent[:255] if user_agent else None,
        details=_sanitize_details(details or {}),
    )
    db.add(entry)
    if commit:
        db.commit()
        db.refresh(entry)
    return entry

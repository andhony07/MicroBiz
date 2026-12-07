"""Immutable security and financial audit log endpoints."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_owner_store, require_role
from app.core.database import get_db
from app.models.auth import User
from app.models.qr_report_audit import AuditLog
from app.models.store import Store
from app.schemas.analytics import AuditLogOut

router = APIRouter(prefix="/audit", tags=["Security & Audit Logs"])


@router.get("/logs", response_model=list[AuditLogOut])
def list_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> list[AuditLogOut]:
    """List immutable security & financial audit events scoped strictly to this store and owner."""
    logs = db.scalars(
        select(AuditLog)
        .where(
            (AuditLog.store_id == store.id)
            | ((AuditLog.store_id.is_(None)) & (AuditLog.user_id == current_user.id))
        )
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
    ).all()
    return [AuditLogOut.model_validate(entry) for entry in logs]

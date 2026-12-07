"""Notification recipients, preferences, delivery logs, and test endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_owner_store, require_role
from app.core.database import get_db
from app.core.exceptions import NotFoundError
from app.integrations.notifications.sms import DLTSMSAdapter
from app.integrations.notifications.whatsapp import WhatsAppCloudAdapter
from app.models.auth import User
from app.models.notification import NotificationJob, NotificationRecipient
from app.models.store import Store
from app.schemas.analytics import (
    NotificationJobOut,
    NotificationPreferenceOut,
    NotificationPreferenceUpdate,
    NotificationTestRequest,
    RecipientCreate,
    RecipientOut,
)
from app.services.notification_service import (
    add_recipient,
    execute_notification_job,
    get_or_create_preferences,
    send_test_notification,
    update_preferences,
)

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("/gateway-status")
def get_gateway_status(_: Store = Depends(get_owner_store)) -> dict[str, dict[str, object]]:
    """Report honest configuration status of SMS & WhatsApp adapters (no secrets exposed)."""
    sms_ok = DLTSMSAdapter().is_configured()
    wa_ok = WhatsAppCloudAdapter().is_configured()
    return {
        "sms": {"configured": sms_ok, "provider": "Indian DLT SMS Gateway"},
        "whatsapp": {"configured": wa_ok, "provider": "Meta WhatsApp Business Cloud API"},
    }


@router.get("/preferences", response_model=NotificationPreferenceOut)
def get_preferences(
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> NotificationPreferenceOut:
    pref = get_or_create_preferences(db, store_id=store.id)
    return NotificationPreferenceOut.model_validate(pref)


@router.patch("/preferences", response_model=NotificationPreferenceOut)
def patch_preferences(
    payload: NotificationPreferenceUpdate,
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> NotificationPreferenceOut:
    pref = update_preferences(db, store=store, user_id=current_user.id, data=payload)
    return NotificationPreferenceOut.model_validate(pref)


@router.get("/recipients", response_model=list[RecipientOut])
def list_recipients(
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> list[RecipientOut]:
    recs = db.scalars(
        select(NotificationRecipient)
        .where(NotificationRecipient.store_id == store.id)
        .order_by(NotificationRecipient.created_at.asc())
    ).all()
    return [RecipientOut.model_validate(r) for r in recs]


@router.post("/recipients", response_model=RecipientOut, status_code=status.HTTP_201_CREATED)
def create_recipient(
    payload: RecipientCreate,
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> RecipientOut:
    rec = add_recipient(db, store=store, user_id=current_user.id, data=payload)
    return RecipientOut.model_validate(rec)


@router.delete("/recipients/{recipient_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_recipient(
    recipient_id: UUID,
    _: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> None:
    rec = db.scalar(
        select(NotificationRecipient).where(
            NotificationRecipient.id == recipient_id,
            NotificationRecipient.store_id == store.id,
        )
    )
    if not rec:
        raise NotFoundError("Recipient not found")
    db.delete(rec)
    db.commit()


@router.get("/jobs", response_model=list[NotificationJobOut])
def list_jobs(
    status_filter: str | None = Query(default=None, alias="status"),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> list[NotificationJobOut]:
    stmt = select(NotificationJob).where(NotificationJob.store_id == store.id)
    if status_filter:
        stmt = stmt.where(NotificationJob.status == status_filter)
    jobs = db.scalars(stmt.order_by(NotificationJob.created_at.desc()).limit(200)).all()
    return [NotificationJobOut.model_validate(j) for j in jobs]


@router.post("/test", response_model=NotificationJobOut)
def test_notification(
    payload: NotificationTestRequest,
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> NotificationJobOut:
    job = send_test_notification(
        db,
        store=store,
        user_id=current_user.id,
        recipient_id=payload.recipient_id,
        channel=payload.channel,
        simulate_failure=payload.simulate_failure,
    )
    return NotificationJobOut.model_validate(job)


@router.post("/jobs/{job_id}/retry", response_model=NotificationJobOut)
def retry_job(
    job_id: UUID,
    _: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> NotificationJobOut:
    job = db.scalar(
        select(NotificationJob).where(
            NotificationJob.id == job_id,
            NotificationJob.store_id == store.id,
        )
    )
    if not job:
        raise NotFoundError("Notification job not found")
    rec = db.scalar(
        select(NotificationRecipient).where(NotificationRecipient.id == job.recipient_id)
    )
    if not rec:
        raise NotFoundError("Recipient not found")
    updated = execute_notification_job(db, job=job, recipient=rec)
    return NotificationJobOut.model_validate(updated)

"""Notification recipients, preferences, Web Push subscriptions, outbox events, and webhooks."""

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, status
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_owner_store, require_role
from app.core.config import get_settings
from app.core.database import get_db
from app.core.exceptions import AuthenticationError, NotFoundError, ValidationError
from app.integrations.notifications.fcm import FCMNotificationAdapter
from app.integrations.notifications.sms import DLTSMSAdapter
from app.integrations.notifications.webpush import WebPushAdapter
from app.integrations.notifications.whatsapp import (
    WhatsAppCloudAdapter,
    verify_meta_webhook_signature,
)
from app.models.auth import User
from app.models.notification import (
    NotificationJob,
    NotificationOutboxEvent,
    NotificationRecipient,
    PushSubscription,
)
from app.models.store import Store
from app.schemas.analytics import (
    NotificationJobOut,
    NotificationOutboxEventOut,
    NotificationPreferenceOut,
    NotificationPreferenceUpdate,
    NotificationTestRequest,
    PushSubscriptionCreate,
    PushSubscriptionOut,
    RecipientCreate,
    RecipientOut,
)
from app.services.audit_service import record_audit_event
from app.services.notification_service import (
    RETRYABLE_JOB_STATUSES,
    add_recipient,
    delete_push_subscription,
    execute_notification_job,
    get_or_create_preferences,
    process_whatsapp_delivery_status_webhook,
    register_push_subscription,
    resolve_uncertain_notification,
    send_test_notification,
    to_push_subscription_out,
    update_preferences,
)

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("/gateway-status")
def get_gateway_status(_: Store = Depends(get_owner_store)) -> dict[str, dict[str, object]]:
    """Report honest configuration status of Push, FCM, SMS, WhatsApp, and Celery (never expose secrets)."""
    settings = get_settings()
    sms_ok = DLTSMSAdapter().is_configured()
    wa_ok = WhatsAppCloudAdapter().is_configured()
    push_ok = WebPushAdapter().is_configured()
    fcm_ok = FCMNotificationAdapter().is_configured()
    return {
        "push": {
            "configured": push_ok,
            "provider": "Browser Web Push (VAPID)",
            "vapid_public_key": settings.vapid_public_key.strip() or None,
        },
        "fcm": {
            "configured": fcm_ok,
            "enabled": settings.fcm_enabled,
            "provider": "Firebase Cloud Messaging (HTTP v1)",
            "vapid_public_key": settings.fcm_vapid_public_key.strip() or None,
        },
        "sms": {
            "configured": sms_ok,
            "status": "configured" if sms_ok else "unavailable",
            "provider": "Indian DLT SMS Gateway",
            "reason": None if sms_ok else "Indian DLT SMS credentials not configured; disabled in $0 deployment",
        },
        "whatsapp": {
            "configured": wa_ok,
            "status": "configured" if wa_ok else "unavailable",
            "provider": "Meta WhatsApp Business Cloud API",
            "reason": None if wa_ok else "WhatsApp Cloud API credentials not configured; disabled in $0 deployment",
        },
        "celery": {
            "enabled": settings.celery_enabled,
            "mode": "async_worker" if settings.celery_enabled else "deferred_no_worker",
        },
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


@router.get("/push-subscriptions", response_model=list[PushSubscriptionOut])
def list_push_subscriptions(
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> list[PushSubscriptionOut]:
    subs = db.scalars(
        select(PushSubscription)
        .where(
            PushSubscription.store_id == store.id,
            PushSubscription.user_id == current_user.id,
        )
        .order_by(PushSubscription.created_at.desc())
    ).all()
    return [to_push_subscription_out(s) for s in subs]


@router.post("/push-subscriptions", response_model=PushSubscriptionOut, status_code=status.HTTP_201_CREATED)
def create_push_subscription(
    payload: PushSubscriptionCreate,
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> PushSubscriptionOut:
    sub = register_push_subscription(
        db, store=store, user_id=current_user.id, data=payload
    )
    return to_push_subscription_out(sub)


@router.delete("/push-subscriptions/{subscription_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_push_subscription(
    subscription_id: UUID,
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> None:
    delete_push_subscription(
        db, store=store, user_id=current_user.id, subscription_id=subscription_id
    )


@router.get("/events", response_model=list[NotificationOutboxEventOut])
def list_outbox_events(
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> list[NotificationOutboxEventOut]:
    """Return owner verified payment event inbox (payment.confirmed outbox history)."""
    events = db.scalars(
        select(NotificationOutboxEvent)
        .where(NotificationOutboxEvent.store_id == store.id)
        .order_by(NotificationOutboxEvent.created_at.desc())
        .limit(100)
    ).all()
    return [NotificationOutboxEventOut.model_validate(e) for e in events]


@router.post("/events/{event_id}/ack", response_model=NotificationOutboxEventOut)
def acknowledge_outbox_event(
    event_id: UUID,
    _: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> NotificationOutboxEventOut:
    """Mark a verified payment notification event as read in the owner's in-app inbox."""
    evt = db.scalar(
        select(NotificationOutboxEvent).where(
            NotificationOutboxEvent.id == event_id,
            NotificationOutboxEvent.store_id == store.id,
        )
    )
    if not evt:
        raise NotFoundError("Notification event not found")
    if evt.acknowledged_at is None:
        evt.acknowledged_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(evt)
    return NotificationOutboxEventOut.model_validate(evt)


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
        push_subscription_id=payload.push_subscription_id,
        channel=payload.channel,
        simulate_failure=payload.simulate_failure,
    )
    return NotificationJobOut.model_validate(job)


@router.post("/jobs/{job_id}/retry", response_model=NotificationJobOut)
def retry_job(
    job_id: UUID,
    confirm_uncertain: bool = Query(default=False),
    current_user: User = Depends(require_role("owner")),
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
    if job.status == "delivery_uncertain":
        if not confirm_uncertain:
            raise ValidationError(
                "Delivery outcome is uncertain; pass confirm_uncertain=true to explicitly resend or use /resolve"
            )
    elif job.status not in RETRYABLE_JOB_STATUSES:
        raise ValidationError(
            f"Cannot retry notification job in '{job.status}' status"
        )

    rec = None
    sub = None
    if job.channel == "push":
        if job.push_subscription_id:
            sub = db.scalar(
                select(PushSubscription).where(
                    PushSubscription.id == job.push_subscription_id,
                    PushSubscription.store_id == store.id,
                )
            )
        if not sub:
            raise NotFoundError("Push subscription not found")
    else:
        if job.recipient_id:
            rec = db.scalar(
                select(NotificationRecipient).where(
                    NotificationRecipient.id == job.recipient_id,
                    NotificationRecipient.store_id == store.id,
                )
            )
        if not rec:
            raise NotFoundError("Recipient not found")

    updated = execute_notification_job(
        db,
        job=job,
        recipient=rec,
        push_sub=sub,
        allow_failed_retry=True,
        allow_uncertain_retry=confirm_uncertain,
    )
    record_audit_event(
        db,
        action="notifications.job_retried",
        resource_type="notification_job",
        resource_id=str(updated.id),
        store_id=store.id,
        user_id=current_user.id,
        details={"channel": updated.channel, "status": updated.status},
        commit=True,
    )
    return NotificationJobOut.model_validate(updated)


@router.post("/jobs/{job_id}/resolve", response_model=NotificationJobOut)
def resolve_uncertain_job(
    job_id: UUID,
    resolution: str = Query(..., pattern="^(sent|cancelled)$"),
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> NotificationJobOut:
    updated = resolve_uncertain_notification(
        db,
        store=store,
        job_id=job_id,
        user_id=current_user.id,
        resolution=resolution,
    )
    return NotificationJobOut.model_validate(updated)


@router.get("/webhooks/whatsapp")
def verify_whatsapp_webhook(
    hub_mode: str = Query(default="", alias="hub.mode"),
    hub_verify_token: str = Query(default="", alias="hub.verify_token"),
    hub_challenge: str = Query(default="", alias="hub.challenge"),
) -> PlainTextResponse:
    """Handle Meta WhatsApp Business Cloud webhook verification challenge."""
    settings = get_settings()
    if (
        not settings.whatsapp_webhook_verify_token
        or hub_mode != "subscribe"
        or hub_verify_token != settings.whatsapp_webhook_verify_token
    ):
        raise AuthenticationError("Invalid WhatsApp webhook verify token")
    return PlainTextResponse(content=hub_challenge, status_code=200)


@router.post("/webhooks/whatsapp")
async def receive_whatsapp_delivery_webhook(
    request: Request,
    x_hub_signature_256: str = Header(default=""),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    """Ingest signed Meta WhatsApp delivery status receipts (sent -> delivered / failed)."""
    settings = get_settings()
    if not settings.whatsapp_app_secret:
        raise ValidationError("WhatsApp App Secret is not configured for webhook verification")
    raw_body = await request.body()
    if not verify_meta_webhook_signature(
        raw_body, x_hub_signature_256, settings.whatsapp_app_secret
    ):
        raise AuthenticationError("Invalid Meta webhook signature")
    payload = await request.json()
    updated = process_whatsapp_delivery_status_webhook(db, payload)
    return {"updated": updated}

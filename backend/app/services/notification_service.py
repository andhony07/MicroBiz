"""Notification orchestration, message formatting, retry policy, and delivery logging."""

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError, ValidationError
from app.integrations.notifications.base import DeliveryResult
from app.integrations.notifications.sms import DLTSMSAdapter
from app.integrations.notifications.whatsapp import WhatsAppCloudAdapter
from app.models.notification import (
    NotificationDeliveryLog,
    NotificationJob,
    NotificationPreference,
    NotificationRecipient,
)
from app.models.store import Store
from app.models.transaction import Transaction
from app.schemas.analytics import NotificationPreferenceUpdate, RecipientCreate
from app.services.audit_service import record_audit_event

IST = ZoneInfo("Asia/Kolkata")


def format_payment_alert(
    *,
    store_name: str,
    amount: Decimal,
    status: str,
    timestamp: datetime,
    reference: str,
) -> str:
    """Format payment alert strictly distinguishing confirmed vs unverified detection."""
    time_str = timestamp.astimezone(IST).strftime("%I:%M %p")
    if status in {"confirmed", "settled"}:
        return (
            f"PAYTRACK - {store_name.upper()}\n\n"
            f"Payment received: ₹{amount:.2f}\n"
            f"Status: Confirmed\n"
            f"Time: {time_str}\n"
            f"Reference: {reference}"
        )
    return (
        f"PAYTRACK - Payment detected.\n"
        f"Amount: ₹{amount:.2f}\n"
        f"Verification pending.\n"
        f"Do not treat this as confirmed revenue."
    )


def get_or_create_preferences(db: Session, *, store_id: uuid.UUID) -> NotificationPreference:
    pref = db.scalar(
        select(NotificationPreference).where(NotificationPreference.store_id == store_id)
    )
    if not pref:
        pref = NotificationPreference(store_id=store_id)
        db.add(pref)
        db.commit()
        db.refresh(pref)
    return pref


def update_preferences(
    db: Session,
    *,
    store: Store,
    user_id: uuid.UUID,
    data: NotificationPreferenceUpdate,
) -> NotificationPreference:
    pref = get_or_create_preferences(db, store_id=store.id)
    updates = data.model_dump(exclude_unset=True)
    for k, v in updates.items():
        setattr(pref, k, v)
    record_audit_event(
        db,
        action="notifications.preferences_updated",
        resource_type="notification_preference",
        resource_id=str(pref.id),
        store_id=store.id,
        user_id=user_id,
        details=updates,
        commit=False,
    )
    db.commit()
    db.refresh(pref)
    return pref


def add_recipient(
    db: Session, *, store: Store, user_id: uuid.UUID, data: RecipientCreate
) -> NotificationRecipient:
    rec = NotificationRecipient(
        store_id=store.id,
        name=data.name.strip(),
        phone_e164=data.phone_e164.strip(),
        channel_sms_enabled=data.channel_sms_enabled,
        channel_whatsapp_enabled=data.channel_whatsapp_enabled,
        whatsapp_opted_in=data.whatsapp_opted_in,
        whatsapp_opt_in_at=datetime.now(timezone.utc) if data.whatsapp_opted_in else None,
    )
    db.add(rec)
    db.flush()
    record_audit_event(
        db,
        action="notifications.recipient_added",
        resource_type="notification_recipient",
        resource_id=str(rec.id),
        store_id=store.id,
        user_id=user_id,
        details={"phone_e164": rec.phone_e164},
        commit=False,
    )
    db.commit()
    db.refresh(rec)
    return rec


def execute_notification_job(
    db: Session,
    *,
    job: NotificationJob,
    recipient: NotificationRecipient,
    simulate_failure: bool = False,
) -> NotificationJob:
    """Execute a single notification job attempt and record immutable delivery log."""
    job.attempt_count += 1
    job.status = "sending"

    if simulate_failure:
        result = DeliveryResult(
            success=False,
            provider_name=f"simulated_{job.channel}",
            status="failed",
            error_code="SIMULATED_GATEWAY_TIMEOUT",
            error_message="Simulated delivery failure for retry & failure-tracking verification.",
        )
    elif job.channel == "sms":
        result = DLTSMSAdapter().send(
            recipient_phone=recipient.phone_e164,
            message_body=job.message_body,
            template_name=job.template_name,
        )
    elif job.channel == "whatsapp":
        if not recipient.whatsapp_opted_in:
            result = DeliveryResult(
                success=False,
                provider_name="whatsapp_cloud_api",
                status="failed",
                error_code="WHATSAPP_OPT_IN_REQUIRED",
                error_message="Recipient has not opted in to WhatsApp business notifications.",
            )
        else:
            result = WhatsAppCloudAdapter().send(
                recipient_phone=recipient.phone_e164,
                message_body=job.message_body,
                template_name=job.template_name,
            )
    else:
        result = DeliveryResult(
            success=False,
            provider_name=job.channel,
            status="failed",
            error_code="UNSUPPORTED_CHANNEL",
            error_message=f"Unsupported channel '{job.channel}'",
        )

    db.add(
        NotificationDeliveryLog(
            job_id=job.id,
            attempt_number=job.attempt_count,
            channel=job.channel,
            provider_name=result.provider_name,
            provider_status=result.status,
            provider_message_id=result.provider_message_id,
            error_code=result.error_code,
            error_message=result.error_message,
            response_payload=result.response_payload,
        )
    )

    if result.success:
        job.status = "sent"
        job.provider_message_id = result.provider_message_id
        job.last_error = None
        job.next_retry_at = None
    else:
        job.last_error = result.error_message
        if job.attempt_count < job.max_attempts:
            backoff_seconds = 60 * (2 ** (job.attempt_count - 1))
            job.status = "retrying"
            job.next_retry_at = datetime.now(timezone.utc) + timedelta(seconds=backoff_seconds)
        else:
            job.status = "failed"
            job.next_retry_at = None

    db.commit()
    db.refresh(job)
    return job


def dispatch_transaction_notifications(
    db: Session,
    *,
    store: Store,
    transaction: Transaction,
) -> list[NotificationJob]:
    """Queue and dispatch notifications for a live (non-demo) transaction."""
    if transaction.is_demo:
        # Strict rule: Demo transactions must NEVER trigger real SMS or WhatsApp messages.
        return []

    pref = get_or_create_preferences(db, store_id=store.id)
    if transaction.status in {"confirmed", "settled"} and not pref.notify_on_confirmed:
        return []
    if transaction.status == "detected" and not pref.notify_on_detected:
        return []

    recipients = list(
        db.scalars(
            select(NotificationRecipient).where(
                NotificationRecipient.store_id == store.id,
                NotificationRecipient.is_active.is_(True),
            )
        ).all()
    )
    if not recipients:
        return []

    body = format_payment_alert(
        store_name=store.name,
        amount=transaction.amount,
        status=transaction.status,
        timestamp=transaction.transaction_timestamp,
        reference=transaction.external_utr or transaction.internal_reference,
    )
    event_type = (
        "payment_confirmed" if transaction.status in {"confirmed", "settled"} else "payment_detected"
    )
    tpl = "confirmed" if event_type == "payment_confirmed" else "detected"

    jobs: list[NotificationJob] = []
    for rec in recipients:
        channels: list[str] = []
        if pref.sms_enabled and rec.channel_sms_enabled:
            channels.append("sms")
        if pref.whatsapp_enabled and rec.channel_whatsapp_enabled and rec.whatsapp_opted_in:
            channels.append("whatsapp")

        for ch in channels:
            job = NotificationJob(
                store_id=store.id,
                transaction_id=transaction.id,
                recipient_id=rec.id,
                channel=ch,
                event_type=event_type,
                template_name=tpl,
                message_body=body,
                status="queued",
                max_attempts=pref.max_retries,
            )
            db.add(job)
            db.flush()
            execute_notification_job(db, job=job, recipient=rec)
            jobs.append(job)

    return jobs


def send_test_notification(
    db: Session,
    *,
    store: Store,
    user_id: uuid.UUID,
    recipient_id: uuid.UUID,
    channel: str,
    simulate_failure: bool = False,
) -> NotificationJob:
    """Trigger a test notification for a configured recipient."""
    rec = db.scalar(
        select(NotificationRecipient).where(
            NotificationRecipient.id == recipient_id,
            NotificationRecipient.store_id == store.id,
        )
    )
    if not rec:
        raise NotFoundError("Notification recipient not found")

    pref = get_or_create_preferences(db, store_id=store.id)
    body = (
        f"PAYTRACK - {store.name.upper()}\n\n"
        f"Test notification for {channel.upper()} channel.\n"
        f"No real payment was processed."
    )
    job = NotificationJob(
        store_id=store.id,
        recipient_id=rec.id,
        channel=channel,
        event_type="test",
        template_name="confirmed",
        message_body=body,
        status="queued",
        max_attempts=pref.max_retries,
    )
    db.add(job)
    db.flush()
    execute_notification_job(db, job=job, recipient=rec, simulate_failure=simulate_failure)

    record_audit_event(
        db,
        action="notifications.test_sent",
        resource_type="notification_job",
        resource_id=str(job.id),
        store_id=store.id,
        user_id=user_id,
        details={"channel": channel, "status": job.status, "simulate_failure": simulate_failure},
        commit=True,
    )
    return job

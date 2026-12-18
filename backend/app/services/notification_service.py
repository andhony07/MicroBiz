"""Notification orchestration, transactional outbox, Web Push/WhatsApp/SMS dispatch, and recovery."""

import hashlib
import ipaddress
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from sqlalchemy import and_, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import NotFoundError, ValidationError
from app.core.logging import get_logger
from app.integrations.notifications.base import DeliveryResult
from app.integrations.notifications.sms import DLTSMSAdapter
from app.integrations.notifications.webpush import WebPushAdapter
from app.integrations.notifications.whatsapp import WhatsAppCloudAdapter
from app.models.notification import (
    NotificationDeliveryLog,
    NotificationJob,
    NotificationOutboxEvent,
    NotificationPreference,
    NotificationRecipient,
    PushSubscription,
)
from app.models.store import ReceivingAccount, Store
from app.models.transaction import Transaction
from app.schemas.analytics import (
    NotificationPreferenceUpdate,
    PushSubscriptionCreate,
    PushSubscriptionOut,
    RecipientCreate,
)
from app.services.audit_service import record_audit_event

IST = ZoneInfo("Asia/Kolkata")
logger = get_logger(__name__)

AUTHORITATIVE_EVIDENCE_SOURCES = frozenset({"bank_api", "webhook", "bank_statement_csv"})
TERMINAL_JOB_STATUSES = frozenset({"sent", "delivered", "cancelled"})
CLAIMABLE_JOB_STATUSES = frozenset({"queued", "retrying"})
RETRYABLE_JOB_STATUSES = frozenset({"retrying", "failed"})

ALLOWED_NOTIFICATION_TRANSITIONS: dict[str, frozenset[str]] = {
    "queued": frozenset({"sending", "failed", "cancelled"}),
    "sending": frozenset({"sent", "retrying", "failed", "delivery_uncertain"}),
    "retrying": frozenset({"sending", "cancelled"}),
    "failed": frozenset({"sending", "cancelled"}),
    "delivery_uncertain": frozenset({"sending", "sent", "cancelled"}),
    "sent": frozenset({"delivered", "failed"}),
    "delivered": frozenset(),
    "cancelled": frozenset(),
}

VERIFICATION_SOURCE_LABELS = {
    "bank_statement_csv": "bank statement reconciliation",
    "manual_reconciliation": "manual verification",
    "bank_api": "official bank API",
    "webhook": "official payment webhook",
}


def validate_notification_transition(current_status: str, target_status: str) -> None:
    """Validate that a notification job state transition is permitted."""
    allowed = ALLOWED_NOTIFICATION_TRANSITIONS.get(current_status, frozenset())
    if target_status not in allowed:
        raise ValidationError(
            f"Invalid notification state transition from '{current_status}' to '{target_status}'"
        )


def mask_reference(reference: Optional[str]) -> str:
    """Mask long transaction/account references so only last 4 characters appear in alerts."""
    cleaned = (reference or "").strip()
    if not cleaned:
        return "N/A"
    if len(cleaned) <= 4:
        return cleaned
    return f"****{cleaned[-4:]}"


def _format_masked_account(account: Optional[ReceivingAccount]) -> str:
    if not account:
        return "Primary Receiving Account"
    last4 = (account.account_number_last4 or "").strip()
    if last4:
        return f"{account.account_label} (****{last4})"
    return f"{account.account_label} ({mask_reference(account.upi_id)})"


def format_payment_alert(
    *,
    store_name: str,
    amount: Decimal,
    status: str,
    timestamp: datetime,
    reference: str,
    account_label: Optional[str] = None,
    source_label: Optional[str] = None,
    transaction_route: Optional[str] = None,
) -> str:
    """Format owner payment alerts using accurate verification language (never real-time claims on CSV)."""
    ist_dt = timestamp.astimezone(IST)
    time_str = ist_dt.strftime("%d %b %Y, %I:%M %p IST")
    masked_ref = mask_reference(reference)
    src = source_label or "bank statement reconciliation"
    route_line = f"\nDetails: PayTrack {transaction_route}" if transaction_route else ""

    if status in {"confirmed", "settled"}:
        acct_part = f"\nAccount: {account_label}" if account_label else ""
        return (
            f"PAYTRACK - {store_name.upper()}\n\n"
            f"Payment verified: ₹{amount:.2f} received for {store_name}.\n"
            f"Status: Confirmed\n"
            f"Reference: {masked_ref}{acct_part}\n"
            f"Verified from {src}\n"
            f"Confirmed at: {time_str}{route_line}"
        )
    if status in {"failed", "reversed", "refunded"}:
        return (
            f"PAYTRACK - {store_name.upper()}\n\n"
            f"Payment {status}: ₹{amount:.2f}\n"
            f"Status: {status.title()}\n"
            f"Time: {time_str}\n"
            f"Reference: {masked_ref}{route_line}"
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
        details={"phone_masked": mask_reference(rec.phone_e164)},
        commit=False,
    )
    db.commit()
    db.refresh(rec)
    return rec


def _validate_push_endpoint(endpoint: str) -> str:
    cleaned = endpoint.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise ValidationError("Push subscription endpoint must use a valid HTTPS origin")
    host = parsed.hostname.lower()
    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local"):
        raise ValidationError("Push endpoint hostname cannot target loopback or local hosts")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise ValidationError("Push endpoint cannot target private or link-local IP addresses")
    except ValueError:
        pass
    return cleaned


def to_push_subscription_out(sub: PushSubscription) -> PushSubscriptionOut:
    parsed = urlparse(sub.endpoint)
    origin = f"{parsed.scheme}://{parsed.netloc}" if parsed.netloc else "https://push"
    tail = sub.endpoint[-8:] if len(sub.endpoint) > 8 else "****"
    return PushSubscriptionOut(
        id=sub.id,
        store_id=sub.store_id,
        user_id=sub.user_id,
        endpoint_preview=f"{origin}/...{tail}",
        device_label=sub.device_label,
        is_active=sub.is_active,
        last_used_at=sub.last_used_at,
        last_error=sub.last_error,
        created_at=sub.created_at,
    )


def register_push_subscription(
    db: Session,
    *,
    store: Store,
    user_id: uuid.UUID,
    data: PushSubscriptionCreate,
) -> PushSubscription:
    """Securely register or reactivate a browser Web Push subscription for this owner & store."""
    endpoint = _validate_push_endpoint(data.endpoint)
    ep_hash = hashlib.sha256(endpoint.encode("utf-8")).hexdigest()

    existing = db.scalar(
        select(PushSubscription).where(
            PushSubscription.user_id == user_id,
            PushSubscription.endpoint_hash == ep_hash,
        )
    )
    if existing:
        if existing.store_id != store.id:
            raise ValidationError("Push subscription belongs to another store")
        existing.p256dh_key = data.p256dh_key.strip()
        existing.auth_secret = data.auth_secret.strip()
        existing.device_label = data.device_label.strip()
        existing.user_agent = data.user_agent
        existing.is_active = True
        existing.last_error = None
        sub = existing
    else:
        sub = PushSubscription(
            store_id=store.id,
            user_id=user_id,
            endpoint=endpoint,
            endpoint_hash=ep_hash,
            p256dh_key=data.p256dh_key.strip(),
            auth_secret=data.auth_secret.strip(),
            device_label=data.device_label.strip(),
            user_agent=data.user_agent,
            is_active=True,
        )
        db.add(sub)
        db.flush()

    record_audit_event(
        db,
        action="notifications.push_subscribed",
        resource_type="push_subscription",
        resource_id=str(sub.id),
        store_id=store.id,
        user_id=user_id,
        details={"device_label": sub.device_label},
        commit=False,
    )
    db.commit()
    db.refresh(sub)
    return sub


def delete_push_subscription(
    db: Session,
    *,
    store: Store,
    user_id: uuid.UUID,
    subscription_id: uuid.UUID,
) -> None:
    """Remove an owner push subscription after strict store + owner validation."""
    sub = db.scalar(
        select(PushSubscription).where(
            PushSubscription.id == subscription_id,
            PushSubscription.store_id == store.id,
            PushSubscription.user_id == user_id,
        )
    )
    if not sub:
        raise NotFoundError("Push subscription not found")
    record_audit_event(
        db,
        action="notifications.push_unsubscribed",
        resource_type="push_subscription",
        resource_id=str(sub.id),
        store_id=store.id,
        user_id=user_id,
        details={"device_label": sub.device_label},
        commit=False,
    )
    db.delete(sub)
    db.commit()


def record_payment_confirmed_outbox_event(
    db: Session,
    *,
    store: Store,
    transaction: Transaction,
    confirmed_at: Optional[datetime] = None,
) -> Optional[NotificationOutboxEvent]:
    """Create canonical 'payment.confirmed' outbox event INSIDE the caller's DB transaction."""
    if transaction.is_demo:
        return None
    if transaction.status not in {"confirmed", "settled"}:
        return None
    if (
        transaction.reconciliation_status == "unreconciled"
        and transaction.evidence_source not in AUTHORITATIVE_EVIDENCE_SOURCES
    ):
        return None

    pref = db.scalar(
        select(NotificationPreference).where(NotificationPreference.store_id == store.id)
    )
    if pref and not pref.notify_on_confirmed:
        return None

    event_type = "payment.confirmed"
    event_key = f"{event_type}:{transaction.id}"
    existing = db.scalar(
        select(NotificationOutboxEvent).where(
            NotificationOutboxEvent.transaction_id == transaction.id,
            NotificationOutboxEvent.event_type == event_type,
        )
    )
    if existing:
        return None

    account = None
    if transaction.receiving_account_id:
        account = db.scalar(
            select(ReceivingAccount).where(
                ReceivingAccount.id == transaction.receiving_account_id,
                ReceivingAccount.store_id == store.id,
            )
        )

    verified_ts = confirmed_at or datetime.now(timezone.utc)
    src_label = VERIFICATION_SOURCE_LABELS.get(
        transaction.evidence_source, "bank statement reconciliation"
    )
    ref_masked = mask_reference(transaction.external_utr or transaction.internal_reference)
    acct_masked = _format_masked_account(account)
    route = f"/transactions/{transaction.id}"
    msg_body = format_payment_alert(
        store_name=store.name,
        amount=transaction.amount,
        status=transaction.status,
        timestamp=verified_ts,
        reference=transaction.external_utr or transaction.internal_reference,
        account_label=acct_masked,
        source_label=src_label,
        transaction_route=route,
    )
    payload = {
        "event": event_type,
        "store_name": store.name,
        "amount_inr": f"{transaction.amount:.2f}",
        "confirmed_at_utc": verified_ts.isoformat(),
        "confirmed_at_ist": verified_ts.astimezone(IST).strftime("%d %b %Y, %I:%M %p IST"),
        "reference_masked": ref_masked,
        "receiving_account_masked": acct_masked,
        "source": src_label,
        "transaction_id": str(transaction.id),
        "route": route,
        "message_body": msg_body,
    }

    evt = NotificationOutboxEvent(
        store_id=store.id,
        owner_id=store.owner_id,
        transaction_id=transaction.id,
        event_type=event_type,
        event_key=event_key,
        payload_json=payload,
        status="pending",
    )
    try:
        with db.begin_nested():
            db.add(evt)
            db.flush()
    except IntegrityError:
        return None
    return evt


def _is_job_eligible_for_delivery(
    db: Session,
    *,
    job: NotificationJob,
    recipient: Optional[NotificationRecipient] = None,
    push_sub: Optional[PushSubscription] = None,
) -> tuple[bool, Optional[str]]:
    """Verify recipient/subscription and store preferences still permit sending this job."""
    pref = db.scalar(
        select(NotificationPreference).where(NotificationPreference.store_id == job.store_id)
    )

    if job.channel == "push":
        if not push_sub or not push_sub.is_active:
            return False, "Browser push subscription is inactive or removed."
        if pref and not pref.push_enabled:
            return False, "Push notifications were disabled prior to delivery."
        return True, None

    if not recipient or not recipient.is_active:
        return False, "Recipient was deactivated prior to delivery."

    if not pref:
        return True, None

    if job.channel == "sms":
        if not pref.sms_enabled or not recipient.channel_sms_enabled:
            return False, "SMS notifications were disabled prior to delivery."
    elif job.channel == "whatsapp":
        if not pref.whatsapp_enabled or not recipient.channel_whatsapp_enabled:
            return False, "WhatsApp notifications were disabled prior to delivery."
        if not recipient.whatsapp_opted_in:
            return False, "Recipient WhatsApp opt-in is not active."
    return True, None


def execute_notification_job(
    db: Session,
    *,
    job: NotificationJob,
    recipient: Optional[NotificationRecipient] = None,
    push_sub: Optional[PushSubscription] = None,
    simulate_failure: bool = False,
    allow_failed_retry: bool = False,
    allow_uncertain_retry: bool = False,
) -> NotificationJob:
    """Atomically claim and execute a notification job attempt, preserving delivery logs."""
    if job.status in TERMINAL_JOB_STATUSES:
        raise ValidationError(f"Notification job in terminal status '{job.status}' cannot be executed")

    if recipient is None and job.recipient_id:
        recipient = db.scalar(
            select(NotificationRecipient).where(NotificationRecipient.id == job.recipient_id)
        )
    if push_sub is None and job.push_subscription_id:
        push_sub = db.scalar(
            select(PushSubscription).where(PushSubscription.id == job.push_subscription_id)
        )

    allowed_claim = set(CLAIMABLE_JOB_STATUSES)
    if allow_failed_retry:
        allowed_claim.add("failed")
    if allow_uncertain_retry:
        allowed_claim.add("delivery_uncertain")

    if job.status not in allowed_claim:
        db.refresh(job)
        return job

    validate_notification_transition(job.status, "sending")

    if job.event_type != "test":
        eligible, reason = _is_job_eligible_for_delivery(
            db, job=job, recipient=recipient, push_sub=push_sub
        )
        if not eligible:
            db.execute(
                update(NotificationJob)
                .where(NotificationJob.id == job.id, NotificationJob.status.in_(list(allowed_claim)))
                .values(
                    status="cancelled",
                    last_error=reason,
                    next_retry_at=None,
                    updated_at=datetime.now(timezone.utc),
                )
            )
            db.commit()
            db.refresh(job)
            return job

    now = datetime.now(timezone.utc)
    claim_stmt = (
        update(NotificationJob)
        .where(
            NotificationJob.id == job.id,
            NotificationJob.status.in_(list(allowed_claim)),
        )
        .values(
            status="sending",
            claimed_at=now,
            attempt_count=NotificationJob.attempt_count + 1,
            updated_at=now,
        )
    )
    claim_res = db.execute(claim_stmt)
    db.commit()
    db.refresh(job)

    if claim_res.rowcount != 1:
        return job

    if simulate_failure:
        result = DeliveryResult(
            success=False,
            provider_name=f"simulated_{job.channel}",
            status="failed",
            error_code="SIMULATED_GATEWAY_TIMEOUT",
            error_message="Simulated delivery failure for retry & failure-tracking verification.",
        )
    elif job.channel == "push":
        if not push_sub or not push_sub.is_active:
            result = DeliveryResult(
                success=False,
                provider_name="web_push_vapid",
                status="failed",
                error_code="INVALID_PUSH_SUBSCRIPTION",
                error_message="Push subscription is inactive or deleted.",
            )
        else:
            outbox_payload = None
            if job.outbox_event_id:
                evt = db.scalar(
                    select(NotificationOutboxEvent).where(
                        NotificationOutboxEvent.id == job.outbox_event_id
                    )
                )
                if evt:
                    outbox_payload = {
                        "title": f"PayTrack — {evt.payload_json.get('store_name', 'Payment Verified')}",
                        "body": job.message_body,
                        "url": evt.payload_json.get("route", "/notifications"),
                        "event_id": str(evt.id),
                    }
            result = WebPushAdapter().send(
                message_body=job.message_body,
                endpoint=push_sub.endpoint,
                p256dh_key=push_sub.p256dh_key,
                auth_secret=push_sub.auth_secret,
                payload_data=outbox_payload,
            )
    elif job.channel == "sms":
        if not recipient:
            result = DeliveryResult(
                success=False,
                provider_name="indian_dlt_sms",
                status="failed",
                error_code="RECIPIENT_MISSING",
                error_message="SMS recipient not found.",
            )
        else:
            result = DLTSMSAdapter().send(
                recipient_phone=recipient.phone_e164,
                message_body=job.message_body,
                template_name=job.template_name,
            )
    elif job.channel == "whatsapp":
        if not recipient:
            result = DeliveryResult(
                success=False,
                provider_name="whatsapp_cloud_api",
                status="failed",
                error_code="RECIPIENT_MISSING",
                error_message="WhatsApp recipient not found.",
            )
        elif not recipient.whatsapp_opted_in:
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
        # Provider accepted request -> status 'sent' (never falsely claim 'delivered' until DLR/confirm)
        job.status = "sent"
        job.provider_message_id = result.provider_message_id
        job.last_error = None
        job.next_retry_at = None
        job.claimed_at = None
        if job.channel == "push" and push_sub:
            push_sub.last_used_at = datetime.now(timezone.utc)
            push_sub.last_error = None
    else:
        job.last_error = result.error_message
        job.claimed_at = None
        if (
            job.channel == "push"
            and push_sub
            and result.response_payload.get("deactivate_subscription")
        ):
            push_sub.is_active = False
            push_sub.last_error = result.error_message
            job.status = "failed"
            job.next_retry_at = None
        elif job.attempt_count < job.max_attempts:
            backoff_seconds = min(3600, 60 * (2 ** (job.attempt_count - 1)))
            job.status = "retrying"
            job.next_retry_at = datetime.now(timezone.utc) + timedelta(seconds=backoff_seconds)
        else:
            job.status = "failed"
            job.next_retry_at = None

    db.commit()
    db.refresh(job)
    return job


def process_whatsapp_delivery_status_webhook(db: Session, payload: dict[str, Any]) -> int:
    """Update sent WhatsApp jobs to delivered or failed when verified Meta webhook events arrive."""
    updated_count = 0
    for entry in payload.get("entry", []) or []:
        for change in entry.get("changes", []) or []:
            value = change.get("value") or {}
            for st in value.get("statuses", []) or []:
                msg_id = st.get("id")
                wa_status = st.get("status")
                if not msg_id or not wa_status:
                    continue
                job = db.scalar(
                    select(NotificationJob).where(
                        NotificationJob.channel == "whatsapp",
                        NotificationJob.provider_message_id == msg_id,
                    )
                )
                if not job:
                    continue
                if wa_status == "delivered" and job.status == "sent":
                    validate_notification_transition(job.status, "delivered")
                    job.status = "delivered"
                    job.delivered_at = datetime.now(timezone.utc)
                    db.add(
                        NotificationDeliveryLog(
                            job_id=job.id,
                            attempt_number=job.attempt_count,
                            channel="whatsapp",
                            provider_name="whatsapp_cloud_api",
                            provider_status="delivered",
                            provider_message_id=msg_id,
                            response_payload={"webhook_status": "delivered"},
                        )
                    )
                    updated_count += 1
                elif wa_status == "failed" and job.status in {"sent", "sending"}:
                    errs = st.get("errors") or [{}]
                    err_title = str(errs[0].get("title") or "WhatsApp delivery failed")[:240]
                    job.status = "failed"
                    job.last_error = err_title
                    db.add(
                        NotificationDeliveryLog(
                            job_id=job.id,
                            attempt_number=job.attempt_count,
                            channel="whatsapp",
                            provider_name="whatsapp_cloud_api",
                            provider_status="failed",
                            provider_message_id=msg_id,
                            error_code="WHATSAPP_DELIVERY_FAILED",
                            error_message=err_title,
                            response_payload={"webhook_status": "failed"},
                        )
                    )
                    updated_count += 1
    if updated_count > 0:
        db.commit()
    return updated_count


def _compute_dispatch_backoff(dispatch_attempts: int) -> int:
    """Bounded exponential backoff in seconds for Celery broker dispatch retries."""
    return min(3600, 30 * (2 ** max(0, dispatch_attempts - 1)))


def _enqueue_celery_job(db: Session, job: NotificationJob) -> bool:
    """Attempt to dispatch a queued job to Celery, recording dispatch_attempts and backoff on error."""
    from app.workers.celery_app import dispatch_notification_job_task

    settings = get_settings()
    if not settings.celery_enabled:
        job.last_error = (
            "Celery background worker disabled in this deployment (CELERY_ENABLED=false); "
            "queued for on-demand dispatch."
        )
        db.commit()
        db.refresh(job)
        return False

    now = datetime.now(timezone.utc)
    expected_attempts = job.dispatch_attempts
    next_attempt_num = expected_attempts + 1

    reserve_res = db.execute(
        update(NotificationJob)
        .where(
            NotificationJob.id == job.id,
            NotificationJob.status == "queued",
            NotificationJob.dispatch_attempts == expected_attempts,
        )
        .values(
            dispatch_attempts=next_attempt_num,
            next_retry_at=now + timedelta(seconds=_compute_dispatch_backoff(next_attempt_num)),
            updated_at=now,
        )
    )
    db.commit()
    if reserve_res.rowcount != 1:
        db.refresh(job)
        return False

    db.refresh(job)
    try:
        dispatch_notification_job_task.delay(str(job.id))
        job.next_retry_at = None
        job.last_error = None
        db.commit()
        db.refresh(job)
        return True
    except Exception as exc:
        err_msg = f"Broker dispatch failed: {str(exc)[:240]}"
        job.last_error = err_msg
        if job.dispatch_attempts >= settings.notification_max_dispatch_attempts:
            job.status = "failed"
            job.next_retry_at = None
        else:
            backoff = _compute_dispatch_backoff(job.dispatch_attempts)
            job.next_retry_at = datetime.now(timezone.utc) + timedelta(seconds=backoff)
        db.commit()
        db.refresh(job)
        logger.warning(
            "celery_dispatch_unavailable",
            job_id=str(job.id),
            dispatch_attempts=job.dispatch_attempts,
            status=job.status,
            error=str(exc),
        )
        return False


def recover_pending_outbox_events(db: Session) -> int:
    """Recover pending payment.confirmed outbox events stranded after commit."""
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(seconds=5)
    pending_events = db.scalars(
        select(NotificationOutboxEvent)
        .where(
            NotificationOutboxEvent.status == "pending",
            NotificationOutboxEvent.created_at <= cutoff,
        )
        .order_by(NotificationOutboxEvent.created_at.asc())
        .limit(50)
    ).all()

    dispatched = 0
    for evt in pending_events:
        store = db.scalar(select(Store).where(Store.id == evt.store_id))
        txn = db.scalar(select(Transaction).where(Transaction.id == evt.transaction_id))
        if not store or not txn:
            evt.status = "failed"
            evt.last_error = "Associated store or transaction not found."
            db.commit()
            continue
        dispatch_transaction_notifications(
            db, store=store, transaction=txn, outbox_event=evt, dispatch_async=True
        )
        dispatched += 1
    return dispatched


def recover_queued_notifications(db: Session) -> dict[str, int]:
    """Recover queued jobs stranded by broker failure without flooding Redis."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    stale_cutoff = now - timedelta(seconds=settings.notification_stale_queued_seconds)

    due_jobs = db.scalars(
        select(NotificationJob)
        .where(
            NotificationJob.status == "queued",
            or_(
                and_(
                    NotificationJob.next_retry_at.is_not(None),
                    NotificationJob.next_retry_at <= now,
                ),
                and_(
                    NotificationJob.next_retry_at.is_(None),
                    NotificationJob.created_at <= stale_cutoff,
                ),
            ),
        )
        .order_by(NotificationJob.created_at.asc())
        .limit(100)
    ).all()

    enqueued = 0
    failed = 0
    cancelled = 0
    for job in due_jobs:
        if job.dispatch_attempts >= settings.notification_max_dispatch_attempts:
            res = db.execute(
                update(NotificationJob)
                .where(NotificationJob.id == job.id, NotificationJob.status == "queued")
                .values(
                    status="failed",
                    next_retry_at=None,
                    last_error=job.last_error or "Max broker dispatch attempts exceeded.",
                    updated_at=now,
                )
            )
            db.commit()
            if res.rowcount == 1:
                failed += 1
            continue

        rec = (
            db.scalar(select(NotificationRecipient).where(NotificationRecipient.id == job.recipient_id))
            if job.recipient_id
            else None
        )
        push_sub = (
            db.scalar(select(PushSubscription).where(PushSubscription.id == job.push_subscription_id))
            if job.push_subscription_id
            else None
        )
        if job.channel != "push" and not rec:
            db.execute(
                update(NotificationJob)
                .where(NotificationJob.id == job.id, NotificationJob.status == "queued")
                .values(status="cancelled", last_error="Recipient deleted.", next_retry_at=None)
            )
            db.commit()
            cancelled += 1
            continue
        if job.channel == "push" and not push_sub:
            db.execute(
                update(NotificationJob)
                .where(NotificationJob.id == job.id, NotificationJob.status == "queued")
                .values(status="cancelled", last_error="Push subscription removed.", next_retry_at=None)
            )
            db.commit()
            cancelled += 1
            continue

        eligible, reason = _is_job_eligible_for_delivery(
            db, job=job, recipient=rec, push_sub=push_sub
        )
        if not eligible:
            db.execute(
                update(NotificationJob)
                .where(NotificationJob.id == job.id, NotificationJob.status == "queued")
                .values(status="cancelled", last_error=reason, next_retry_at=None)
            )
            db.commit()
            cancelled += 1
            continue

        if _enqueue_celery_job(db, job):
            enqueued += 1
        else:
            if job.status == "failed":
                failed += 1
            break

    return {"enqueued": enqueued, "failed": failed, "cancelled": cancelled}


def recover_stale_sending_notifications(db: Session) -> int:
    """Transition expired 'sending' jobs to 'delivery_uncertain' instead of blind re-send."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(seconds=settings.notification_stale_sending_seconds)

    stale_jobs = db.scalars(
        select(NotificationJob).where(
            NotificationJob.status == "sending",
            or_(
                and_(NotificationJob.claimed_at.is_not(None), NotificationJob.claimed_at <= cutoff),
                and_(NotificationJob.claimed_at.is_(None), NotificationJob.updated_at <= cutoff),
            ),
        )
    ).all()

    recovered = 0
    for job in stale_jobs:
        msg = (
            "Worker claim expired before outcome was persisted; external delivery status is uncertain. "
            "Manual review required before resending."
        )
        res = db.execute(
            update(NotificationJob)
            .where(
                NotificationJob.id == job.id,
                NotificationJob.status == "sending",
            )
            .values(
                status="delivery_uncertain",
                claimed_at=None,
                next_retry_at=None,
                last_error=msg,
                updated_at=now,
            )
        )
        if res.rowcount == 1:
            db.add(
                NotificationDeliveryLog(
                    job_id=job.id,
                    attempt_number=job.attempt_count,
                    channel=job.channel,
                    provider_name="paytrack_recovery",
                    provider_status="delivery_uncertain",
                    error_code="WORKER_CLAIM_EXPIRED",
                    error_message=msg,
                    response_payload={"recovered_at": now.isoformat()},
                )
            )
            db.commit()
            recovered += 1
        else:
            db.rollback()

    return recovered


def resolve_uncertain_notification(
    db: Session,
    *,
    store: Store,
    job_id: uuid.UUID,
    user_id: uuid.UUID,
    resolution: str,
) -> NotificationJob:
    """Allow store owner to resolve an ambiguous delivery_uncertain job as sent or cancelled."""
    if resolution not in {"sent", "cancelled"}:
        raise ValidationError("Resolution must be 'sent' or 'cancelled'")

    job = db.scalar(
        select(NotificationJob).where(
            NotificationJob.id == job_id,
            NotificationJob.store_id == store.id,
        )
    )
    if not job:
        raise NotFoundError("Notification job not found")
    if job.status != "delivery_uncertain":
        raise ValidationError("Only 'delivery_uncertain' jobs can be manually resolved")

    validate_notification_transition(job.status, resolution)
    job.status = resolution
    if resolution == "sent":
        job.last_error = None
    record_audit_event(
        db,
        action="notifications.uncertain_resolved",
        resource_type="notification_job",
        resource_id=str(job.id),
        store_id=store.id,
        user_id=user_id,
        details={"resolution": resolution},
        commit=False,
    )
    db.commit()
    db.refresh(job)
    return job


def _dispatch_jobs(
    db: Session,
    jobs: list[NotificationJob],
    *,
    dispatch_async: bool,
) -> None:
    broker_down = False
    for job in jobs:
        db.refresh(job)
        if dispatch_async:
            if not broker_down:
                ok = _enqueue_celery_job(db, job)
                if not ok:
                    broker_down = True
            else:
                now = datetime.now(timezone.utc)
                job.next_retry_at = now + timedelta(seconds=_compute_dispatch_backoff(1))
                job.last_error = "Deferred due to unavailable Celery broker."
                db.commit()
                db.refresh(job)
        else:
            execute_notification_job(db, job=job)


def dispatch_transaction_notifications(
    db: Session,
    *,
    store: Store,
    transaction: Transaction,
    outbox_event: Optional[NotificationOutboxEvent] = None,
    dispatch_async: bool = True,
) -> list[NotificationJob]:
    """Idempotently fan out transaction alerts across enabled channels (Push, WhatsApp, SMS)."""
    if transaction.is_demo:
        return []

    persisted_txn = db.scalar(
        select(Transaction).where(
            Transaction.id == transaction.id,
            Transaction.store_id == store.id,
            Transaction.deleted_at.is_(None),
        )
    )
    if not persisted_txn:
        return []

    pref = get_or_create_preferences(db, store_id=store.id)
    if persisted_txn.status in {"confirmed", "settled"}:
        if not pref.notify_on_confirmed:
            if outbox_event:
                outbox_event.status = "skipped"
                outbox_event.processed_at = datetime.now(timezone.utc)
                db.commit()
            return []
        event_type = "payment_confirmed"
        tpl = "confirmed"
        if outbox_event is None:
            outbox_event = db.scalar(
                select(NotificationOutboxEvent).where(
                    NotificationOutboxEvent.transaction_id == persisted_txn.id,
                    NotificationOutboxEvent.event_type == "payment.confirmed",
                )
            )
            if outbox_event is None:
                outbox_event = record_payment_confirmed_outbox_event(
                    db, store=store, transaction=persisted_txn
                )
                if outbox_event:
                    db.commit()
                    db.refresh(outbox_event)
    elif persisted_txn.status == "detected":
        if not pref.notify_on_detected:
            return []
        event_type = "payment_detected"
        tpl = "detected"
    elif persisted_txn.status in {"failed", "reversed", "refunded"}:
        if not pref.notify_on_failed_reversal:
            return []
        event_type = f"payment_{persisted_txn.status}"
        tpl = "confirmed"
    else:
        return []

    if outbox_event and outbox_event.payload_json.get("message_body"):
        body = str(outbox_event.payload_json["message_body"])
    else:
        acct = (
            db.scalar(
                select(ReceivingAccount).where(
                    ReceivingAccount.id == persisted_txn.receiving_account_id,
                    ReceivingAccount.store_id == store.id,
                )
            )
            if persisted_txn.receiving_account_id
            else None
        )
        body = format_payment_alert(
            store_name=store.name,
            amount=persisted_txn.amount,
            status=persisted_txn.status,
            timestamp=persisted_txn.transaction_timestamp,
            reference=persisted_txn.external_utr or persisted_txn.internal_reference,
            account_label=_format_masked_account(acct),
            source_label=VERIFICATION_SOURCE_LABELS.get(
                persisted_txn.evidence_source, "bank statement reconciliation"
            ),
            transaction_route=f"/transactions/{persisted_txn.id}",
        )

    created_jobs: list[NotificationJob] = []

    # 1) Owner Browser Push channel
    if pref.push_enabled:
        subs = list(
            db.scalars(
                select(PushSubscription).where(
                    PushSubscription.store_id == store.id,
                    PushSubscription.user_id == store.owner_id,
                    PushSubscription.is_active.is_(True),
                )
            ).all()
        )
        for sub in subs:
            dedupe = f"txn:{persisted_txn.id}:evt:{event_type}:ch:push:sub:{sub.id}"
            if db.scalar(select(NotificationJob.id).where(NotificationJob.dedupe_key == dedupe)):
                continue
            job = NotificationJob(
                store_id=store.id,
                transaction_id=persisted_txn.id,
                outbox_event_id=outbox_event.id if outbox_event else None,
                push_subscription_id=sub.id,
                dedupe_key=dedupe,
                channel="push",
                event_type=event_type,
                template_name=tpl,
                message_body=body,
                status="queued",
                max_attempts=max(1, pref.max_retries),
            )
            try:
                with db.begin_nested():
                    db.add(job)
                    db.flush()
                created_jobs.append(job)
            except IntegrityError:
                continue

    # 2) SMS & WhatsApp recipient channels
    recipients = list(
        db.scalars(
            select(NotificationRecipient).where(
                NotificationRecipient.store_id == store.id,
                NotificationRecipient.is_active.is_(True),
            )
        ).all()
    )
    for rec in recipients:
        channels: list[str] = []
        if pref.sms_enabled and rec.channel_sms_enabled:
            channels.append("sms")
        if pref.whatsapp_enabled and rec.channel_whatsapp_enabled and rec.whatsapp_opted_in:
            channels.append("whatsapp")

        for ch in channels:
            dedupe = f"txn:{persisted_txn.id}:evt:{event_type}:ch:{ch}:rec:{rec.id}"
            existing = db.scalar(
                select(NotificationJob).where(
                    or_(
                        NotificationJob.dedupe_key == dedupe,
                        and_(
                            NotificationJob.store_id == store.id,
                            NotificationJob.transaction_id == persisted_txn.id,
                            NotificationJob.recipient_id == rec.id,
                            NotificationJob.channel == ch,
                            NotificationJob.event_type == event_type,
                        ),
                    )
                )
            )
            if existing:
                continue

            job = NotificationJob(
                store_id=store.id,
                transaction_id=persisted_txn.id,
                outbox_event_id=outbox_event.id if outbox_event else None,
                recipient_id=rec.id,
                dedupe_key=dedupe,
                channel=ch,
                event_type=event_type,
                template_name=tpl,
                message_body=body,
                status="queued",
                max_attempts=max(1, pref.max_retries),
            )
            try:
                with db.begin_nested():
                    db.add(job)
                    db.flush()
                created_jobs.append(job)
            except IntegrityError:
                continue

    if outbox_event:
        outbox_event.status = "dispatched"
        outbox_event.processed_at = datetime.now(timezone.utc)
        outbox_event.dispatch_attempts += 1

    if not created_jobs:
        if outbox_event:
            db.commit()
        return []

    db.commit()
    _dispatch_jobs(db, created_jobs, dispatch_async=dispatch_async)
    return created_jobs


def send_test_notification(
    db: Session,
    *,
    store: Store,
    user_id: uuid.UUID,
    channel: str,
    recipient_id: Optional[uuid.UUID] = None,
    push_subscription_id: Optional[uuid.UUID] = None,
    simulate_failure: bool = False,
) -> NotificationJob:
    """Trigger a test notification for a configured recipient or browser push device."""
    pref = get_or_create_preferences(db, store_id=store.id)
    rec = None
    sub = None

    if channel == "push":
        if push_subscription_id:
            sub = db.scalar(
                select(PushSubscription).where(
                    PushSubscription.id == push_subscription_id,
                    PushSubscription.store_id == store.id,
                    PushSubscription.user_id == user_id,
                )
            )
        else:
            sub = db.scalar(
                select(PushSubscription).where(
                    PushSubscription.store_id == store.id,
                    PushSubscription.user_id == user_id,
                    PushSubscription.is_active.is_(True),
                )
            )
        if not sub:
            raise NotFoundError("Active owner push subscription not found")
    else:
        if not recipient_id:
            raise ValidationError("recipient_id is required for SMS or WhatsApp test notifications")
        rec = db.scalar(
            select(NotificationRecipient).where(
                NotificationRecipient.id == recipient_id,
                NotificationRecipient.store_id == store.id,
            )
        )
        if not rec:
            raise NotFoundError("Notification recipient not found")

    body = (
        f"PAYTRACK - {store.name.upper()}\n\n"
        f"Test notification for {channel.upper()} channel.\n"
        f"No real payment was processed."
    )
    job = NotificationJob(
        store_id=store.id,
        recipient_id=rec.id if rec else None,
        push_subscription_id=sub.id if sub else None,
        dedupe_key=f"test:{uuid.uuid4()}",
        channel=channel,
        event_type="test",
        template_name="confirmed",
        message_body=body,
        status="queued",
        max_attempts=max(1, pref.max_retries),
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    execute_notification_job(
        db,
        job=job,
        recipient=rec,
        push_sub=sub,
        simulate_failure=simulate_failure,
    )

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

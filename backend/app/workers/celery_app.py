"""Celery application and background notification dispatch, outbox, and recovery tasks."""

import uuid
from datetime import datetime, timezone

from celery import Celery
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models.notification import NotificationJob, NotificationRecipient, PushSubscription
from app.services.notification_service import (
    CLAIMABLE_JOB_STATUSES,
    execute_notification_job,
    recover_pending_outbox_events,
    recover_queued_notifications,
    recover_stale_sending_notifications,
)

settings = get_settings()

celery_app = Celery(
    "paytrack",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
)
celery_app.conf.update(
    timezone=settings.timezone,
    enable_utc=True,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    beat_schedule={
        "retry-pending-notifications-every-minute": {
            "task": "app.workers.celery_app.retry_failed_notifications",
            "schedule": 60.0,
        }
    },
)


def process_notification_job_id(db, job_id: str) -> str:
    """Idempotently execute a single queued/retrying notification job across Push, SMS, or WhatsApp."""
    try:
        parsed_id = uuid.UUID(str(job_id))
    except ValueError:
        return "invalid_id"
    job = db.scalar(select(NotificationJob).where(NotificationJob.id == parsed_id))
    if not job:
        return "not_found"
    if job.status not in CLAIMABLE_JOB_STATUSES:
        return f"skipped:{job.status}"

    rec = None
    sub = None
    if job.channel == "push":
        if job.push_subscription_id:
            sub = db.scalar(
                select(PushSubscription).where(PushSubscription.id == job.push_subscription_id)
            )
        if not sub:
            return "push_subscription_not_found"
    else:
        if job.recipient_id:
            rec = db.scalar(
                select(NotificationRecipient).where(NotificationRecipient.id == job.recipient_id)
            )
        if not rec:
            return "recipient_not_found"

    updated = execute_notification_job(db, job=job, recipient=rec, push_sub=sub)
    return updated.status


def run_recovery_and_retry_sweep(db) -> dict[str, int]:
    """Execute outbox recovery, stale-sending recovery, queued-broker recovery, and due retrying jobs."""
    outbox_recovered = recover_pending_outbox_events(db)
    stale_recovered = recover_stale_sending_notifications(db)
    queued_stats = recover_queued_notifications(db)

    now = datetime.now(timezone.utc)
    retried = 0
    jobs = db.scalars(
        select(NotificationJob).where(
            NotificationJob.status == "retrying",
            NotificationJob.next_retry_at <= now,
        )
    ).all()
    for job in jobs:
        rec = (
            db.scalar(
                select(NotificationRecipient).where(NotificationRecipient.id == job.recipient_id)
            )
            if job.recipient_id
            else None
        )
        sub = (
            db.scalar(
                select(PushSubscription).where(PushSubscription.id == job.push_subscription_id)
            )
            if job.push_subscription_id
            else None
        )
        if (job.channel == "push" and sub) or (job.channel != "push" and rec):
            execute_notification_job(db, job=job, recipient=rec, push_sub=sub)
            retried += 1

    return {
        "outbox_recovered": outbox_recovered,
        "stale_sending_uncertain": stale_recovered,
        "queued_re_enqueued": queued_stats["enqueued"],
        "queued_failed": queued_stats["failed"],
        "queued_cancelled": queued_stats["cancelled"],
        "retrying_processed": retried,
    }


@celery_app.task(name="app.workers.celery_app.dispatch_notification_job_task")
def dispatch_notification_job_task(job_id: str) -> str:
    """Execute a queued notification job asynchronously and idempotently."""
    with SessionLocal() as db:
        return process_notification_job_id(db, job_id)


@celery_app.task(name="app.workers.celery_app.retry_failed_notifications")
def retry_failed_notifications() -> int:
    """Run periodic notification outbox, recovery, and retry sweep."""
    with SessionLocal() as db:
        summary = run_recovery_and_retry_sweep(db)
        return (
            summary["outbox_recovered"]
            + summary["retrying_processed"]
            + summary["queued_re_enqueued"]
            + summary["stale_sending_uncertain"]
        )

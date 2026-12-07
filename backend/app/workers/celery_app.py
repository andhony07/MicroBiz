"""Celery application and background notification retry / daily summary tasks."""

from celery import Celery
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models.notification import NotificationJob, NotificationRecipient
from app.services.notification_service import execute_notification_job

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


@celery_app.task(name="app.workers.celery_app.dispatch_notification_job_task")
def dispatch_notification_job_task(job_id: str) -> str:
    """Execute a queued notification job asynchronously."""
    with SessionLocal() as db:
        job = db.scalar(select(NotificationJob).where(NotificationJob.id == job_id))
        if not job:
            return "not_found"
        rec = db.scalar(
            select(NotificationRecipient).where(NotificationRecipient.id == job.recipient_id)
        )
        if not rec:
            return "recipient_not_found"
        execute_notification_job(db, job=job, recipient=rec)
        return job.status


@celery_app.task(name="app.workers.celery_app.retry_failed_notifications")
def retry_failed_notifications() -> int:
    """Process retrying notification jobs whose backoff timer has elapsed."""
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    processed = 0
    with SessionLocal() as db:
        jobs = db.scalars(
            select(NotificationJob).where(
                NotificationJob.status == "retrying",
                NotificationJob.next_retry_at <= now,
            )
        ).all()
        for job in jobs:
            rec = db.scalar(
                select(NotificationRecipient).where(NotificationRecipient.id == job.recipient_id)
            )
            if rec:
                execute_notification_job(db, job=job, recipient=rec)
                processed += 1
    return processed

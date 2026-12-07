"""Notification recipients, preferences, background jobs, and delivery logs."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin, utcnow


class NotificationRecipient(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Phone number configured to receive store payment alerts."""

    __tablename__ = "notification_recipients"
    __table_args__ = (
        UniqueConstraint("store_id", "phone_e164", name="uq_store_recipient_phone"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone_e164: Mapped[str] = mapped_column(String(20), nullable=False)
    channel_sms_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    channel_whatsapp_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    whatsapp_opted_in: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    whatsapp_opt_in_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class NotificationPreference(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Store-level notification preferences and retry policy."""

    __tablename__ = "notification_preferences"

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    notify_on_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notify_on_detected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    notify_on_failed_reversal: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    daily_summary_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    daily_summary_hour_ist: Mapped[int] = mapped_column(Integer, nullable=False, default=21)
    sms_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    whatsapp_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False, default=3)


class NotificationJob(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Queued or processed notification dispatch job."""

    __tablename__ = "notification_jobs"

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True
    )
    transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("transactions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    recipient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("notification_recipients.id", ondelete="CASCADE"),
        nullable=False,
    )
    channel: Mapped[str] = mapped_column(String(20), nullable=False)  # sms | whatsapp | telegram
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    template_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    message_body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="queued", index=True
    )  # queued | sending | sent | delivered | failed | retrying | cancelled
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    provider_message_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    delivery_logs: Mapped[list["NotificationDeliveryLog"]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )


class NotificationDeliveryLog(Base, UUIDPrimaryKeyMixin):
    """Immutable per-attempt delivery log for a notification job."""

    __tablename__ = "notification_delivery_logs"

    job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("notification_jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    channel: Mapped[str] = mapped_column(String(20), nullable=False)
    provider_name: Mapped[str] = mapped_column(String(50), nullable=False)
    provider_status: Mapped[str] = mapped_column(String(40), nullable=False)
    provider_message_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    response_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    job: Mapped["NotificationJob"] = relationship(back_populates="delivery_logs")

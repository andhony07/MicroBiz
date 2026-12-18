"""Notification recipients, preferences, transactional outbox events, push subscriptions, jobs, and delivery logs."""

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
    push_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    sms_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    whatsapp_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False, default=3)


class PushSubscription(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Owner browser Web Push subscription bound strictly to owner user & store."""

    __tablename__ = "push_subscriptions"
    __table_args__ = (
        UniqueConstraint("user_id", "endpoint_hash", name="uq_push_sub_user_endpoint"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    endpoint: Mapped[str] = mapped_column(Text, nullable=False)
    endpoint_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    p256dh_key: Mapped[str] = mapped_column(String(255), nullable=False)
    auth_secret: Mapped[str] = mapped_column(String(255), nullable=False)
    device_label: Mapped[str] = mapped_column(String(120), nullable=False, default="Owner Browser")
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)


class NotificationOutboxEvent(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Transactional outbox record created atomically inside the payment verification transaction."""

    __tablename__ = "notification_outbox_events"
    __table_args__ = (
        UniqueConstraint("transaction_id", "event_type", name="uq_outbox_txn_event_type"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    transaction_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("transactions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    event_type: Mapped[str] = mapped_column(
        String(40), nullable=False, default="payment.confirmed"
    )
    event_key: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="pending", index=True
    )  # pending | dispatched | failed | skipped
    dispatch_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)


class NotificationJob(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Queued or processed notification dispatch job."""

    __tablename__ = "notification_jobs"
    __table_args__ = (
        UniqueConstraint(
            "store_id",
            "transaction_id",
            "recipient_id",
            "channel",
            "event_type",
            name="uq_notif_job_txn_recipient_channel_event",
        ),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True
    )
    transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("transactions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    outbox_event_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("notification_outbox_events.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    recipient_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("notification_recipients.id", ondelete="CASCADE"),
        nullable=True,
    )
    push_subscription_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("push_subscriptions.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    dedupe_key: Mapped[str] = mapped_column(
        String(200), nullable=False, unique=True, default=lambda: f"job:{uuid.uuid4()}"
    )
    channel: Mapped[str] = mapped_column(String(20), nullable=False)  # push | sms | whatsapp
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    template_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    message_body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="queued", index=True
    )  # queued | sending | retrying | sent | delivered | failed | delivery_uncertain | cancelled
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    dispatch_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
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

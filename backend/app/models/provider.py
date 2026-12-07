"""Payment provider configuration and encrypted credential metadata."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, JSON, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin


class PaymentProvider(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Configured payment verification / integration provider."""

    __tablename__ = "payment_providers"
    __table_args__ = (
        UniqueConstraint("store_id", "provider_code", name="uq_store_provider_code"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True
    )
    provider_code: Mapped[str] = mapped_column(
        String(50), nullable=False
    )  # bank_api | statement_import | manual_reconciliation | android_companion
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="unconfigured"
    )  # active | unconfigured | disabled | error
    webhook_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    config_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    credentials: Mapped[list["ProviderCredential"]] = relationship(
        back_populates="provider", cascade="all, delete-orphan"
    )


class ProviderCredential(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Encrypted configuration secrets (encrypted at rest via Fernet, key kept in env)."""

    __tablename__ = "provider_credentials"
    __table_args__ = (
        UniqueConstraint("provider_id", "key_name", name="uq_provider_key_name"),
    )

    provider_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payment_providers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    key_name: Mapped[str] = mapped_column(String(80), nullable=False)
    encrypted_value: Mapped[str] = mapped_column(Text, nullable=False)
    key_hint: Mapped[str] = mapped_column(String(32), nullable=False, default="****")

    provider: Mapped["PaymentProvider"] = relationship(back_populates="credentials")

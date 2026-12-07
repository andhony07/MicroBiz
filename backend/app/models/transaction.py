"""Transaction and immutable transaction evidence models."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import SoftDeleteMixin, TimestampMixin, UUIDPrimaryKeyMixin, utcnow


class Transaction(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin):
    """Core financial transaction record with fixed-precision Decimal arithmetic."""

    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint("amount >= 0", name="ck_transaction_amount_non_negative"),
        UniqueConstraint(
            "store_id", "external_utr", "is_demo", name="uq_store_external_utr_demo"
        ),
        UniqueConstraint("store_id", "idempotency_key", name="uq_store_idempotency_key"),
        Index("ix_transactions_store_ts", "store_id", "transaction_timestamp"),
        Index("ix_transactions_store_status_demo", "store_id", "status", "is_demo"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True
    )
    receiving_account_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("receiving_accounts.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    internal_reference: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False, index=True
    )
    external_utr: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    transaction_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )
    # Status: pending | detected | confirmed | settled | failed | reversed | refunded
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending", index=True)
    # Payment type: customer_payment | other_incoming | refund | reversal | unknown_credit
    payment_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="customer_payment", index=True
    )
    # Evidence source: bank_api | webhook | bank_statement_csv | manual_reconciliation | qr_intent | demo_synthetic
    evidence_source: Mapped[str] = mapped_column(
        String(40), nullable=False, default="manual_reconciliation"
    )
    provider_reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    customer_reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # Reconciliation: unreconciled | matched | disputed | manual_reviewed
    reconciliation_status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="unreconciled"
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    evidence_records: Mapped[list["TransactionEvidence"]] = relationship(
        back_populates="transaction", cascade="all, delete-orphan"
    )


class TransactionEvidence(Base, UUIDPrimaryKeyMixin):
    """Immutable evidence record attached to a transaction."""

    __tablename__ = "transaction_evidence"

    transaction_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("transactions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    evidence_type: Mapped[str] = mapped_column(String(40), nullable=False)
    source_name: Mapped[str] = mapped_column(String(100), nullable=False)
    raw_reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    signature_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    transaction: Mapped["Transaction"] = relationship(back_populates="evidence_records")

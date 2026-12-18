"""Bank statement import batches and reconciliation record models."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import UUIDPrimaryKeyMixin, utcnow


class ReconciliationBatch(Base, UUIDPrimaryKeyMixin):
    """Represents an uploaded bank statement file and its reconciliation summary."""

    __tablename__ = "reconciliation_batches"
    __table_args__ = (
        UniqueConstraint("store_id", "file_hash", name="uq_store_statement_file_hash"),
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
    uploaded_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    source_format: Mapped[str] = mapped_column(String(16), nullable=False, default="csv")
    total_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    matched_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unmatched_credits_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    outgoing_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reversal_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicate_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ambiguous_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    error_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    opening_balance: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    closing_balance: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="uploaded"
    )  # uploaded | previewed | completed | failed
    column_mapping: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    summary: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    records: Mapped[list["ReconciliationRecord"]] = relationship(
        back_populates="batch", cascade="all, delete-orphan"
    )


class ReconciliationRecord(Base, UUIDPrimaryKeyMixin):
    """Individual parsed row from a bank statement."""

    __tablename__ = "reconciliation_records"

    batch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("reconciliation_batches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    transaction_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    value_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    utr_reference: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    direction: Mapped[str] = mapped_column(String(16), nullable=False)  # credit | debit
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    balance: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    classification: Mapped[str] = mapped_column(
        String(32), nullable=False, default="unknown_credit"
    )  # customer_payment | other_incoming | refund | reversal | unknown_credit | outgoing
    match_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="unmatched"
    )  # matched | suggested_match | ambiguous | unmatched | duplicate | ignored | rejected | confirmed
    matched_transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("transactions.id", ondelete="SET NULL"), nullable=True
    )
    candidate_transaction_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list, server_default="[]")
    confidence_score: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("0.00")
    )
    match_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    ledger_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="awaiting_review",
        server_default="awaiting_review",
    )  # awaiting_review | classified | excluded | duplicate_skipped | upi_matched
    ledger_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("financial_ledger_entries.id", ondelete="SET NULL"),
        nullable=True,
    )
    exclusion_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_row: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    batch: Mapped["ReconciliationBatch"] = relationship(back_populates="records")

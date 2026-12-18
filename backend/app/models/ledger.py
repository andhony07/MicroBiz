"""Unified financial ledger model for cash/digital income, expenses, and supplier payments."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.base import SoftDeleteMixin, TimestampMixin, UUIDPrimaryKeyMixin


class FinancialLedgerEntry(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin):
    """Store-scoped income/expense ledger entry with Decimal precision and auditability."""

    __tablename__ = "financial_ledger_entries"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_ledger_amount_positive"),
        CheckConstraint("entry_type IN ('income', 'expense')", name="ck_ledger_entry_type"),
        CheckConstraint("payment_method IN ('cash', 'digital')", name="ck_ledger_payment_method"),
        CheckConstraint(
            "status IN ('recorded', 'pending_review', 'reversed')",
            name="ck_ledger_status",
        ),
        CheckConstraint(
            "source_type IN ('manual_entry', 'imported_statement', 'system_adjustment')",
            name="ck_ledger_source_type",
        ),
        UniqueConstraint(
            "linked_reconciliation_record_id",
            name="uq_ledger_linked_reconciliation_record",
        ),
        Index("ix_ledger_store_date", "store_id", "entry_date"),
        Index("ix_ledger_store_type_method", "store_id", "entry_type", "payment_method"),
        Index("ix_ledger_store_category", "store_id", "category"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    entry_type: Mapped[str] = mapped_column(String(16), nullable=False)  # income | expense
    payment_method: Mapped[str] = mapped_column(String(16), nullable=False)  # cash | digital
    category: Mapped[str] = mapped_column(String(60), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    entry_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    counterparty_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    external_reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    source_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="manual_entry"
    )  # manual_entry | imported_statement | system_adjustment
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="recorded", index=True
    )  # recorded | pending_review | reversed
    linked_transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("transactions.id", ondelete="SET NULL"), nullable=True
    )
    linked_reconciliation_record_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("reconciliation_records.id", ondelete="SET NULL"),
        nullable=True,
    )
    reversal_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reversed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

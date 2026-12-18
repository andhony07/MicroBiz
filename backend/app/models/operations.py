"""Stage 4 models: expense categories, daily cash closings, suppliers, bills, and payments."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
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
from app.models.base import SoftDeleteMixin, TimestampMixin, UUIDPrimaryKeyMixin, utcnow


class ExpenseCategory(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Store-scoped reusable expense category (archivable, protected if referenced)."""

    __tablename__ = "expense_categories"
    __table_args__ = (
        UniqueConstraint("store_id", "slug", name="uq_expense_category_store_slug"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    slug: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    description: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class DailyCashClosing(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Immutable-snapshot daily cash closing record in Asia/Kolkata calendar date."""

    __tablename__ = "daily_cash_closings"
    __table_args__ = (
        CheckConstraint("opening_cash >= 0", name="ck_cash_closing_opening_non_neg"),
        CheckConstraint("cash_income_snapshot >= 0", name="ck_cash_closing_income_non_neg"),
        CheckConstraint("cash_expenses_snapshot >= 0", name="ck_cash_closing_expense_non_neg"),
        CheckConstraint("actual_counted_cash >= 0", name="ck_cash_closing_actual_non_neg"),
        CheckConstraint("status IN ('closed', 'reopened')", name="ck_cash_closing_status"),
        UniqueConstraint("store_id", "business_date", name="uq_daily_cash_closing_store_date"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True
    )
    closed_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    reopened_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    business_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    opening_cash: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    cash_income_snapshot: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    cash_expenses_snapshot: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    expected_closing_cash: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    actual_counted_cash: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    cash_variance: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="closed")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    reopen_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    closed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    reopened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Supplier(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin):
    """Store-scoped supplier / vendor directory entry."""

    __tablename__ = "suppliers"
    __table_args__ = (
        UniqueConstraint("store_id", "name", name="uq_supplier_store_name"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    upi_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    gstin: Mapped[str | None] = mapped_column(String(20), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class SupplierBill(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin):
    """Payable obligation to a supplier (does NOT create an immediate cash expense)."""

    __tablename__ = "supplier_bills"
    __table_args__ = (
        CheckConstraint("total_amount > 0", name="ck_supplier_bill_total_positive"),
        CheckConstraint("paid_amount >= 0", name="ck_supplier_bill_paid_non_neg"),
        CheckConstraint("paid_amount <= total_amount", name="ck_supplier_bill_no_overpay"),
        CheckConstraint(
            "status IN ('unpaid', 'partially_paid', 'paid', 'cancelled')",
            name="ck_supplier_bill_status",
        ),
        Index("ix_supplier_bills_store_due", "store_id", "due_date"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    bill_number: Mapped[str | None] = mapped_column(String(80), nullable=True)
    bill_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    paid_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00"), server_default="0.00"
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="unpaid", index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class SupplierPayment(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Auditable payment against a SupplierBill, linked 1:1 to a FinancialLedgerEntry expense."""

    __tablename__ = "supplier_payments"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_supplier_payment_amount_positive"),
        CheckConstraint("payment_method IN ('cash', 'digital')", name="ck_supplier_payment_method"),
        CheckConstraint("status IN ('recorded', 'reversed')", name="ck_supplier_payment_status"),
        UniqueConstraint("store_id", "idempotency_key", name="uq_supplier_payment_store_idem"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    bill_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("supplier_bills.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    ledger_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("financial_ledger_entries.id", ondelete="SET NULL"),
        nullable=True,
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    payment_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    payment_method: Mapped[str] = mapped_column(String(16), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="recorded", index=True)
    reversal_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reversed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

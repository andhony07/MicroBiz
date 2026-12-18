"""add Stage 4 expense_categories, daily_cash_closings, suppliers, supplier_bills, and supplier_payments

Revision ID: h3c4d5e6f7a8
Revises: g2b3c4d5e6f7
Create Date: 2026-12-17 23:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "h3c4d5e6f7a8"
down_revision = "g2b3c4d5e6f7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "expense_categories",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("slug", sa.String(length=60), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("store_id", "slug", name="uq_expense_category_store_slug"),
    )
    op.create_index("ix_expense_categories_store_id", "expense_categories", ["store_id"])
    op.create_index("ix_expense_categories_slug", "expense_categories", ["slug"])

    op.create_table(
        "daily_cash_closings",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("closed_by", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("reopened_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("business_date", sa.Date(), nullable=False),
        sa.Column("opening_cash", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("cash_income_snapshot", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("cash_expenses_snapshot", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("expected_closing_cash", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("actual_counted_cash", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("cash_variance", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="closed"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("reopen_reason", sa.Text(), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reopened_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("opening_cash >= 0", name="ck_cash_closing_opening_non_neg"),
        sa.CheckConstraint("cash_income_snapshot >= 0", name="ck_cash_closing_income_non_neg"),
        sa.CheckConstraint("cash_expenses_snapshot >= 0", name="ck_cash_closing_expense_non_neg"),
        sa.CheckConstraint("actual_counted_cash >= 0", name="ck_cash_closing_actual_non_neg"),
        sa.CheckConstraint("status IN ('closed', 'reopened')", name="ck_cash_closing_status"),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["closed_by"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["reopened_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("store_id", "business_date", name="uq_daily_cash_closing_store_date"),
    )
    op.create_index("ix_daily_cash_closings_store_id", "daily_cash_closings", ["store_id"])
    op.create_index("ix_daily_cash_closings_business_date", "daily_cash_closings", ["business_date"])

    op.create_table(
        "suppliers",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("phone", sa.String(length=20), nullable=True),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("upi_id", sa.String(length=120), nullable=True),
        sa.Column("gstin", sa.String(length=20), nullable=True),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("store_id", "name", name="uq_supplier_store_name"),
    )
    op.create_index("ix_suppliers_store_id", "suppliers", ["store_id"])

    op.create_table(
        "supplier_bills",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("supplier_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("bill_number", sa.String(length=80), nullable=True),
        sa.Column("bill_date", sa.Date(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("total_amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("paid_amount", sa.Numeric(precision=14, scale=2), nullable=False, server_default="0.00"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="unpaid"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.CheckConstraint("total_amount > 0", name="ck_supplier_bill_total_positive"),
        sa.CheckConstraint("paid_amount >= 0", name="ck_supplier_bill_paid_non_neg"),
        sa.CheckConstraint("paid_amount <= total_amount", name="ck_supplier_bill_no_overpay"),
        sa.CheckConstraint(
            "status IN ('unpaid', 'partially_paid', 'paid', 'cancelled')",
            name="ck_supplier_bill_status",
        ),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["supplier_id"], ["suppliers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_supplier_bills_store_id", "supplier_bills", ["store_id"])
    op.create_index("ix_supplier_bills_supplier_id", "supplier_bills", ["supplier_id"])
    op.create_index("ix_supplier_bills_bill_date", "supplier_bills", ["bill_date"])
    op.create_index("ix_supplier_bills_due_date", "supplier_bills", ["due_date"])
    op.create_index("ix_supplier_bills_status", "supplier_bills", ["status"])
    op.create_index("ix_supplier_bills_store_due", "supplier_bills", ["store_id", "due_date"])

    op.create_table(
        "supplier_payments",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("supplier_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("bill_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("ledger_entry_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("payment_date", sa.Date(), nullable=False),
        sa.Column("payment_method", sa.String(length=16), nullable=False),
        sa.Column("amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("reference", sa.String(length=100), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="recorded"),
        sa.Column("reversal_reason", sa.Text(), nullable=True),
        sa.Column("reversed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reversed_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.CheckConstraint("amount > 0", name="ck_supplier_payment_amount_positive"),
        sa.CheckConstraint("payment_method IN ('cash', 'digital')", name="ck_supplier_payment_method"),
        sa.CheckConstraint("status IN ('recorded', 'reversed')", name="ck_supplier_payment_status"),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["supplier_id"], ["suppliers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["bill_id"], ["supplier_bills.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["ledger_entry_id"], ["financial_ledger_entries.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["reversed_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("store_id", "idempotency_key", name="uq_supplier_payment_store_idem"),
    )
    op.create_index("ix_supplier_payments_store_id", "supplier_payments", ["store_id"])
    op.create_index("ix_supplier_payments_supplier_id", "supplier_payments", ["supplier_id"])
    op.create_index("ix_supplier_payments_bill_id", "supplier_payments", ["bill_id"])
    op.create_index("ix_supplier_payments_payment_date", "supplier_payments", ["payment_date"])
    op.create_index("ix_supplier_payments_status", "supplier_payments", ["status"])


def downgrade() -> None:
    op.drop_index("ix_supplier_payments_status", table_name="supplier_payments")
    op.drop_index("ix_supplier_payments_payment_date", table_name="supplier_payments")
    op.drop_index("ix_supplier_payments_bill_id", table_name="supplier_payments")
    op.drop_index("ix_supplier_payments_supplier_id", table_name="supplier_payments")
    op.drop_index("ix_supplier_payments_store_id", table_name="supplier_payments")
    op.drop_table("supplier_payments")

    op.drop_index("ix_supplier_bills_store_due", table_name="supplier_bills")
    op.drop_index("ix_supplier_bills_status", table_name="supplier_bills")
    op.drop_index("ix_supplier_bills_due_date", table_name="supplier_bills")
    op.drop_index("ix_supplier_bills_bill_date", table_name="supplier_bills")
    op.drop_index("ix_supplier_bills_supplier_id", table_name="supplier_bills")
    op.drop_index("ix_supplier_bills_store_id", table_name="supplier_bills")
    op.drop_table("supplier_bills")

    op.drop_index("ix_suppliers_store_id", table_name="suppliers")
    op.drop_table("suppliers")

    op.drop_index("ix_daily_cash_closings_business_date", table_name="daily_cash_closings")
    op.drop_index("ix_daily_cash_closings_store_id", table_name="daily_cash_closings")
    op.drop_table("daily_cash_closings")

    op.drop_index("ix_expense_categories_slug", table_name="expense_categories")
    op.drop_index("ix_expense_categories_store_id", table_name="expense_categories")
    op.drop_table("expense_categories")

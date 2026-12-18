"""add financial_ledger_entries table for MicroBiz Stage 1

Revision ID: f1a2b3c4d5e6
Revises: e7a2b4d8f901
Create Date: 2026-12-17 20:10:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "f1a2b3c4d5e6"
down_revision = "e7a2b4d8f901"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "financial_ledger_entries",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("entry_type", sa.String(length=16), nullable=False),
        sa.Column("payment_method", sa.String(length=16), nullable=False),
        sa.Column("category", sa.String(length=60), nullable=False),
        sa.Column("amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="INR"),
        sa.Column("entry_date", sa.Date(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("counterparty_name", sa.String(length=150), nullable=True),
        sa.Column("external_reference", sa.String(length=100), nullable=True),
        sa.Column(
            "source_type",
            sa.String(length=32),
            nullable=False,
            server_default="manual_entry",
        ),
        sa.Column(
            "status",
            sa.String(length=24),
            nullable=False,
            server_default="recorded",
        ),
        sa.Column("linked_transaction_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("linked_reconciliation_record_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("reversal_reason", sa.Text(), nullable=True),
        sa.Column("reversed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reversed_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.CheckConstraint("amount > 0", name="ck_ledger_amount_positive"),
        sa.CheckConstraint("entry_type IN ('income', 'expense')", name="ck_ledger_entry_type"),
        sa.CheckConstraint("payment_method IN ('cash', 'digital')", name="ck_ledger_payment_method"),
        sa.CheckConstraint(
            "status IN ('recorded', 'pending_review', 'reversed')",
            name="ck_ledger_status",
        ),
        sa.CheckConstraint(
            "source_type IN ('manual_entry', 'imported_statement', 'system_adjustment')",
            name="ck_ledger_source_type",
        ),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["linked_transaction_id"], ["transactions.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["linked_reconciliation_record_id"],
            ["reconciliation_records.id"],
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(["reversed_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_financial_ledger_entries_store_id",
        "financial_ledger_entries",
        ["store_id"],
        unique=False,
    )
    op.create_index(
        "ix_financial_ledger_entries_entry_date",
        "financial_ledger_entries",
        ["entry_date"],
        unique=False,
    )
    op.create_index(
        "ix_financial_ledger_entries_status",
        "financial_ledger_entries",
        ["status"],
        unique=False,
    )
    op.create_index(
        "ix_ledger_store_date",
        "financial_ledger_entries",
        ["store_id", "entry_date"],
        unique=False,
    )
    op.create_index(
        "ix_ledger_store_type_method",
        "financial_ledger_entries",
        ["store_id", "entry_type", "payment_method"],
        unique=False,
    )
    op.create_index(
        "ix_ledger_store_category",
        "financial_ledger_entries",
        ["store_id", "category"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_ledger_store_category", table_name="financial_ledger_entries")
    op.drop_index("ix_ledger_store_type_method", table_name="financial_ledger_entries")
    op.drop_index("ix_ledger_store_date", table_name="financial_ledger_entries")
    op.drop_index("ix_financial_ledger_entries_status", table_name="financial_ledger_entries")
    op.drop_index("ix_financial_ledger_entries_entry_date", table_name="financial_ledger_entries")
    op.drop_index("ix_financial_ledger_entries_store_id", table_name="financial_ledger_entries")
    op.drop_table("financial_ledger_entries")

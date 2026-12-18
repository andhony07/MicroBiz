"""add Stage 2 reconciliation-to-ledger linking and classification fields

Revision ID: g2b3c4d5e6f7
Revises: f1a2b3c4d5e6
Create Date: 2026-12-17 20:25:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "g2b3c4d5e6f7"
down_revision = "f1a2b3c4d5e6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("reconciliation_records") as batch_op:
        batch_op.add_column(
            sa.Column(
                "ledger_status",
                sa.String(length=24),
                nullable=False,
                server_default="awaiting_review",
            )
        )
        batch_op.add_column(
            sa.Column("ledger_entry_id", sa.Uuid(as_uuid=True), nullable=True)
        )
        batch_op.add_column(sa.Column("exclusion_reason", sa.Text(), nullable=True))
        batch_op.create_foreign_key(
            "fk_recon_record_ledger_entry",
            "financial_ledger_entries",
            ["ledger_entry_id"],
            ["id"],
            ondelete="SET NULL",
        )

    with op.batch_alter_table("financial_ledger_entries") as batch_op:
        batch_op.create_unique_constraint(
            "uq_ledger_linked_reconciliation_record",
            ["linked_reconciliation_record_id"],
        )


def downgrade() -> None:
    with op.batch_alter_table("financial_ledger_entries") as batch_op:
        batch_op.drop_constraint(
            "uq_ledger_linked_reconciliation_record", type_="unique"
        )

    with op.batch_alter_table("reconciliation_records") as batch_op:
        batch_op.drop_constraint("fk_recon_record_ledger_entry", type_="foreignkey")
        batch_op.drop_column("exclusion_reason")
        batch_op.drop_column("ledger_entry_id")
        batch_op.drop_column("ledger_status")

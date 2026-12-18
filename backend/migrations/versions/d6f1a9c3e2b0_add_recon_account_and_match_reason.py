"""add receiving_account_id to reconciliation_batches and match_reason to reconciliation_records

Revision ID: d6f1a9c3e2b0
Revises: c5d8e1a2b3f4
Create Date: 2026-12-09 14:25:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "d6f1a9c3e2b0"
down_revision = "c5d8e1a2b3f4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("reconciliation_batches") as batch_op:
        batch_op.add_column(sa.Column("receiving_account_id", sa.Uuid(as_uuid=True), nullable=True))
        batch_op.create_index("ix_reconciliation_batches_receiving_account_id", ["receiving_account_id"])
        batch_op.create_foreign_key(
            "fk_reconciliation_batches_receiving_account_id",
            "receiving_accounts",
            ["receiving_account_id"],
            ["id"],
            ondelete="SET NULL",
        )

    with op.batch_alter_table("reconciliation_records") as batch_op:
        batch_op.add_column(sa.Column("match_reason", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("reconciliation_records") as batch_op:
        batch_op.drop_column("match_reason")

    with op.batch_alter_table("reconciliation_batches") as batch_op:
        batch_op.drop_constraint("fk_reconciliation_batches_receiving_account_id", type_="foreignkey")
        batch_op.drop_index("ix_reconciliation_batches_receiving_account_id")
        batch_op.drop_column("receiving_account_id")

"""add reconciliation statement balance, value_date, ambiguous candidates, and error tracking fields

Revision ID: c5d8e1a2b3f4
Revises: b41c7d9e2f10
Create Date: 2026-12-08 16:05:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "c5d8e1a2b3f4"
down_revision = "b41c7d9e2f10"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("reconciliation_batches") as batch_op:
        batch_op.add_column(
            sa.Column("ambiguous_count", sa.Integer(), nullable=False, server_default="0")
        )
        batch_op.add_column(
            sa.Column("error_count", sa.Integer(), nullable=False, server_default="0")
        )
        batch_op.add_column(
            sa.Column("opening_balance", sa.Numeric(14, 2), nullable=True)
        )
        batch_op.add_column(
            sa.Column("closing_balance", sa.Numeric(14, 2), nullable=True)
        )

    with op.batch_alter_table("reconciliation_records") as batch_op:
        batch_op.add_column(
            sa.Column("value_date", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.add_column(
            sa.Column("balance", sa.Numeric(14, 2), nullable=True)
        )
        batch_op.add_column(
            sa.Column("candidate_transaction_ids", sa.JSON(), nullable=False, server_default="[]")
        )
        batch_op.add_column(
            sa.Column("review_note", sa.Text(), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table("reconciliation_records") as batch_op:
        batch_op.drop_column("review_note")
        batch_op.drop_column("candidate_transaction_ids")
        batch_op.drop_column("balance")
        batch_op.drop_column("value_date")

    with op.batch_alter_table("reconciliation_batches") as batch_op:
        batch_op.drop_column("closing_balance")
        batch_op.drop_column("opening_balance")
        batch_op.drop_column("error_count")
        batch_op.drop_column("ambiguous_count")

"""add notification job idempotency constraint

Revision ID: a83f9c2e1b04
Revises: 925a55abc619
Create Date: 2026-12-08 14:40:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "a83f9c2e1b04"
down_revision: Union[str, None] = "925a55abc619"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("notification_jobs", schema=None) as batch_op:
        batch_op.create_unique_constraint(
            "uq_notif_job_txn_recipient_channel_event",
            ["store_id", "transaction_id", "recipient_id", "channel", "event_type"],
        )


def downgrade() -> None:
    with op.batch_alter_table("notification_jobs", schema=None) as batch_op:
        batch_op.drop_constraint(
            "uq_notif_job_txn_recipient_channel_event",
            type_="unique",
        )

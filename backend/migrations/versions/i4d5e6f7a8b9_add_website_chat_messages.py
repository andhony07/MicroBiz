"""Add Stage 5.1 website_chat_messages table for persisted WebSocket messaging.

Revision ID: i4d5e6f7a8b9
Revises: h3c4d5e6f7a8
Create Date: 2026-12-18
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "i4d5e6f7a8b9"
down_revision: Union[str, None] = "h3c4d5e6f7a8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "website_chat_messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("sender_user_id", sa.Uuid(), nullable=True),
        sa.Column("sender_name", sa.String(length=120), nullable=False),
        sa.Column("sender_role", sa.String(length=32), nullable=False, server_default="owner"),
        sa.Column("client_message_id", sa.String(length=64), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("delivery_status", sa.String(length=24), nullable=False, server_default="persisted"),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["sender_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("store_id", "client_message_id", name="uq_chat_store_client_msg"),
    )
    op.create_index("ix_website_chat_messages_store_id", "website_chat_messages", ["store_id"])
    op.create_index("ix_chat_store_created", "website_chat_messages", ["store_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_chat_store_created", table_name="website_chat_messages")
    op.drop_index("ix_website_chat_messages_store_id", table_name="website_chat_messages")
    op.drop_table("website_chat_messages")

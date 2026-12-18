"""add stage 6 outbox events, push subscriptions, and multi-channel delivery tracking

Revision ID: e7a2b4d8f901
Revises: d6f1a9c3e2b0
Create Date: 2026-12-10 23:05:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "e7a2b4d8f901"
down_revision = "d6f1a9c3e2b0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("notification_preferences") as batch_op:
        batch_op.add_column(
            sa.Column("push_enabled", sa.Boolean(), nullable=False, server_default=sa.false())
        )

    op.create_table(
        "push_subscriptions",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("endpoint", sa.Text(), nullable=False),
        sa.Column("endpoint_hash", sa.String(length=64), nullable=False),
        sa.Column("p256dh_key", sa.String(length=255), nullable=False),
        sa.Column("auth_secret", sa.String(length=255), nullable=False),
        sa.Column(
            "device_label",
            sa.String(length=120),
            nullable=False,
            server_default="Owner Browser",
        ),
        sa.Column("user_agent", sa.String(length=255), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "endpoint_hash", name="uq_push_sub_user_endpoint"),
    )
    op.create_index("ix_push_subscriptions_store_id", "push_subscriptions", ["store_id"])
    op.create_index("ix_push_subscriptions_user_id", "push_subscriptions", ["user_id"])
    op.create_index("ix_push_subscriptions_endpoint_hash", "push_subscriptions", ["endpoint_hash"])

    op.create_table(
        "notification_outbox_events",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("owner_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("transaction_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "event_type",
            sa.String(length=40),
            nullable=False,
            server_default="payment.confirmed",
        ),
        sa.Column("event_key", sa.String(length=160), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("dispatch_attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["transaction_id"], ["transactions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("event_key", name="uq_outbox_event_key"),
        sa.UniqueConstraint("transaction_id", "event_type", name="uq_outbox_txn_event_type"),
    )
    op.create_index("ix_notification_outbox_events_store_id", "notification_outbox_events", ["store_id"])
    op.create_index("ix_notification_outbox_events_owner_id", "notification_outbox_events", ["owner_id"])
    op.create_index("ix_notification_outbox_events_transaction_id", "notification_outbox_events", ["transaction_id"])
    op.create_index("ix_notification_outbox_events_status", "notification_outbox_events", ["status"])

    with op.batch_alter_table("notification_jobs") as batch_op:
        batch_op.alter_column("recipient_id", existing_type=sa.Uuid(as_uuid=True), nullable=True)
        batch_op.add_column(sa.Column("outbox_event_id", sa.Uuid(as_uuid=True), nullable=True))
        batch_op.add_column(sa.Column("push_subscription_id", sa.Uuid(as_uuid=True), nullable=True))
        batch_op.add_column(sa.Column("dedupe_key", sa.String(length=200), nullable=True))
        batch_op.add_column(sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True))

    # Backfill dedupe_key safely across both PostgreSQL and SQLite before setting NOT NULL + UNIQUE
    dialect = op.get_bind().dialect.name
    if dialect == "postgresql":
        op.execute(
            "UPDATE notification_jobs SET dedupe_key = 'legacy:' || id::text WHERE dedupe_key IS NULL"
        )
    else:
        op.execute(
            "UPDATE notification_jobs SET dedupe_key = 'legacy:' || CAST(id AS TEXT) WHERE dedupe_key IS NULL"
        )

    with op.batch_alter_table("notification_jobs") as batch_op:
        batch_op.alter_column("dedupe_key", existing_type=sa.String(length=200), nullable=False)
        batch_op.create_unique_constraint("uq_notification_jobs_dedupe_key", ["dedupe_key"])
        batch_op.create_index("ix_notification_jobs_outbox_event_id", ["outbox_event_id"])
        batch_op.create_index("ix_notification_jobs_push_subscription_id", ["push_subscription_id"])
        batch_op.create_foreign_key(
            "fk_notification_jobs_outbox_event_id",
            "notification_outbox_events",
            ["outbox_event_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_foreign_key(
            "fk_notification_jobs_push_subscription_id",
            "push_subscriptions",
            ["push_subscription_id"],
            ["id"],
            ondelete="CASCADE",
        )


def downgrade() -> None:
    with op.batch_alter_table("notification_jobs") as batch_op:
        batch_op.drop_constraint("fk_notification_jobs_push_subscription_id", type_="foreignkey")
        batch_op.drop_constraint("fk_notification_jobs_outbox_event_id", type_="foreignkey")
        batch_op.drop_index("ix_notification_jobs_push_subscription_id")
        batch_op.drop_index("ix_notification_jobs_outbox_event_id")
        batch_op.drop_constraint("uq_notification_jobs_dedupe_key", type_="unique")
        batch_op.drop_column("delivered_at")
        batch_op.drop_column("dedupe_key")
        batch_op.drop_column("push_subscription_id")
        batch_op.drop_column("outbox_event_id")
        batch_op.alter_column("recipient_id", existing_type=sa.Uuid(as_uuid=True), nullable=False)

    op.drop_index("ix_notification_outbox_events_status", table_name="notification_outbox_events")
    op.drop_index("ix_notification_outbox_events_transaction_id", table_name="notification_outbox_events")
    op.drop_index("ix_notification_outbox_events_owner_id", table_name="notification_outbox_events")
    op.drop_index("ix_notification_outbox_events_store_id", table_name="notification_outbox_events")
    op.drop_table("notification_outbox_events")

    op.drop_index("ix_push_subscriptions_endpoint_hash", table_name="push_subscriptions")
    op.drop_index("ix_push_subscriptions_user_id", table_name="push_subscriptions")
    op.drop_index("ix_push_subscriptions_store_id", table_name="push_subscriptions")
    op.drop_table("push_subscriptions")

    with op.batch_alter_table("notification_preferences") as batch_op:
        batch_op.drop_column("push_enabled")

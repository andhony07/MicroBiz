"""SQLAlchemy model for persisted store-scoped website chat messages."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin


class WebsiteChatMessage(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Persisted store-scoped website chat message with delivery acknowledgment state."""

    __tablename__ = "website_chat_messages"
    __table_args__ = (
        UniqueConstraint("store_id", "client_message_id", name="uq_chat_store_client_msg"),
        Index("ix_chat_store_created", "store_id", "created_at"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True
    )
    sender_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    sender_name: Mapped[str] = mapped_column(String(120), nullable=False)
    sender_role: Mapped[str] = mapped_column(String(32), nullable=False, default="owner")
    client_message_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    delivery_status: Mapped[str] = mapped_column(String(24), nullable=False, default="persisted")
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

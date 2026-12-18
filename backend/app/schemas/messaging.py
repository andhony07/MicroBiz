"""Pydantic schemas for store-scoped website messaging."""

from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ChatMessageCreate(BaseModel):
    body: str = Field(min_length=1, max_length=2000)
    client_message_id: Optional[str] = Field(default=None, max_length=64)


class ChatMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    store_id: UUID
    sender_user_id: Optional[UUID]
    sender_name: str
    sender_role: str
    client_message_id: Optional[str]
    body: str
    delivery_status: str
    delivered_at: Optional[datetime]
    created_at: datetime

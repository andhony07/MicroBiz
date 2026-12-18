"""Store-scoped website chat persistence and WebSocket connection management."""

import asyncio
import hashlib
import secrets
import threading
import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import WebSocket
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ValidationError
from app.models.auth import User
from app.models.messaging import WebsiteChatMessage
from app.models.store import Store
from app.schemas.messaging import ChatMessageOut


def persist_chat_message(
    db: Session,
    *,
    store: Store,
    sender: User,
    body: str,
    client_message_id: str | None = None,
) -> WebsiteChatMessage:
    """Persist a chat message to PostgreSQL BEFORE any delivery acknowledgment is sent."""
    cleaned = body.strip()
    if not cleaned:
        raise ValidationError("Message body cannot be empty")
    if len(cleaned) > 2000:
        raise ValidationError("Message body exceeds 2000 characters")

    cid = client_message_id.strip() if client_message_id and client_message_id.strip() else None
    if cid:
        existing = db.scalar(
            select(WebsiteChatMessage).where(
                WebsiteChatMessage.store_id == store.id,
                WebsiteChatMessage.client_message_id == cid,
            )
        )
        if existing:
            return existing

    msg = WebsiteChatMessage(
        store_id=store.id,
        sender_user_id=sender.id,
        sender_name=sender.full_name or sender.email,
        sender_role=sender.role.name if sender.role else "owner",
        client_message_id=cid,
        body=cleaned,
        delivery_status="persisted",
    )
    db.add(msg)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if cid:
            existing = db.scalar(
                select(WebsiteChatMessage).where(
                    WebsiteChatMessage.store_id == store.id,
                    WebsiteChatMessage.client_message_id == cid,
                )
            )
            if existing:
                return existing
        raise
    db.refresh(msg)
    return msg


def mark_message_delivered(db: Session, *, message_id: uuid.UUID) -> WebsiteChatMessage | None:
    """Mark a persisted message as delivered once broadcast to active store WebSockets."""
    msg = db.scalar(select(WebsiteChatMessage).where(WebsiteChatMessage.id == message_id))
    if not msg:
        return None
    if msg.delivery_status != "delivered":
        msg.delivery_status = "delivered"
        msg.delivered_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(msg)
    return msg


def list_chat_messages(
    db: Session, *, store_id: uuid.UUID, limit: int = 50
) -> list[WebsiteChatMessage]:
    """List recent store-scoped chat messages in chronological order."""
    safe_limit = max(1, min(limit, 200))
    rows = list(
        db.scalars(
            select(WebsiteChatMessage)
            .where(WebsiteChatMessage.store_id == store_id)
            .order_by(WebsiteChatMessage.created_at.desc())
            .limit(safe_limit)
        ).all()
    )
    rows.reverse()
    return rows


class StoreWebSocketManager:
    """Per-store WebSocket registry for single-instance Render/Docker deployments."""

    def __init__(self) -> None:
        self._connections: dict[uuid.UUID, set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def connect(self, store_id: uuid.UUID, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections[store_id].add(websocket)

    async def disconnect(self, store_id: uuid.UUID, websocket: WebSocket) -> None:
        async with self._lock:
            conns = self._connections.get(store_id)
            if conns:
                conns.discard(websocket)
                if not conns:
                    self._connections.pop(store_id, None)

    async def broadcast_to_store(self, store_id: uuid.UUID, payload: dict[str, Any]) -> int:
        async with self._lock:
            targets = list(self._connections.get(store_id, set()))
        delivered = 0
        stale: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_json(payload)
                delivered += 1
            except Exception:
                stale.append(ws)
        for ws in stale:
            await self.disconnect(store_id, ws)
        return delivered


ws_manager = StoreWebSocketManager()


class WebSocketTicketManager:
    """Short-lived, single-use, store-bound WebSocket authentication ticket store."""

    def __init__(self, ttl_seconds: int = 30) -> None:
        self._ttl_seconds = ttl_seconds
        self._lock = threading.Lock()
        self._tickets: dict[str, dict[str, Any]] = {}

    def _hash_ticket(self, raw_ticket: str) -> str:
        return hashlib.sha256(raw_ticket.encode("utf-8")).hexdigest()

    def issue_ticket(
        self, *, user_id: uuid.UUID, store_id: uuid.UUID, jti: str | None
    ) -> tuple[str, int]:
        raw = secrets.token_urlsafe(32)
        digest = self._hash_ticket(raw)
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(seconds=self._ttl_seconds)
        with self._lock:
            # Prune expired tickets
            expired = [k for k, v in self._tickets.items() if v["expires_at"] <= now]
            for k in expired:
                self._tickets.pop(k, None)
            self._tickets[digest] = {
                "user_id": user_id,
                "store_id": store_id,
                "jti": jti,
                "expires_at": expires_at,
            }
        return raw, self._ttl_seconds

    def consume_ticket(self, raw_ticket: str) -> dict[str, Any] | None:
        if not raw_ticket or len(raw_ticket) < 16:
            return None
        digest = self._hash_ticket(raw_ticket)
        now = datetime.now(timezone.utc)
        with self._lock:
            record = self._tickets.pop(digest, None)
        if not record or record["expires_at"] <= now:
            return None
        return record


ws_ticket_manager = WebSocketTicketManager(ttl_seconds=30)


def serialize_chat_message(msg: WebsiteChatMessage) -> dict[str, Any]:
    return ChatMessageOut.model_validate(msg).model_dump(mode="json")

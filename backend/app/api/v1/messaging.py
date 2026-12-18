"""Website messaging HTTP + WebSocket endpoints (single-use ticket auth, persisted before ack)."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, Request, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_owner_store, require_role
from app.core.database import SessionLocal, get_db
from app.models.auth import User, UserSession
from app.models.store import Store
from app.schemas.messaging import ChatMessageCreate, ChatMessageOut
from app.services.messaging_service import (
    list_chat_messages,
    mark_message_delivered,
    persist_chat_message,
    serialize_chat_message,
    ws_manager,
    ws_ticket_manager,
)

router = APIRouter(tags=["Website Messaging"])


class WebSocketTicketOut(BaseModel):
    ticket: str
    expires_in_seconds: int


@router.post("/ws/tickets", response_model=WebSocketTicketOut)
def create_ws_ticket(
    request: Request,
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
) -> WebSocketTicketOut:
    """Issue a short-lived, single-use WebSocket auth ticket (never pass JWT in WS URL)."""
    jti = getattr(request.state, "current_jti", None)
    ticket, ttl = ws_ticket_manager.issue_ticket(
        user_id=current_user.id,
        store_id=store.id,
        jti=str(jti) if jti else None,
    )
    return WebSocketTicketOut(ticket=ticket, expires_in_seconds=ttl)


@router.get("/messages", response_model=list[ChatMessageOut])
def get_messages(
    limit: int = Query(default=50, ge=1, le=200),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> list[ChatMessageOut]:
    """Return store-scoped persisted website chat messages."""
    rows = list_chat_messages(db, store_id=store.id, limit=limit)
    return [ChatMessageOut.model_validate(r) for r in rows]


@router.post("/messages", response_model=ChatMessageOut, status_code=status.HTTP_201_CREATED)
async def post_message(
    payload: ChatMessageCreate,
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> ChatMessageOut:
    """Persist a chat message with server-determined sender identity and broadcast to store."""
    msg = persist_chat_message(
        db,
        store=store,
        sender=current_user,
        body=payload.body,
        client_message_id=payload.client_message_id,
    )
    delivered = await ws_manager.broadcast_to_store(
        store.id, {"type": "message", "message": serialize_chat_message(msg)}
    )
    if delivered > 0:
        updated = mark_message_delivered(db, message_id=msg.id)
        if updated:
            msg = updated
    return ChatMessageOut.model_validate(msg)


def _authenticate_ws_ticket(db: Session, ticket: str) -> tuple[User, Store] | None:
    record = ws_ticket_manager.consume_ticket(ticket)
    if not record:
        return None

    user_id = record["user_id"]
    store_id = record["store_id"]
    jti = record.get("jti")

    user = db.scalar(
        select(User).where(
            User.id == user_id,
            User.is_active.is_(True),
            User.deleted_at.is_(None),
        )
    )
    if not user or not user.role or user.role.name != "owner":
        return None

    if jti:
        session = db.scalar(select(UserSession).where(UserSession.jti == jti))
        if session and session.revoked_at is not None:
            return None
        if session:
            expires_at = session.expires_at
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            if expires_at <= datetime.now(timezone.utc):
                return None

    store = db.scalar(
        select(Store).where(Store.id == store_id, Store.owner_id == user.id)
    )
    if not store:
        return None
    return user, store


@router.websocket("/ws/messages")
async def websocket_messages(
    websocket: WebSocket,
    ticket: str = Query(default=""),
) -> None:
    """Authenticated store-scoped WebSocket endpoint using single-use ticket (no JWT in URL)."""
    # Reject any legacy token query parameter
    if "token" in websocket.query_params:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    with SessionLocal() as db:
        auth = _authenticate_ws_ticket(db, ticket)
        if not auth:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return
        user, store = auth
        store_id = store.id
        user_id = user.id

    await ws_manager.connect(store_id, websocket)
    try:
        await websocket.send_json({"type": "connected", "store_id": str(store_id)})
        while True:
            data = await websocket.receive_json()
            msg_type = str(data.get("type") or "message")
            if msg_type == "ping":
                await websocket.send_json({"type": "pong"})
                continue
            if msg_type != "message":
                await websocket.send_json({"type": "error", "detail": "Unsupported event type"})
                continue

            # Sender identity and store_id are strictly derived server-side; client fields ignored.
            body = str(data.get("body") or "")
            client_msg_id = data.get("client_message_id")
            with SessionLocal() as db:
                db_user = db.scalar(select(User).where(User.id == user_id))
                db_store = db.scalar(
                    select(Store).where(Store.id == store_id, Store.owner_id == user_id)
                )
                if not db_user or not db_store:
                    await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
                    return
                try:
                    msg = persist_chat_message(
                        db,
                        store=db_store,
                        sender=db_user,
                        body=body,
                        client_message_id=str(client_msg_id) if client_msg_id else None,
                    )
                except Exception as exc:
                    await websocket.send_json({"type": "error", "detail": str(exc)})
                    continue

                serialized = serialize_chat_message(msg)
                # Ack ONLY after DB commit succeeded
                await websocket.send_json(
                    {"type": "ack", "status": "persisted", "message": serialized}
                )
                delivered_count = await ws_manager.broadcast_to_store(
                    store_id, {"type": "message", "message": serialized}
                )
                if delivered_count > 0:
                    updated = mark_message_delivered(db, message_id=msg.id)
                    if updated:
                        await websocket.send_json(
                            {
                                "type": "ack",
                                "status": "delivered",
                                "message": serialize_chat_message(updated),
                            }
                        )
    except WebSocketDisconnect:
        await ws_manager.disconnect(store_id, websocket)
    except Exception:
        await ws_manager.disconnect(store_id, websocket)

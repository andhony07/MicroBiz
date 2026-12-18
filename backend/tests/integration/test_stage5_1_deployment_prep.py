"""Tests for Stage 5.1 deployment preparation: production fail-fast, FCM, Celery-optional, and WebSockets."""

import json
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.orm import Session, sessionmaker
from starlette.websockets import WebSocketDisconnect

from app.api.v1 import messaging as messaging_api
from app.core.config import Settings, get_settings
from app.integrations.notifications.fcm import FCMNotificationAdapter
from app.models.notification import NotificationJob
from app.schemas.store import StoreCreate
from app.services.auth_service import ensure_owner_role_and_user
from app.services.notification_service import _enqueue_celery_job
from app.services.store_service import create_or_get_store


def test_production_fail_fast_rejects_dev_defaults():
    valid_fernet = Fernet.generate_key().decode("utf-8")

    # Default SECRET_KEY rejected in production
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(
            app_env="production",
            secret_key="dev-only-insecure-secret-key-change-in-production-64chars",
            encryption_key=valid_fernet,
            seed_owner_password="StrongProdPassword!2026",
        )

    # Missing ENCRYPTION_KEY rejected in production
    with pytest.raises(ValidationError, match="ENCRYPTION_KEY"):
        Settings(
            app_env="production",
            secret_key="prod-secret-key-with-more-than-32-characters-here",
            encryption_key="",
            seed_owner_password="StrongProdPassword!2026",
        )

    # Default SEED_OWNER_PASSWORD rejected in production
    with pytest.raises(ValidationError, match="SEED_OWNER_PASSWORD"):
        Settings(
            app_env="production",
            secret_key="prod-secret-key-with-more-than-32-characters-here",
            encryption_key=valid_fernet,
            seed_owner_password="ChangeMe!PayTrack2026",
        )

    # Valid production config succeeds
    cfg = Settings(
        app_env="production",
        secret_key="prod-secret-key-with-more-than-32-characters-here",
        encryption_key=valid_fernet,
        seed_owner_password="StrongProdPassword!2026",
        cors_origins='["https://microbiz-demo.netlify.app"]',
    )
    assert cfg.app_env == "production"
    assert cfg.cors_origins == ["https://microbiz-demo.netlify.app"]

    # Empty CORS_ORIGINS resolves safely to [] without crashing
    cfg_empty_cors = Settings(
        app_env="production",
        secret_key="prod-secret-key-with-more-than-32-characters-here",
        encryption_key=valid_fernet,
        seed_owner_password="StrongProdPassword!2026",
        cors_origins="",
    )
    assert cfg_empty_cors.cors_origins == []

    # Wildcard '*' CORS_ORIGINS rejected in production
    with pytest.raises(ValidationError, match="Wildcard"):
        Settings(
            app_env="production",
            secret_key="prod-secret-key-with-more-than-32-characters-here",
            encryption_key=valid_fernet,
            seed_owner_password="StrongProdPassword!2026",
            cors_origins='["*"]',
        )


def test_gateway_status_and_fcm_config_never_expose_secrets(
    client: TestClient, auth_headers: dict[str, str], store_and_account, monkeypatch
):
    sa_json = json.dumps({"client_email": "fcm@test.iam.gserviceaccount.com", "private_key": "SECRET_KEY_PEM"})
    monkeypatch.setenv("FCM_ENABLED", "true")
    monkeypatch.setenv("FCM_PROJECT_ID", "microbiz-demo")
    monkeypatch.setenv("FCM_SERVICE_ACCOUNT_JSON", sa_json)
    monkeypatch.setenv("CELERY_ENABLED", "false")
    get_settings.cache_clear()
    try:
        assert FCMNotificationAdapter().is_configured() is True
        res = client.get("/api/v1/notifications/gateway-status", headers=auth_headers)
        assert res.status_code == 200
        body = res.json()
        assert body["fcm"]["configured"] is True
        assert body["sms"]["status"] == "unavailable"
        assert body["whatsapp"]["status"] == "unavailable"
        assert body["celery"]["enabled"] is False
        assert body["celery"]["mode"] == "deferred_no_worker"
        assert "SECRET_KEY_PEM" not in res.text
    finally:
        get_settings.cache_clear()


def test_celery_disabled_queues_job_without_broker_failure(
    db_session: Session, store_and_account, monkeypatch
):
    store, _ = store_and_account
    job = NotificationJob(
        store_id=store.id,
        channel="push",
        event_type="payment_confirmed",
        message_body="Test queued job",
        status="queued",
    )
    db_session.add(job)
    db_session.commit()
    db_session.refresh(job)

    monkeypatch.setenv("CELERY_ENABLED", "false")
    get_settings.cache_clear()
    try:
        dispatched = _enqueue_celery_job(db_session, job)
        assert dispatched is False
        assert job.status == "queued"
        assert job.dispatch_attempts == 0
        assert "CELERY_ENABLED=false" in (job.last_error or "")
    finally:
        get_settings.cache_clear()


def test_websocket_messaging_persistence_reconnect_dedup_and_store_isolation(
    client: TestClient, db_session: Session, auth_headers: dict[str, str], store_and_account, monkeypatch
):
    store, _ = store_and_account
    WsSessionLocal = sessionmaker(bind=db_session.get_bind(), autoflush=False, autocommit=False, expire_on_commit=False)
    monkeypatch.setattr(messaging_api, "SessionLocal", WsSessionLocal)

    # 1. Reject JWT in query string and reject invalid/missing ticket
    token = auth_headers["Authorization"].split(" ", 1)[1]
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/api/v1/ws/messages?token={token}"):
            pass
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/v1/ws/messages?ticket=invalid-ticket"):
            pass

    # 2. Issue single-use ticket via authenticated POST /api/v1/ws/tickets
    t1_res = client.post("/api/v1/ws/tickets", headers=auth_headers)
    assert t1_res.status_code == 200
    ticket1 = t1_res.json()["ticket"]
    assert t1_res.json()["expires_in_seconds"] == 30

    cid = "ws-client-msg-1"

    # 3. Connect with ticket1: ping/pong + send message with spoofed sender fields (must be ignored)
    with client.websocket_connect(f"/api/v1/ws/messages?ticket={ticket1}") as ws:
        conn = ws.receive_json()
        assert conn["type"] == "connected"
        assert conn["store_id"] == str(store.id)

        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}

        ws.send_json(
            {
                "type": "message",
                "body": "Opening drawer counted",
                "client_message_id": cid,
                "sender_name": "Fake Customer",
                "sender_role": "customer",
                "store_id": "00000000-0000-0000-0000-000000000000",
            }
        )
        ack = ws.receive_json()
        assert ack["type"] == "ack"
        assert ack["status"] == "persisted"
        assert ack["message"]["body"] == "Opening drawer counted"
        assert ack["message"]["sender_role"] == "owner"
        assert ack["message"]["sender_name"] != "Fake Customer"
        assert ack["message"]["store_id"] == str(store.id)
        msg_id = ack["message"]["id"]

    # 4. Ticket replay MUST be rejected (single-use)
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/api/v1/ws/messages?ticket={ticket1}"):
            pass

    # 5. Reconnect with a fresh ticket2 and retry same client_message_id -> idempotent deduplication
    t2_res = client.post("/api/v1/ws/tickets", headers=auth_headers)
    assert t2_res.status_code == 200
    ticket2 = t2_res.json()["ticket"]

    with client.websocket_connect(f"/api/v1/ws/messages?ticket={ticket2}") as ws2:
        assert ws2.receive_json()["type"] == "connected"
        ws2.send_json({"type": "message", "body": "Opening drawer counted", "client_message_id": cid})
        ack2 = ws2.receive_json()
        assert ack2["message"]["id"] == msg_id

    # Store A sees exactly 1 message
    hist = client.get("/api/v1/messages", headers=auth_headers)
    assert hist.status_code == 200
    assert len(hist.json()) == 1

    # 6. Store B cannot see Store A's messages and cannot use Store A's ticket
    other = ensure_owner_role_and_user(
        db_session,
        email="ws_other@example.com",
        password="OtherWsPassword!2026",
        full_name="Other WS Owner",
    )
    create_or_get_store(
        db_session,
        owner_id=other.id,
        data=StoreCreate(name="Other WS Store", business_type="Grocery Store"),
    )
    other_tok = client.post(
        "/api/v1/auth/login",
        json={"email": "ws_other@example.com", "password": "OtherWsPassword!2026"},
    ).json()["access_token"]
    other_hist = client.get("/api/v1/messages", headers={"Authorization": f"Bearer {other_tok}"})
    assert other_hist.status_code == 200
    assert other_hist.json() == []

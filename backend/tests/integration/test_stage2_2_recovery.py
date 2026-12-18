"""Stage 2.2 regression tests: broker failure recovery, stale sending recovery, and state machine."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.core.database import Base
from app.core.exceptions import ValidationError
from app.integrations.notifications.base import DeliveryResult
from app.models.notification import NotificationDeliveryLog, NotificationJob, NotificationRecipient
from app.models.store import Store
from app.models.transaction import Transaction
from app.schemas.analytics import NotificationPreferenceUpdate, RecipientCreate
from app.schemas.store import StoreCreate
from app.schemas.transaction import TransactionCreate
from app.services.auth_service import ensure_owner_role_and_user
from app.services.notification_service import (
    add_recipient,
    dispatch_transaction_notifications,
    recover_queued_notifications,
    recover_stale_sending_notifications,
    update_preferences,
    validate_notification_transition,
)
from app.services.store_service import create_or_get_store
from app.services.transaction_service import create_transaction
from app.workers.celery_app import run_recovery_and_retry_sweep


def test_broker_failure_preserves_job_and_recovers_with_backoff(db_session, owner_user, store_and_account):
    store, _ = store_and_account
    add_recipient(
        db_session, store=store, user_id=owner_user.id,
        data=RecipientCreate(name="Owner", phone_e164="+919876543210"),
    )
    update_preferences(
        db_session, store=store, user_id=owner_user.id,
        data=NotificationPreferenceUpdate(sms_enabled=True, notify_on_confirmed=True),
    )
    txn1 = create_transaction(
        db_session, store=store, user_id=owner_user.id,
        data=TransactionCreate(external_utr="BROK001", amount=Decimal("110.00"), status="confirmed"),
    )
    txn2 = create_transaction(
        db_session, store=store, user_id=owner_user.id,
        data=TransactionCreate(external_utr="BROK002", amount=Decimal("220.00"), status="confirmed"),
    )

    # 1. Redis down during initial dispatch -> preserves queued job with backoff
    with patch("app.workers.celery_app.dispatch_notification_job_task.delay", side_effect=ConnectionError("Redis unavailable")):
        jobs1 = dispatch_transaction_notifications(db_session, store=store, transaction=txn1, dispatch_async=True)
        jobs2 = dispatch_transaction_notifications(db_session, store=store, transaction=txn2, dispatch_async=True)

    assert len(jobs1) == 1 and len(jobs2) == 1
    j1, j2 = jobs1[0], jobs2[0]
    assert j1.status == "queued"
    assert j1.dispatch_attempts == 1
    assert j1.next_retry_at is not None
    assert "Redis unavailable" in (j1.last_error or "")

    # 2. Sweep BEFORE backoff expires does NOT flood Redis
    with patch("app.workers.celery_app.dispatch_notification_job_task.delay") as mock_delay:
        stats = recover_queued_notifications(db_session)
        assert stats["enqueued"] == 0
        assert mock_delay.call_count == 0

    # 3. Expire backoff for both; sweep while Redis STILL down stops after 1st failure (no flooding)
    past = datetime.now(timezone.utc) - timedelta(seconds=10)
    j1.next_retry_at = past
    j2.next_retry_at = past
    db_session.commit()

    with patch("app.workers.celery_app.dispatch_notification_job_task.delay", side_effect=ConnectionError("Redis still down")) as mock_fail:
        recover_queued_notifications(db_session)
        assert mock_fail.call_count == 1  # Stopped sweep immediately instead of flooding Redis

    db_session.refresh(j1)
    assert j1.dispatch_attempts == 2
    assert j1.status == "queued"

    # 4. Once Redis recovers, original jobs are re-enqueued without creating duplicates
    j1.next_retry_at = past
    j2.next_retry_at = past
    db_session.commit()

    with patch("app.workers.celery_app.dispatch_notification_job_task.delay") as mock_ok:
        stats_ok = recover_queued_notifications(db_session)
        assert stats_ok["enqueued"] == 2
        assert mock_ok.call_count == 2

    assert db_session.query(NotificationJob).count() == 2


def test_broker_max_dispatch_attempts_transitions_to_failed(db_session, owner_user, store_and_account):
    store, _ = store_and_account
    add_recipient(
        db_session, store=store, user_id=owner_user.id,
        data=RecipientCreate(name="Owner", phone_e164="+919876543211"),
    )
    update_preferences(
        db_session, store=store, user_id=owner_user.id,
        data=NotificationPreferenceUpdate(sms_enabled=True),
    )
    txn = create_transaction(
        db_session, store=store, user_id=owner_user.id,
        data=TransactionCreate(external_utr="BROKMAX01", amount=Decimal("90.00"), status="confirmed"),
    )

    with patch("app.workers.celery_app.dispatch_notification_job_task.delay", side_effect=ConnectionError("Down")):
        job = dispatch_transaction_notifications(db_session, store=store, transaction=txn, dispatch_async=True)[0]

    max_disp = get_settings().notification_max_dispatch_attempts
    job.dispatch_attempts = max_disp - 1
    job.next_retry_at = datetime.now(timezone.utc) - timedelta(seconds=5)
    db_session.commit()

    with patch("app.workers.celery_app.dispatch_notification_job_task.delay", side_effect=ConnectionError("Still down")):
        stats = recover_queued_notifications(db_session)
        assert stats["failed"] == 1

    db_session.refresh(job)
    assert job.status == "failed"
    assert job.next_retry_at is None


def test_queued_recovery_respects_preference_and_recipient_active(db_session, owner_user, store_and_account):
    store, _ = store_and_account
    rec = add_recipient(
        db_session, store=store, user_id=owner_user.id,
        data=RecipientCreate(name="Owner", phone_e164="+919876543212"),
    )
    update_preferences(
        db_session, store=store, user_id=owner_user.id,
        data=NotificationPreferenceUpdate(sms_enabled=True),
    )
    txn = create_transaction(
        db_session, store=store, user_id=owner_user.id,
        data=TransactionCreate(external_utr="PREFCANCEL01", amount=Decimal("100.00"), status="confirmed"),
    )
    with patch("app.workers.celery_app.dispatch_notification_job_task.delay", side_effect=ConnectionError("Down")):
        job = dispatch_transaction_notifications(db_session, store=store, transaction=txn, dispatch_async=True)[0]

    # Deactivate recipient while job is queued
    rec.is_active = False
    job.next_retry_at = datetime.now(timezone.utc) - timedelta(seconds=5)
    db_session.commit()

    with patch("app.workers.celery_app.dispatch_notification_job_task.delay") as mock_delay:
        stats = recover_queued_notifications(db_session)
        assert stats["cancelled"] == 1
        assert mock_delay.call_count == 0

    db_session.refresh(job)
    assert job.status == "cancelled"


def test_concurrent_queued_and_stale_sending_recovery(tmp_path):
    db_file = tmp_path / "conc_recovery.db"
    eng = create_engine(
        f"sqlite+pysqlite:///{db_file}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    Base.metadata.create_all(bind=eng)
    LocalSession = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)

    with LocalSession() as db:
        owner = ensure_owner_role_and_user(
            db, email="recov@test.example.com", password="RecovPassword!123", full_name="Recov"
        )
        store = create_or_get_store(db, owner_id=owner.id, data=StoreCreate(name="Recov Store"))
        rec = add_recipient(
            db, store=store, user_id=owner.id,
            data=RecipientCreate(name="Owner", phone_e164="+919876543213"),
        )
        update_preferences(
            db, store=store, user_id=owner.id,
            data=NotificationPreferenceUpdate(sms_enabled=True),
        )
        txn_q = create_transaction(
            db, store=store, user_id=owner.id,
            data=TransactionCreate(external_utr="CONCREC_Q", amount=Decimal("120.00"), status="confirmed"),
        )
        txn_s = create_transaction(
            db, store=store, user_id=owner.id,
            data=TransactionCreate(external_utr="CONCREC_S", amount=Decimal("130.00"), status="confirmed"),
        )
        txn_recent = create_transaction(
            db, store=store, user_id=owner.id,
            data=TransactionCreate(external_utr="CONCREC_FRESH", amount=Decimal("140.00"), status="confirmed"),
        )

        past = datetime.now(timezone.utc) - timedelta(seconds=600)
        q_job = NotificationJob(
            store_id=store.id, transaction_id=txn_q.id, recipient_id=rec.id,
            channel="sms", event_type="payment_confirmed", template_name="confirmed",
            message_body="test", status="queued", dispatch_attempts=1,
            next_retry_at=datetime.now(timezone.utc) - timedelta(seconds=10),
        )
        stale_sending_job = NotificationJob(
            store_id=store.id, transaction_id=txn_s.id, recipient_id=rec.id,
            channel="sms", event_type="payment_confirmed", template_name="confirmed",
            message_body="test", status="sending", attempt_count=1, claimed_at=past,
        )
        fresh_sending_job = NotificationJob(
            store_id=store.id, transaction_id=txn_recent.id, recipient_id=rec.id,
            channel="sms", event_type="payment_confirmed", template_name="confirmed",
            message_body="test", status="sending", attempt_count=1,
            claimed_at=datetime.now(timezone.utc) - timedelta(seconds=10),
        )
        db.add_all([q_job, stale_sending_job, fresh_sending_job])
        db.commit()
        q_id, s_id, fresh_id = q_job.id, stale_sending_job.id, fresh_sending_job.id

    def run_queued():
        with LocalSession() as s:
            with patch("app.workers.celery_app.dispatch_notification_job_task.delay") as m:
                recover_queued_notifications(s)
                return m.call_count

    with ThreadPoolExecutor(max_workers=4) as pool:
        enqueued_calls = sum(pool.map(lambda _: run_queued(), range(4)))
    assert enqueued_calls == 1

    def run_stale():
        with LocalSession() as s:
            return recover_stale_sending_notifications(s)

    with ThreadPoolExecutor(max_workers=4) as pool:
        stale_counts = sum(pool.map(lambda _: run_stale(), range(4)))
    assert stale_counts == 1

    with LocalSession() as db:
        s_row = db.get(NotificationJob, s_id)
        fresh_row = db.get(NotificationJob, fresh_id)
        assert s_row.status == "delivery_uncertain"
        assert s_row.claimed_at is None
        assert fresh_row.status == "sending"  # Fresh claim untouched
        logs = db.scalars(select(NotificationDeliveryLog).where(NotificationDeliveryLog.job_id == s_id)).all()
        assert len(logs) == 1
        assert logs[0].error_code == "WORKER_CLAIM_EXPIRED"

    eng.dispose()


def test_delivery_uncertain_review_and_invalid_state_transitions(client, auth_headers, db_session, owner_user, store_and_account):
    store, _ = store_and_account
    rec = add_recipient(
        db_session, store=store, user_id=owner_user.id,
        data=RecipientCreate(name="Owner", phone_e164="+919876543214"),
    )
    txn = create_transaction(
        db_session, store=store, user_id=owner_user.id,
        data=TransactionCreate(external_utr="UNCERT01", amount=Decimal("250.00"), status="confirmed"),
    )
    uncertain_job = NotificationJob(
        store_id=store.id, transaction_id=txn.id, recipient_id=rec.id,
        channel="sms", event_type="payment_confirmed", template_name="confirmed",
        message_body="msg", status="sending", attempt_count=1,
        claimed_at=datetime.now(timezone.utc) - timedelta(seconds=600),
    )
    db_session.add(uncertain_job)
    db_session.commit()

    # Sweep moves it to delivery_uncertain and NEVER auto-resends externally
    with patch("app.services.notification_service.DLTSMSAdapter.send") as mock_send:
        summary = run_recovery_and_retry_sweep(db_session)
        assert summary["stale_sending_uncertain"] == 1
        assert mock_send.call_count == 0

    # Plain retry without confirm_uncertain=true must be rejected (422)
    r_no_confirm = client.post(f"/api/v1/notifications/jobs/{uncertain_job.id}/retry", headers=auth_headers)
    assert r_no_confirm.status_code == 422

    # Owner can explicitly resolve as 'sent' without re-sending externally
    r_resolve = client.post(
        f"/api/v1/notifications/jobs/{uncertain_job.id}/resolve?resolution=sent",
        headers=auth_headers,
    )
    assert r_resolve.status_code == 200
    assert r_resolve.json()["status"] == "sent"

    # Invalid state transitions rejected
    with pytest.raises(ValidationError):
        validate_notification_transition("sent", "sending")
    with pytest.raises(ValidationError):
        validate_notification_transition("cancelled", "sending")
    with pytest.raises(ValidationError):
        validate_notification_transition("queued", "sent")

"""Stage 2 regression tests: notification idempotency, Celery dispatch, QR deactivation, CSV safety."""

import csv
import io
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import patch

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.database import Base
from app.integrations.notifications.base import DeliveryResult
from app.models.notification import NotificationDeliveryLog, NotificationJob
from app.models.qr_report_audit import QRConfiguration
from app.schemas.analytics import NotificationPreferenceUpdate, RecipientCreate
from app.schemas.transaction import TransactionCreate, TransactionStatusUpdate
from app.services.notification_service import (
    add_recipient,
    dispatch_transaction_notifications,
    execute_notification_job,
    update_preferences,
)
from app.services.transaction_service import create_transaction, update_transaction_status
from app.utils.csv_safety import sanitize_csv_cell
from app.workers.celery_app import process_notification_job_id


def test_notification_repeated_and_concurrent_dispatch_idempotent(tmp_path, store_and_account, owner_user):
    # Use file-backed SQLite so multiple threads share the exact same DB & unique constraint
    db_file = tmp_path / "conc_notif.db"
    eng = create_engine(
        f"sqlite+pysqlite:///{db_file}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    Base.metadata.create_all(bind=eng)
    LocalSession = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)

    with LocalSession() as db:
        from app.schemas.store import StoreCreate
        from app.services.auth_service import ensure_owner_role_and_user
        from app.services.store_service import create_or_get_store

        owner = ensure_owner_role_and_user(
            db, email="conc@test.example.com", password="ConcPassword!123", full_name="Conc"
        )
        store = create_or_get_store(db, owner_id=owner.id, data=StoreCreate(name="Conc Store"))
        add_recipient(
            db, store=store, user_id=owner.id, data=RecipientCreate(name="Owner", phone_e164="+919876543210")
        )
        update_preferences(
            db, store=store, user_id=owner.id, data=NotificationPreferenceUpdate(sms_enabled=True, notify_on_confirmed=True)
        )
        txn = create_transaction(
            db, store=store, user_id=owner.id,
            data=TransactionCreate(external_utr="CONCUTR001", amount=Decimal("150.00"), status="confirmed"),
        )
        store_id, txn_id = store.id, txn.id

    def worker_call():
        with LocalSession() as s:
            from app.models.store import Store
            from app.models.transaction import Transaction

            st = s.get(Store, store_id)
            tx = s.get(Transaction, txn_id)
            with patch("app.workers.celery_app.dispatch_notification_job_task.delay") as mock_delay:
                jobs = dispatch_transaction_notifications(s, store=st, transaction=tx, dispatch_async=True)
                return len(jobs), mock_delay.call_count

    with ThreadPoolExecutor(max_workers=4) as pool:
        outcomes = list(pool.map(lambda _: worker_call(), range(4)))

    total_created = sum(c for c, _ in outcomes)
    total_delayed = sum(d for _, d in outcomes)
    assert total_created == 1
    assert total_delayed == 1

    # Repeated sequential dispatch creates 0 more jobs
    with LocalSession() as s:
        from app.models.store import Store
        from app.models.transaction import Transaction

        st = s.get(Store, store_id)
        tx = s.get(Transaction, txn_id)
        with patch("app.workers.celery_app.dispatch_notification_job_task.delay") as mock_delay:
            again = dispatch_transaction_notifications(s, store=st, transaction=tx, dispatch_async=True)
            assert again == []
            assert mock_delay.call_count == 0
        count_in_db = s.query(NotificationJob).filter_by(transaction_id=txn_id).count()
        assert count_in_db == 1

    eng.dispose()


def test_celery_duplicate_task_execution_and_retry_guards(client, auth_headers, db_session, owner_user, store_and_account):
    store, _ = store_and_account
    rec = add_recipient(
        db_session, store=store, user_id=owner_user.id,
        data=RecipientCreate(name="Owner", phone_e164="+919812345678"),
    )
    update_preferences(
        db_session, store=store, user_id=owner_user.id,
        data=NotificationPreferenceUpdate(sms_enabled=True, max_retries=2),
    )
    txn = create_transaction(
        db_session, store=store, user_id=owner_user.id,
        data=TransactionCreate(external_utr="CELERYUTR01", amount=Decimal("320.00"), status="confirmed"),
    )

    with patch("app.workers.celery_app.dispatch_notification_job_task.delay") as mock_delay:
        jobs = dispatch_transaction_notifications(db_session, store=store, transaction=txn, dispatch_async=True)
        assert len(jobs) == 1
        assert jobs[0].status == "queued"
        mock_delay.assert_called_once_with(str(jobs[0].id))

    job = jobs[0]
    ok_res = DeliveryResult(success=True, provider_name="mock_sms", status="sent", provider_message_id="msg-1")

    # Simulate duplicate Celery task delivery for same job_id -> send() called ONLY ONCE
    with patch("app.services.notification_service.DLTSMSAdapter.send", return_value=ok_res) as mock_send:
        first_status = process_notification_job_id(db_session, str(job.id))
        second_status = process_notification_job_id(db_session, str(job.id))
        assert first_status == "sent"
        assert second_status == "skipped:sent"
        assert mock_send.call_count == 1

    # Retrying an already-sent job via API must be rejected (422)
    retry_sent = client.post(f"/api/v1/notifications/jobs/{job.id}/retry", headers=auth_headers)
    assert retry_sent.status_code == 422

    # Failure exhaustion -> failed -> manual retry succeeds
    txn_fail = create_transaction(
        db_session, store=store, user_id=owner_user.id,
        data=TransactionCreate(external_utr="CELERYUTR02", amount=Decimal("410.00"), status="confirmed"),
    )
    with patch("app.workers.celery_app.dispatch_notification_job_task.delay"):
        fail_jobs = dispatch_transaction_notifications(db_session, store=store, transaction=txn_fail, dispatch_async=True)
    fjob = fail_jobs[0]

    fail_res = DeliveryResult(success=False, provider_name="mock_sms", status="failed", error_code="TIMEOUT", error_message="Gateway timeout")
    with patch("app.services.notification_service.DLTSMSAdapter.send", return_value=fail_res):
        execute_notification_job(db_session, job=fjob, recipient=rec)
        assert fjob.status == "retrying"
        assert fjob.attempt_count == 1
        execute_notification_job(db_session, job=fjob, recipient=rec)
        assert fjob.status == "failed"
        assert fjob.attempt_count == 2

    # Owner manual retry of failed job is permitted and recovers to 'sent'
    with patch("app.services.notification_service.DLTSMSAdapter.send", return_value=ok_res):
        retry_failed = client.post(f"/api/v1/notifications/jobs/{fjob.id}/retry", headers=auth_headers)
        assert retry_failed.status_code == 200
        assert retry_failed.json()["status"] == "sent"
        assert retry_failed.json()["attempt_count"] == 3

    logs = db_session.scalars(
        select(NotificationDeliveryLog).where(NotificationDeliveryLog.job_id == fjob.id)
    ).all()
    assert len(logs) == 3


def test_failed_reversal_preference_and_rollback_safety(db_session, owner_user, store_and_account):
    store, _ = store_and_account
    add_recipient(
        db_session, store=store, user_id=owner_user.id,
        data=RecipientCreate(name="Owner", phone_e164="+919899990000"),
    )

    # Disabled notify_on_failed_reversal -> 0 jobs
    update_preferences(
        db_session, store=store, user_id=owner_user.id,
        data=NotificationPreferenceUpdate(sms_enabled=True, notify_on_failed_reversal=False),
    )
    txn1 = create_transaction(
        db_session, store=store, user_id=owner_user.id,
        data=TransactionCreate(external_utr="REVPREF01", amount=Decimal("100.00"), status="confirmed"),
    )
    with patch("app.workers.celery_app.dispatch_notification_job_task.delay"):
        update_transaction_status(
            db_session, store=store, transaction_id=txn1.id, user_id=owner_user.id,
            data=TransactionStatusUpdate(status="reversed"),
        )
    assert db_session.query(NotificationJob).filter_by(transaction_id=txn1.id, event_type="payment_reversed").count() == 0

    # Enabled notify_on_failed_reversal -> creates payment_reversed job
    update_preferences(
        db_session, store=store, user_id=owner_user.id,
        data=NotificationPreferenceUpdate(notify_on_failed_reversal=True),
    )
    txn2 = create_transaction(
        db_session, store=store, user_id=owner_user.id,
        data=TransactionCreate(external_utr="REVPREF02", amount=Decimal("200.00"), status="confirmed"),
    )
    with patch("app.workers.celery_app.dispatch_notification_job_task.delay"):
        update_transaction_status(
            db_session, store=store, transaction_id=txn2.id, user_id=owner_user.id,
            data=TransactionStatusUpdate(status="reversed"),
        )
    assert db_session.query(NotificationJob).filter_by(transaction_id=txn2.id, event_type="payment_reversed").count() == 1

    # Uncommitted/rolled-back transaction must never produce notification jobs
    uncommitted_txn = TransactionCreate(external_utr="ROLLBACK01", amount=Decimal("50.00"), status="confirmed")
    from app.models.transaction import Transaction
    ghost = Transaction(
        store_id=store.id,
        internal_reference="PT-GHOST-1",
        external_utr="ROLLBACK01",
        amount=uncommitted_txn.amount,
        currency="INR",
        transaction_timestamp=datetime.now(timezone.utc),
        status="confirmed",
        payment_type="customer_payment",
        evidence_source="manual_reconciliation",
        is_demo=False,
    )
    db_session.add(ghost)
    db_session.flush()
    ghost_id = ghost.id
    db_session.rollback()
    assert dispatch_transaction_notifications(db_session, store=store, transaction=ghost) == []
    assert db_session.query(NotificationJob).filter_by(transaction_id=ghost_id).count() == 0


def test_qr_configuration_invalidation_preserves_history(client, auth_headers, db_session, store_and_account):
    _, account = store_and_account

    # Create QR config with initial UPI ID
    r_gen = client.post(
        "/api/v1/qr/generate",
        headers=auth_headers,
        json={
            "receiving_account_id": str(account.id),
            "label": "Initial Counter QR",
            "qr_mode": "static",
            "transaction_note": "Store",
            "save_config": True,
        },
    )
    assert r_gen.status_code == 200
    old_cfg_id = r_gen.json()["config"]["id"]

    # Edit UPI ID
    r_edit = client.patch(
        f"/api/v1/stores/current/accounts/{account.id}",
        headers=auth_headers,
        json={"upi_id": "lakshmi.v2@okicici"},
    )
    assert r_edit.status_code == 200

    # Historical QR row is preserved in DB with is_active=False (not deleted)
    import uuid as _uuid
    old_row = db_session.get(QRConfiguration, _uuid.UUID(old_cfg_id))
    assert old_row is not None
    assert old_row.is_active is False

    # Active configs endpoint excludes stale QR; include_inactive=true preserves auditability
    active_list = client.get("/api/v1/qr/configs", headers=auth_headers).json()
    assert all(c["id"] != old_cfg_id for c in active_list)
    all_list = client.get("/api/v1/qr/configs?include_inactive=true", headers=auth_headers).json()
    assert any(c["id"] == old_cfg_id and c["is_active"] is False for c in all_list)

    # Downloading deactivated QR fails with 422
    assert client.get(f"/api/v1/qr/{old_cfg_id}/download", headers=auth_headers).status_code == 422

    # Generating new QR works with updated UPI ID
    r_new = client.post(
        "/api/v1/qr/generate",
        headers=auth_headers,
        json={
            "receiving_account_id": str(account.id),
            "label": "New Counter QR",
            "qr_mode": "static",
            "save_config": True,
        },
    )
    assert r_new.status_code == 200
    new_cfg_id = r_new.json()["config"]["id"]
    assert "pa=lakshmi.v2%40okicici" in r_new.json()["validation"]["upi_uri"]
    assert client.get(f"/api/v1/qr/{new_cfg_id}/download", headers=auth_headers).status_code == 200


def test_csv_formula_injection_protection_preserves_numbers(client, auth_headers, db_session, owner_user, store_and_account):
    store, account = store_and_account
    assert sanitize_csv_cell("=CMD|' /C calc'!A0") == "'=CMD|' /C calc'!A0"
    assert sanitize_csv_cell("  +1+1") == "'  +1+1"
    assert sanitize_csv_cell("-2+3") == "'-2+3"
    assert sanitize_csv_cell("@SUM(A1:A2)") == "'@SUM(A1:A2)"
    assert sanitize_csv_cell("\t=1+1") == "'\t=1+1"
    assert sanitize_csv_cell("Rice and Dal") == "Rice and Dal"

    create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account.id,
            external_utr="=HYPERLINK(\"http://evil\",\"UTR\")",
            amount=Decimal("450.50"),
            status="confirmed",
            notes="  =1+1 malicious note",
        ),
    )

    csv_resp = client.get("/api/v1/transactions/export/csv", headers=auth_headers)
    assert csv_resp.status_code == 200
    rows = list(csv.reader(io.StringIO(csv_resp.text)))
    data_row = rows[1]
    assert data_row[1].startswith("'=")
    assert data_row[2] == "450.50"  # Monetary numeric field untouched
    assert data_row[9].startswith("'  =1+1")

    rpt_resp = client.post(
        "/api/v1/reports/generate",
        headers=auth_headers,
        json={"report_type": "transaction", "export_format": "csv"},
    )
    assert rpt_resp.status_code == 200
    rpt_text = rpt_resp.content.decode("utf-8")
    assert "'=HYPERLINK" in rpt_text
    assert "INR 450.50" in rpt_text

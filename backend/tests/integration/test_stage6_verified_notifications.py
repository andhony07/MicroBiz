"""Stage 6 integration & security tests: payment.confirmed outbox, Web Push/WhatsApp/SMS, & RBAC."""

import base64
import hashlib
import hmac
import json
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.core.database import Base
from app.core.logging import redact_sensitive_fields
from app.core.security import hash_password
from app.models.auth import Role, User
from app.models.notification import (
    NotificationDeliveryLog,
    NotificationJob,
    NotificationOutboxEvent,
    PushSubscription,
)
from app.models.qr_report_audit import AuditLog
from app.models.reconciliation import ReconciliationRecord
from app.models.store import Store
from app.models.transaction import Transaction
from app.schemas.analytics import (
    NotificationPreferenceUpdate,
    PushSubscriptionCreate,
    RecipientCreate,
)
from app.schemas.reconciliation import ReconciliationReviewAction
from app.schemas.store import ReceivingAccountCreate, StoreCreate
from app.schemas.transaction import TransactionCreate, TransactionStatusUpdate
from app.services.auth_service import ensure_owner_role_and_user
from app.services.notification_service import (
    add_recipient,
    dispatch_transaction_notifications,
    register_push_subscription,
    update_preferences,
)
from app.services.reconciliation_service import (
    import_and_reconcile_csv,
    preview_csv_statement,
    review_reconciliation_record,
)
from app.services.store_service import create_or_get_store
from app.services.transaction_service import create_transaction, update_transaction_status
from app.workers.celery_app import process_notification_job_id

IST = ZoneInfo("Asia/Kolkata")


def _b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _generate_synthetic_vapid_and_device_keys():
    vapid_priv = ec.generate_private_key(ec.SECP256R1())
    vapid_priv_b64 = _b64u(
        vapid_priv.private_numbers().private_value.to_bytes(32, "big")
    )
    vapid_pub_b64 = _b64u(
        vapid_priv.public_key().public_bytes(
            serialization.Encoding.X962,
            serialization.PublicFormat.UncompressedPoint,
        )
    )
    ua_priv = ec.generate_private_key(ec.SECP256R1())
    ua_pub_b64 = _b64u(
        ua_priv.public_key().public_bytes(
            serialization.Encoding.X962,
            serialization.PublicFormat.UncompressedPoint,
        )
    )
    ua_auth_b64 = _b64u(os.urandom(16))
    return vapid_pub_b64, vapid_priv_b64, ua_pub_b64, ua_auth_b64


def test_payment_confirmed_outbox_gating_and_no_duplicate_events(
    db_session, owner_user, store_and_account
):
    store, account = store_and_account
    now_ist = datetime(2026, 12, 10, 14, 15, tzinfo=IST).astimezone(timezone.utc)

    # Enable push+sms+wa on store (still with external creds unconfigured to inspect jobs safely)
    add_recipient(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=RecipientCreate(name="Owner", phone_e164="+919876543210", whatsapp_opted_in=True),
    )
    update_preferences(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=NotificationPreferenceUpdate(notify_on_confirmed=True, sms_enabled=True),
    )

    pending_match = create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account.id,
            external_utr="634200001001",
            amount=Decimal("450.00"),
            status="pending",
            evidence_source="manual_reconciliation",
            transaction_timestamp=now_ist,
        ),
    )
    amb_1 = create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account.id,
            amount=Decimal("200.00"),
            status="pending",
            evidence_source="qr_intent",
            transaction_timestamp=now_ist,
        ),
    )
    amb_2 = create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account.id,
            amount=Decimal("200.00"),
            status="pending",
            evidence_source="qr_intent",
            transaction_timestamp=now_ist,
        ),
    )
    reject_target = create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account.id,
            external_utr="634200001009",
            amount=Decimal("125.00"),
            status="pending",
            evidence_source="manual_reconciliation",
            transaction_timestamp=now_ist,
        ),
    )

    csv_bytes = (
        "Txn Date,Description,Credit,Debit,UTR\n"
        "10/12/2026,UPI/CR/634200001001/Grocery,450.00,,634200001001\n"
        "10/12/2026,UPI/CR/Ambiguous200,200.00,,\n"
        "10/12/2026,UPI/CR/634200001009/ToReject,125.00,,634200001009\n"
        "10/12/2026,UPI/CR/REFUND/634200001008/Reversal,,50.00,634200001008\n"
    ).encode("utf-8")

    # 1) CSV preview MUST emit 0 events and 0 jobs
    preview_csv_statement(filename="stmt.csv", content=csv_bytes)
    assert db_session.query(NotificationOutboxEvent).count() == 0
    assert db_session.query(NotificationJob).count() == 0

    # 2) CSV import alone (even exact UTR match 'matched') MUST emit 0 events & 0 jobs
    with patch("app.workers.celery_app.dispatch_notification_job_task.delay") as mock_delay:
        batch = import_and_reconcile_csv(
            db_session,
            store=store,
            user_id=owner_user.id,
            filename="stmt.csv",
            content=csv_bytes,
            receiving_account_id=account.id,
        )
        assert mock_delay.call_count == 0
    assert db_session.query(NotificationOutboxEvent).count() == 0
    assert db_session.query(NotificationJob).count() == 0

    records = list(
        db_session.scalars(
            select(ReconciliationRecord)
            .where(ReconciliationRecord.batch_id == batch.id)
            .order_by(ReconciliationRecord.row_number.asc())
        ).all()
    )
    rec_confirm, rec_ambig, rec_reject, rec_rev = records
    assert rec_ambig.match_status == "ambiguous"

    # 3) Rejecting a match emits 0 events & 0 jobs
    with patch("app.workers.celery_app.dispatch_notification_job_task.delay") as mock_delay:
        review_reconciliation_record(
            db_session,
            store=store,
            batch_id=batch.id,
            record_id=rec_reject.id,
            user_id=owner_user.id,
            review=ReconciliationReviewAction(action="reject"),
        )
        assert mock_delay.call_count == 0
    assert db_session.query(NotificationOutboxEvent).count() == 0

    # 4) Reversal confirmation does NOT emit payment.confirmed outbox event
    with patch("app.workers.celery_app.dispatch_notification_job_task.delay"):
        review_reconciliation_record(
            db_session,
            store=store,
            batch_id=batch.id,
            record_id=rec_rev.id,
            user_id=owner_user.id,
            review=ReconciliationReviewAction(action="confirm_new", classification="reversal"),
        )
    assert (
        db_session.query(NotificationOutboxEvent)
        .filter_by(event_type="payment.confirmed")
        .count()
        == 0
    )

    # 5) Explicit owner confirmation creates EXACTLY ONE atomic payment.confirmed event
    with patch("app.workers.celery_app.dispatch_notification_job_task.delay") as mock_delay:
        review_reconciliation_record(
            db_session,
            store=store,
            batch_id=batch.id,
            record_id=rec_confirm.id,
            user_id=owner_user.id,
            review=ReconciliationReviewAction(action="confirm_match"),
        )
        assert mock_delay.call_count == 1

    events = list(
        db_session.scalars(
            select(NotificationOutboxEvent).where(
                NotificationOutboxEvent.transaction_id == pending_match.id,
                NotificationOutboxEvent.event_type == "payment.confirmed",
            )
        ).all()
    )
    assert len(events) == 1
    payload = events[0].payload_json
    assert payload["store_name"] == store.name
    assert payload["amount_inr"] == "450.00"
    assert payload["reference_masked"] == "****1001"
    assert "****" in payload["receiving_account_masked"]
    assert payload["source"] == "bank statement reconciliation"
    assert payload["route"] == f"/transactions/{pending_match.id}"
    assert "Customer just paid" not in payload["message_body"]

    # 6) Settling or re-confirming same transaction creates ZERO duplicate payment.confirmed events
    with patch("app.workers.celery_app.dispatch_notification_job_task.delay") as mock_delay:
        update_transaction_status(
            db_session,
            store=store,
            transaction_id=pending_match.id,
            user_id=owner_user.id,
            data=TransactionStatusUpdate(status="settled"),
        )
        dispatch_transaction_notifications(
            db_session, store=store, transaction=pending_match, dispatch_async=True
        )
        assert mock_delay.call_count == 0
    assert (
        db_session.query(NotificationOutboxEvent)
        .filter_by(transaction_id=pending_match.id, event_type="payment.confirmed")
        .count()
        == 1
    )

    # 7) Duplicate CSV re-import creates 0 new payment.confirmed events
    with patch("app.workers.celery_app.dispatch_notification_job_task.delay") as mock_delay:
        dup_csv = (
            "Txn Date,Description,Credit,Debit,UTR\n"
            "10/12/2026,UPI/CR/634200001001/DuplicateRow,450.00,,634200001001\n"
        ).encode("utf-8")
        dup_batch = import_and_reconcile_csv(
            db_session,
            store=store,
            user_id=owner_user.id,
            filename="stmt_dup.csv",
            content=dup_csv,
            receiving_account_id=account.id,
        )
        assert dup_batch.duplicate_count == 1
        assert mock_delay.call_count == 0
    assert db_session.query(NotificationOutboxEvent).count() == 1


def test_multichannel_push_whatsapp_sms_delivery_failures_expiry_and_dlr_webhook(
    client, auth_headers, db_session, owner_user, store_and_account
):
    store, account = store_and_account
    vapid_pub, vapid_priv, ua_pub, ua_auth = _generate_synthetic_vapid_and_device_keys()

    settings = get_settings()
    orig_vals = (
        settings.vapid_public_key,
        settings.vapid_private_key,
        settings.vapid_subject,
        settings.whatsapp_enabled,
        settings.whatsapp_phone_number_id,
        settings.whatsapp_access_token,
        settings.whatsapp_app_secret,
        settings.sms_provider,
        settings.sms_api_url,
        settings.sms_api_key,
        settings.sms_sender_id,
        settings.sms_dlt_entity_id,
    )
    try:
        # Unconfigured gateway status initially
        gw_unconf = client.get("/api/v1/notifications/gateway-status", headers=auth_headers)
        assert gw_unconf.status_code == 200
        assert gw_unconf.json()["push"]["configured"] is False
        assert gw_unconf.json()["whatsapp"]["configured"] is False
        assert gw_unconf.json()["sms"]["configured"] is False

        # Enable mocked external providers safely in memory
        settings.vapid_public_key = vapid_pub
        settings.vapid_private_key = vapid_priv
        settings.vapid_subject = "mailto:owner@test.example.com"
        settings.whatsapp_enabled = True
        settings.whatsapp_phone_number_id = "1234567890"
        settings.whatsapp_access_token = "test-wa-secret-token"
        settings.whatsapp_app_secret = "test-wa-app-secret"
        settings.sms_provider = "synthetic_dlt"
        settings.sms_api_url = "https://sms.example.invalid/send"
        settings.sms_api_key = "test-sms-secret-key"
        settings.sms_sender_id = "PYTRCK"
        settings.sms_dlt_entity_id = "110100000001"

        gw_conf = client.get("/api/v1/notifications/gateway-status", headers=auth_headers)
        assert gw_conf.status_code == 200
        assert gw_conf.json()["push"]["configured"] is True
        assert gw_conf.json()["push"]["vapid_public_key"] == vapid_pub
        # Ensure private key is NEVER leaked
        assert vapid_priv not in gw_conf.text

        # Register browser push subscription & opted-in phone recipient
        sub_resp = client.post(
            "/api/v1/notifications/push-subscriptions",
            headers=auth_headers,
            json={
                "endpoint": "https://fcm.googleapis.com/fcm/send/synthetic-device-1",
                "p256dh_key": ua_pub,
                "auth_secret": ua_auth,
                "device_label": "Counter Tablet",
            },
        )
        assert sub_resp.status_code == 201, sub_resp.text
        sub_id = sub_resp.json()["id"]
        assert "p256dh_key" not in sub_resp.json()
        assert "auth_secret" not in sub_resp.json()

        add_recipient(
            db_session,
            store=store,
            user_id=owner_user.id,
            data=RecipientCreate(name="Shop Owner", phone_e164="+919876543211", whatsapp_opted_in=True),
        )
        update_preferences(
            db_session,
            store=store,
            user_id=owner_user.id,
            data=NotificationPreferenceUpdate(
                push_enabled=True,
                whatsapp_enabled=True,
                sms_enabled=True,
                notify_on_confirmed=True,
            ),
        )

        # Create pending txn and confirm it cleanly
        txn = create_transaction(
            db_session,
            store=store,
            user_id=owner_user.id,
            data=TransactionCreate(
                receiving_account_id=account.id,
                external_utr="634200002001",
                amount=Decimal("640.00"),
                status="pending",
                evidence_source="manual_reconciliation",
            ),
        )
        with patch("app.workers.celery_app.dispatch_notification_job_task.delay") as mock_delay:
            update_transaction_status(
                db_session,
                store=store,
                transaction_id=txn.id,
                user_id=owner_user.id,
                data=TransactionStatusUpdate(status="confirmed"),
            )
            assert mock_delay.call_count == 3  # 1 push + 1 whatsapp + 1 sms

        jobs = list(
            db_session.scalars(
                select(NotificationJob).where(NotificationJob.transaction_id == txn.id)
            ).all()
        )
        assert {j.channel for j in jobs} == {"push", "whatsapp", "sms"}

        # Execute each job against mocked httpx.Client.post (NO real network sends)
        def fake_post(self, url, **kwargs):
            resp = MagicMock()
            resp.headers = {}
            if "fcm.googleapis.com" in str(url):
                assert kwargs["headers"]["Content-Encoding"] == "aes128gcm"
                assert kwargs["headers"]["Authorization"].startswith("vapid t=")
                resp.status_code = 201
                resp.content = b""
                return resp
            if "graph.facebook.com" in str(url):
                resp.status_code = 200
                resp.content = b'{"messages":[{"id":"wamid.synthetic123"}]}'
                resp.json.return_value = {"messages": [{"id": "wamid.synthetic123"}]}
                return resp
            resp.status_code = 200
            resp.content = b'{"message_id":"sms.synthetic123"}'
            resp.json.return_value = {"message_id": "sms.synthetic123"}
            return resp

        with patch("httpx.Client.post", autospec=True, side_effect=fake_post):
            for j in jobs:
                assert process_notification_job_id(db_session, str(j.id)) == "sent"
                # Re-running same task idempotently skips without double-send
                assert process_notification_job_id(db_session, str(j.id)) == "skipped:sent"

        # Signed Meta WhatsApp delivery receipt promotes 'sent' -> 'delivered' + sets delivered_at
        wa_job = next(j for j in jobs if j.channel == "whatsapp")
        assert wa_job.status == "sent"
        assert wa_job.delivered_at is None
        wa_body = json.dumps(
            {
                "entry": [
                    {
                        "changes": [
                            {
                                "value": {
                                    "statuses": [
                                        {"id": "wamid.synthetic123", "status": "delivered"}
                                    ]
                                }
                            }
                        ]
                    }
                ]
            }
        ).encode("utf-8")
        bad_sig = client.post(
            "/api/v1/notifications/webhooks/whatsapp",
            content=wa_body,
            headers={"X-Hub-Signature-256": "sha256=deadbeef"},
        )
        assert bad_sig.status_code == 401

        sig = "sha256=" + hmac.new(
            settings.whatsapp_app_secret.encode("utf-8"), wa_body, hashlib.sha256
        ).hexdigest()
        good_sig = client.post(
            "/api/v1/notifications/webhooks/whatsapp",
            content=wa_body,
            headers={"X-Hub-Signature-256": sig},
        )
        assert good_sig.status_code == 200
        assert good_sig.json()["updated"] == 1
        db_session.refresh(wa_job)
        assert wa_job.status == "delivered"
        assert wa_job.delivered_at is not None

        # Expired push endpoint (HTTP 410) automatically deactivates subscription & never alters txn
        expired_resp = MagicMock()
        expired_resp.status_code = 410
        expired_resp.headers = {}
        expired_resp.text = "Gone"
        mock_client = MagicMock()
        mock_client.__enter__.return_value = mock_client
        mock_client.__exit__.return_value = False
        mock_client.post.return_value = expired_resp
        with patch("app.integrations.notifications.webpush.httpx.Client", return_value=mock_client):
            test_push = client.post(
                "/api/v1/notifications/test",
                headers=auth_headers,
                json={"channel": "push", "push_subscription_id": sub_id},
            )
            assert test_push.status_code == 200
            assert test_push.json()["status"] == "failed"

        sub_obj = db_session.get(PushSubscription, uuid.UUID(sub_id))
        assert sub_obj.is_active is False
        db_session.refresh(txn)
        assert txn.status == "confirmed"
    finally:
        (
            settings.vapid_public_key,
            settings.vapid_private_key,
            settings.vapid_subject,
            settings.whatsapp_enabled,
            settings.whatsapp_phone_number_id,
            settings.whatsapp_access_token,
            settings.whatsapp_app_secret,
            settings.sms_provider,
            settings.sms_api_url,
            settings.sms_api_key,
            settings.sms_sender_id,
            settings.sms_dlt_entity_id,
        ) = orig_vals


def test_stage6_security_ssrf_cross_owner_staff_and_log_redaction(
    client, auth_headers, db_session, owner_user, store_and_account
):
    store, _ = store_and_account
    _, _, ua_pub, ua_auth = _generate_synthetic_vapid_and_device_keys()

    # 1) Unauthenticated access rejected
    assert client.get("/api/v1/notifications/events").status_code == 401
    assert client.get("/api/v1/notifications/push-subscriptions").status_code == 401

    # 2) SSRF & invalid E.164 guards
    for bad_ep in [
        "http://fcm.googleapis.com/fcm/send/insecure",
        "https://127.0.0.1/push",
        "https://169.254.169.254/latest",
    ]:
        r = client.post(
            "/api/v1/notifications/push-subscriptions",
            headers=auth_headers,
            json={"endpoint": bad_ep, "p256dh_key": ua_pub, "auth_secret": ua_auth},
        )
        assert r.status_code == 422

    bad_phone = client.post(
        "/api/v1/notifications/recipients",
        headers=auth_headers,
        json={"name": "Bad Phone", "phone_e164": "9876543210"},
    )
    assert bad_phone.status_code == 422

    # 3) Staff role blocked from notification preferences & push subscriptions
    staff_role = db_session.scalar(select(Role).where(Role.name == "staff"))
    staff_user = User(
        email="staffstage6@test.example.com",
        password_hash=hash_password("StaffStage6!123"),
        full_name="Counter Staff",
        role_id=staff_role.id,
    )
    db_session.add(staff_user)
    db_session.commit()
    staff_token = client.post(
        "/api/v1/auth/login",
        json={"email": "staffstage6@test.example.com", "password": "StaffStage6!123"},
    ).json()["access_token"]
    staff_headers = {"Authorization": f"Bearer {staff_token}"}
    assert client.get("/api/v1/notifications/preferences", headers=staff_headers).status_code == 403
    assert client.post(
        "/api/v1/notifications/push-subscriptions",
        headers=staff_headers,
        json={
            "endpoint": "https://fcm.googleapis.com/fcm/send/staff-try",
            "p256dh_key": ua_pub,
            "auth_secret": ua_auth,
        },
    ).status_code == 403

    # 4) Cross-owner push subscription deletion / access isolation
    owner_sub = register_push_subscription(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=PushSubscriptionCreate(
            endpoint="https://fcm.googleapis.com/fcm/send/owner-sub-only",
            p256dh_key=ua_pub,
            auth_secret=ua_auth,
            device_label="Owner Browser",
        ),
    )
    other_owner = ensure_owner_role_and_user(
        db_session,
        email="otherowner6@test.example.com",
        password="OtherOwner6!123",
        full_name="Other Store Owner",
    )
    create_or_get_store(
        db_session,
        owner_id=other_owner.id,
        data=StoreCreate(name="Other Store"),
    )
    other_token = client.post(
        "/api/v1/auth/login",
        json={"email": "otherowner6@test.example.com", "password": "OtherOwner6!123"},
    ).json()["access_token"]
    other_headers = {"Authorization": f"Bearer {other_token}"}

    assert (
        client.delete(
            f"/api/v1/notifications/push-subscriptions/{owner_sub.id}",
            headers=other_headers,
        ).status_code
        == 404
    )

    # 5) Log redaction hides secret keys
    redacted = redact_sensitive_fields(
        None,
        "info",
        {
            "vapid_private_key": "super-secret-vapid",
            "whatsapp_access_token": "EAAG-secret-token",
            "sms_api_key": "sms-secret",
            "nested": {"auth_secret": "sub-auth-secret"},
        },
    )
    assert redacted["vapid_private_key"] == "[REDACTED]"
    assert redacted["whatsapp_access_token"] == "[REDACTED]"
    assert redacted["sms_api_key"] == "[REDACTED]"
    assert redacted["nested"]["auth_secret"] == "[REDACTED]"

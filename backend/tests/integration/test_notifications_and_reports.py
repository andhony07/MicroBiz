"""Integration tests for notifications, retry behavior, demo isolation, and PDF/CSV reports."""

from datetime import datetime, timezone
from decimal import Decimal

from app.reports.generator import format_inr, generate_report
from app.schemas.analytics import NotificationPreferenceUpdate, RecipientCreate
from app.schemas.transaction import TransactionCreate
from app.services.notification_service import (
    add_recipient,
    dispatch_transaction_notifications,
    format_payment_alert,
    send_test_notification,
    update_preferences,
)
from app.services.transaction_service import create_transaction


def test_notification_formatting_and_demo_isolation(db_session, owner_user, store_and_account):
    store, _ = store_and_account
    ts = datetime(2026, 12, 7, 15, 12, tzinfo=timezone.utc)  # 08:42 PM IST

    confirmed_msg = format_payment_alert(
        store_name="Grocery Store",
        amount=Decimal("450.00"),
        status="confirmed",
        timestamp=ts,
        reference="UTR123456",
    )
    assert "Status: Confirmed" in confirmed_msg
    assert "₹450.00" in confirmed_msg

    detected_msg = format_payment_alert(
        store_name="Grocery Store",
        amount=Decimal("450.00"),
        status="detected",
        timestamp=ts,
        reference="REF123",
    )
    assert "Verification pending." in detected_msg
    assert "Do not treat this as confirmed revenue." in detected_msg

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
        data=NotificationPreferenceUpdate(sms_enabled=True, whatsapp_enabled=True),
    )

    demo_txn = create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        is_demo=True,
        data=TransactionCreate(amount=Decimal("100.00"), status="confirmed"),
    )
    jobs = dispatch_transaction_notifications(db_session, store=store, transaction=demo_txn)
    assert jobs == []  # Demo data NEVER triggers SMS or WhatsApp


def test_sms_and_whatsapp_failure_and_retry_tracking(db_session, owner_user, store_and_account):
    store, _ = store_and_account
    rec = add_recipient(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=RecipientCreate(name="Mother", phone_e164="+919811112222", whatsapp_opted_in=False),
    )

    # Simulated SMS failure triggers retrying status with backoff
    sms_job = send_test_notification(
        db_session,
        store=store,
        user_id=owner_user.id,
        recipient_id=rec.id,
        channel="sms",
        simulate_failure=True,
    )
    assert sms_job.status == "retrying"
    assert sms_job.attempt_count == 1
    assert sms_job.next_retry_at is not None

    # Unopted WhatsApp recipient fails immediately with opt-in error
    wa_job = send_test_notification(
        db_session,
        store=store,
        user_id=owner_user.id,
        recipient_id=rec.id,
        channel="whatsapp",
        simulate_failure=False,
    )
    assert wa_job.status == "retrying"
    assert "opted in" in (wa_job.last_error or "")


def test_csv_and_pdf_report_generation(db_session, owner_user, store_and_account):
    store, account = store_and_account
    assert format_inr(Decimal("123456.78")) == "INR 1,23,456.78"

    create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account.id,
            external_utr="RPTUTR001",
            amount=Decimal("550.00"),
            status="confirmed",
        ),
    )

    _, csv_bytes, csv_mime = generate_report(
        db_session,
        store=store,
        user_id=owner_user.id,
        report_type="daily",
        export_format="csv",
    )
    assert csv_mime == "text/csv"
    assert b"RPTUTR001" in csv_bytes

    _, pdf_bytes, pdf_mime = generate_report(
        db_session,
        store=store,
        user_id=owner_user.id,
        report_type="daily",
        export_format="pdf",
    )
    assert pdf_mime == "application/pdf"
    assert pdf_bytes[:4] == b"%PDF"

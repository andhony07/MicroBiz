"""Integration tests for transactions, duplicate protection, webhooks, and CSV reconciliation."""

import hashlib
import hmac
import json
from decimal import Decimal

import pytest

from app.core.exceptions import ConflictError, ValidationError
from app.models.provider import PaymentProvider, ProviderCredential
from app.core.security import encrypt_secret
from app.schemas.reconciliation import ReconciliationReviewAction
from app.schemas.transaction import TransactionCreate, TransactionStatusUpdate
from app.services.reconciliation_service import import_and_reconcile_csv, review_reconciliation_record
from app.services.transaction_service import create_transaction, update_transaction_status


def test_duplicate_utr_and_idempotency_rejected(db_session, owner_user, store_and_account):
    store, account = store_and_account
    create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account.id,
            external_utr="434212345678",
            idempotency_key="idem-001",
            amount=Decimal("250.00"),
            status="confirmed",
        ),
    )

    with pytest.raises(ConflictError):
        create_transaction(
            db_session,
            store=store,
            user_id=owner_user.id,
            data=TransactionCreate(
                receiving_account_id=account.id,
                external_utr="434212345678",
                amount=Decimal("250.00"),
                status="confirmed",
            ),
        )

    with pytest.raises(ConflictError):
        create_transaction(
            db_session,
            store=store,
            user_id=owner_user.id,
            data=TransactionCreate(
                receiving_account_id=account.id,
                idempotency_key="idem-001",
                amount=Decimal("250.00"),
                status="confirmed",
            ),
        )


def test_invalid_status_transition_rejected(db_session, owner_user, store_and_account):
    store, _ = store_and_account
    txn = create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=TransactionCreate(amount=Decimal("100.00"), status="failed"),
    )
    with pytest.raises(ValidationError):
        update_transaction_status(
            db_session,
            store=store,
            transaction_id=txn.id,
            user_id=owner_user.id,
            data=TransactionStatusUpdate(status="confirmed"),
        )


def test_csv_reconciliation_workflow(db_session, owner_user, store_and_account):
    store, account = store_and_account

    # Pre-existing pending transaction matching row 1 UTR
    pending_txn = create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account.id,
            external_utr="434299990001",
            amount=Decimal("450.00"),
            status="pending",
            evidence_source="qr_intent",
        ),
    )

    csv_content = (
        "Date,Description,Credit,Debit,UTR\n"
        "07/12/2026,UPI/CR/434299990001/Ramesh,450.00,,434299990001\n"
        "07/12/2026,UPI/CR/434299990002/Suresh,180.00,,434299990002\n"
        "07/12/2026,NEFT/SALARY/REF99,12000.00,,\n"
        "07/12/2026,UPI/DR/434299990003/Wholesale,,950.00,434299990003\n"
    ).encode("utf-8")

    batch = import_and_reconcile_csv(
        db_session,
        store=store,
        user_id=owner_user.id,
        filename="dec_statement.csv",
        content=csv_content,
    )
    assert batch.total_rows == 4
    assert batch.matched_count == 1
    assert batch.unmatched_credits_count == 2
    assert batch.outgoing_count == 1

    # Duplicate file upload must be rejected
    with pytest.raises(ConflictError):
        import_and_reconcile_csv(
            db_session,
            store=store,
            user_id=owner_user.id,
            filename="dec_statement_copy.csv",
            content=csv_content,
        )

    # Review unmatched UPI credit and confirm as new customer payment
    unmatched_upi = next(r for r in batch.records if r.utr_reference == "434299990002")
    reviewed = review_reconciliation_record(
        db_session,
        store=store,
        batch_id=batch.id,
        record_id=unmatched_upi.id,
        user_id=owner_user.id,
        review=ReconciliationReviewAction(
            action="confirm_new",
            classification="customer_payment",
        ),
    )
    assert reviewed.match_status == "confirmed"
    assert reviewed.matched_transaction_id is not None

    # Confirm matched pending transaction
    matched_rec = next(r for r in batch.records if r.utr_reference == "434299990001")
    review_reconciliation_record(
        db_session,
        store=store,
        batch_id=batch.id,
        record_id=matched_rec.id,
        user_id=owner_user.id,
        review=ReconciliationReviewAction(action="confirm_match"),
    )
    db_session.refresh(pending_txn)
    assert pending_txn.status == "confirmed"


def test_webhook_signature_verification_and_idempotency(client, db_session, store_and_account):
    store, _ = store_and_account
    provider = (
        db_session.query(PaymentProvider)
        .filter_by(store_id=store.id, provider_code="bank_api")
        .first()
    )
    provider.status = "active"
    secret = "test-webhook-secret-key"
    db_session.add(
        ProviderCredential(
            provider_id=provider.id,
            key_name="webhook_secret",
            encrypted_value=encrypt_secret(secret),
            key_hint="****-key",
        )
    )
    db_session.commit()

    body = json.dumps({
        "event_id": "evt_1001",
        "utr": "500112233445",
        "amount": "325.00",
        "currency": "INR",
        "status": "confirmed",
    }).encode("utf-8")
    sig = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()

    # Bad signature rejected
    bad_resp = client.post(
        f"/api/v1/providers/webhooks/{store.id}/bank-api",
        content=body,
        headers={"X-PayTrack-Signature": "invalid", "Content-Type": "application/json"},
    )
    assert bad_resp.status_code == 401

    # Valid signature accepted
    ok_resp = client.post(
        f"/api/v1/providers/webhooks/{store.id}/bank-api",
        content=body,
        headers={"X-PayTrack-Signature": f"sha256={sig}", "Content-Type": "application/json"},
    )
    assert ok_resp.status_code == 201
    assert ok_resp.json()["external_utr"] == "500112233445"

    # Duplicate webhook rejected idempotently
    dup_resp = client.post(
        f"/api/v1/providers/webhooks/{store.id}/bank-api",
        content=body,
        headers={"X-PayTrack-Signature": f"sha256={sig}", "Content-Type": "application/json"},
    )
    assert dup_resp.status_code == 409

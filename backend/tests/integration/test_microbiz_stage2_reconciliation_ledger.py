"""Integration tests for MicroBiz Stage 2: Enhanced CSV Reconciliation & Ledger Integration."""

from datetime import datetime, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.ledger import FinancialLedgerEntry
from app.models.reconciliation import ReconciliationRecord
from app.models.transaction import Transaction
from app.schemas.store import StoreCreate
from app.services.auth_service import ensure_owner_role_and_user
from app.services.store_service import create_or_get_store


def _upload_csv(client: TestClient, headers: dict[str, str], filename: str, csv_text: str):
    return client.post(
        "/api/v1/reconciliation/import",
        headers=headers,
        files={"file": (filename, csv_text.encode("utf-8"), "text/csv")},
    )


def _create_second_owner_headers(client: TestClient, db_session: Session) -> dict[str, str]:
    other = ensure_owner_role_and_user(
        db_session,
        email="stage2_other@test.example.com",
        password="OtherPassword!123",
        full_name="Other Owner",
    )
    create_or_get_store(
        db_session,
        owner_id=other.id,
        data=StoreCreate(name="Other Store", business_type="Grocery Store"),
    )
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "stage2_other@test.example.com", "password": "OtherPassword!123"},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_debit_and_credit_classification_and_duplicate_prevention(
    client: TestClient, db_session: Session, auth_headers: dict[str, str], store_and_account
):
    csv_body = (
        "Date,Description,Debit,Credit,UTR\n"
        "17/12/2026,METRO WHOLESALE SUPPLIER,1500.00,,UTR111122223333\n"
        "17/12/2026,NEFT BANK INTEREST,,250.00,UTR444455556666\n"
        "17/12/2026,PERSONAL ATM WITHDRAWAL,500.00,,UTR777788889999\n"
        "17/12/2026,DUPLICATE ROW SUPPLIER,1500.00,,UTR111122223333\n"
    )
    imp = _upload_csv(client, auth_headers, "stmt_stage2.csv", csv_body)
    assert imp.status_code == 201
    batch_id = imp.json()["id"]

    # Duplicate file upload is rejected
    dup_imp = _upload_csv(client, auth_headers, "stmt_stage2_copy.csv", csv_body)
    assert dup_imp.status_code == 409

    recs = client.get(
        f"/api/v1/reconciliation/batches/{batch_id}/records", headers=auth_headers
    ).json()
    assert len(recs) == 4

    debit_rec, credit_rec, personal_rec, dup_rec = recs
    assert debit_rec["direction"] == "debit"
    assert debit_rec["ledger_status"] == "awaiting_review"
    assert dup_rec["match_status"] == "duplicate"
    assert dup_rec["ledger_status"] == "duplicate_skipped"

    # Outgoing debits are NOT auto-created as expenses before owner approval
    assert db_session.scalars(select(FinancialLedgerEntry)).all() == []

    # Invalid classification (missing category) rolls back cleanly
    bad_cls = client.post(
        f"/api/v1/reconciliation/batches/{batch_id}/records/{debit_rec['id']}/classify-ledger",
        headers=auth_headers,
        json={"decision": "approve_expense"},
    )
    assert bad_cls.status_code == 422
    assert db_session.scalars(select(FinancialLedgerEntry)).all() == []

    # Approve debit as supplier_payment expense
    exp_cls = client.post(
        f"/api/v1/reconciliation/batches/{batch_id}/records/{debit_rec['id']}/classify-ledger",
        headers=auth_headers,
        json={
            "decision": "approve_expense",
            "category": "supplier_payment",
            "counterparty_name": "Metro Wholesale",
            "description": "Monthly rice & oil stock",
        },
    )
    assert exp_cls.status_code == 200
    exp_data = exp_cls.json()
    assert exp_data["ledger_status"] == "classified"
    assert exp_data["ledger_entry_id"] is not None

    # Second classification attempt on same record is blocked (409)
    dup_cls = client.post(
        f"/api/v1/reconciliation/batches/{batch_id}/records/{debit_rec['id']}/classify-ledger",
        headers=auth_headers,
        json={"decision": "approve_expense", "category": "supplier_payment"},
    )
    assert dup_cls.status_code == 409

    # Approve unmatched credit as other_income
    inc_cls = client.post(
        f"/api/v1/reconciliation/batches/{batch_id}/records/{credit_rec['id']}/classify-ledger",
        headers=auth_headers,
        json={"decision": "approve_income", "category": "other_income"},
    )
    assert inc_cls.status_code == 200
    assert inc_cls.json()["ledger_status"] == "classified"

    # Exclude personal debit with reason
    exc_cls = client.post(
        f"/api/v1/reconciliation/batches/{batch_id}/records/{personal_rec['id']}/classify-ledger",
        headers=auth_headers,
        json={"decision": "exclude", "reason": "Personal ATM cash withdrawal"},
    )
    assert exc_cls.status_code == 200
    assert exc_cls.json()["ledger_status"] == "excluded"

    # Resolve duplicate row
    res_dup = client.post(
        f"/api/v1/reconciliation/batches/{batch_id}/records/{dup_rec['id']}/classify-ledger",
        headers=auth_headers,
        json={"decision": "resolve_duplicate", "reason": "Duplicate UTR in same CSV"},
    )
    assert res_dup.status_code == 200
    assert res_dup.json()["ledger_status"] == "excluded"

    # Verify ledger summary reflects only approved expense (1500) + approved income (250)
    summary = client.get("/api/v1/ledger/summary", headers=auth_headers).json()
    assert Decimal(summary["total_recorded_income"]) == Decimal("250.00")
    assert Decimal(summary["total_recorded_expenses"]) == Decimal("1500.00")


def test_upi_matched_credit_cannot_be_duplicated_in_ledger_and_ambiguous_stays_unmerged(
    client: TestClient, db_session: Session, auth_headers: dict[str, str], store_and_account
):
    store, account = store_and_account
    now = datetime(2026, 12, 17, 10, 0, tzinfo=timezone.utc)

    # Create 1 exact-UTR pending UPI txn and 2 same-amount pending txns for ambiguity
    t_exact = Transaction(
        store_id=store.id,
        receiving_account_id=account.id,
        internal_reference="PT-STAGE2-EXACT",
        external_utr="UTR999900001111",
        amount=Decimal("400.00"),
        currency="INR",
        transaction_timestamp=now,
        status="pending",
        payment_type="customer_payment",
        evidence_source="qr_intent",
        reconciliation_status="unreconciled",
        is_demo=False,
    )
    t_amb1 = Transaction(
        store_id=store.id,
        receiving_account_id=account.id,
        internal_reference="PT-STAGE2-AMB1",
        amount=Decimal("750.00"),
        currency="INR",
        transaction_timestamp=now,
        status="pending",
        payment_type="customer_payment",
        evidence_source="qr_intent",
        reconciliation_status="unreconciled",
        is_demo=False,
    )
    t_amb2 = Transaction(
        store_id=store.id,
        receiving_account_id=account.id,
        internal_reference="PT-STAGE2-AMB2",
        amount=Decimal("750.00"),
        currency="INR",
        transaction_timestamp=now,
        status="pending",
        payment_type="customer_payment",
        evidence_source="qr_intent",
        reconciliation_status="unreconciled",
        is_demo=False,
    )
    db_session.add_all([t_exact, t_amb1, t_amb2])
    db_session.commit()

    csv_body = (
        "Date,Description,Debit,Credit,UTR\n"
        "17/12/2026,UPI/CUSTOMER/400,,400.00,UTR999900001111\n"
        "17/12/2026,UPI/CUSTOMER/750,,750.00,\n"
    )
    imp = _upload_csv(client, auth_headers, "stmt_upi_match.csv", csv_body)
    assert imp.status_code == 201
    batch_id = imp.json()["id"]

    recs = client.get(
        f"/api/v1/reconciliation/batches/{batch_id}/records", headers=auth_headers
    ).json()
    exact_rec, amb_rec = recs
    assert exact_rec["match_status"] == "matched"
    assert amb_rec["match_status"] == "ambiguous"
    assert len(amb_rec["candidate_transaction_ids"]) == 2

    # Confirm exact UPI match -> sets ledger_status = upi_matched
    conf = client.post(
        f"/api/v1/reconciliation/batches/{batch_id}/records/{exact_rec['id']}/review",
        headers=auth_headers,
        json={"action": "confirm_match"},
    )
    assert conf.status_code == 200
    assert conf.json()["ledger_status"] == "upi_matched"

    # Attempting to also classify that UPI-matched credit into FinancialLedgerEntry fails (409)
    dup_income = client.post(
        f"/api/v1/reconciliation/batches/{batch_id}/records/{exact_rec['id']}/classify-ledger",
        headers=auth_headers,
        json={"decision": "approve_income", "category": "digital_sales"},
    )
    assert dup_income.status_code == 409

    # Store isolation: another owner cannot classify Store A's record
    other_headers = _create_second_owner_headers(client, db_session)
    iso = client.post(
        f"/api/v1/reconciliation/batches/{batch_id}/records/{amb_rec['id']}/classify-ledger",
        headers=other_headers,
        json={"decision": "exclude", "reason": "Cross-tenant attempt"},
    )
    assert iso.status_code == 404

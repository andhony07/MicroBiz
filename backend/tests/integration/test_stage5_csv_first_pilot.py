"""Stage 5 CSV-first payment verification & pilot readiness integration tests."""

from datetime import datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.analytics.engine import compute_analytics_overview
from app.core.config import get_settings
from app.core.exceptions import NotFoundError, ValidationError
from app.core.security import hash_password
from app.models.auth import Role, User
from app.models.qr_report_audit import AuditLog
from app.models.reconciliation import ReconciliationRecord
from app.models.store import Store
from app.models.transaction import Transaction
from app.schemas.reconciliation import ReconciliationReviewAction
from app.schemas.store import ReceivingAccountCreate
from app.schemas.transaction import TransactionCreate
from app.services.reconciliation_service import (
    import_and_reconcile_csv,
    preview_csv_statement,
    review_reconciliation_record,
)
from app.services.store_service import create_receiving_account
from app.services.transaction_service import create_transaction

IST = ZoneInfo("Asia/Kolkata")


def test_csv_delimiters_bom_indian_amounts_dates_balances_and_row_errors(
    client, auth_headers
):
    # Semicolon-delimited + UTF-8 BOM + quoted commas + Indian amounts + ambiguous date (05/06/2026)
    csv_bom = (
        "\ufeff"
        "Opening Balance;5000.00\n"
        "Txn Date;Value Date;Narration;Credit;Debit;Balance;UTR\n"
        '05/06/2026;05/06/2026;"UPI/CR, Fresh Vegetables & Milk, Ramesh";1,250.50;;6,250.50;534200001001\n'
        '05/06/2026;05/06/2026;"NEFT DR, Wholesale Sugar";;250.50;6,000.00;534200001002\n'
        "Closing Balance;6,000.00\n"
    ).encode("utf-8")

    resp_auto = client.post(
        "/api/v1/reconciliation/preview",
        headers=auth_headers,
        files={"file": ("semicolon_bom.csv", csv_bom, "text/csv")},
        data={"date_format": "auto_dmy"},
    )
    assert resp_auto.status_code == 200, resp_auto.text
    body = resp_auto.json()
    assert body["delimiter"] == ";"
    assert body["date_format"] == "auto_dmy"
    assert Decimal(body["total_credits"]) == Decimal("1250.50")
    assert Decimal(body["total_debits"]) == Decimal("250.50")
    assert Decimal(body["opening_balance"]) == Decimal("5000.00")
    assert Decimal(body["closing_balance"]) == Decimal("6000.00")
    assert body["balance_consistent"] is True
    assert Decimal(body["balance_discrepancy"]) == Decimal("0.00")
    assert body["ambiguous_date_rows"] == 2
    assert body["preview_rows"][0]["description"] == "UPI/CR, Fresh Vegetables & Milk, Ramesh"
    assert "2026-06-05" in body["preview_rows"][0]["transaction_date"]

    # Explicit mdy override flips 05/06/2026 -> May 6, 2026 and clears ambiguity flag
    resp_mdy = client.post(
        "/api/v1/reconciliation/preview",
        headers=auth_headers,
        files={"file": ("semicolon_bom.csv", csv_bom, "text/csv")},
        data={"date_format": "mdy"},
    )
    assert resp_mdy.status_code == 200
    body_mdy = resp_mdy.json()
    assert body_mdy["ambiguous_date_rows"] == 0
    assert "2026-05-06" in body_mdy["preview_rows"][0]["transaction_date"]

    # Tab-delimited + balance mismatch + explicit non-silent row error on zero/missing amount
    tab_csv = (
        "Opening Balance\t1000.00\n"
        "Txn Date\tDescription\tCredit\tDebit\tUTR\n"
        "14/12/2026\tUPI/CR/534200001003/Counter\t300.00\t\t534200001003\n"
        "14/12/2026\tUPI/CR/MalformedZeroRow\t0.00\t\t\n"
        "Closing Balance\t1500.00\n"
    ).encode("utf-8")

    tab_res = preview_csv_statement(filename="tab_mismatch.csv", content=tab_csv)
    assert tab_res.delimiter == "\t"
    assert tab_res.balance_consistent is False
    assert tab_res.balance_discrepancy == Decimal("200.00")
    assert len(tab_res.errors) == 1
    assert tab_res.errors[0].row_number == 4
    assert "missing" in tab_res.errors[0].message.lower() or "zero" in tab_res.errors[0].message.lower()

    # Row limit enforcement
    settings = get_settings()
    orig_max = settings.max_csv_rows
    settings.max_csv_rows = 2
    try:
        big_csv = (
            "Txn Date,Description,Credit,Debit,UTR\n"
            "01/12/2026,Sale 1,10.00,,534200001011\n"
            "01/12/2026,Sale 2,20.00,,534200001012\n"
            "01/12/2026,Sale 3,30.00,,534200001013\n"
        ).encode("utf-8")
        with pytest.raises(ValidationError, match="maximum allowed"):
            preview_csv_statement(filename="too_many_rows.csv", content=big_csv)
    finally:
        settings.max_csv_rows = orig_max


def test_receiving_account_scoping_match_reason_reject_and_cross_store_guard(
    client, auth_headers, db_session, owner_user, store_and_account
):
    store, primary_acc = store_and_account
    secondary_acc = create_receiving_account(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=ReceivingAccountCreate(
            account_label="Secondary Backup",
            account_holder_name="Backup Holder",
            upi_id="backup@okicici",
            bank_name="ICICI Bank",
            account_number_last4="9988",
            is_primary=False,
        ),
    )

    now_ist = datetime(2026, 12, 8, 12, 30, tzinfo=IST).astimezone(timezone.utc)
    # Txn on primary account
    primary_txn = create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=primary_acc.id,
            external_utr="534200002001",
            amount=Decimal("420.00"),
            status="pending",
            evidence_source="manual_reconciliation",
            transaction_timestamp=now_ist,
            notes="Primary register pending sale",
        ),
    )
    # Txn on secondary account (same store, different receiving account)
    secondary_txn = create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=secondary_acc.id,
            external_utr="534200002002",
            amount=Decimal("195.00"),
            status="pending",
            evidence_source="manual_reconciliation",
            transaction_timestamp=now_ist,
            notes="Secondary account pending sale",
        ),
    )

    csv_bytes = (
        "Txn Date,Description,Credit,Debit,UTR\n"
        "08/12/2026,UPI/CR/534200002001/PrimaryCustomer,420.00,,534200002001\n"
        "08/12/2026,UPI/CR/534200002002/WrongAccountUTR,195.00,,534200002002\n"
        "08/12/2026,NEFT/CR/PersonalGiftFromRelative,500.00,,\n"
    ).encode("utf-8")

    batch = import_and_reconcile_csv(
        db_session,
        store=store,
        user_id=owner_user.id,
        filename="primary_account_stmt.csv",
        content=csv_bytes,
        receiving_account_id=primary_acc.id,
        date_format="auto_dmy",
    )
    assert batch.receiving_account_id == primary_acc.id

    records = list(
        db_session.scalars(
            select(ReconciliationRecord)
            .where(ReconciliationRecord.batch_id == batch.id)
            .order_by(ReconciliationRecord.row_number.asc())
        ).all()
    )
    assert len(records) == 3

    # Row 2: exact UTR on primary account -> matched + explanatory match_reason
    rec_primary, rec_wrong_acc, rec_unmatched = records
    assert rec_primary.match_status == "matched"
    assert rec_primary.matched_transaction_id == primary_txn.id
    assert "UTR" in (rec_primary.match_reason or "")

    # Row 3: UTR belongs to secondary_acc while batch is scoped to primary_acc -> flagged suggested_match (confidence 45) for manual review/reject!
    assert rec_wrong_acc.match_status == "suggested_match"
    assert rec_wrong_acc.matched_transaction_id == secondary_txn.id
    assert rec_wrong_acc.confidence_score == Decimal("45.00")
    assert "different receiving account" in (rec_wrong_acc.match_reason or "").lower()
    with pytest.raises(ValidationError, match="different receiving account"):
        review_reconciliation_record(
            db_session,
            store=store,
            batch_id=batch.id,
            record_id=rec_wrong_acc.id,
            user_id=owner_user.id,
            review=ReconciliationReviewAction(action="confirm_match"),
        )

    # Reject the suggested primary match via review API -> rejected status, pending txn stays pending!
    rejected = review_reconciliation_record(
        db_session,
        store=store,
        batch_id=batch.id,
        record_id=rec_primary.id,
        user_id=owner_user.id,
        review=ReconciliationReviewAction(action="reject", notes="Wrong payer bill"),
    )
    assert rejected.match_status == "rejected"
    assert rejected.matched_transaction_id is None
    db_session.refresh(primary_txn)
    assert primary_txn.status == "pending"

    # Mark Row 4 PersonalGiftFromRelative as non-sale -> never added to confirmed revenue
    non_sale = review_reconciliation_record(
        db_session,
        store=store,
        batch_id=batch.id,
        record_id=rec_unmatched.id,
        user_id=owner_user.id,
        review=ReconciliationReviewAction(action="mark_other_incoming"),
    )
    assert non_sale.match_status == "confirmed"
    assert non_sale.classification == "other_incoming"

    overview = compute_analytics_overview(db_session, store_id=store.id)
    assert overview.kpis.total_confirmed_transactions == 0
    assert overview.kpis.this_month_revenue == Decimal("0.00")

    # Cross-store receiving_account_id must be rejected cleanly
    owner_role = db_session.scalar(select(Role).where(Role.name == "owner"))
    other_owner = User(
        email="otherpilot@test.example.com",
        password_hash=hash_password("OtherPilot!12345"),
        full_name="Other Owner",
        role_id=owner_role.id,
    )
    db_session.add(other_owner)
    db_session.flush()
    other_store = Store(owner_id=other_owner.id, name="Other Store")
    db_session.add(other_store)
    db_session.flush()
    other_acc = create_receiving_account(
        db_session,
        store=other_store,
        user_id=other_owner.id,
        data=ReceivingAccountCreate(
            account_label="Other Account",
            account_holder_name="Other Holder",
            upi_id="other@okaxis",
            bank_name="Axis Bank",
        ),
    )

    cross_resp = client.post(
        "/api/v1/reconciliation/import",
        headers=auth_headers,
        files={"file": ("cross.csv", csv_bytes, "text/csv")},
        data={"receiving_account_id": str(other_acc.id)},
    )
    assert cross_resp.status_code == 404

    # Verify audit event exists without leaking raw narration strings
    audits = list(
        db_session.scalars(
            select(AuditLog).where(
                AuditLog.store_id == store.id,
                AuditLog.action == "reconciliation.batch_imported",
            )
        ).all()
    )
    assert len(audits) == 1
    assert "PrimaryCustomer" not in str(audits[0].details)

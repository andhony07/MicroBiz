"""Stage 3 integration and security tests covering payment lifecycle, reconciliation, analytics, and RBAC."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from app.analytics.engine import compute_analytics_overview
from app.core.exceptions import ConflictError, ValidationError
from app.core.security import hash_password
from app.models.auth import Role, User
from app.models.qr_report_audit import AuditLog
from app.models.store import Store
from app.schemas.reconciliation import ReconciliationReviewAction
from app.schemas.transaction import TransactionCreate, TransactionStatusUpdate
from app.services.reconciliation_service import (
    import_and_reconcile_csv,
    preview_csv_statement,
    review_reconciliation_record,
)
from app.services.transaction_service import (
    create_transaction,
    list_transaction_audit_logs,
    update_transaction_status,
)
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

IST = ZoneInfo("Asia/Kolkata")


def test_transaction_lifecycle_and_unverified_evidence_guards(
    client, auth_headers, db_session, owner_user, store_and_account
):
    store, account = store_and_account

    # 1) Manual confirmation without UTR/bank proof MUST fail
    with pytest.raises(ValidationError):
        create_transaction(
            db_session,
            store=store,
            user_id=owner_user.id,
            data=TransactionCreate(
                receiving_account_id=account.id,
                amount=Decimal("250.00"),
                status="confirmed",
                evidence_source="manual_reconciliation",
            ),
        )

    # 2) qr_intent cannot confirm or settle a payment
    with pytest.raises(ValidationError):
        create_transaction(
            db_session,
            store=store,
            user_id=owner_user.id,
            data=TransactionCreate(
                receiving_account_id=account.id,
                external_utr="434200009999",
                amount=Decimal("250.00"),
                status="confirmed",
                evidence_source="qr_intent",
            ),
        )

    # 3) Pending transaction cannot skip confirmation straight to settled
    pending = create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account.id,
            amount=Decimal("180.00"),
            status="pending",
            evidence_source="qr_intent",
        ),
    )
    with pytest.raises(ValidationError):
        update_transaction_status(
            db_session,
            store=store,
            transaction_id=pending.id,
            user_id=owner_user.id,
            data=TransactionStatusUpdate(status="settled", external_utr="434211112222"),
        )

    # 4) Manual PATCH to confirmed without UTR fails; with UTR succeeds with manual_reviewed + audit
    with pytest.raises(ValidationError):
        update_transaction_status(
            db_session,
            store=store,
            transaction_id=pending.id,
            user_id=owner_user.id,
            data=TransactionStatusUpdate(status="confirmed"),
        )

    confirmed = update_transaction_status(
        db_session,
        store=store,
        transaction_id=pending.id,
        user_id=owner_user.id,
        data=TransactionStatusUpdate(status="confirmed", external_utr="434211112222"),
    )
    assert confirmed.status == "confirmed"
    assert confirmed.reconciliation_status == "manual_reviewed"

    settled = update_transaction_status(
        db_session,
        store=store,
        transaction_id=confirmed.id,
        user_id=owner_user.id,
        data=TransactionStatusUpdate(status="settled"),
    )
    assert settled.status == "settled"

    # 5) delivery_uncertain is rejected on payment transaction API (notification-only state)
    bad_status = client.patch(
        f"/api/v1/transactions/{settled.id}/status",
        headers=auth_headers,
        json={"status": "delivery_uncertain"},
    )
    assert bad_status.status_code == 422

    # 6) Invalid amount rejected
    bad_amt = client.post(
        "/api/v1/transactions",
        headers=auth_headers,
        json={"amount": "0.00", "status": "pending"},
    )
    assert bad_amt.status_code == 422

    # 7) Every status change recorded in immutable AuditLog
    audits = list_transaction_audit_logs(db_session, store_id=store.id, transaction_id=settled.id)
    assert len(audits) >= 3
    audit_api = client.get(f"/api/v1/transactions/{settled.id}/audit", headers=auth_headers)
    assert audit_api.status_code == 200
    assert len(audit_api.json()) >= 3


def test_csv_preview_balances_value_date_errors_and_debit_protection(
    db_session, owner_user, store_and_account
):
    store, _ = store_and_account
    csv_bytes = (
        "Account Statement,Sri Lakshmi Kirana\n"
        "Opening Balance,10000.00\n"
        "Txn Date,Value Date,Narration,Credit,Debit,Balance,Ref No\n"
        "07/12/2026,07/12/2026,UPI/CR/434200001001/Kumar,320.00,,10320.00,434200001001\n"
        "bad-date,07/12/2026,Broken Date Row,100.00,,10420.00,434200001002\n"
        "07/12/2026,07/12/2026,Bad Amount Row,NOTANUMBER,,10420.00,434200001003\n"
        "07/12/2026,07/12/2026,UPI/DR/434200001004/Supplier,,500.00,9820.00,434200001004\n"
        "07/12/2026,07/12/2026,UPI/CR/434200001005/REV/FailedTxn,150.00,,9970.00,434200001005\n"
        "Closing Balance,9970.00\n"
    ).encode("utf-8")

    prev = preview_csv_statement(filename="sbi_export.csv", content=csv_bytes)
    assert prev.opening_balance == Decimal("10000.00")
    assert prev.closing_balance == Decimal("9970.00")
    assert prev.total_rows == 3
    assert len(prev.errors) == 2
    assert prev.preview_rows[0].value_date is not None
    assert prev.preview_rows[0].balance == Decimal("10320.00")
    assert prev.preview_rows[0].classification == "unknown_credit"  # Never auto-sale

    batch = import_and_reconcile_csv(
        db_session,
        store=store,
        user_id=owner_user.id,
        filename="sbi_export.csv",
        content=csv_bytes,
    )
    assert batch.opening_balance == Decimal("10000.00")
    assert batch.closing_balance == Decimal("9970.00")
    assert batch.error_count == 2
    assert batch.reversal_count == 1
    assert batch.outgoing_count == 1

    # Debit row cannot be confirmed as customer_payment
    debit_rec = next(r for r in batch.records if r.direction == "debit")
    debit_rec.match_status = "unmatched"
    db_session.commit()
    with pytest.raises(ValidationError):
        review_reconciliation_record(
            db_session,
            store=store,
            batch_id=batch.id,
            record_id=debit_rec.id,
            user_id=owner_user.id,
            review=ReconciliationReviewAction(
                action="confirm_new", classification="customer_payment"
            ),
        )


def test_ambiguous_reconciliation_cross_batch_duplicate_and_concurrency(
    db_session, owner_user, store_and_account
):
    store, account = store_and_account
    ts = datetime(2026, 12, 7, 14, 0, tzinfo=IST).astimezone(timezone.utc)

    # Two pending transactions with identical Rs 500 amount and no UTR
    t1 = create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account.id,
            amount=Decimal("500.00"),
            status="pending",
            evidence_source="qr_intent",
            transaction_timestamp=ts,
        ),
    )
    t2 = create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account.id,
            amount=Decimal("500.00"),
            status="pending",
            evidence_source="qr_intent",
            transaction_timestamp=ts,
        ),
    )

    csv_1 = (
        "Date,Description,Credit,Debit,UTR\n"
        "07/12/2026,UPI/CR/434277770001/WalkinCustomer,500.00,,434277770001\n"
        "07/12/2026,UPI/CR/434277770002/UnmatchedCredit,275.00,,434277770002\n"
    ).encode("utf-8")
    batch1 = import_and_reconcile_csv(
        db_session,
        store=store,
        user_id=owner_user.id,
        filename="batch1.csv",
        content=csv_1,
    )
    assert batch1.ambiguous_count == 1
    ambig_rec = next(r for r in batch1.records if r.utr_reference == "434277770001")
    assert ambig_rec.match_status == "ambiguous"
    assert ambig_rec.matched_transaction_id is None
    assert set(ambig_rec.candidate_transaction_ids) == {str(t1.id), str(t2.id)}

    # Confirm match picking t1 across two concurrent threads -> strictly one succeeds
    engine = db_session.get_bind()
    SessionMaker = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def _confirm_worker():
        s = SessionMaker()
        try:
            review_reconciliation_record(
                s,
                store=store,
                batch_id=batch1.id,
                record_id=ambig_rec.id,
                user_id=owner_user.id,
                review=ReconciliationReviewAction(
                    action="confirm_match", matched_transaction_id=t1.id
                ),
            )
            return "ok"
        except ConflictError:
            return "conflict"
        finally:
            s.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: _confirm_worker(), range(2)))
    assert sorted(outcomes) == ["conflict", "ok"]

    # Overlapping different CSV with already-reconciled UTR 434277770001 -> duplicate row
    csv_2 = (
        "Date,Description,Credit,Debit,UTR\n"
        "07/12/2026,UPI/CR/434277770001/WalkinCustomer,500.00,,434277770001\n"
    ).encode("utf-8")
    batch2 = import_and_reconcile_csv(
        db_session,
        store=store,
        user_id=owner_user.id,
        filename="batch2_overlap.csv",
        content=csv_2,
    )
    assert batch2.duplicate_count == 1
    assert batch2.records[0].match_status == "duplicate"


def test_cross_store_isolation_and_analytics_kpis_accuracy(
    client, auth_headers, db_session, owner_user, store_and_account
):
    store_a, account_a = store_and_account
    now_ist = datetime(2026, 12, 7, 12, 0, tzinfo=IST)
    utc_ts = now_ist.astimezone(timezone.utc)

    # Second store belonging to another owner
    owner_role = db_session.scalar(select(Role).where(Role.name == "owner"))
    other_owner = User(
        email="other@paytrack.in",
        full_name="Other Owner",
        password_hash=hash_password("StrongPass!2026"),
        role_id=owner_role.id,
    )
    db_session.add(other_owner)
    db_session.flush()
    store_b = Store(owner_id=other_owner.id, name="Other Store", business_type="grocery")
    db_session.add(store_b)
    db_session.flush()
    txn_b = create_transaction(
        db_session,
        store=store_b,
        user_id=other_owner.id,
        data=TransactionCreate(
            external_utr="OTHERSTORE999",
            amount=Decimal("999.00"),
            status="confirmed",
            transaction_timestamp=utc_ts,
        ),
    )

    # Cross-store transaction & audit isolation checks via HTTP
    assert client.get(f"/api/v1/transactions/{txn_b.id}", headers=auth_headers).status_code == 404
    assert client.get(f"/api/v1/transactions/{txn_b.id}/audit", headers=auth_headers).status_code == 404

    # Seed Store A transactions: confirmed (bank_statement_csv), settled (manual), pending, reversed, refunded
    create_transaction(
        db_session,
        store=store_a,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account_a.id,
            external_utr="ST3CONF00001",
            amount=Decimal("100.00"),
            status="confirmed",
            evidence_source="bank_statement_csv",
            transaction_timestamp=utc_ts,
        ),
    )
    create_transaction(
        db_session,
        store=store_a,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account_a.id,
            external_utr="ST3SETT00002",
            amount=Decimal("200.00"),
            status="settled",
            evidence_source="manual_reconciliation",
            transaction_timestamp=utc_ts,
        ),
    )
    create_transaction(
        db_session,
        store=store_a,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account_a.id,
            amount=Decimal("500.00"),
            status="pending",
            evidence_source="qr_intent",
            transaction_timestamp=utc_ts,
        ),
    )
    rev_txn = create_transaction(
        db_session,
        store=store_a,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account_a.id,
            external_utr="ST3REV00003",
            amount=Decimal("150.00"),
            status="confirmed",
            evidence_source="bank_statement_csv",
            transaction_timestamp=utc_ts,
        ),
    )
    update_transaction_status(
        db_session,
        store=store_a,
        transaction_id=rev_txn.id,
        user_id=owner_user.id,
        data=TransactionStatusUpdate(status="reversed"),
    )
    ref_txn = create_transaction(
        db_session,
        store=store_a,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account_a.id,
            external_utr="ST3REF00004",
            amount=Decimal("80.00"),
            status="settled",
            evidence_source="bank_api",
            transaction_timestamp=utc_ts,
        ),
    )
    update_transaction_status(
        db_session,
        store=store_a,
        transaction_id=ref_txn.id,
        user_id=owner_user.id,
        data=TransactionStatusUpdate(status="refunded"),
    )

    # Import CSV leaving 1 unmatched credit of Rs 75.00
    import_and_reconcile_csv(
        db_session,
        store=store_a,
        user_id=owner_user.id,
        filename="unmatched_analytics.csv",
        content=b"Date,Description,Credit,Debit,UTR\n07/12/2026,UPI/CR/434290001111/Unknown,75.00,,434290001111\n",
    )

    overview = compute_analytics_overview(
        db_session,
        store_id=store_a.id,
        preset="30d",
        include_demo=False,
        now_ist=now_ist,
    )
    # Only 100.00 + 200.00 count as confirmed revenue (300.00); pending/reversed/refunded excluded
    assert overview.kpis.today_confirmed_revenue == Decimal("300.00")
    assert overview.kpis.total_confirmed_transactions == 2
    assert overview.kpis.average_transaction_value == Decimal("150.00")
    assert overview.kpis.pending_verification_amount == Decimal("500.00")
    assert overview.kpis.reversed_amount == Decimal("150.00")
    assert overview.kpis.refunded_amount == Decimal("80.00")
    assert overview.kpis.reversed_count == 1
    assert overview.kpis.refunded_count == 1
    assert overview.kpis.unmatched_credits_count == 1
    assert overview.kpis.unmatched_credits_amount == Decimal("75.00")
    # 2 reconciled (100, 200) out of 3 active customer_payments (100, 200, 500 pending) = 66.67%
    assert overview.kpis.reconciliation_rate_pct == Decimal("66.67")
    methods = {m.method: m.amount for m in overview.method_breakdown}
    assert methods["bank_statement_csv"] == Decimal("100.00")
    assert methods["manual_reconciliation"] == Decimal("200.00")

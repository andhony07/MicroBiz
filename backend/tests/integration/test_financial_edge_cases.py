"""Financial correctness tests for negative CSV amounts, one-to-one matching, refunds, and API validation."""

from datetime import datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.analytics.engine import compute_analytics_overview
from app.integrations.bank_statements.csv_parser import CSVStatementParser
from app.schemas.transaction import TransactionCreate, TransactionStatusUpdate
from app.services.reconciliation_service import import_and_reconcile_csv
from app.services.transaction_service import create_transaction, update_transaction_status

IST = ZoneInfo("Asia/Kolkata")


def test_single_amount_column_negative_is_debit():
    csv_bytes = (
        "Date,Narration,Amount\n"
        "07/12/2026,UPI/DR/434200001111/Supplier,-450.00\n"
        "07/12/2026,UPI/DR/434200001112/Rent,(1200.00)\n"
        "07/12/2026,UPI/CR/434200001113/Customer,250.00\n"
    ).encode("utf-8")

    rows = CSVStatementParser().parse(csv_bytes)
    assert len(rows) == 3
    assert rows[0].direction == "debit"
    assert rows[0].amount == Decimal("450.00")
    assert rows[0].classification == "outgoing"
    assert rows[1].direction == "debit"
    assert rows[1].amount == Decimal("1200.00")
    assert rows[2].direction == "credit"
    assert rows[2].classification == "unknown_credit"  # Never auto-classified as sale


def test_one_to_one_suggested_matching_and_refund_exclusion(db_session, owner_user, store_and_account):
    store, account = store_and_account
    now_ist = datetime(2026, 12, 7, 15, 0, tzinfo=IST)

    # Single pending transaction for Rs 450.00
    create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account.id,
            amount=Decimal("450.00"),
            status="pending",
            transaction_timestamp=now_ist.astimezone(timezone.utc),
        ),
    )

    # Two separate Rs 450.00 credits in CSV -> only ONE may suggest-match the single pending txn
    csv_bytes = (
        "Date,Description,Credit,Debit,UTR\n"
        "07/12/2026,UPI/CR/434288880001/A,450.00,,434288880001\n"
        "07/12/2026,UPI/CR/434288880002/B,450.00,,434288880002\n"
    ).encode("utf-8")
    batch = import_and_reconcile_csv(
        db_session,
        store=store,
        user_id=owner_user.id,
        filename="two_450.csv",
        content=csv_bytes,
    )
    suggested = [r for r in batch.records if r.match_status == "suggested_match"]
    assert len(suggested) == 1

    # Confirmed transaction later refunded must drop out of confirmed revenue
    sale = create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account.id,
            external_utr="REFUNDUTR01",
            amount=Decimal("300.00"),
            status="confirmed",
            transaction_timestamp=now_ist.astimezone(timezone.utc),
        ),
    )
    update_transaction_status(
        db_session,
        store=store,
        transaction_id=sale.id,
        user_id=owner_user.id,
        data=TransactionStatusUpdate(status="refunded"),
    )

    overview = compute_analytics_overview(
        db_session,
        store_id=store.id,
        preset="7d",
        include_demo=False,
        now_ist=now_ist,
    )
    assert overview.kpis.today_confirmed_revenue == Decimal("0.00")
    assert overview.kpis.refunded_amount == Decimal("300.00")


def test_api_validation_rejects_bad_upi_and_phone(client, auth_headers, store_and_account):
    bad_upi = client.post(
        "/api/v1/stores/current/accounts",
        headers=auth_headers,
        json={
            "account_label": "Bad",
            "account_holder_name": "Test",
            "upi_id": "not-a-valid-upi",
        },
    )
    assert bad_upi.status_code == 422

    bad_phone = client.post(
        "/api/v1/notifications/recipients",
        headers=auth_headers,
        json={"name": "Bad Phone", "phone_e164": "9876543210"},
    )
    assert bad_phone.status_code == 422

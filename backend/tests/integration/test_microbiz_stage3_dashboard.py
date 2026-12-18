"""Integration tests for MicroBiz Stage 3 Financial Intelligence Dashboard."""

from datetime import date, datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.analytics.microbiz_intelligence import compute_microbiz_dashboard
from app.models.ledger import FinancialLedgerEntry
from app.models.transaction import Transaction
from app.schemas.store import StoreCreate
from app.services.auth_service import ensure_owner_role_and_user
from app.services.store_service import create_or_get_store

IST = ZoneInfo("Asia/Kolkata")


def test_empty_dataset_returns_zeros_and_no_misleading_percentages(
    client: TestClient, auth_headers: dict[str, str], store_and_account
):
    resp = client.get("/api/v1/analytics/microbiz-dashboard?preset=30d", headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    kpis = data["kpis"]
    assert Decimal(kpis["total_recorded_income"]) == Decimal("0.00")
    assert Decimal(kpis["total_recorded_expenses"]) == Decimal("0.00")
    assert Decimal(kpis["net_cash_movement"]) == Decimal("0.00")
    assert kpis["income_change_pct"] is None
    assert kpis["expense_change_pct"] is None
    assert data["expense_by_category"] == []
    assert data["insights"] == []


def test_microbiz_dashboard_calculations_timezone_exclusions_and_insights(
    db_session: Session, owner_user, store_and_account
):
    store, account = store_and_account
    now_ist = datetime(2026, 12, 17, 15, 0, tzinfo=IST)

    # 1. Cash income on 2026-12-17 (current 7d: Dec 11 - Dec 17)
    # 2. Digital expense (supplier_payment) on 2026-12-16
    # 3. Cash expense (rent) on 2026-12-15
    # 4. Previous period (Dec 4 - Dec 10) income & expense for comparison
    # 5. Reversed and pending_review entries that MUST be excluded
    # 6. Linked-transaction ledger entry that MUST NOT double-count UPI
    entries = [
        FinancialLedgerEntry(
            store_id=store.id,
            created_by=owner_user.id,
            entry_type="income",
            payment_method="cash",
            category="cash_sales",
            amount=Decimal("2000.00"),
            entry_date=date(2026, 12, 17),
            description="Cash counter",
            source_type="manual_entry",
            status="recorded",
        ),
        FinancialLedgerEntry(
            store_id=store.id,
            created_by=owner_user.id,
            entry_type="expense",
            payment_method="digital",
            category="supplier_payment",
            amount=Decimal("800.00"),
            entry_date=date(2026, 12, 16),
            description="Wholesale stock",
            source_type="manual_entry",
            status="recorded",
        ),
        FinancialLedgerEntry(
            store_id=store.id,
            created_by=owner_user.id,
            entry_type="expense",
            payment_method="cash",
            category="rent",
            amount=Decimal("200.00"),
            entry_date=date(2026, 12, 15),
            description="Shop rent",
            source_type="manual_entry",
            status="recorded",
        ),
        # Previous 7d period (Dec 4 - Dec 10)
        FinancialLedgerEntry(
            store_id=store.id,
            created_by=owner_user.id,
            entry_type="income",
            payment_method="cash",
            category="cash_sales",
            amount=Decimal("1000.00"),
            entry_date=date(2026, 12, 8),
            description="Prev period cash",
            source_type="manual_entry",
            status="recorded",
        ),
        FinancialLedgerEntry(
            store_id=store.id,
            created_by=owner_user.id,
            entry_type="expense",
            payment_method="cash",
            category="inventory_stock",
            amount=Decimal("500.00"),
            entry_date=date(2026, 12, 8),
            description="Prev period expense",
            source_type="manual_entry",
            status="recorded",
        ),
        # Excluded: pending_review & reversed
        FinancialLedgerEntry(
            store_id=store.id,
            created_by=owner_user.id,
            entry_type="expense",
            payment_method="digital",
            category="utilities",
            amount=Decimal("9999.00"),
            entry_date=date(2026, 12, 17),
            description="Pending review",
            source_type="imported_statement",
            status="pending_review",
        ),
        FinancialLedgerEntry(
            store_id=store.id,
            created_by=owner_user.id,
            entry_type="income",
            payment_method="cash",
            category="cash_sales",
            amount=Decimal("5000.00"),
            entry_date=date(2026, 12, 17),
            description="Reversed sale",
            source_type="manual_entry",
            status="reversed",
        ),
    ]
    db_session.add_all(entries)

    # Confirmed UPI transaction at 2026-12-16 19:00 UTC == 2026-12-17 00:30 IST
    upi_txn = Transaction(
        store_id=store.id,
        receiving_account_id=account.id,
        internal_reference="PT-STAGE3-IST",
        external_utr="UTR333344445555",
        amount=Decimal("500.00"),
        currency="INR",
        transaction_timestamp=datetime(2026, 12, 16, 19, 0, tzinfo=timezone.utc),
        status="confirmed",
        payment_type="customer_payment",
        evidence_source="bank_statement_csv",
        reconciliation_status="matched",
        is_demo=False,
    )
    # Pending UPI txn MUST be excluded
    pending_upi = Transaction(
        store_id=store.id,
        receiving_account_id=account.id,
        internal_reference="PT-STAGE3-PEND",
        amount=Decimal("8888.00"),
        currency="INR",
        transaction_timestamp=datetime(2026, 12, 17, 10, 0, tzinfo=timezone.utc),
        status="pending",
        payment_type="customer_payment",
        evidence_source="qr_intent",
        reconciliation_status="unreconciled",
        is_demo=False,
    )
    db_session.add_all([upi_txn, pending_upi])
    db_session.commit()

    out = compute_microbiz_dashboard(
        db_session, store_id=store.id, preset="7d", now_ist=now_ist
    )

    # Income: 2000 cash + 500 UPI = 2500.00; Expenses: 800 + 200 = 1000.00
    assert out.kpis.total_recorded_income == Decimal("2500.00")
    assert out.kpis.total_recorded_expenses == Decimal("1000.00")
    assert out.kpis.net_cash_movement == Decimal("1500.00")
    assert out.kpis.cash_income == Decimal("2000.00")
    assert out.kpis.digital_income == Decimal("500.00")
    assert out.kpis.cash_expenses == Decimal("200.00")
    assert out.kpis.digital_expenses == Decimal("800.00")

    # Previous period comparison: income 2500 vs 1000 (+150.00%), expenses 1000 vs 500 (+100.00%)
    assert out.kpis.previous_income == Decimal("1000.00")
    assert out.kpis.previous_expenses == Decimal("500.00")
    assert out.kpis.income_change_pct == Decimal("150.00")
    assert out.kpis.expense_change_pct == Decimal("100.00")

    # Expense categories: supplier_payment 80%, rent 20%
    assert out.expense_by_category[0].category == "supplier_payment"
    assert out.expense_by_category[0].share_pct == Decimal("80.00")

    # Daily, weekly, monthly series populated; IST boundary puts upi_txn on 17 Dec
    assert len(out.daily_series) == 7
    dec17 = out.daily_series[-1]
    assert dec17.label == "17 Dec"
    assert dec17.income == Decimal("2500.00")
    assert len(out.weekly_series) >= 1
    assert len(out.monthly_series) == 1

    # Deterministic insights generated
    insight_ids = {i.id for i in out.insights}
    assert "expense_increase" in insight_ids
    assert "income_increase" in insight_ids
    assert "top_expense_category" in insight_ids
    assert "payment_mix" in insight_ids


def test_microbiz_dashboard_store_isolation(
    client: TestClient, db_session: Session, auth_headers: dict[str, str], store_and_account
):
    # Create an income entry in Store A
    r = client.post(
        "/api/v1/ledger",
        headers=auth_headers,
        json={
            "entry_type": "income",
            "payment_method": "cash",
            "category": "cash_sales",
            "amount": "1234.00",
            "entry_date": "2026-12-17",
            "description": "Store A sale",
        },
    )
    assert r.status_code == 201

    # Create Store B and verify Store B sees 0.00
    other = ensure_owner_role_and_user(
        db_session,
        email="stage3_other@test.example.com",
        password="OtherPassword!123",
        full_name="Other Owner",
    )
    create_or_get_store(
        db_session,
        owner_id=other.id,
        data=StoreCreate(name="Store B", business_type="Grocery Store"),
    )
    login_b = client.post(
        "/api/v1/auth/login",
        json={"email": "stage3_other@test.example.com", "password": "OtherPassword!123"},
    )
    headers_b = {"Authorization": f"Bearer {login_b.json()['access_token']}"}

    dash_b = client.get("/api/v1/analytics/microbiz-dashboard?preset=30d", headers=headers_b)
    assert dash_b.status_code == 200
    assert Decimal(dash_b.json()["kpis"]["total_recorded_income"]) == Decimal("0.00")

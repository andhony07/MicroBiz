"""Integration tests for MicroBiz Stage 1 Unified Financial Ledger."""

from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.schemas.store import StoreCreate
from app.services.auth_service import ensure_owner_role_and_user
from app.services.store_service import create_or_get_store


def _create_second_owner_headers(client: TestClient, db_session: Session) -> dict[str, str]:
    other_user = ensure_owner_role_and_user(
        db_session,
        email="other_owner@test.example.com",
        password="OtherOwnerPassword!123",
        full_name="Other Store Owner",
    )
    create_or_get_store(
        db_session,
        owner_id=other_user.id,
        data=StoreCreate(name="Other Neighborhood Store", business_type="Grocery Store"),
    )
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "other_owner@test.example.com", "password": "OtherOwnerPassword!123"},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_ledger_requires_authentication(client: TestClient):
    assert client.get("/api/v1/ledger").status_code == 401
    assert client.get("/api/v1/ledger/summary").status_code == 401
    assert (
        client.post(
            "/api/v1/ledger",
            json={
                "entry_type": "income",
                "payment_method": "cash",
                "category": "cash_sales",
                "amount": "100.00",
                "entry_date": "2026-12-17",
            },
        ).status_code
        == 401
    )


def test_create_income_and_expense_records(
    client: TestClient, auth_headers: dict[str, str], store_and_account
):
    inc_resp = client.post(
        "/api/v1/ledger",
        headers=auth_headers,
        json={
            "entry_type": "income",
            "payment_method": "cash",
            "category": "cash_sales",
            "amount": "1450.50",
            "entry_date": "2026-12-17",
            "description": "Morning counter cash sales",
        },
    )
    assert inc_resp.status_code == 201
    inc_data = inc_resp.json()
    assert inc_data["entry_type"] == "income"
    assert inc_data["payment_method"] == "cash"
    assert inc_data["amount"] == "1450.50"
    assert inc_data["status"] == "recorded"

    exp_resp = client.post(
        "/api/v1/ledger",
        headers=auth_headers,
        json={
            "entry_type": "expense",
            "payment_method": "digital",
            "category": "supplier_payment",
            "amount": "620.25",
            "entry_date": "2026-12-17",
            "description": "Dairy supplier invoice",
            "counterparty_name": "Nandini Milk Agency",
            "external_reference": "INV-8821",
        },
    )
    assert exp_resp.status_code == 201
    exp_data = exp_resp.json()
    assert exp_data["entry_type"] == "expense"
    assert exp_data["payment_method"] == "digital"
    assert exp_data["category"] == "supplier_payment"
    assert exp_data["counterparty_name"] == "Nandini Milk Agency"


def test_ledger_validation_rejects_invalid_inputs(
    client: TestClient, auth_headers: dict[str, str], store_and_account
):
    # Zero amount
    r_zero = client.post(
        "/api/v1/ledger",
        headers=auth_headers,
        json={
            "entry_type": "income",
            "payment_method": "cash",
            "category": "cash_sales",
            "amount": "0.00",
            "entry_date": "2026-12-17",
        },
    )
    assert r_zero.status_code == 422

    # Negative amount
    r_neg = client.post(
        "/api/v1/ledger",
        headers=auth_headers,
        json={
            "entry_type": "expense",
            "payment_method": "cash",
            "category": "rent",
            "amount": "-50.00",
            "entry_date": "2026-12-17",
        },
    )
    assert r_neg.status_code == 422

    # Invalid entry_type
    r_type = client.post(
        "/api/v1/ledger",
        headers=auth_headers,
        json={
            "entry_type": "transfer",
            "payment_method": "cash",
            "category": "cash_sales",
            "amount": "100.00",
            "entry_date": "2026-12-17",
        },
    )
    assert r_type.status_code == 422

    # Invalid payment_method
    r_method = client.post(
        "/api/v1/ledger",
        headers=auth_headers,
        json={
            "entry_type": "income",
            "payment_method": "crypto",
            "category": "cash_sales",
            "amount": "100.00",
            "entry_date": "2026-12-17",
        },
    )
    assert r_method.status_code == 422


def test_ledger_store_isolation(
    client: TestClient, db_session: Session, auth_headers: dict[str, str], store_and_account
):
    create_resp = client.post(
        "/api/v1/ledger",
        headers=auth_headers,
        json={
            "entry_type": "income",
            "payment_method": "cash",
            "category": "cash_sales",
            "amount": "500.00",
            "entry_date": "2026-12-17",
            "description": "Store A private sale",
        },
    )
    assert create_resp.status_code == 201
    entry_id = create_resp.json()["id"]

    other_headers = _create_second_owner_headers(client, db_session)

    # Store B cannot see Store A's entry in list, detail, update, or reverse
    list_b = client.get("/api/v1/ledger", headers=other_headers)
    assert list_b.status_code == 200
    assert list_b.json()["total"] == 0

    assert client.get(f"/api/v1/ledger/{entry_id}", headers=other_headers).status_code == 404
    assert (
        client.patch(
            f"/api/v1/ledger/{entry_id}",
            headers=other_headers,
            json={"amount": "999.00"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/ledger/{entry_id}/reverse",
            headers=other_headers,
            json={"reason": "Unauthorized attempt"},
        ).status_code
        == 404
    )


def test_filtering_pagination_update_and_summary_calculations(
    client: TestClient, auth_headers: dict[str, str], store_and_account
):
    entries = [
        {
            "entry_type": "income",
            "payment_method": "cash",
            "category": "cash_sales",
            "amount": "1000.00",
            "entry_date": "2026-12-15",
            "description": "Day 1 cash",
        },
        {
            "entry_type": "income",
            "payment_method": "digital",
            "category": "digital_sales",
            "amount": "500.00",
            "entry_date": "2026-12-16",
            "description": "Day 2 digital",
        },
        {
            "entry_type": "expense",
            "payment_method": "cash",
            "category": "inventory_stock",
            "amount": "300.00",
            "entry_date": "2026-12-16",
            "description": "Rice bags",
        },
        {
            "entry_type": "expense",
            "payment_method": "digital",
            "category": "supplier_payment",
            "amount": "200.00",
            "entry_date": "2026-12-17",
            "description": "Oil supplier",
        },
        # Imported entry starts as pending_review and must be excluded from totals
        {
            "entry_type": "expense",
            "payment_method": "digital",
            "category": "utilities",
            "amount": "999.00",
            "entry_date": "2026-12-17",
            "description": "Unreviewed imported debit",
            "source_type": "imported_statement",
        },
    ]

    created_ids = []
    for payload in entries:
        r = client.post("/api/v1/ledger", headers=auth_headers, json=payload)
        assert r.status_code == 201
        created_ids.append(r.json()["id"])

    # Update the first manual entry (1000.00 -> 1200.00)
    patch_r = client.patch(
        f"/api/v1/ledger/{created_ids[0]}",
        headers=auth_headers,
        json={"amount": "1200.00", "description": "Day 1 cash updated"},
    )
    assert patch_r.status_code == 200
    assert patch_r.json()["amount"] == "1200.00"

    # Imported entry cannot be edited directly
    patch_imp = client.patch(
        f"/api/v1/ledger/{created_ids[4]}",
        headers=auth_headers,
        json={"amount": "100.00"},
    )
    assert patch_imp.status_code == 422

    # Reverse the 200.00 supplier payment; it must be excluded from totals
    rev_r = client.post(
        f"/api/v1/ledger/{created_ids[3]}/reverse",
        headers=auth_headers,
        json={"reason": "Duplicate bill"},
    )
    assert rev_r.status_code == 200
    assert rev_r.json()["status"] == "reversed"

    # Verify summary calculations:
    # Recorded income = 1200.00 (cash) + 500.00 (digital) = 1700.00
    # Recorded expenses = 300.00 (cash); 200.00 reversed & 999.00 pending_review excluded
    # Net cash movement = 1700.00 - 300.00 = 1400.00
    sum_r = client.get("/api/v1/ledger/summary", headers=auth_headers)
    assert sum_r.status_code == 200
    summary = sum_r.json()
    assert Decimal(summary["total_recorded_income"]) == Decimal("1700.00")
    assert Decimal(summary["total_recorded_expenses"]) == Decimal("300.00")
    assert Decimal(summary["net_cash_movement"]) == Decimal("1400.00")
    assert Decimal(summary["cash_income"]) == Decimal("1200.00")
    assert Decimal(summary["digital_income"]) == Decimal("500.00")
    assert Decimal(summary["cash_expenses"]) == Decimal("300.00")
    assert Decimal(summary["digital_expenses"]) == Decimal("0.00")
    assert summary["recorded_count"] == 3
    assert summary["pending_review_count"] == 1
    assert summary["reversed_count"] == 1

    # Filter by payment_method=cash and pagination
    filt_r = client.get(
        "/api/v1/ledger?payment_method=cash&page=1&page_size=1", headers=auth_headers
    )
    assert filt_r.status_code == 200
    filt_data = filt_r.json()
    assert filt_data["total"] == 2
    assert len(filt_data["items"]) == 1

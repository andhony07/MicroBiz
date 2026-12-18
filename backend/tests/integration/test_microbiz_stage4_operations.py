"""Integration tests for MicroBiz Stage 4: Cash & Expense Management."""

from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.schemas.store import StoreCreate
from app.services.auth_service import ensure_owner_role_and_user
from app.services.store_service import create_or_get_store


def _create_second_owner_headers(client: TestClient, db_session: Session) -> dict[str, str]:
    other = ensure_owner_role_and_user(
        db_session,
        email="stage4_other@example.com",
        password="OtherStage4Password!123",
        full_name="Other Stage 4 Owner",
    )
    create_or_get_store(
        db_session,
        owner_id=other.id,
        data=StoreCreate(name="Other Stage 4 Store", business_type="Grocery Store"),
    )
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "stage4_other@example.com", "password": "OtherStage4Password!123"},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_expense_categories_defaults_creation_archiving_and_delete_protection(
    client: TestClient, auth_headers: dict[str, str], store_and_account
):
    # Defaults auto-seeded
    cats = client.get("/api/v1/expense-categories", headers=auth_headers).json()
    slugs = {c["slug"] for c in cats}
    assert {"rent", "electricity", "water", "transport", "inventory_purchases"}.issubset(slugs)

    # Create custom category
    c_resp = client.post(
        "/api/v1/expense-categories",
        headers=auth_headers,
        json={"name": "Cold Storage", "description": "Ice & freezer"},
    )
    assert c_resp.status_code == 201
    cat_id = c_resp.json()["id"]
    assert c_resp.json()["slug"] == "cold_storage"

    # Use category in a ledger entry
    l_resp = client.post(
        "/api/v1/ledger",
        headers=auth_headers,
        json={
            "entry_type": "expense",
            "payment_method": "cash",
            "category": "cold_storage",
            "amount": "250.00",
            "entry_date": "2026-12-17",
            "description": "Freezer repair",
        },
    )
    assert l_resp.status_code == 201

    # Deleting used category is blocked (409); archiving succeeds
    del_resp = client.delete(f"/api/v1/expense-categories/{cat_id}", headers=auth_headers)
    assert del_resp.status_code == 409

    arch_resp = client.patch(
        f"/api/v1/expense-categories/{cat_id}",
        headers=auth_headers,
        json={"is_active": False},
    )
    assert arch_resp.status_code == 200
    assert arch_resp.json()["is_active"] is False

    # Create unused category and delete it cleanly
    u_resp = client.post(
        "/api/v1/expense-categories",
        headers=auth_headers,
        json={"name": "Temp Unused"},
    )
    assert u_resp.status_code == 201
    assert (
        client.delete(
            f"/api/v1/expense-categories/{u_resp.json()['id']}", headers=auth_headers
        ).status_code
        == 204
    )


def test_daily_cash_closing_calculations_immutability_and_reopen(
    client: TestClient, auth_headers: dict[str, str], store_and_account
):
    # Record cash income 1200.00 and cash expense 300.00 on 2026-12-17
    inc = client.post(
        "/api/v1/ledger",
        headers=auth_headers,
        json={
            "entry_type": "income",
            "payment_method": "cash",
            "category": "cash_sales",
            "amount": "1200.00",
            "entry_date": "2026-12-17",
            "description": "Day cash sales",
        },
    )
    assert inc.status_code == 201
    inc_id = inc.json()["id"]

    exp = client.post(
        "/api/v1/ledger",
        headers=auth_headers,
        json={
            "entry_type": "expense",
            "payment_method": "cash",
            "category": "rent",
            "amount": "300.00",
            "entry_date": "2026-12-17",
            "description": "Day cash rent",
        },
    )
    assert exp.status_code == 201

    # Preview: cash_in=1200, cash_out=300
    prev = client.get(
        "/api/v1/cash-closings/preview?business_date=2026-12-17", headers=auth_headers
    ).json()
    assert Decimal(prev["cash_income"]) == Decimal("1200.00")
    assert Decimal(prev["cash_expenses"]) == Decimal("300.00")

    # Close day with opening=500.00, actual=1350.00 -> expected=1400.00, variance=-50.00
    close_r = client.post(
        "/api/v1/cash-closings",
        headers=auth_headers,
        json={
            "business_date": "2026-12-17",
            "opening_cash": "500.00",
            "actual_counted_cash": "1350.00",
            "notes": "Short by 50",
        },
    )
    assert close_r.status_code == 201
    c_data = close_r.json()
    assert Decimal(c_data["expected_closing_cash"]) == Decimal("1400.00")
    assert Decimal(c_data["cash_variance"]) == Decimal("-50.00")
    assert c_data["status"] == "closed"

    # Duplicate closing for same date rejected (409)
    dup_r = client.post(
        "/api/v1/cash-closings",
        headers=auth_headers,
        json={
            "business_date": "2026-12-17",
            "opening_cash": "500.00",
            "actual_counted_cash": "1400.00",
        },
    )
    assert dup_r.status_code == 409

    # Reversing a historical cash entry does NOT silently mutate the closed snapshot
    rev_r = client.post(
        f"/api/v1/ledger/{inc_id}/reverse",
        headers=auth_headers,
        json={"reason": "Test immutability"},
    )
    assert rev_r.status_code == 200
    closings = client.get("/api/v1/cash-closings", headers=auth_headers).json()
    assert Decimal(closings[0]["expected_closing_cash"]) == Decimal("1400.00")

    # Explicit reopen & reclose updates snapshot
    reopen_r = client.post(
        f"/api/v1/cash-closings/{c_data['id']}/reopen",
        headers=auth_headers,
        json={"reason": "Adjusting after reversal"},
    )
    assert reopen_r.status_code == 200
    assert reopen_r.json()["status"] == "reopened"

    reclose_r = client.post(
        "/api/v1/cash-closings",
        headers=auth_headers,
        json={
            "business_date": "2026-12-17",
            "opening_cash": "500.00",
            "actual_counted_cash": "200.00",
        },
    )
    assert reclose_r.status_code == 201
    # Now cash_in=0, cash_out=300, open=500 -> expected=200.00, variance=0.00
    assert Decimal(reclose_r.json()["expected_closing_cash"]) == Decimal("200.00")
    assert Decimal(reclose_r.json()["cash_variance"]) == Decimal("0.00")


def test_suppliers_bills_partial_full_payments_overpayment_reversal_and_isolation(
    client: TestClient, db_session: Session, auth_headers: dict[str, str], store_and_account
):
    # Create supplier
    sup_r = client.post(
        "/api/v1/suppliers",
        headers=auth_headers,
        json={"name": "Metro Cash & Carry", "phone": "9876543210"},
    )
    assert sup_r.status_code == 201
    sup_id = sup_r.json()["id"]

    # Record bill for 1000.00 -> must NOT create immediate ledger expense
    bill_r = client.post(
        "/api/v1/suppliers/bills",
        headers=auth_headers,
        json={
            "supplier_id": sup_id,
            "bill_number": "INV-1001",
            "bill_date": "2026-12-17",
            "due_date": "2026-12-24",
            "total_amount": "1000.00",
        },
    )
    assert bill_r.status_code == 201
    bill_id = bill_r.json()["id"]
    assert Decimal(bill_r.json()["outstanding_amount"]) == Decimal("1000.00")

    # Confirm 0 ledger expenses yet, and dashboard shows 1000.00 outstanding dues
    assert Decimal(
        client.get("/api/v1/ledger/summary", headers=auth_headers).json()["total_recorded_expenses"]
    ) == Decimal("0.00")
    dash_1 = client.get("/api/v1/analytics/microbiz-dashboard?preset=30d", headers=auth_headers).json()
    assert Decimal(dash_1["supplier_dues"]["total_outstanding_dues"]) == Decimal("1000.00")

    # Partial payment of 400.00 cash with idempotency key
    pay1 = client.post(
        "/api/v1/suppliers/payments",
        headers=auth_headers,
        json={
            "bill_id": bill_id,
            "payment_date": "2026-12-17",
            "payment_method": "cash",
            "amount": "400.00",
            "idempotency_key": "pay-idem-1",
        },
    )
    assert pay1.status_code == 201
    pay1_id = pay1.json()["id"]

    # Identical retry returns the original payment without creating a duplicate
    dup_pay = client.post(
        "/api/v1/suppliers/payments",
        headers=auth_headers,
        json={
            "bill_id": bill_id,
            "payment_date": "2026-12-17",
            "payment_method": "cash",
            "amount": "400.00",
            "idempotency_key": "pay-idem-1",
        },
    )
    assert dup_pay.status_code == 201
    assert dup_pay.json()["id"] == pay1_id
    assert dup_pay.json()["ledger_entry_id"] == pay1.json()["ledger_entry_id"]

    # Same idempotency_key with different payload rejected (409)
    diff_pay = client.post(
        "/api/v1/suppliers/payments",
        headers=auth_headers,
        json={
            "bill_id": bill_id,
            "payment_date": "2026-12-17",
            "payment_method": "cash",
            "amount": "350.00",
            "idempotency_key": "pay-idem-1",
        },
    )
    assert diff_pay.status_code == 409

    # Overpayment (700.00 > 600.00 remaining) rejected (422)
    over_pay = client.post(
        "/api/v1/suppliers/payments",
        headers=auth_headers,
        json={
            "bill_id": bill_id,
            "payment_date": "2026-12-17",
            "payment_method": "digital",
            "amount": "700.00",
        },
    )
    assert over_pay.status_code == 422

    # Ledger expenses now = 400.00; outstanding dues = 600.00
    assert Decimal(
        client.get("/api/v1/ledger/summary", headers=auth_headers).json()["total_recorded_expenses"]
    ) == Decimal("400.00")
    dash_2 = client.get("/api/v1/analytics/microbiz-dashboard?preset=30d", headers=auth_headers).json()
    assert Decimal(dash_2["supplier_dues"]["total_outstanding_dues"]) == Decimal("600.00")

    # Reverse the 400.00 payment -> bill returns to 1000.00 unpaid, ledger expenses returns to 0.00
    rev_pay = client.post(
        f"/api/v1/suppliers/payments/{pay1_id}/reverse",
        headers=auth_headers,
        json={"reason": "Wrong bill selected"},
    )
    assert rev_pay.status_code == 200
    assert rev_pay.json()["status"] == "reversed"

    assert Decimal(
        client.get("/api/v1/ledger/summary", headers=auth_headers).json()["total_recorded_expenses"]
    ) == Decimal("0.00")
    dash_3 = client.get("/api/v1/analytics/microbiz-dashboard?preset=30d", headers=auth_headers).json()
    assert Decimal(dash_3["supplier_dues"]["total_outstanding_dues"]) == Decimal("1000.00")

    # Store isolation: second owner cannot see or pay Store A's supplier/bill
    other_headers = _create_second_owner_headers(client, db_session)
    assert client.get("/api/v1/suppliers", headers=other_headers).json() == []
    assert (
        client.post(
            "/api/v1/suppliers/payments",
            headers=other_headers,
            json={
                "bill_id": bill_id,
                "payment_date": "2026-12-17",
                "payment_method": "cash",
                "amount": "100.00",
            },
        ).status_code
        == 404
    )


def test_expense_category_reversed_ledger_entry_sets_can_delete_false(
    client, auth_headers, store_and_account
):
    cat_res = client.post(
        "/api/v1/expense-categories",
        headers=auth_headers,
        json={"name": "Packaging Extras", "description": "Boxes and tape"},
    )
    assert cat_res.status_code == 201
    cat_id = cat_res.json()["id"]
    cat_slug = cat_res.json()["slug"]
    assert cat_res.json()["can_delete"] is True

    # Create and reverse a ledger entry using this category
    entry_res = client.post(
        "/api/v1/ledger",
        headers=auth_headers,
        json={
            "entry_type": "expense",
            "payment_method": "cash",
            "amount": "75.00",
            "entry_date": "2026-12-17",
            "category": cat_slug,
            "description": "Tape roll",
        },
    )
    assert entry_res.status_code == 201
    entry_id = entry_res.json()["id"]

    rev_res = client.post(
        f"/api/v1/ledger/{entry_id}/reverse",
        headers=auth_headers,
        json={"reason": "Entered by mistake"},
    )
    assert rev_res.status_code == 200

    # Active usage_count is 0, but can_delete must be False because reversed entry exists
    cats = client.get("/api/v1/expense-categories", headers=auth_headers).json()
    target = next(c for c in cats if c["id"] == cat_id)
    assert target["usage_count"] == 0
    assert target["can_delete"] is False

    # Backend delete still returns 409 Conflict
    del_res = client.delete(f"/api/v1/expense-categories/{cat_id}", headers=auth_headers)
    assert del_res.status_code == 409


def test_supplier_payment_idempotency_prevents_duplicate_ledger_entries(
    client, db_session: Session, auth_headers, store_and_account
):
    from concurrent.futures import ThreadPoolExecutor
    import threading
    from sqlalchemy import func, select
    from sqlalchemy.orm import sessionmaker
    from app.models.ledger import FinancialLedgerEntry
    from app.models.operations import SupplierPayment
    from app.schemas.operations import SupplierPaymentCreate
    from app.services.operations_service import record_supplier_payment

    store, _ = store_and_account

    sup_res = client.post(
        "/api/v1/suppliers",
        headers=auth_headers,
        json={"name": "Idem Test Supplier"},
    )
    assert sup_res.status_code == 201
    sup_id = sup_res.json()["id"]

    bill_res = client.post(
        "/api/v1/suppliers/bills",
        headers=auth_headers,
        json={
            "supplier_id": sup_id,
            "bill_number": "IDEM-001",
            "bill_date": "2026-12-17",
            "total_amount": "500.00",
        },
    )
    assert bill_res.status_code == 201
    bill_id = bill_res.json()["id"]

    idem_key = "stage42-idem-key-123"
    # 1. First submission creates payment and ledger entry
    p1 = client.post(
        "/api/v1/suppliers/payments",
        headers=auth_headers,
        json={
            "bill_id": bill_id,
            "payment_date": "2026-12-17",
            "payment_method": "cash",
            "amount": "200.00",
            "idempotency_key": idem_key,
        },
    )
    assert p1.status_code == 201

    # 2 & 3. Identical retry returns original payment and creates no extra ledger entry
    p2 = client.post(
        "/api/v1/suppliers/payments",
        headers=auth_headers,
        json={
            "bill_id": bill_id,
            "payment_date": "2026-12-17",
            "payment_method": "cash",
            "amount": "200.00",
            "idempotency_key": idem_key,
        },
    )
    assert p2.status_code == 201
    assert p2.json()["id"] == p1.json()["id"]
    assert p2.json()["ledger_entry_id"] == p1.json()["ledger_entry_id"]

    # 4. Same key with changed amount is rejected (409)
    p_diff = client.post(
        "/api/v1/suppliers/payments",
        headers=auth_headers,
        json={
            "bill_id": bill_id,
            "payment_date": "2026-12-17",
            "payment_method": "cash",
            "amount": "150.00",
            "idempotency_key": idem_key,
        },
    )
    assert p_diff.status_code == 409

    ledger_items = client.get("/api/v1/ledger", headers=auth_headers).json()["items"]
    matching = [item for item in ledger_items if item["id"] == p1.json()["ledger_entry_id"]]
    assert len(matching) == 1
    assert Decimal(
        client.get("/api/v1/ledger/summary", headers=auth_headers).json()["total_recorded_expenses"]
    ) == Decimal("200.00")

    # 5. Concurrent duplicate requests create exactly 1 payment and 1 ledger entry
    conc_key = "stage42-concurrent-key"
    SessionMaker = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False)
    barrier = threading.Barrier(2)

    def _run_concurrent():
        s = SessionMaker()
        try:
            barrier.wait(timeout=5)
            return record_supplier_payment(
                s,
                store=store,
                user_id=store.owner_id,
                data=SupplierPaymentCreate(
                    bill_id=bill_id,
                    payment_date="2026-12-17",
                    payment_method="digital",
                    amount=Decimal("100.00"),
                    idempotency_key=conc_key,
                ),
            )
        finally:
            s.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_run_concurrent)
        f2 = pool.submit(_run_concurrent)
        r1 = f1.result(timeout=15)
        r2 = f2.result(timeout=15)

    assert r1.id == r2.id
    assert r1.ledger_entry_id == r2.ledger_entry_id
    assert (
        db_session.scalar(
            select(func.count(SupplierPayment.id)).where(
                SupplierPayment.store_id == store.id,
                SupplierPayment.idempotency_key == conc_key,
            )
        )
        == 1
    )

    # 6. Different stores can use the same idempotency_key independently
    other_headers = _create_second_owner_headers(client, db_session)
    other_sup = client.post("/api/v1/suppliers", headers=other_headers, json={"name": "Store B Sup"})
    assert other_sup.status_code == 201
    other_bill = client.post(
        "/api/v1/suppliers/bills",
        headers=other_headers,
        json={
            "supplier_id": other_sup.json()["id"],
            "bill_date": "2026-12-17",
            "total_amount": "300.00",
        },
    )
    assert other_bill.status_code == 201
    other_pay = client.post(
        "/api/v1/suppliers/payments",
        headers=other_headers,
        json={
            "bill_id": other_bill.json()["id"],
            "payment_date": "2026-12-17",
            "payment_method": "cash",
            "amount": "100.00",
            "idempotency_key": idem_key,
        },
    )
    assert other_pay.status_code == 201
    assert other_pay.json()["id"] != p1.json()["id"]

    # 7. Failed payment creation (IntegrityError race or DB error) does not leave an orphan ledger entry
    before_ledger_count = db_session.scalar(
        select(func.count(FinancialLedgerEntry.id)).where(FinancialLedgerEntry.store_id == store.id)
    )
    bad_pay = client.post(
        "/api/v1/suppliers/payments",
        headers=auth_headers,
        json={
            "bill_id": bill_id,
            "payment_date": "2026-12-17",
            "payment_method": "cash",
            "amount": "9999.00",
            "idempotency_key": "stage42-fail-key",
        },
    )
    assert bad_pay.status_code == 422
    after_ledger_count = db_session.scalar(
        select(func.count(FinancialLedgerEntry.id)).where(FinancialLedgerEntry.store_id == store.id)
    )
    assert after_ledger_count == before_ledger_count

# MicroBiz – Stage 4: Cash & Expense Management

**Date:** 2026-12-17  
**Repository:** `PayTrack` (`E:\Desktop\Projects\MicroBizz\PayTrack`)

---

## 1. Architecture & Database Models

Stage 4 extends MicroBiz's unified `FinancialLedgerEntry` foundation with store-scoped expense categories, immutable-snapshot daily cash closings, and supplier payables/payments (`backend/app/models/operations.py`, exported in `backend/app/models/__init__.py`):

### Migration: `h3c4d5e6f7a8_add_stage4_cash_expense_suppliers.py` (revises `g2b3c4d5e6f7`)
1. **`expense_categories` (`ExpenseCategory`):**
   - Store-scoped (`store_id`, unique `(store_id, slug)`), auto-seeded with 10 defaults (`Rent`, `Electricity`, `Water`, `Transport`, `Inventory Purchases`, `Staff Payments`, `Maintenance`, `Packaging`, `Utilities`, `Other`).
   - Categories referenced by `FinancialLedgerEntry` cannot be deleted (`409 Conflict`); owners archive/deactivate them (`is_active = False`).
2. **`daily_cash_closings` (`DailyCashClosing`):**
   - Store-scoped (`unique (store_id, business_date)` in `Asia/Kolkata` IST).
   - Stores `opening_cash`, `cash_income_snapshot`, `cash_expenses_snapshot`, `expected_closing_cash`, `actual_counted_cash`, `cash_variance`, `status` (`closed` | `reopened`), `notes`, `reopen_reason`.
   - Closed snapshots are locked against silent historical edits; adjustments require explicit `POST /reopen` with a reason and re-closing.
   - Opening and closing balances never auto-create `FinancialLedgerEntry` rows.
3. **`suppliers`, `supplier_bills`, `supplier_payments`:**
   - `Supplier`: store-scoped directory (`unique (store_id, name)`).
   - `SupplierBill`: payable obligation (`total_amount > 0`, `0 <= paid_amount <= total_amount`, `status`: `unpaid` | `partially_paid` | `paid` | `cancelled`). Recording a bill **never** creates an immediate cash/ledger expense.
   - `SupplierPayment`: partial/full payment against a `SupplierBill` (`unique (store_id, idempotency_key)`), atomically creating **one** `FinancialLedgerEntry` (`entry_type="expense"`, `category="supplier_payment"`) and updating `bill.paid_amount` & `bill.status`. Reversal restores `bill.paid_amount`/`status` and reverses the linked `FinancialLedgerEntry`.

---

## 2. Backend APIs & Duplicate Protection

Implemented in `backend/app/api/v1/operations.py`, `backend/app/services/operations_service.py`, and `backend/app/schemas/operations.py` (registered in `backend/app/main.py`):
- **Expense Categories (`/api/v1/expense-categories`):** `GET`, `POST`, `PATCH /{id}`, `DELETE /{id}` (blocked with `409` if in use).
- **Daily Cash Closing (`/api/v1/cash-closings`):** `GET /preview?business_date=YYYY-MM-DD`, `GET`, `POST`, `POST /{id}/reopen`.
- **Suppliers, Bills & Payments (`/api/v1/suppliers`):** `GET`, `POST`, `PATCH /{id}`, `GET /bills`, `POST /bills`, `GET /payments`, `POST /payments`, `POST /payments/{id}/reverse`.
- **Ledger Duplicate Reference Guard (`backend/app/services/ledger_service.py`):** `create_ledger_entry` rejects `external_reference` if already present in active `FinancialLedgerEntry`, live `Transaction.external_utr`, or classified/UPI-matched `ReconciliationRecord.utr_reference`.
- **Dashboard Integration (`backend/app/analytics/microbiz_intelligence.py`):** Added `cash_closing` and `supplier_dues` (`total_outstanding_dues`, `unpaid_bills_count`, `suppliers_with_dues_count`) to `MicroBizDashboardOut`.

---

## 3. Financial Formulas & Security Controls

- **Expected Closing Cash:** `opening_cash + cash_income_snapshot - cash_expenses_snapshot` (`Decimal`, IST date).
- **Cash Variance:** `actual_counted_cash - expected_closing_cash`.
- **Outstanding Supplier Dues:** `SUM(bill.total_amount - bill.paid_amount)` across `unpaid` and `partially_paid` bills (never double-counted with payments).
- **Security:** Every endpoint enforces `get_owner_store` / `require_role("owner")` and `store_id == store.id`, `Decimal` (`Numeric(14, 2)`), idempotency constraints, DB check constraints (`paid_amount <= total_amount`), and `AuditLog` tracking.

---

## 4. Frontend Implementation

- **Cash & Categories (`frontend/src/features/operations/CashOperationsPage.tsx`, route `/operations/cash`):** Live IST cash drawer preview, Expected vs Actual Counted Cash & Variance calculation, immutable closing history with explicit Reopen workflow, and Expense Category management (create, archive, delete unused).
- **Suppliers & Dues (`frontend/src/features/operations/SuppliersPage.tsx`, route `/suppliers`):** Supplier directory with outstanding dues, bill recording, partial/full payment panel with overpayment guard, and payment history with auditable reversal.
- **Dashboard (`frontend/src/features/dashboard/DashboardPage.tsx`):** Added **Latest Daily Cash Closing** and **Outstanding Supplier Dues (Liabilities)** cards without altering Stage 3 KPIs or PayTrack features.
- **Financial Ledger (`frontend/src/features/ledger/FinancialLedgerPage.tsx`):** Dynamically merges store-scoped `/expense-categories` into the expense category selector.

---

## 5. Tests Executed & Results

- **Python Syntax (`python -m py_compile` on all Stage 4 Python files):** **Passed (exit code `0`)**.
- **Isolated Alembic Upgrade (`base -> ... -> g2b3c4d5e6f7 -> h3c4d5e6f7a8 (head)`):** **Passed (exit code `0`)**.
- **Backend Integration Suite (`test_microbiz_stage4_operations.py` + Stages 1–3 tests):** **13 passed, 0 failed, 0 skipped (exit code `0`)** in `46.56s`.
- **Frontend TypeScript & Vite Production Build (`npx tsc --noEmit && npm run build`):** **Passed (exit code `0`)** (`2,159` modules transformed in `1m 20s`).
- **Playwright Stage 4 E2E (`microbiz_stage4_e2e.spec.ts` against isolated Stage 4 stack):** **1 passed (28.3s), exit code `0`**.
- **Remaining Blocker for Live Docker Production Stack:** Live `paytrack-backend-1` and `paytrack-frontend-1` containers have not yet been rebuilt with Stage 4 code (`docker compose build && docker compose up -d --no-deps backend frontend celery_worker celery_beat`).

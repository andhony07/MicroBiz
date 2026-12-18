# MicroBiz – Stage 1: Unified Financial Ledger

**Date:** 2026-12-17  
**Repository:** `PayTrack` (`E:\Desktop\Projects\MicroBizz\PayTrack`)  
**Pre-Stage 1 Backup:** `backups/pre_microbiz_stage1_20261217.patch`

---

## 1. Overview & Architecture

Stage 1 introduces the **Unified Financial Ledger** foundation for MicroBiz so a small business owner can record **cash sales, digital sales, cash expenses, digital expenses, and supplier payments** alongside PayTrack's existing UPI QR, CSV reconciliation, and notification workflows—without duplicating existing UPI `Transaction` records or altering PayTrack's UPI verification rules.

---

## 2. Database Model & Migration

### Model: `FinancialLedgerEntry` (`backend/app/models/ledger.py`)
Table: `financial_ledger_entries` (exported in `backend/app/models/__init__.py`).

- **Ownership & Auditability:** `store_id` (FK `stores.id`, `ON DELETE CASCADE`), `created_by` (FK `users.id`, `ON DELETE RESTRICT`), `created_at`, `updated_at`, `deleted_at` (`SoftDeleteMixin`), `reversal_reason`, `reversed_at`, `reversed_by`.
- **Classification:**
  - `entry_type`: `income` | `expense` (`ck_ledger_entry_type`)
  - `payment_method`: `cash` | `digital` (`ck_ledger_payment_method`)
  - `category`: `String(60)` (e.g., `cash_sales`, `digital_sales`, `other_income`, `inventory_stock`, `supplier_payment`, `rent`, `utilities`, `staff_wages`, `transport`, `maintenance`, `other_expense`)
  - `source_type`: `manual_entry` | `imported_statement` | `system_adjustment` (`ck_ledger_source_type`)
  - `status`: `recorded` | `pending_review` | `reversed` (`ck_ledger_status`)
- **Monetary Precision:** `amount` uses `Numeric(14, 2)` with `CheckConstraint("amount > 0", name="ck_ledger_amount_positive")` and `currency` (`INR`).
- **Optional Cross-Links (non-duplicating):** `linked_transaction_id` (FK `transactions.id`, `ON DELETE SET NULL`) and `linked_reconciliation_record_id` (FK `reconciliation_records.id`, `ON DELETE SET NULL`).
- **Indexes:** `ix_financial_ledger_entries_store_id`, `ix_financial_ledger_entries_entry_date`, `ix_financial_ledger_entries_status`, `ix_ledger_store_date`, `ix_ledger_store_type_method`, `ix_ledger_store_category`.

### Alembic Migration
- **File:** `backend/migrations/versions/f1a2b3c4d5e6_add_financial_ledger_entries.py`
- **Revision:** `f1a2b3c4d5e6` (revises `e7a2b4d8f901`, strictly additive `create_table` + indexes, reversible `downgrade()`).

---

## 3. Backend APIs (`/api/v1/ledger`)

Implemented in `backend/app/api/v1/ledger.py`, `backend/app/services/ledger_service.py`, `backend/app/schemas/ledger.py`, and registered in `backend/app/main.py`:

- `GET /api/v1/ledger`: Paginated list with search (`description`, `category`, `counterparty_name`, `external_reference`) and filters (`entry_type`, `payment_method`, `category`, `status`, `source_type`, `date_from`, `date_to`, `include_reversed`, `sort_by`, `sort_dir`).
- `GET /api/v1/ledger/summary`: Deterministic financial totals (`total_recorded_income`, `total_recorded_expenses`, `net_cash_movement`, `cash_income`, `cash_expenses`, `digital_income`, `digital_expenses`, `expense_by_category`, `income_by_category`, and status counts).
- `POST /api/v1/ledger`: Create an income or expense entry. Manual entries start as `recorded`; `imported_statement` entries start as `pending_review`.
- `GET /api/v1/ledger/{entry_id}`: Retrieve a single store-scoped entry.
- `PATCH /api/v1/ledger/{entry_id}`: Update eligible `manual_entry` records that are not `reversed`.
- `POST /api/v1/ledger/{entry_id}/reverse` & `DELETE /api/v1/ledger/{entry_id}`: Auditable reversal (sets `status = "reversed"`, `deleted_at`, `reversed_at`, `reversed_by`, `reversal_reason`).

---

## 4. Financial Calculation Rules

Implemented in `compute_ledger_summary` (`backend/app/services/ledger_service.py`):
- All arithmetic uses fixed-precision `Decimal` quantized to `0.01`.
- **Explicit Status Rule:** Only entries with `status == "recorded"` and `deleted_at IS NULL` count toward totals. `pending_review` and `reversed` entries are excluded and counted separately.
- **Net Cash Movement:** `total_recorded_income - total_recorded_expenses`. Explicitly labeled as *Net Cash Movement* (cashflow only), not accounting profit.

---

## 5. Security Controls

- **Authentication & RBAC:** All endpoints require a valid Bearer JWT (`get_owner_store` / `require_role("owner")`).
- **Store Isolation:** Every query and mutation filters by `FinancialLedgerEntry.store_id == store.id`.
- **Input Validation:** Pydantic v2 enforces `amount > 0` (`<= 10,000,000.00`), `entry_type`, `payment_method`, `source_type`, and category normalization; database `CheckConstraint`s enforce invariants at the storage layer.
- **Audit Logging:** `record_audit_event` logs `ledger.entry.created`, `ledger.entry.updated`, and `ledger.entry.reversed` to `audit_logs`.

---

## 6. Frontend Implementation

- **Page:** `frontend/src/features/ledger/FinancialLedgerPage.tsx`
- **Routing & Navigation:** Registered `/ledger` in `frontend/src/app/App.tsx` and added `Financial Ledger` to `NAV_ITEMS` in `frontend/src/components/layout/AppLayout.tsx`.
- **Types & Badges:** Added `LedgerEntry`, `PaginatedLedgerEntries`, `LedgerSummary`, and `LedgerCategoryBreakdown` in `frontend/src/types/api.ts` and `recorded` / `pending_review` badge styles in `frontend/src/utils/format.ts`.
- **Features:** KPI summary cards, Add Income / Add Expense quick actions, inline create/edit form, multi-filter & search bar, pagination, auditable inline reversal with reason, and loading/empty/error states.

---

## 7. Tests & Verification Results

- **Added Backend Integration Tests:** `backend/tests/integration/test_microbiz_stage1_ledger.py` (authentication, create income/expense, invalid inputs, store isolation, filtering/pagination, update/import-lock, reversal, and summary calculations).
- **Added Frontend E2E Spec:** `frontend/e2e/stage1_microbiz_ledger.spec.ts`.
- **Executed Checks:**
  - `python -m py_compile` on all new/modified backend Python files: **Passed (exit 0)**.
  - `npx tsc --noEmit` + `npm run build` in `PayTrack/frontend`: **See final report for exact exit status**.
  - `python -m pytest tests/integration/test_microbiz_stage1_ledger.py -q`: **Blocked in host environment** (`ModuleNotFoundError: No module named 'sqlalchemy'`; Docker Desktop is also not running on this machine).

---

## 8. Known Limitations & Recommended Stage 2

- **Known Limitations:** Backend runtime tests and Alembic migration execution could not run in this host environment due to missing Python dependencies (`sqlalchemy`, `alembic`) and stopped Docker Desktop. Existing UPI `Transaction` records and `FinancialLedgerEntry` records are intentionally separate in Stage 1.
- **Recommended Stage 2:** **Enhanced CSV Reconciliation (Credits + Outgoing Debits)** — allow owners to classify and import bank statement debit rows into `FinancialLedgerEntry` (with `linked_reconciliation_record_id` and `pending_review` -> `recorded` confirmation) and add cross-channel duplicate detection.

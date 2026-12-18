# MicroBiz – Stage 2: Enhanced CSV Reconciliation and Ledger Integration

**Date:** 2026-12-17  
**Repository:** `PayTrack` (`E:\Desktop\Projects\MicroBizz\PayTrack`)

---

## 1. Architecture & Data Flow

Stage 2 integrates PayTrack's CSV bank statement reconciliation engine with MicroBiz's `FinancialLedgerEntry` model without duplicating UPI `Transaction` records or auto-converting bank debits into expenses:

1. **CSV Import (`import_and_reconcile_csv`):**
   - Incoming **credits** continue to match against live UPI `Transaction` records using exact UTR + amount, UTR-only mismatches, or 24h time-window + amount candidates (with ambiguous matches left unmerged for manual selection).
   - Outgoing **debits** are no longer auto-ignored; they are stored as `match_status="unmatched"` and `ledger_status="awaiting_review"` so the owner can review and either classify them as a business expense or exclude them with a reason.
   - Duplicate CSV files (SHA-256 `file_hash`) are rejected (`409 Conflict`); in-file and prior-batch duplicate UTR rows are marked `match_status="duplicate"` and `ledger_status="duplicate_skipped"`.
   - Cross-source check: if a CSV row's `utr_reference` already exists in `FinancialLedgerEntry.external_reference` for the store, a warning is appended to `match_reason`.

2. **Owner Review & Ledger Classification (`classify_reconciliation_record_to_ledger`):**
   - **UPI-Matched Credits:** Confirming a UPI match (`confirm_match` / `confirm_new`) sets `rec.ledger_status = "upi_matched"`, preventing the same credit from also being added to `FinancialLedgerEntry`.
   - **Unmatched Credits:** Owner can confirm as a UPI sale (`confirm_new`), mark as non-sale, exclude, or explicitly approve into `FinancialLedgerEntry` (`approve_income`, e.g., `other_income` / `digital_sales`).
   - **Outgoing Debits:** Owner explicitly approves into `FinancialLedgerEntry` (`approve_expense` with category, optional counterparty, and description) or excludes (`exclude` with required reason).
   - **Duplicate Candidates:** Owner can resolve via `resolve_duplicate` with a reason.

---

## 2. Database Changes

### Migration: `g2b3c4d5e6f7_add_ledger_recon_linking.py` (revises `f1a2b3c4d5e6`)
- **`reconciliation_records` (`backend/app/models/reconciliation.py`):**
  - `ledger_status` (`String(24)`, default `"awaiting_review"`): `awaiting_review` | `classified` | `excluded` | `duplicate_skipped` | `upi_matched`.
  - `ledger_entry_id` (`Uuid`, FK `financial_ledger_entries.id`, `ON DELETE SET NULL`).
  - `exclusion_reason` (`Text`, nullable).
- **`financial_ledger_entries` (`backend/app/models/ledger.py`):**
  - Added `UniqueConstraint("linked_reconciliation_record_id", name="uq_ledger_linked_reconciliation_record")` to enforce 1:1 linking at the database level.

---

## 3. API Changes

- **`POST /api/v1/reconciliation/batches/{batch_id}/records/{record_id}/classify-ledger`** (`backend/app/api/v1/reconciliation.py`)
  - Request schema: `ReconciliationLedgerClassifyRequest` (`decision`: `approve_expense` | `approve_income` | `exclude` | `resolve_duplicate`, `category`, `counterparty_name`, `description`, `reason`).
  - Response schema: `ReconciliationRecordOut` (extended with `ledger_status`, `ledger_entry_id`, `exclusion_reason`).

---

## 4. Frontend Changes

Enhanced `frontend/src/features/reconciliation/ReconciliationPage.tsx` (plus `frontend/src/types/api.ts` and `frontend/src/utils/format.ts`):
- **Filter Tabs:** `All`, `Awaiting Review`, `Matched`, `Unmatched`, `Duplicates`, `Incoming Credits`, `Outgoing Debits`, `Classified into Ledger`, `Excluded`.
- **Ledger Status Column:** Displays `ledger_status` badge, link to `/ledger` when classified, and exclusion reason tooltip.
- **Explicit Confirmation Panel:** Inline confirmation step for `Classify Expense`, `Classify Income`, `Exclude`, and `Resolve Duplicate` before mutating ledger records.
- Preserved all existing CSV preview, column mapping, date format selection, and UPI reconciliation actions.

---

## 5. Security & Correctness Controls

- **Store Isolation:** All batch and record queries filter by `ReconciliationBatch.store_id == store.id`.
- **Atomic Transactions & Rollback:** `classify_reconciliation_record_to_ledger` runs inside a single DB transaction with `db.rollback()` on any validation, integrity, or unexpected error.
- **Duplicate Prevention:** Enforced via `rec.ledger_entry_id` check, `linked_reconciliation_record_id` unique constraint, `upi_matched` guard, and `external_reference` duplicate check per `(store_id, entry_type)`.
- **Audit Logging:** Emits `reconciliation.ledger_classified`, `reconciliation.record_excluded`, and `reconciliation.duplicate_resolved` events to `audit_logs`.
- **Decimal Arithmetic:** All amounts remain `Decimal` (`Numeric(14, 2)`).

---

## 6. Test Results & Remaining Limitations

- **Backend Integration Tests Added:** `backend/tests/integration/test_microbiz_stage2_reconciliation_ledger.py`.
- **Python Syntax (`python -m py_compile`):** Passed (exit code 0).
- **Frontend TypeScript & Build (`npx tsc --noEmit` & `npm run build`):** See final report for exact `task-222` result.
- **Runtime `pytest` / `alembic upgrade head` / Playwright E2E:** Not executed in this environment because Docker Desktop is stopped and host Python 3.12 lacks `sqlalchemy` and `alembic`.

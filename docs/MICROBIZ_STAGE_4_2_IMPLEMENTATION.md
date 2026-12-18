# MicroBiz Stage 4.2 — UX & Workflow Hardening Implementation

**Date:** 2026-12-18  
**Scope:** Five minor UX and workflow hardening fixes identified in `docs/MICROBIZ_STAGE_4_1_STABILIZATION_REPORT.md`  
**Deployment Status:** Not deployed (per Stage 4.2 rules; live containers and live database untouched)

---

## 1. Summary of Changes

### Fix 1 — Preserve intentional `openingCash` input on `CashOperationsPage`
- **File:** [CashOperationsPage.tsx](file:///E:/Desktop/Projects/MicroBizz/PayTrack/frontend/src/features/operations/CashOperationsPage.tsx)
- **Change:** Added `openingCashDirty` state.
  - Set `openingCashDirty = true` when the user edits the `Opening Cash Balance` input.
  - Reset `openingCashDirty = false` when the user changes `Business Date (IST)`.
  - Guarded the `preview` `useEffect` with `if (!openingCashDirty && preview && preview.suggested_opening_cash)` so React Query refetches (such as window focus) do not overwrite intentional user edits.

### Fix 2 — Accurate expense category deletion eligibility (`can_delete`) including reversed ledger entries
- **Files:**
  - [operations.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/app/schemas/operations.py)
  - [operations_service.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/app/services/operations_service.py)
  - [api.ts](file:///E:/Desktop/Projects/MicroBizz/PayTrack/frontend/src/types/api.ts)
  - [CashOperationsPage.tsx](file:///E:/Desktop/Projects/MicroBizz/PayTrack/frontend/src/features/operations/CashOperationsPage.tsx)
- **Change:**
  - Added `can_delete: bool = True` to `ExpenseCategoryOut` (and `can_delete?: boolean` to `ExpenseCategoryItem`).
  - In `list_expense_categories`, kept `usage_count` as the count of active (`deleted_at IS NULL`) ledger entries, and computed `can_delete = (all_usage_map.get(c.slug, 0) == 0) and (not c.is_default)` across **all** `FinancialLedgerEntry` rows for the store (including reversed/soft-deleted entries), matching `delete_expense_category`'s audit-preservation rule.
  - Updated `CashOperationsPage` to render the Delete button only when `cat.can_delete ?? (cat.usage_count === 0 && !cat.is_default)`.

### Fix 3 — Reliable `idempotency_key` for supplier payment submissions
- **File:** [SuppliersPage.tsx](file:///E:/Desktop/Projects/MicroBizz/PayTrack/frontend/src/features/operations/SuppliersPage.tsx)
- **Change:**
  - Added `generateIdemKey()` (using `crypto.randomUUID()` with a safe fallback) and `payIdemKey` state.
  - Generated a fresh `payIdemKey` when opening the Record Payment panel for a bill, sent `idempotency_key` in `POST /api/v1/suppliers/payments`, preserved the key across retries if a request fails, and cleared it on modal cancel or payment success.
  - Backend `supplier_payments` already enforces `UniqueConstraint("store_id", "idempotency_key", name="uq_supplier_payment_store_idem")` and rejects duplicate submissions with `409 Conflict`, preventing duplicate `FinancialLedgerEntry` creation.

### Fix 4 — Inline error states on `CashOperationsPage`
- **File:** [CashOperationsPage.tsx](file:///E:/Desktop/Projects/MicroBizz/PayTrack/frontend/src/features/operations/CashOperationsPage.tsx)
- **Change:** Destructured `isError` and `error` from `preview`, `closings`, and `categories` queries and rendered `role="alert"` inline error banners inside each section when a query fails.

### Fix 5 — Inline error states on `SuppliersPage`
- **File:** [SuppliersPage.tsx](file:///E:/Desktop/Projects/MicroBizz/PayTrack/frontend/src/features/operations/SuppliersPage.tsx)
- **Change:** Destructured `isError` and `error` from `suppliers`, `bills`, and `payments` queries and rendered `role="alert"` inline error banners inside Supplier Directory, Supplier Bills & Payables, and Supplier Payment History when a query fails.

---

## 2. Tests Added

1. **Backend (`backend/tests/integration/test_microbiz_stage4_operations.py`):**
   - `test_expense_category_reversed_ledger_entry_sets_can_delete_false`: Verifies a custom category used by a reversed ledger entry reports `usage_count == 0`, `can_delete is False`, and `DELETE /api/v1/expense-categories/{id}` returns `409`.
   - `test_supplier_payment_idempotency_prevents_duplicate_ledger_entries`: Verifies submitting `POST /api/v1/suppliers/payments` twice with the same `idempotency_key` returns `201` then `409` and creates exactly one `FinancialLedgerEntry`.
2. **Frontend Playwright E2E (`frontend/e2e/microbiz_stage4_e2e.spec.ts`):**
   - `Stage 4.2 UX hardening: openingCash preserved, reversed category can_delete=false, payment idempotency_key, inline errors`: Verifies `Opening Cash Balance` preserves manual edits across window focus/preview refetch, reversed-history category hides its Delete button, `POST /api/v1/suppliers/payments` includes a non-empty `idempotency_key`, and `role="alert"` inline error banners render on `SuppliersPage` and `CashOperationsPage` when queries return HTTP 500.

---

## 3. Verification Results

| Check | Command | Result | Exit Code |
| :--- | :--- | :--- | :--- |
| Backend compile + Stage 3 & Stage 4 pytest | `docker run --rm -v E:/Desktop/Projects/MicroBizz/PayTrack:/repo -w /repo/backend paytrack-backend sh -c "python -m py_compile app/schemas/operations.py app/services/operations_service.py tests/integration/test_microbiz_stage4_operations.py && pytest tests/integration/test_microbiz_stage4_operations.py tests/integration/test_microbiz_stage3_dashboard.py -v -o cache_dir=/tmp/pytest_cache"` | **8 passed, 0 failed** (5 Stage 4 + 3 Stage 3) | `0` |
| Frontend TypeScript check | `npx tsc --noEmit` | **Passed** | `0` |
| Frontend production build | `npm run build` | **Passed** (`vite build` succeeded) | `0` |
| Isolated Playwright Stage 4 & 4.2 E2E | `npx playwright test e2e/microbiz_stage4_e2e.spec.ts --project=desktop` (against isolated `microbiz-s42-e2e-backend` on `127.0.0.1:8012` + Vite on `127.0.0.1:5175`) | **2 passed, 0 failed** | `0` |

---

## 4. Remaining Issues & Next Steps
- **Deployment pending:** Per Stage 4.2 instructions, changes are verified locally/in isolated containers and have **not** been deployed to the live Docker Compose stack (`localhost:3001` / `127.0.0.1:8002`).
- **Schema changes:** None (no Alembic migration required).
- **Pre-existing non-blocking notes:**
  - `npm run build` emits the existing Vite chunk-size warning (`index-*.js` > 500 kB).
  - Live stack remains on Stage 4 (`h3c4d5e6f7a8`) until a controlled rebuild/deployment of `backend` and `frontend` is requested.

---

## 5. Independent Pre-Deployment Audit (2026-12-18)

### 5.1 Supplier Payment Idempotency Audit
Inspected [operations_service.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/app/services/operations_service.py) (`record_supplier_payment`, lines 641–750), [operations.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/app/models/operations.py) (`SupplierPayment`, lines 141–185), and [SuppliersPage.tsx](file:///E:/Desktop/Projects/MicroBizz/PayTrack/frontend/src/features/operations/SuppliersPage.tsx):

| Guarantee | Status | Evidence & Notes |
| :--- | :--- | :--- |
| Same `idempotency_key` + same payload cannot create multiple payments | **PASS** | `record_supplier_payment` checks `(store_id, idempotency_key)` and raises `ConflictError` (HTTP `409`), backed by `UniqueConstraint("store_id", "idempotency_key", name="uq_supplier_payment_store_idem")`. |
| Same `idempotency_key` + different payload is rejected | **PASS** | Any reuse of `(store_id, idempotency_key)` is rejected with HTTP `409 Conflict` before mutating records. |
| Concurrent duplicate requests cannot create duplicate ledger entries | **PASS** | Even if concurrent requests pass the initial `SELECT`, `uq_supplier_payment_store_idem` raises `IntegrityError`, and `except IntegrityError` calls `db.rollback()`, rolling back both `FinancialLedgerEntry` and `SupplierPayment`. |
| Retry after timeout returns the original payment result | **LIMITATION (Missing Replay)** | `record_supplier_payment` raises `ConflictError` (HTTP `409`) instead of returning the original `SupplierPaymentOut` when an identical payload is retried after a timeout. On the frontend, a `409` leaves the payment modal open with an error toast instead of syncing/closing. *(Existing Stage 4 integration tests explicitly assert `status_code == 409` on duplicate `idempotency_key`.)* |
| Different legitimate payment sessions use different keys | **PASS** | `SuppliersPage.tsx` generates a fresh key via `generateIdemKey()` (`crypto.randomUUID()`) each time `Record Payment` is clicked and clears `payIdemKey` on `Cancel` and `onSuccess`. |
| Payment and ledger entry creation remain atomic | **PASS** | `FinancialLedgerEntry`, `SupplierPayment`, `SupplierBill.paid_amount`/`status`, and `record_audit_event(..., commit=False)` share one SQLAlchemy transaction with `db.commit()` and `db.rollback()` on any error. |

### 5.2 Audit of the Other Four Fixes
- **Manual `openingCash` survives `preview` refetch:** **PASS** — `openingCashDirty` guards `useEffect` in `CashOperationsPage.tsx`.
- **Business-date changes reset state:** **PASS** — Changing `Business Date` resets `openingCashDirty` to `false`, allowing the new date's `suggested_opening_cash` to populate.
- **Category deletion eligibility & reversed ledger entries:** **PASS** — `list_expense_categories` computes `can_delete` across all `FinancialLedgerEntry` rows (including reversed/soft-deleted entries) and `!is_default`, matching `delete_expense_category`'s `409 Conflict` check while keeping `usage_count` scoped to active entries.
- **Inline error states:** **PASS** — `CashOperationsPage.tsx` (`preview`, `closings`, `categories`) and `SuppliersPage.tsx` (`suppliers`, `bills`, `payments`) render `role="alert"` inline error banners on query failures.
- **Existing financial calculations unchanged:** **PASS** — `microbiz_intelligence.py`, `ledger_service.py`, and cash-closing/supplier-balance formulas were not altered.

### 5.3 Pre-Deployment Regression Test Results (2026-12-18)

| Check | Command / Environment | Result | Exit Code |
| :--- | :--- | :--- | :--- |
| Full backend `pytest` suite | `.\.venv\Scripts\python.exe -m pytest -v` (host `.venv`, isolated SQLite test fixtures) | **61 passed, 1 failed** | `1` |
| Stage 3 & Stage 4 integration `pytest` | `.\.venv\Scripts\python.exe -m pytest tests/integration/test_microbiz_stage4_operations.py tests/integration/test_microbiz_stage3_dashboard.py -v` | **8 passed, 0 failed** | `0` |
| Frontend TypeScript check & production build | `npx tsc --noEmit; npm run build` | **Passed** | `0` |
| Stage 4 & Stage 4.2 Playwright E2E | `npx playwright test e2e/microbiz_stage4_e2e.spec.ts --project=desktop` (against isolated `.venv` uvicorn on `127.0.0.1:8012` + Vite on `127.0.0.1:5175`) | **2 passed, 0 failed** | `0` |

**Full-suite failure detail (pre-existing, unrelated to Stage 4.2):**
- `tests/integration/test_microbiz_stage2_reconciliation_ledger.py::test_upi_matched_credit_cannot_be_duplicated_in_ledger_and_ambiguous_stays_unmerged` failed at `assert amb_rec["match_status"] == "ambiguous"` (`'unmatched' == 'ambiguous'`), due to hardcoded CSV date `"17/12/2026"` vs `datetime.now(timezone.utc)` (`2026-12-18`).

### 5.4 Remaining Risks & Audit Verdict
- **Risks:**
  1. On a network timeout where a supplier payment actually committed on the server, retrying from the modal receives `409 Conflict` rather than replaying the original `SupplierPaymentOut`; the owner must close/refresh to see the recorded payment.
  2. Docker Desktop daemon was offline during this audit (`dockerDesktopLinuxEngine` pipe unavailable), so regression tests ran against the host `.venv` and an isolated SQLite E2E instance rather than a live Docker rebuild (deployment was prohibited by audit rules).
  3. One pre-existing Stage 2 reconciliation test fails in the full suite (`17/12/2026` vs `2026-12-18`).
- **Audit Verdict:** **CONDITIONAL PASS** — Safe against duplicate payments/ledger entries and all five Stage 4.2 UX fixes are verified, with the documented limitation that timeout retries return `409 Conflict` rather than replaying the original payment response.

---

## 6. Idempotency Replay Fix & Final Regression (2026-12-18)

### 6.1 Supplier Payment Idempotency Replay
- **File:** [operations_service.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/app/services/operations_service.py) (`_is_same_payment_payload`, `_build_payment_out`, `record_supplier_payment`)
- **Behavior implemented:**
  - Normalized `idempotency_key`, `amount` (quantized to `0.01`), `reference`, and `notes`.
  - **Same `store_id` + same `idempotency_key` + identical payload (`bill_id`, `payment_date`, `payment_method`, `amount`, `reference`, `notes`):** Returns the original persisted `SupplierPaymentOut` via `_build_payment_out(db, dup)` without creating another `SupplierPayment` or `FinancialLedgerEntry`, even if the bill is now fully paid.
  - **Same `store_id` + same `idempotency_key` + different payload:** Raises `ConflictError` (HTTP `409`).
  - **Concurrent identical requests:** Preserved `uq_supplier_payment_store_idem`; on `IntegrityError`, `db.rollback()` rolls back the losing request's uncommitted `FinancialLedgerEntry` and `SupplierPayment`, then queries `(store.id, idem_key)` to replay the committed original payment if the payload matches (or raise `409` if it differs).
  - **Store isolation & atomicity:** Different stores can use the same `idempotency_key` independently; failed submissions roll back cleanly with zero orphan ledger entries.
- **Tests updated/added:** [test_microbiz_stage4_operations.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/tests/integration/test_microbiz_stage4_operations.py) now verifies all 7 required idempotency cases (first creation, identical retry replay, no extra ledger entry, changed-amount `409` rejection, 2-thread concurrent duplicate safety via `ThreadPoolExecutor` + `Barrier`, cross-store key independence, and failed-payment rollback with no orphan ledger entry).

### 6.2 Stage 2 Test Determinism Fix
- **File:** [test_microbiz_stage2_reconciliation_ledger.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/tests/integration/test_microbiz_stage2_reconciliation_ledger.py)
- **Root cause:** `test_upi_matched_credit_cannot_be_duplicated_in_ledger_and_ambiguous_stays_unmerged` used `now = datetime.now(timezone.utc)` (`2026-12-18`) against hardcoded CSV rows dated `"17/12/2026"`, causing the non-UTR `750.00` row to fall outside the date matching window on `2026-12-18`.
- **Fix:** Pinned `now = datetime(2026, 12, 17, 10, 0, tzinfo=timezone.utc)` so the test fixture is deterministic on any execution date without altering application matching logic or test assertions.

### 6.3 Final Regression Verification Results

| Check | Command / Environment | Result | Exit Code |
| :--- | :--- | :--- | :--- |
| Full backend `pytest` suite (incl. Stage 2, 3, 4) | `.\.venv\Scripts\python.exe -m pytest -v` (host `.venv`, isolated SQLite test fixtures) | **62 passed, 0 failed** | `0` |
| Frontend TypeScript check & production build | `npx tsc --noEmit; npm run build` | **Passed** | `0` |
| Stage 4 & Stage 4.2 Playwright E2E | `npx playwright test e2e/microbiz_stage4_e2e.spec.ts --project=desktop` (against isolated `.venv` uvicorn on `127.0.0.1:8012` + Vite on `127.0.0.1:5175`) | **2 passed, 0 failed** | `0` |

### 6.4 Remaining Risks & Final Verdict
- **Remaining Risks:**
  - Live Docker Compose containers (`localhost:3001`, `127.0.0.1:8002`) remain on Stage 4 (`h3c4d5e6f7a8`) and have **not** been rebuilt/deployed yet (per Stage 4.2 rules).
  - Docker Desktop daemon was offline during this verification run, so tests ran against the host `.venv` and isolated SQLite databases rather than a live PostgreSQL container.
- **Final Verdict:** **PASS** — All Stage 4.2 blockers (including idempotency replay and the Stage 2 test date dependency) are resolved, and all backend, frontend, and E2E regression suites pass with exit code `0`. Ready for controlled deployment when approved.



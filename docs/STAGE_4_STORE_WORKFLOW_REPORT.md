# PayTrack — Stage 4: End-to-End Store Operations Validation Report

**Date:** 2026-12-08  
**Project:** `E:\Projects\PayTrack` (`master`, uncommitted working tree)

---

## 1. Validation Summary Matrix

| Area / Check | Classification | Scope & Evidence |
| :--- | :---: | :--- |
| **Login & Logout (JWT Session Revocation)** | **PASS** | Owner login, `/auth/me`, `/auth/logout` (`204`), post-logout `401` verified in [test_stage4_operations_validation.py](file:///e:/Projects/PayTrack/backend/tests/integration/test_stage4_operations_validation.py) and Playwright desktop/mobile. |
| **Store Profile & Receiving Account Setup** | **PASS** | `PATCH /stores/current`, receiving account selector, and inline account edit verified in API tests & Playwright (`paytrack.spec.ts`, `stage4_operations.spec.ts`). |
| **Static & Fixed-Amount QR + PNG/A4/Stand Decode** | **PASS** | Static QR, Fixed ₹245.50 QR, PNG/A4/Counter Stand downloads decoded pixel-for-pixel back to `upi://pay?...` via `zxing-cpp` (`decode_qr_image`), plus inactive history toggle on `QRStudioPage.tsx`. |
| **Transaction Creation, Search, Filters, & Audit History** | **PASS** | Pending creation, UTR/amount search, status/reconciliation/date filters, `TransactionDetailPage` immutable Evidence Trail + Audit History (`GET /transactions/{id}/audit`). |
| **CSV Preview, Custom Column Mapping, & Reconciliation** | **PASS** | Pre-header metadata, `Opening Balance`/`Closing Balance`, custom column mapping (`Posting Day`, `DepositAmt`, etc.), exact UTR match, ambiguous candidate selection, duplicate row & cross-batch skip. |
| **Refund, Reversal, Non-Sale, & Debit Guards** | **PASS** | Debits blocked from `customer_payment`, non-sale `other_incoming` excluded, reversals (`₹90.00`) & refunds (`₹60.00`) excluded from confirmed revenue without double-counting. |
| **Financial Correctness (IST & Decimal Parity)** | **PASS** | Independent expected totals matched API `/analytics/overview` to the paisa (`today=₹1045.00`, `yesterday=₹200.00`, `30d=₹1245.00`, `pending=₹1020.00`, `unmatched=₹80.00`). |
| **CSV & PDF Exports** | **PASS** | `GET /transactions/export/csv` & `POST /reports/generate` (`export_format="pdf"` -> `%PDF-`) verified. |
| **Security, RBAC, & Log Hygiene** | **PASS** | Staff role blocked (`403`) on owner mutations & audit logs; `.exe` upload rejected (`422`); cross-store access returns `404`; zero tracebacks or secrets in Docker logs. |
| **Playwright Desktop & Mobile E2E + Console Check** | **PASS** | `8 passed (38.9s)` across `desktop` (`1280x800`) and `mobile` (`390x844`) with `0` browser console errors, `0` pageerrors, and `0` 5xx responses, including live Docker `http://127.0.0.1:3001/login`. |
| **Live Docker Stack & DB Integrity Preservation** | **PASS** | All 6 `paytrack` containers `(healthy)`, Alembic `c5d8e1a2b3f4`; live DB unchanged (`stores=1`, `txns=25`, `batches=0`, `records=0`, `notif_jobs=3`). |
| **Real-Device UPI Payment / Live Bank API / SMS / WhatsApp** | **BLOCKED / NOT TESTED** | No real bank credentials, merchant onboarding, DLT SMS, or Meta WhatsApp Cloud credentials; no real payments or external messages sent. |

---

## 2. Independent Financial Calculations vs. Observed API/UI Output

Synthetic deterministic dataset constructed in [test_stage4_operations_validation.py](file:///e:/Projects/PayTrack/backend/tests/integration/test_stage4_operations_validation.py) (`Asia/Kolkata` boundaries):

1. **Confirmed Revenue Items (Today IST):**
   - `T_PEND_MATCH` confirmed via CSV UTR `434210000001`: `₹350.00`
   - `T_DIRECT_SETTLED` settled with UTR `434210000002`: `₹150.00`
   - `T_AMBIG_A` manually confirmed from ambiguous match `434210000004`: `₹420.00`
   - `434210000005` confirmed as new grocery sale from CSV: `₹125.00`
   - **Expected `today_confirmed_revenue`:** `350.00 + 150.00 + 420.00 + 125.00 = ₹1045.00` -> **API observed: `1045.00` (MATCH)**
2. **Yesterday IST Boundary (`23:55 IST`):**
   - `434210000003` (`₹200.00`) -> **Expected `yesterday_confirmed_revenue`: `₹200.00`** -> **API observed: `200.00` (MATCH)**
3. **30-Day Period & Average Ticket:**
   - **Expected `current_period_revenue`:** `1045.00 + 200.00 = ₹1245.00` across `5` confirmed txns (`1245.00 / 5 = ₹249.00`) -> **API observed: `1245.00`, `count=5`, `avg=249.00` (MATCH)**
4. **Excluded Items (Verified Not Inflating Revenue):**
   - Pending `T_PEND_STAY` (`₹600.00`) + unconfirmed `T_AMBIG_B` (`₹420.00`) = `₹1020.00` -> **API `pending_verification_amount`: `1020.00` (MATCH)**
   - Unreviewed CSV credit `434210000006` (`₹80.00`) -> **API `unmatched_credits_count=1`, `unmatched_credits_amount=80.00` (MATCH)**
   - Non-sale `NEFT/INTEREST/SELF01` (`₹500.00`), Debit `Supplier` (`₹900.00`), Duplicate in-file (`₹125.00`), Overlapping re-import (`₹350.00` + `₹125.00`) -> **Zero impact on confirmed revenue.**
   - Reversal (`₹90.00`) & Refund (`₹60.00`) -> **API `reversed_amount=90.00 (count=1)`, `refunded_amount=60.00 (count=1)` (MATCH)**

---

## 3. Defects Found & Fixed During Stage 4

1. **Custom CSV Header Column-Mapping UX Deadlock (`ReconciliationPage.tsx`):**
   - **Defect Found:** When uploading a bank CSV whose headers were not auto-detected (e.g. `Posting Day, Particulars, DepositAmt`), clicking `Preview CSV` failed with `422` and never rendered the column-mapping `<Select>` dropdowns, preventing the owner from mapping custom columns in the UI.
   - **Fix:** Updated [ReconciliationPage.tsx](file:///e:/Projects/PayTrack/frontend/src/features/reconciliation/ReconciliationPage.tsx) to automatically call `/reconciliation/preview-headers` on file selection (and fall back cleanly on preview error), rendering the column-mapping controls immediately with zero console errors.
2. **Playwright E2E Strict-Mode Locator & Rate-Limit Observation:**
   - Updated [stage4_operations.spec.ts](file:///e:/Projects/PayTrack/frontend/e2e/stage4_operations.spec.ts) to target `getByRole("heading", { name: "Saved QR Configurations" })`, wait for `Generate & Validate QR` enabled state on mobile, and run multi-suite local E2E with `RATE_LIMIT_PER_MINUTE=1000`.

---

## 4. Test Suites & Browser Screenshot Evidence

- **Full Backend `pytest` Suite (`backend/.venv/Scripts/python.exe -m pytest backend/tests -v --tb=short`):** **`42 passed, 1 warning in 102.88s`** (isolated SQLite, includes [test_stage4_operations_validation.py](file:///e:/Projects/PayTrack/backend/tests/integration/test_stage4_operations_validation.py)).
- **Frontend Production Build (`npm run build`):** Exited `0` (`tsc -b && vite build` in `18.35s`).
- **Playwright Desktop & Mobile E2E (`npx playwright test --workers=1`):** **`8 passed (38.9s)`** (`paytrack.spec.ts`, `stage3_workflow.spec.ts`, `stage4_operations.spec.ts` x2 on `desktop` and `mobile`), `0` console errors, `0` page errors, `0` 5xx responses.
- **Screenshots Captured (`12` PNGs in conversation scratch `stage4_screenshots/`):**
  - `desktop-01-dashboard.png`, `desktop-02-qr-studio.png`, `desktop-03-txn-detail.png`, `desktop-04-reconciliation.png`, `desktop-05-analytics.png`, `desktop-live-docker-login.png`
  - `mobile-01-dashboard.png`, `mobile-02-qr-studio.png`, `mobile-03-txn-detail.png`, `mobile-04-reconciliation.png`, `mobile-05-analytics.png`, `mobile-live-docker-login.png`
- **Note on Live Docker Frontend Container:** The live `paytrack-frontend-1` container (`7d6bf8508fbb`) serves the Stage 3 build; the small `ReconciliationPage.tsx` custom-header auto-detect improvement applied during Stage 4 is verified in the local Vite build and Playwright E2E and has not yet been rebuilt into `paytrack-frontend-1`.

---

## 5. Remaining Blockers & Exact Git Status

- **External / Hardware Blockers:** Live bank API onboarding, DLT SMS, Meta WhatsApp Cloud credentials, and physical phone UPI camera scanning + ₹1 test settlement remain external prerequisites; PayTrack cannot independently verify live UPI payments without an authorized bank/provider feed or imported bank statement CSV.
- **Exact Git Status:** Uncommitted working tree preserved (`38` modified tracked files, `20` untracked paths). No commit, stash, reset, or volume deletion was performed, and unrelated Docker projects were untouched.

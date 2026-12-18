# PayTrack — Stage 3: Core Payment Workflow Engineering Report

**Date:** 2026-12-08  
**Project:** `E:\Projects\PayTrack` (`master`, uncommitted working tree)

---

## 1. Initial Gap Analysis (Existing vs. Stage 3 Added)

### What Already Existed Prior to Stage 3
- Multi-tenant store & receiving-account CRUD with inline QR Studio account edit ([store_service.py](file:///e:/Projects/PayTrack/backend/app/services/store_service.py)).
- Standard NPCI `upi://pay` URI construction and Pillow PNG / A4 Poster / Counter Stand rendering ([upi.py](file:///e:/Projects/PayTrack/backend/app/qr/upi.py), [renderer.py](file:///e:/Projects/PayTrack/backend/app/qr/renderer.py)).
- Core `Transaction`, `TransactionEvidence`, `ReconciliationBatch`, `ReconciliationRecord`, `PaymentProvider`, and `AuditLog` models, plus `Decimal` (`Numeric(14, 2)`) and `Asia/Kolkata` (`IST`) analytics computation.
- Signed official bank webhook ingestion contract ([providers.py](file:///e:/Projects/PayTrack/backend/app/api/v1/providers.py), [bank_api.py](file:///e:/Projects/PayTrack/backend/app/integrations/payments/bank_api.py)).

### Stage 3 Gaps Closed
1. **Unverified Manual Confirmation & Premature Settlement:** `create_transaction()` and `update_transaction_status()` previously allowed `confirmed`/`settled` creation without an external UTR/provider proof and permitted `pending -> settled` without confirmation.
2. **QR Validation & Pixel Decoding:** `mcc` / `tr` format validation and exact beneficiary matching were incomplete, exported QR PNGs lacked automated pixel-level decode tests, and invalidated historical QR configurations lacked a history toggle in `QRStudioPage.tsx`.
3. **CSV Parser & Reconciliation Robustness:** `csv_parser.py` could not skip pre-header Indian bank metadata lines, ignored `Value Date` and `Balance` / opening & closing balances, silently dropped malformed amounts/dates, missed cross-batch overlapping UTR duplicates, did not expose `POST /reconciliation/preview`, lacked multi-candidate `ambiguous` handling and concurrency locking, and `ReconciliationPage.tsx` hid the `Confirm Match` action on exact UTR `matched` rows.
4. **Transaction & Analytics Completeness:** `TransactionsPage.tsx` lacked IST date range, payment-type, and reconciliation-status filters; `TransactionDetailPage.tsx` lacked per-transaction `AuditLog` history; analytics lacked unmatched credit totals, reconciliation rate, reversal/refund counts, and payment-evidence breakdown.

---

## 2. Actual Payment Workflow & Transaction Lifecycle

1. **Zero-Custody Separation:** PayTrack generates standard UPI QRs and tracks ledger records without holding funds or scraping banking applications.
2. **Evidence Sources (`evidence_source`):**
   - Authoritative: `bank_api`, `webhook` (HMAC-SHA256 verified), `bank_statement_csv` (imported bank statement row).
   - Non-authoritative / tracking-only: `qr_intent` (can only initiate `pending`), `manual_reconciliation` (cannot enter `confirmed`/`settled` without an `external_utr` >= 6 chars; marked `manual_reviewed` rather than bank-`matched`), `demo_synthetic` (strictly isolated behind `is_demo=True`).
   - Customer screenshots and UPI intent links are never accepted as proof of confirmed revenue.
3. **Lifecycle & Allowed State Transitions ([transaction_service.py](file:///e:/Projects/PayTrack/backend/app/services/transaction_service.py)):**
   - `pending` -> `detected`, `confirmed`, `failed`, `reversed`
   - `detected` -> `confirmed`, `failed`, `reversed`
   - `confirmed` -> `settled`, `reversed`, `refunded`
   - `settled` -> `reversed`, `refunded`
   - `failed`, `reversed`, `refunded` -> terminal
   - `delivery_uncertain` applies strictly to `NotificationJob` crash recovery (Stage 2.2) and is rejected (`422`) on transaction status updates.
   - Every transaction create, status update, and reconciliation confirmation writes immutable `TransactionEvidence` and `AuditLog` rows.

---

## 3. QR Studio Behavior & Pixel Decode Verification

- `build_upi_intent_uri()` and `validate_upi_intent_uri()` ([upi.py](file:///e:/Projects/PayTrack/backend/app/qr/upi.py)) validate VPA syntax, strip control characters while preserving special characters (`&`, `+`, `%`, `/`) via `quote_plus`, enforce `cu=INR`, validate `fixed_amount` (`0.01`–`100000.00`), validate 4-digit `mc` (`^\d{4}$`) when configured, validate `tr` (`^[a-zA-Z0-9.\-_]{1,35}$`) when supplied, and verify round-trip `pa`, `pn`, `cu`, `am`, and `mc` against the configured `ReceivingAccount`.
- Added `decode_qr_image()` using `zxing-cpp>=2.2.0` ([renderer.py](file:///e:/Projects/PayTrack/backend/app/qr/renderer.py), [requirements.txt](file:///e:/Projects/PayTrack/backend/requirements.txt)) and verified that static PNG, fixed-amount PNG, centered-logo PNG, A4 Poster, and Counter Stand images decode back to exact `upi://pay?...` strings.
- `QRStudioPage.tsx` now includes a **Show Inactive History** toggle (`/qr/configs?include_inactive=true`) displaying invalidated historical QRs with disabled downloads, separate from active QRs.

---

## 4. Supported CSV Formats, Preview & Reconciliation Algorithm

### Supported Formats ([csv_parser.py](file:///e:/Projects/PayTrack/backend/app/integrations/bank_statements/csv_parser.py))
- Encodings: `utf-8-sig`, `utf-8`, `cp1252`, `latin-1`.
- Pre-header metadata extraction: skips account header lines above the table header and extracts `Opening Balance` and `Closing Balance` when present.
- Column aliases & custom mapping (`POST /api/v1/reconciliation/preview`, `POST /api/v1/reconciliation/import`): `date_col`, `value_date_col`, `description_col`, `credit_col`, `debit_col`, `amount_col`, `type_col`, `utr_col`, `balance_col`.
- Signed & separate amounts: separate Credit/Debit columns as well as single Amount columns with `-`, `(amount)`, `DR`, or `CR`, using strict `Decimal` parsing with row-level `errors` reporting (`CSVParseErrorOut`).
- Reversal/refund classification: `REV/`, `reversal`, `failed`, `returned` credits are classified as `reversal`; `refund`/`chargeback` debits as `refund`; NEFT/RTGS/salary/interest as `other_incoming`; remaining credits as `unknown_credit` (never auto-classified as grocery sales).

### Reconciliation Algorithm ([reconciliation_service.py](file:///e:/Projects/PayTrack/backend/app/services/reconciliation_service.py))
1. Reject exact re-upload of identical files via per-store SHA-256 `uq_store_statement_file_hash`.
2. Mark same-file duplicate UTRs and previously reconciled/confirmed UTRs across earlier batches as `duplicate`.
3. Match unreconciled live transactions by exact `UTR` + exact `Decimal` amount (`matched`, `100.00%` confidence, one-to-one) or `suggested_match` if reversal/amount mismatch.
4. For credits without UTR match, search unreconciled transactions matching amount within `±24h`:
   - `1` candidate -> `suggested_match` (one-to-one claimed).
   - `>1` candidates -> `ambiguous` (`matched_transaction_id=None`, all candidates stored in `candidate_transaction_ids` for explicit owner selection).
   - `0` candidates -> `unmatched`.
5. Atomic conditional `UPDATE` claims both `ReconciliationRecord` (`match_status IN (...)`) and target `Transaction` (`reconciliation_status != 'matched'`) during review to prevent concurrent double-confirmation.

---

## 5. Security, Analytics Parity & External Boundaries

- **Security:** Cross-store access returns `404` across transactions, `/transactions/{id}/audit`, batches, and analytics; CSV exports use `sanitize_csv_cell()`; debit entries cannot be confirmed as `customer_payment`; secrets remain Fernet-encrypted and redacted.
- **Analytics ([engine.py](file:///e:/Projects/PayTrack/backend/app/analytics/engine.py), [AnalyticsPage.tsx](file:///e:/Projects/PayTrack/frontend/src/features/analytics/AnalyticsPage.tsx)):** Confirmed revenue strictly counts `status IN {'confirmed', 'settled'}` AND `payment_type == 'customer_payment'`; exposes `reconciliation_rate_pct`, `unmatched_credits_count`, `unmatched_credits_amount`, `reversed_count`/`amount`, `refunded_count`/`amount`, and `method_breakdown` (grouped by `evidence_source`).
- **External Integrations:** `OfficialBankAPIAdapter`, `DLTSMSAdapter`, and `WhatsAppCloudAdapter` remain disabled unless explicitly authorized credentials are configured; PayTrack does not scrape bank apps, collect bank passwords/OTPs/UPI PINs, automate WhatsApp Web, or emit fake webhooks.

---

## 6. Database Schema & Verification Results

- Added Alembic revision [c5d8e1a2b3f4_add_reconciliation_statement_fields.py](file:///e:/Projects/PayTrack/backend/migrations/versions/c5d8e1a2b3f4_add_reconciliation_statement_fields.py) (`b41c7d9e2f10 -> c5d8e1a2b3f4`).
- **Checks Executed After Stage 3 Edits:**
  - **Alembic Migration Roundtrip (isolated SQLite):** `upgrade head` -> `downgrade b41c7d9e2f10` -> `upgrade head` all exited `0`.
  - **Backend `pytest` (`backend/.venv/Scripts/python.exe -m pytest backend/tests -v --tb=short`):** **`40 passed, 1 warning in 83.05s`** (isolated SQLite, `zxing-cpp` QR pixel decode, Stage 3 concurrency/security/analytics tests).
  - **`pip check`:** `No broken requirements found.`
  - **TypeScript + Vite Production Build (`npm run build` in `frontend/`):** Exited `0` (`dist/` built in `21.16s`).
  - **`npm audit` (in `frontend/`):** `found 0 vulnerabilities`.
  - **Playwright E2E (`npx playwright test --workers=1` across desktop & mobile against isolated seeded SQLite + Vite):** **`4 passed (25.3s)`** (`paytrack.spec.ts` + `stage3_workflow.spec.ts` desktop & mobile).
  - **Docker Compose Config (`docker compose config --quiet`):** Exited `0`.

> **Runtime Note:** Stage 3 code and migration `c5d8e1a2b3f4` were verified in isolated local tests/E2E (`uvicorn` + `vite` + SQLite). The running Docker containers (`paytrack-*`) remain healthy on Stage 2.2 (`b41c7d9e2f10`) and were not rebuilt during Stage 3; live real-device UPI app scanning and live Bank API / DLT SMS / Meta WhatsApp delivery remain manual/credential-gated.

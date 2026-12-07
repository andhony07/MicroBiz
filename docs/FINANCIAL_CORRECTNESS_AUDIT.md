# PayTrack Financial Correctness Audit

**Audit Date:** 2026-12-07

## 1. Monetary Arithmetic & Currency Formatting
- **Database Storage:** `transactions.amount` and `reconciliation_records.amount` use `Numeric(14, 2)` (fixed-precision `Decimal`).
- **Analytics Engine (`backend/app/analytics/engine.py`):** All aggregations use `Decimal` quantized to `0.01`. Verified via unit test (`100.10 + 200.20 == 300.30`, zero floating-point drift).
- **INR Formatting (`backend/app/reports/generator.py` & `frontend/src/utils/format.ts`):** Uses Indian numbering (`1,23,456.78`) and `Intl.NumberFormat("en-IN", { currency: "INR" })`.

## 2. Timezone Boundaries (`Asia/Kolkata`)
- All calendar aggregations (`today`, `yesterday`, `this_week`, `this_month`, `hourly_distribution`, `day_of_week_activity`) convert UTC timestamps to `ZoneInfo("Asia/Kolkata")` before bucketing.
- Verified with `00:15 IST` (`18:45 UTC` previous day) counting toward today IST, and `23:50 IST` counting toward yesterday IST.

## 3. Transaction State Separation & Revenue Rules
- **Confirmed Revenue Rule:** Only transactions with `status IN ('confirmed', 'settled')` AND `payment_type == 'customer_payment'` contribute to confirmed revenue.
- **Pending & Detected Exclusion:** `pending` and `detected` transactions are summed into `pending_verification_amount` and **excluded** from confirmed revenue.
- **Refunds & Reversals:** Transitioning a confirmed transaction to `refunded` or `reversed` removes it from confirmed revenue and records it in `refunded_amount` / `reversed_amount`.
- **Demo Mode Isolation:** `is_demo=True` transactions are excluded from live analytics (`include_demo=False` default) and never trigger notifications.

## 4. Duplicate Protection & Idempotency
- **Database Constraints:** `uq_store_external_utr_demo` on `(store_id, external_utr, is_demo)` and `uq_store_idempotency_key` on `(store_id, idempotency_key)`.
- **Webhook Idempotency:** Duplicate webhook payloads return `409 Conflict` and never inflate revenue totals.
- **Statement File Deduplication:** `uq_store_statement_file_hash` (SHA-256) prevents re-importing the same bank statement CSV.

## 5. Defects Found & Remediated
1. **Single-Column Negative CSV Amounts (`csv_parser.py`):** Previously called `abs()` before checking sign, misclassifying `-450.00` or `(1200.00)` as `credit`. **Fixed** to detect leading `-` or `(...)` and classify as `debit` / `outgoing`.
2. **One-to-One Fuzzy Matching (`reconciliation_service.py`):** Previously allowed multiple CSV rows of the same amount to suggest-match the same single pending transaction. **Fixed** with per-batch `suggested_txn_ids` tracking.
3. **Ambiguous Credits:** UPI credits in CSV without an existing transaction match remain `unknown_credit` until explicitly reviewed by the owner (`Confirm Sale` vs `Non-Sale`).

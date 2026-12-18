# MicroBiz – Stage 3: Financial Intelligence Dashboard

**Date:** 2026-12-17  
**Repository:** `PayTrack` (`E:\Desktop\Projects\MicroBizz\PayTrack`)

---

## 1. Analytics Architecture

Stage 3 adds a deterministic Python financial intelligence engine (`backend/app/analytics/microbiz_intelligence.py`) alongside the existing PayTrack UPI analytics engine (`backend/app/analytics/engine.py`), preserving `/api/v1/analytics/overview` and `AnalyticsPage.tsx` intact.

### Non-Duplication & Data Sources
- **Recorded Ledger Entries (`FinancialLedgerEntry`):** Includes only rows with `store_id == store.id`, `deleted_at IS NULL`, `status == "recorded"`, and `linked_transaction_id IS NULL`. Excludes `pending_review` and `reversed` entries.
- **Confirmed UPI Collections (`Transaction`):** Includes only live rows (`is_demo == False`, `deleted_at IS NULL`, `payment_type == "customer_payment"`, `status IN ("confirmed", "settled")`). Excludes `pending`, `detected`, `failed`, `reversed`, `refunded`, and demo records.
- **Reconciliation Status (`ReconciliationRecord`):** Aggregated across all `ReconciliationBatch` rows belonging to the store.

---

## 2. Calculation Definitions

All monetary calculations use fixed-precision `Decimal` (`Numeric(14, 2)` quantized to `0.01`) and `Asia/Kolkata` (IST) calendar boundaries:
- **Total Recorded Income:** Sum of `income` `FinancialLedgerEntry` rows + confirmed/settled live UPI `Transaction` rows in `[range_start, range_end]`.
- **Total Recorded Expenses:** Sum of `expense` `FinancialLedgerEntry` rows in `[range_start, range_end]`.
- **Net Cash Movement:** `total_recorded_income - total_recorded_expenses` (cashflow only; explicitly not labeled as accounting profit).
- **Cash vs Digital Breakdown:** `cash_income`, `digital_income` (includes confirmed UPI), `cash_expenses`, `digital_expenses`.
- **Previous-Period Comparison:** Equal-length window `[prev_start, prev_end]` immediately preceding `range_start`. Percentage change (`income_change_pct`, `expense_change_pct`) is returned as `None` when the previous baseline is `0.00` to avoid misleading percentages.
- **Time-Series Grouping:** Continuous `daily_series` across `[range_start, range_end]`, plus `weekly_series` (`YYYY-Www`) and `monthly_series` (`YYYY-MM`).

---

## 3. API Endpoint & Schemas

- **Endpoint:** `GET /api/v1/analytics/microbiz-dashboard` (`backend/app/api/v1/analytics.py`)
  - Query parameters: `preset` (`today|yesterday|7d|30d|90d|custom`), optional `date_from`, `date_to`.
- **Response Schema:** `MicroBizDashboardOut` (`backend/app/schemas/analytics.py`) containing `kpis`, `daily_series`, `weekly_series`, `monthly_series`, `expense_by_category`, `payment_method_breakdown`, `reconciliation`, and `insights`.

---

## 4. Dashboard Frontend (`frontend/src/features/dashboard/DashboardPage.tsx`)

Enhanced `DashboardPage.tsx` with 5 structured sections (while preserving Recent UPI Transactions and quick links):
- **Section A – Financial Summary Cards:** Recorded Income, Recorded Expenses, Net Cash Movement, and Transactions Awaiting Review.
- **Section B – Financial Trends:** Recharts Income vs Expenses grouped bar chart with `daily` / `weekly` / `monthly` granularity toggle and previous-period summary.
- **Section C – Expense Analysis:** Cash vs Digital activity summary and Highest Expense Categories with share percentage bars.
- **Section D – Reconciliation Overview:** Store-wide counts for Matched, Unmatched, Awaiting Review, Classified into Ledger, and Excluded records.
- **Section E – Business Insights:** Deterministic data-backed insight cards with empty state when data is insufficient.

---

## 5. Deterministic Insight Rules (No AI Dependency)

Insights are generated purely in Python (`compute_microbiz_dashboard`) only when supporting data exists:
- **Expense Change (`expense_increase` / `expense_decrease`):** Emitted when `previous_expenses > 0`, `cur_expenses > 0`, and `|expense_change_pct| >= 10%`.
- **Income Change (`income_increase` / `income_decrease`):** Emitted when `previous_income > 0`, `cur_income > 0`, and `|income_change_pct| >= 10%`.
- **Top Expense Category (`top_expense_category`):** Emitted when `cur_expenses > 0` and top category share `>= 35%`.
- **Reconciliation Attention (`recon_attention`):** Emitted when `awaiting_review > 0` or `unmatched > 0`.
- **Payment Mix (`payment_mix`):** Emitted when `cur_income > 0`.

---

## 6. Security, Isolation & Test Results

- **Security:** Endpoint enforces `get_owner_store` (`store_id == store.id`); all aggregations are computed server-side.
- **Tests Added:** `backend/tests/integration/test_microbiz_stage3_dashboard.py`.
- **Python Syntax (`python -m py_compile`):** Passed (exit code 0).
- **Frontend TypeScript & Build (`npx tsc --noEmit` & `npm run build`):** See final report for exact `task-264` result.
- **Known Limitations:** Runtime `pytest` and `alembic upgrade head` remain unexecuted in this environment because Docker Desktop is stopped and host Python 3.12 lacks `sqlalchemy` and `alembic`.

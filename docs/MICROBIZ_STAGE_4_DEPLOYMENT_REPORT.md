# MicroBiz Stage 4 — Controlled Live Deployment Report

**Date:** 2026-12-17  
**Repository:** `PayTrack` (`E:\Desktop\Projects\MicroBizz\PayTrack`)

---

## 1. Pre-Deployment Backup Verification

- **Pre-Deployment Alembic Revision:** `g2b3c4d5e6f7 (head)`
- **Backup File:** `PayTrack/backups/paytrack_pre_stage4_deploy_20261217.dump` (`84,354` bytes)
- **SHA-256 Checksum:** `1FB4A592949E541F62294313F46FE18F2623A6C309E48431A1935BDE35EF54CD`
- **Verification:** Created binary-safe via `pg_dump -Fc` inside `paytrack-postgres-1` and `docker cp`; verified with `pg_restore --list` (`184` TOC lines, exit code `0`). *(Note: an initial PowerShell `>` stdout redirect produced a text-encoded corrupt file before `pg_restore --list` caught it; replaced immediately via `docker cp` and re-verified with `pg_restore --list` before any build/migration.)*

---

## 2. Docker Build & Controlled Rollout

- **Build (`docker compose build backend frontend celery_worker celery_beat`):** **Passed (exit code `0`)** in `2m 31s`.
- **Controlled Rollout (`docker compose up -d --no-deps backend frontend celery_worker celery_beat`):** **Passed (exit code `0`)** in `24s`.
- **Preserved Infrastructure:** `paytrack-postgres-1` (`Up 2 hours (healthy)`) and `paytrack-redis-1` (`Up 2 hours (healthy)`) were never recreated or reset; `paytrack_postgres_data` and `paytrack_backend_uploads` volumes preserved intact.

---

## 3. Live Alembic Migration Verification

- **Backend Startup Logs:**
  - `Running upgrade g2b3c4d5e6f7 -> h3c4d5e6f7a8, add Stage 4 expense_categories, daily_cash_closings, suppliers, supplier_bills, and supplier_payments`
  - `paytrack_startup_complete`
- **Live Alembic Checks:**
  - `docker compose exec -T backend alembic current` -> `h3c4d5e6f7a8 (head)` (exit code `0`)
  - `docker compose exec -T backend alembic heads` -> `h3c4d5e6f7a8 (head)` (exit code `0`)

---

## 4. Container Health & Live API Verification

All 6 Docker Compose services report **`healthy`** (`docker compose ps -a`, exit code `0`):
- `paytrack-postgres-1`: `Up 2 hours (healthy)`
- `paytrack-redis-1`: `Up 2 hours (healthy)`
- `paytrack-backend-1`: `Up About a minute (healthy)`
- `paytrack-celery_beat-1`: `Up About a minute (healthy)`
- `paytrack-celery_worker-1`: `Up About a minute (healthy)`
- `paytrack-frontend-1`: `Up About a minute (healthy)`

**HTTP Health Endpoints:**
- `http://127.0.0.1:8002/api/v1/health` -> **HTTP `200`**
- `http://localhost:3001/api/v1/health` -> **HTTP `200`**

**Live OpenAPI Spec (`62` total paths verified):**
- **Stage 4 Routes:** `/api/v1/expense-categories`, `/api/v1/expense-categories/{category_id}`, `/api/v1/cash-closings`, `/api/v1/cash-closings/preview`, `/api/v1/cash-closings/{closing_id}/reopen`, `/api/v1/suppliers`, `/api/v1/suppliers/{supplier_id}`, `/api/v1/suppliers/bills`, `/api/v1/suppliers/payments`, `/api/v1/suppliers/payments/{payment_id}/reverse`.
- **Stage 1–3 Routes:** `/api/v1/ledger`, `/api/v1/ledger/summary`, `/api/v1/ledger/{entry_id}`, `/api/v1/ledger/{entry_id}/reverse`, `/api/v1/reconciliation/batches/{batch_id}/records/{record_id}/classify-ledger`, `/api/v1/analytics/microbiz-dashboard`.
- **Legacy PayTrack Routes:** `/api/v1/qr/configs`, `/api/v1/qr/generate`, `/api/v1/qr/{config_id}/download`, `/api/v1/stores/current`, `/api/v1/stores/current/accounts`, `/api/v1/transactions`, etc.

---

## 5. Non-Destructive Live Smoke Tests

- **Data Preservation Check (read-only query on live PostgreSQL):**
  - Store present (`has_store: True`), `2` receiving accounts, `7` QR configurations, `25` transactions, `0` ledger entries — all existing store, QR, receiving-account, and transaction records preserved intact.
- **Authenticated Read-Only Endpoint Smoke (`GET`, in-memory owner JWT, no credentials/secrets logged, no test transactions written):**
  - `/auth/me`: `200`
  - `/analytics/microbiz-dashboard`: `200`
  - `/cash-closings`: `200`
  - `/suppliers`: `200`
  - `/expense-categories`: `200` (auto-seeded default categories for the store)
  - `/ledger`: `200`
  - `/stores/current/accounts`: `200`
  - `/qr/configs`: `200`
- **Playwright Live Frontend Smoke (`$env:PLAYWRIGHT_BASE_URL="http://localhost:3001"; npx playwright test e2e/stage1_microbiz_ledger.spec.ts --project=desktop`):**
  - **1 passed (17.2s), exit code `0`** — zero console errors, zero page errors, zero HTTP 5xx responses.

---

## 6. Warnings & Final Verdict

- **Warnings:** None on the live deployment.
- **Final Verdict:** **PASS** — MicroBiz Stages 1–4 are cleanly deployed, migrated (`h3c4d5e6f7a8`), healthy across all 6 services, and verified non-destructively against the live Docker Compose environment.

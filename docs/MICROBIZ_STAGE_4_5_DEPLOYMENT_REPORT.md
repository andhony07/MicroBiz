# MicroBiz — Stage 4.5 Controlled Deployment Report

**Date:** 2026-12-18  
**Project:** `E:\Desktop\Projects\MicroBizz\PayTrack`  
**Verdict:** **PASS**

---

## 1. Pre-Deployment Audit & Secret Configuration
- **Git state:** Preserved all uncommitted local changes (`56` modified files, `124` status lines; no `commit`, `push`, or destructive git commands executed).
- **Stage 4.2 source verified locally:**
  - `backend/app/services/operations_service.py`: `_is_same_payment_payload` idempotency replay + concurrent `IntegrityError` recovery; `can_delete` across all ledger entries including reversed/soft-deleted rows.
  - `frontend/src/features/operations/CashOperationsPage.tsx`: `openingCashDirty`, `can_delete` gating, and `role="alert"` inline error banners.
  - `frontend/src/features/operations/SuppliersPage.tsx`: `generateIdemKey()` per payment session and `role="alert"` inline error banners.
- **Secret configuration (`.env`):** Verified `.env` exists and overrides dev fallbacks (`APP_ENV` len 11, `SECRET_KEY` len 64, `POSTGRES_PASSWORD` len 32). Secret values were never printed. Backend port remains bound to `127.0.0.1:8002` (not publicly exposed).

---

## 2. Database Backup Verification
- **Command:** `pg_dump -U paytrack_user -d paytrack -Fc` via `paytrack-postgres-1`
- **Backup Path:** `backups/paytrack_pre_stage4_5_deploy_20261218.dump`
- **File Size:** `107,033` bytes
- **SHA-256:** `C1E50DE68CF091CFDFA5CA8537B887EF1AAA71BE3076926CEEFFFE073803A9E3`
- **`pg_restore --list` Verification:** `233` TOC lines, exit code `0`

---

## 3. Deployment Commands & Exit Codes

| Step | Command | Exit Code |
| :--- | :--- | :--- |
| Build application images | `docker compose build backend frontend celery_worker celery_beat` | `0` |
| Controlled rollout (preserving PG & Redis) | `docker compose up -d --no-deps backend frontend celery_worker celery_beat` | `0` |

Unrelated containers (`fixvox-*`, `cloudpulse-*`, `monitoring-*`, `prisma-default-project-db`, `redis`, `cloud-file-storage-minio`) and all Docker volumes (`paytrack_postgres_data`, `paytrack_backend_uploads`) were left untouched.

---

## 4. Pre / Post Container & Image IDs

| Service | Pre-Deploy Container ID | Pre-Deploy Image ID | Post-Deploy Container ID | Post-Deploy Image ID | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `backend` | `3712d144c1f8` | `sha256:bda84372711f` | `14f6d1828649` | `sha256:27a36c4048b9` | Recreated, `Up (healthy)` |
| `frontend` | `1bacb2726951` | `sha256:9fde1a80bf06` | `72c1e61013a6` | `sha256:d4dd7bde031f` | Recreated, `Up (healthy)` |
| `celery_worker` | `1ce490c99152` | `sha256:0de0ea3ac4fd` | `925b61884075` | `sha256:ec024f574b4f` | Recreated, `Up (healthy)` |
| `celery_beat` | `edca4d1d17f6` | `sha256:664b32a78988` | `5089ba0424f0` | `sha256:209f6e5c505e` | Recreated, `Up (healthy)` |
| `postgres` | `97533d85ad89` | `sha256:aa6cb33cf4c1` | `97533d85ad89` | `sha256:aa6cb33cf4c1` | **Preserved** (`Up (healthy)`) |
| `redis` | `4b23b28b5b21` | `sha256:7f7d30b7fdd0` | `4b23b28b5b21` | `sha256:7f7d30b7fdd0` | **Preserved** (`Up (healthy)`) |

---

## 5. Migration & Service Health Results
- **Alembic `current`:** `h3c4d5e6f7a8 (head)`
- **Alembic `heads`:** `h3c4d5e6f7a8 (head)` (no pending migrations)
- **PostgreSQL (`pg_isready`):** `/var/run/postgresql:5432 - accepting connections`
- **Redis (`redis-cli ping`):** `PONG`
- **Celery Worker (`celery inspect ping`):** `celery@925b61884075: OK pong`
- **Backend Health (`GET http://127.0.0.1:8002/api/v1/health`):** HTTP `200`
- **Frontend (`GET http://127.0.0.1:3001/`):** HTTP `200`
- **OpenAPI Stage 1–4 Routes Verified:** `/api/v1/ledger`, `/api/v1/reconciliation/import`, `/api/v1/analytics/microbiz-dashboard`, `/api/v1/expense-categories`, `/api/v1/cash-closings`, `/api/v1/suppliers/payments` all present.
- **Container Logs:** Clean startup (`paytrack_startup_complete`), Celery worker ready, zero errors or crash loops.

---

## 6. Financial Record Count Comparison

| Table | Pre-Deployment | Post-Deployment | Match |
| :--- | :---: | :---: | :---: |
| `stores` | `1` | `1` | Exact |
| `transactions` | `25` | `25` | Exact |
| `expense_categories` | `10` | `10` | Exact |
| `financial_ledger_entries` | `0` | `0` | Exact |
| `daily_cash_closings` | `0` | `0` | Exact |
| `suppliers` | `0` | `0` | Exact |
| `supplier_bills` | `0` | `0` | Exact |
| `supplier_payments` | `0` | `0` | Exact |
| `reconciliation_batches` | `0` | `0` | Exact |
| `reconciliation_records` | `0` | `0` | Exact |

---

## 7. Stage 4.2 Deployment & Smoke Verification
- **Live Backend Code Check (`docker exec paytrack-backend-1 python -c ...`):**
  - `has_replay_helper: True` (`_is_same_payment_payload` present in deployed `operations_service.py`)
  - `has_can_delete: True` (`can_delete` present in deployed `list_expense_categories`)
- **Live Auth Smoke Note:** Attempting login with default `seed_owner_email` / `seed_owner_password` returned HTTP `401 Unauthorized` (confirming the live store owner uses non-default credentials and auth protection is active). No test accounts or financial transactions were created in the live database.

---

## 8. Remaining Security & Production-Readiness Notes
- `.env` currently runs with `APP_ENV=development` and `demo_mode: true` in startup logs; switch `APP_ENV=production` and `DEMO_MODE=false` with production CORS origins before public/external hosting.
- Stage 5 has not been started.

# MicroBiz – Stage 0: Complete Codebase Audit

**Date:** 2026-12-17  
**Target Repository:** `PayTrack` (`E:\Desktop\Projects\MicroBizz\PayTrack`)  
**Scope:** Audit-only baseline assessment prior to evolving PayTrack into **MicroBiz** (*Financial Intelligence for Small Businesses*).  
**Constraint Compliance:** No features implemented, no schema/code/payment-workflow modifications, no dependency installations, no destructive database or Git operations.

---

## 1. Executive Summary

PayTrack is a well-structured, self-hosted **UPI payment-management and bank-statement reconciliation platform** built with **FastAPI + SQLAlchemy 2.0 + Alembic + PostgreSQL/SQLite + Celery/Redis + React 18 + TypeScript + Vite**. It already enforces strong financial hygiene for incoming UPI payments: fixed-precision `Decimal` (`Numeric(14, 2)`), `Asia/Kolkata` (IST) calendar boundaries, strict separation between QR intent generation and payment confirmation, CSV formula-injection protection, and transactional outbox notifications.

However, PayTrack is **UPI-collection-centric**, not yet a full small-business financial intelligence ledger:
- **Cash sales, expenses, and supplier payments** are **not implemented** as first-class records or workflows (outgoing bank debits in CSV statements are classified as `outgoing` and `ignored` during reconciliation).
- **Business-level financial insights** (cashflow net profit, expense categories, margin/burn/runway, anomaly or plain-language explainable insights) are **not implemented**; analytics currently cover incoming confirmed UPI revenue, counts, hourly/day-of-week distributions, and reconciliation rates.
- **Duplicate/unmatched detection** is implemented for CSV-imported bank statements (UTR-based deduplication + amount/window matching), while **manual cash/expense duplicate detection** does not exist because those record types do not exist.
- **Working tree state:** The `PayTrack` repository on branch `master` has **uncommitted modifications across 49 tracked files and 33+ untracked files** (covering Stages 2–6 reports, migrations, tests, and recent QR Studio inline account editing).
- **Runtime & test verification in this environment:** Docker Desktop is not running and Python dependencies (`sqlalchemy`, `alembic`) are not installed in the host Python 3.12 environment (`pytest.exe` is also blocked by Windows Application Control policy). Frontend TypeScript compilation (`npx tsc --noEmit`) **passed** with exit code 0.

---

## 2. Existing Architecture

PayTrack follows a layered modular monolith architecture:
- **Frontend (`frontend/`):** React 18 + TypeScript + Vite SPA using React Router v7, TanStack React Query v5, React Hook Form + Zod, Tailwind CSS, and Recharts. In Docker (`infrastructure/docker/frontend.Dockerfile` and `infrastructure/docker/nginx.conf`), Nginx serves the static bundle on host port `3001` and reverse-proxies `/api/` to `http://backend:8000`.
- **Backend (`backend/app/`):** FastAPI (`create_app()` in `backend/app/main.py`) with 10 versioned routers under `/api/v1`, synchronous SQLAlchemy 2.0 ORM (`SessionLocal`), Pydantic v2 schemas, and structured logging (`backend/app/core/logging.py`).
- **Database & Migrations (`backend/migrations/`):** PostgreSQL 16 in Docker Compose (`docker-compose.yml`), with SQLite fallback (`sqlite+pysqlite:///./paytrack_dev.db`) for local standalone dev/test. Alembic manages schema migrations (`backend/migrations/versions/`).
- **Background Workers (`backend/app/workers/celery_app.py`):** Celery + Redis (`redis:7-alpine`) for asynchronous notification dispatch (`dispatch_notification_job_task`) and periodic 60-second recovery/retry sweeps (`retry_failed_notifications`).
- **Core Domain Principles (`README.md`, `backend/app/services/transaction_service.py`):**
  - Zero custody / non-intermediary.
  - Pending/detected/QR-intent transactions never count toward confirmed revenue.
  - Live confirmation/settlement requires `external_utr` or authoritative evidence (`bank_api`, `webhook`, `bank_statement_csv`).

---

## 3. Repository Structure

Root workspace `E:\Desktop\Projects\MicroBizz\` contains a single project directory `PayTrack/` (which is the Git repository).

- **Git Status (`git -C PayTrack status`):**
  - **Branch:** `master`
  - **Recent commits:**
    - `ee1c2d0` — `feat(qr-studio): add inline receiving account editing`
    - `45858b8` — `chore(docker): isolate PayTrack ports (3001/8002), relative API routing, and Nginx DNS config`
    - `e02c242` — `audit: remediate security/financial defects, expand tests, and add audit reports`
    - `eed7625` — `feat: implement PayTrack UPI payment management and analytics platform`
  - **Working tree:** Dirty — 49 modified files (across `backend/app/`, `frontend/src/`, `docs/`, `docker-compose.yml`, `.env.example`) and untracked files including 5 Alembic migrations (`a83f9c2e1b04` through `e7a2b4d8f901`), `backend/app/utils/csv_safety.py`, `backend/app/integrations/notifications/webpush.py`, stage integration tests, Playwright E2E specs, and stage verification docs.
- **Key Directories:**
  - `backend/app/api/v1/` — 10 FastAPI route modules (`auth`, `stores`, `qr`, `transactions`, `providers`, `reconciliation`, `notifications`, `analytics`, `reports`, `audit`).
  - `backend/app/models/` — SQLAlchemy ORM models (`auth`, `store`, `transaction`, `reconciliation`, `notification`, `provider`, `qr_report_audit`).
  - `backend/app/services/` — Business logic (`auth_service`, `store_service`, `transaction_service`, `reconciliation_service`, `notification_service`, `audit_service`).
  - `backend/app/analytics/engine.py` — KPI & time-series aggregation engine.
  - `backend/app/integrations/` — `bank_statements/csv_parser.py`, `payments/bank_api.py`, `notifications/{sms,whatsapp,telegram,webpush}.py`.
  - `backend/app/qr/` — `upi.py` (NPCI URI builder/validator) and `renderer.py` (PNG, A4 poster, counter stand).
  - `backend/migrations/versions/` — 6 Alembic migration scripts.
  - `backend/tests/` — `unit/`, `integration/`, `security/`.
  - `frontend/src/` — `app/`, `components/`, `features/`, `hooks/`, `services/`, `types/`, `utils/`.
  - `frontend/e2e/` — 5 Playwright E2E test suites.
  - `infrastructure/docker/` — `backend.Dockerfile`, `frontend.Dockerfile`, `nginx.conf`.
  - `backups/` — 4 database dump/SQL backups (`paytrack_pre_stage2_2.sql` .. `paytrack_pre_stage6_20261210.dump`).
  - `docs/` — 31 existing architecture, QA, security, and stage reports.

---

## 4. Backend Audit

- **FastAPI Application (`backend/app/main.py`):**
  - `lifespan` initializes logging, runs `Base.metadata.create_all` when `DATABASE_URL` starts with `sqlite`, and seeds the owner user via `ensure_owner_role_and_user()`.
  - HTTP middleware enforces request `Content-Length` bounds (`max_upload_bytes + 1 MiB`), per-IP in-memory rate limiting (`rate_limit_per_minute = 120`), and security headers (`X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `Cache-Control: no-store`).
  - Health endpoint: `GET /api/v1/health` returns `{"status": "ok", "service": "paytrack-backend"}`.
- **API Routes & Schemas:**
  - `auth.py`: `/login`, `/refresh`, `/me`, `/logout`, `/revoke-all`, `/change-password`.
  - `stores.py`: `/stores/current` (GET/POST/PATCH), `/stores/current/logo` (POST), `/stores/current/accounts` (GET/POST/PATCH).
  - `qr.py`: `/qr/configs` (GET), `/qr/generate` (POST), `/qr/{config_id}/download` (GET).
  - `transactions.py`: `/transactions` (GET/POST), `/transactions/demo/seed` (POST), `/transactions/export/csv` (GET), `/transactions/{id}` (GET), `/transactions/{id}/audit` (GET), `/transactions/{id}/status` (PATCH).
  - `reconciliation.py`: `/reconciliation/batches` (GET), `/reconciliation/preview-headers` (POST), `/reconciliation/preview` (POST), `/reconciliation/import` (POST), `/reconciliation/batches/{id}/records` (GET), `/reconciliation/batches/{id}/records/{record_id}/review` (POST).
  - `analytics.py`: `/analytics/overview` (GET with `preset` in `today|yesterday|7d|30d|90d|custom`, `include_demo`).
  - `reports.py`: `/reports` (GET), `/reports/generate` (POST CSV/PDF/JSON).
  - `providers.py`, `notifications.py`, `audit.py`: Provider config + HMAC webhook ingestion, notification preferences/recipients/outbox/push, audit log listing.
- **CSV Import & Reconciliation (`backend/app/integrations/bank_statements/csv_parser.py`, `backend/app/services/reconciliation_service.py`):**
  - Supports `.csv` up to `max_upload_size_mb` (10 MB), encoding fallback (`utf-8-sig`, `utf-8`, `cp1252`, `latin-1`), delimiter sniffing (`,`, `;`, `\t`, `|`), date format disambiguation (`auto_dmy`, `dmy`, `mdy`, `ymd`), opening/closing balance consistency checks, and UTR regex extraction.
  - Duplicate detection: SHA-256 `file_hash` per store prevents re-importing identical CSVs; per-row UTR checks catch in-file duplicates and prior-batch/already-reconciled UTRs.
  - Matching: Exact UTR + amount (`matched`, confidence 100), UTR + mismatched amount or wrong receiving account (`suggested_match`), and amount + time-window (`reconciliation_window_hours = 24`) fallback (`suggested_match` or `ambiguous`).
  - **Gap for MicroBiz:** Debit rows classified as `outgoing` are marked `ignored` (`"Outgoing bank debit — excluded from incoming customer sales"`). There is no expense/supplier-payment creation from debits.
- **Celery & Redis (`backend/app/workers/celery_app.py`):**
  - Configured for notification dispatch and 60s recovery sweeps; no analytics, reconciliation, or scheduled summary-generation tasks exist yet.
- **Validation & Error Handling:**
  - `TransactionCreate` & `create_transaction` (`backend/app/services/transaction_service.py`) enforce `amount >= 0`, `Decimal` quantization, idempotency keys, UTR uniqueness per `(store_id, external_utr, is_demo)`, and state-machine transitions (`ALLOWED_STATUS_TRANSITIONS`).
  - CSV exports use `sanitize_csv_cell` (`backend/app/utils/csv_safety.py`) to neutralize CWE-1236 formula injection.

---

## 5. Frontend Audit

- **Structure (`frontend/src/`):**
  - `app/App.tsx`: `QueryClientProvider` -> `ToastProvider` -> `AuthProvider` -> `BrowserRouter` with `ProtectedRoute` wrapping `AppLayout`.
  - `components/layout/AppLayout.tsx`: Responsive sidebar + mobile drawer + sticky topbar with dark mode toggle and demo-mode indicator.
  - `services/api.ts`: Fetch wrapper using `VITE_API_BASE_URL || "/api/v1"`, automatic 401 refresh retry (`tryRefresh()`), and `apiDownloadBlob` for CSV/PDF/PNG downloads.
- **Pages & Workflows:**
  - `DashboardPage.tsx`: Displays confirmed/settled revenue KPIs, 30d/7d/today/yesterday/custom selector, daily revenue area chart (Recharts), recent transactions, reconciliation batch summary, and gateway status.
  - `TransactionsPage.tsx` & `TransactionDetailPage.tsx`: Search/filter/paginate transactions, export CSV, seed demo data, and record **pending** manual UPI transactions (`status: "pending"`, `evidence_source: "manual_reconciliation"`). No UI for cash sales or expenses.
  - `QRStudioPage.tsx`: Lists receiving accounts, supports **inline receiving account editing** (Zod-validated), generates static or fixed-amount UPI QRs, validates URI against receiving account, and downloads PNG / A4 poster / counter stand.
  - `ReconciliationPage.tsx`: Multi-step CSV preview (header detection, column mapping, date format selection, balance discrepancy alert), import, and row-by-row review UI.
  - `AnalyticsPage.tsx`, `NotificationsPage.tsx`, `ReportsPage.tsx`, `StoreProfilePage.tsx`, `IntegrationsPage.tsx`, `SecurityAuditPage.tsx`: Complete UI coverage for existing PayTrack features.
- **Usability & Gaps:**
  - Clean, responsive Tailwind UI with loading skeletons and empty states.
  - **Gap for MicroBiz:** Branding is still PayTrack (`Direct UPI Ledger`), and there are no navigation routes, forms, or views for Cash Sales, Expenses, Supplier Payments, or Explainable Business Insights.

---

## 6. Database and Data Model Audit

- **Models (`backend/app/models/`):**
  - `Role`, `User`, `UserSession` (`auth.py`): RBAC roles, lockout fields (`failed_login_attempts`, `locked_until`), JWT `jti` revocation tracking.
  - `Store`, `ReceivingAccount` (`store.py`): Store profile (timezone, currency, `demo_mode_enabled`, `logo_path`) and receiving UPI/bank accounts (`upi_id`, `account_holder_name`, `is_verified`, `is_primary`).
  - `Transaction`, `TransactionEvidence` (`transaction.py`): `Numeric(14, 2)` amount, `status` (`pending|detected|confirmed|settled|failed|reversed|refunded`), `payment_type` (`customer_payment|other_incoming|refund|reversal|unknown_credit`), `evidence_source`, `reconciliation_status`, `is_demo`, unique `(store_id, external_utr, is_demo)` and `(store_id, idempotency_key)`.
  - `ReconciliationBatch`, `ReconciliationRecord` (`reconciliation.py`): Batch file-hash uniqueness `(store_id, file_hash)`, parsed rows with `direction` (`credit|debit`), `classification`, `match_status`, `confidence_score`, `candidate_transaction_ids`.
  - `NotificationRecipient`, `NotificationPreference`, `PushSubscription`, `NotificationOutboxEvent`, `NotificationJob` (`notification.py`).
  - `PaymentProvider`, `ProviderCredential` (`provider.py`): Fernet-encrypted secrets.
  - `QRConfiguration`, `Report`, `AuditLog` (`qr_report_audit.py`).
- **Migrations (`backend/migrations/versions/`):**
  - 6 Alembic revisions (`925a55abc619` initial schema through `e7a2b4d8f901` Stage 6 outbox/push).
- **Missing Entities for MicroBiz:**
  - No `payment_method` / `channel` distinction for `cash` vs `upi` vs `bank_transfer` on sales.
  - No `expenses` or `ledger_entries` (inflow/outflow) table, no `categories` (e.g., inventory/stock, rent, electricity, staff, transport), and no `suppliers` / `parties` table.

---

## 7. Financial Workflow Capability Matrix

| Capability | Classification | Evidence & Notes |
|---|---|---|
| **A. Sales recording** | **Partially implemented** | UPI sales are recorded via `POST /api/v1/transactions` (`backend/app/api/v1/transactions.py`) and `TransactionsPage.tsx` with `payment_type="customer_payment"`, strict `Decimal` amounts, and status/evidence rules. However, **only UPI/bank-transfer inflows** are modeled; there is no POS/quick-sale or cash-sale recording. |
| **B. Cash transaction recording** | **Not implemented** | `Transaction` (`backend/app/models/transaction.py`) has no `cash` payment channel/method, and live `confirmed`/`settled` status requires an `external_utr` or bank/webhook/CSV proof (`backend/app/services/transaction_service.py#L95-L100`). No cash drawer or cash-in/cash-out workflow exists. |
| **C. Expense recording** | **Not implemented** | `Transaction` models incoming payments (`customer_payment`, `other_incoming`, `refund`, `reversal`, `unknown_credit`) with `amount >= 0`. Outgoing debits in CSV imports are classified as `outgoing` and marked `ignored` (`backend/app/services/reconciliation_service.py#L212-L216`). No expense categories, supplier payments, or expense UI exist. |
| **D. Imported payment transaction records** | **Implemented and verified** *(code-verified; runtime tests blocked here)* | `CSVStatementParser` (`csv_parser.py`) and `import_and_reconcile_csv` (`reconciliation_service.py`) parse bank CSVs, validate balances, persist `ReconciliationBatch` + `ReconciliationRecord`, and allow creating/confirming transactions during row review (`review_reconciliation_record`). |
| **E. Transaction reconciliation** | **Implemented and verified** *(code-verified; runtime tests blocked here)* | Exact UTR+amount matching, UTR-only mismatch flagging, 24h time-window + amount candidate matching, ambiguous match surfacing, and manual review workflow in `reconciliation_service.py` and `ReconciliationPage.tsx`. |
| **F. Duplicate and unmatched transaction detection** | **Partially implemented** | **Implemented for UPI/CSV:** `uq_store_external_utr_demo`, `uq_store_idempotency_key`, `uq_store_statement_file_hash`, in-file/prior-batch UTR duplicate detection, and `unmatched`/`ambiguous` status tracking (`engine.py#L274-L289`). **Not implemented** for cash/expense entries or fuzzy non-UTR duplicate detection across manual records. |
| **G. Daily and monthly financial summaries** | **Partially implemented** | `compute_analytics_overview` (`backend/app/analytics/engine.py`) computes IST-aligned today/yesterday/week/month confirmed UPI revenue, `daily_series`, `weekly_series`, and `monthly_series`, plus CSV/PDF/JSON reports (`reports/generator.py`). **Missing:** Net cashflow (income minus expenses), cash vs UPI breakdown, and supplier/expense summaries. |
| **H. Business-level financial insights** | **Not implemented** | `AnalyticsOverviewOut` returns numeric KPIs, period growth %, and chart series, but **no explainable business insights** (e.g., plain-language cashflow narratives, expense spikes, margin trends, or actionable recommendations). |

---

## 8. Security Findings

1. **[HIGH] Ephemeral `ENCRYPTION_KEY` fallback can silently orphan encrypted credentials** (`backend/app/core/config.py#L97-L103`):
   - `ensure_encryption_key` generates a fresh random `Fernet.generate_key()` at startup if `ENCRYPTION_KEY` is empty or starts with `"change-me"`. On container/process restart without a persistent key, all `ProviderCredential.encrypted_value` rows in the database become permanently undecryptable (`decrypt_secret` raises `ValueError`).
2. **[HIGH] Hardcoded fallback `SECRET_KEY` and default seeded credentials** (`backend/app/core/config.py#L26-L29`, `#L57-L59`, `docker-compose.yml#L10`):
   - `SECRET_KEY` defaults to `"dev-only-insecure-secret-key-change-in-production-64chars"` and `seed_owner_password` defaults to `"ChangeMe!PayTrack2026"` with no startup guard failing fast when `APP_ENV=production`.
3. **[MEDIUM] JWT `access` tokens stored in `localStorage` + `get_current_user` revocation check gap** (`frontend/src/services/api.ts#L3-L18`, `backend/app/api/deps.py#L43-L55`):
   - Storing access and refresh tokens in `localStorage` exposes them to any XSS payload.
   - In `deps.py#L43-L45`, `if session and session.revoked_at is not None:` only rejects a token if a `UserSession` row exists *and* is revoked; if a `UserSession` row is missing, the valid JWT still authenticates. Additionally, `uuid.UUID(sub)` at line 51 is unguarded and would raise an unhandled `ValueError` (HTTP 500) if `sub` were non-UUID.
4. **[MEDIUM] In-memory per-process rate limiting** (`backend/app/main.py#L69-L104`):
   - `rate_buckets` is a process-local `dict`, which resets on restart and is not shared across multiple Uvicorn workers or behind Nginx without `X-Forwarded-For` handling (`request.client.host` sees the Nginx proxy IP inside Docker unless `proxy_headers` is enabled).
5. **[LOW / Positive Controls Observed]:**
   - **Tenant isolation:** `get_owner_store` scopes queries by `Store.owner_id == current_user.id` and `store_id == store.id` across `transactions`, `reconciliation`, `qr`, `analytics`, `reports`, and `stores`.
   - **SQL injection:** Queries use SQLAlchemy 2.0 parameterized `select(...)` statements.
   - **CSV upload & export security:** Extension `.csv` check, 10 MB size cap, `max_csv_rows = 5000`, UTF-8/CP1252/Latin-1 decoding, and `sanitize_csv_cell` (`csv_safety.py`) for CWE-1236 formula injection on exports.
   - **Logo upload:** `save_store_logo` (`store_service.py#L270-L290`) validates `.png/.jpg/.jpeg`, 2 MB cap, and `PIL.Image.verify()`, writing to `uploads/logos/{store.id}{ext}` (safe UUID filename).
   - **Docker hardening:** `backend.Dockerfile` runs as non-root user `paytrack` (UID 10001); Postgres/Redis are not exposed on host ports; backend binds `127.0.0.1:8002:8000`.

---

## 9. Testing Results

| Check | Command | Outcome | Details |
|---|---|---|---|
| **Frontend TypeScript** | `cd PayTrack/frontend; npx tsc --noEmit` | **Passed (exit 0)** | No TypeScript compilation errors. |
| **Backend Pytest** | `cd PayTrack/backend; python -m pytest -q` | **Not executable in host env** | `pytest.exe` blocked by Windows Application Control policy; `python -m pytest` failed during `conftest.py` collection with `ModuleNotFoundError: No module named 'sqlalchemy'` (host Python 3.12 lacks project venv packages). |
| **Alembic Migrations** | `cd PayTrack/backend; python -m alembic heads` | **Not executable in host env** | `No module named alembic` in host Python 3.12. Inspected 6 migration files in `backend/migrations/versions/` statically. |
| **Docker Compose Health** | `docker compose -f PayTrack/docker-compose.yml ps` | **Not running** | Docker Desktop Linux engine pipe (`//./pipe/dockerDesktopLinuxEngine`) not available; daemon is stopped. |
| **Playwright E2E** | `npm run test:e2e` | **Not run** | Requires running backend/frontend stack. 5 spec files present in `frontend/e2e/`. |

---

## 10. Existing Functionality to Preserve

1. **Google Pay / UPI QR Studio & Receiving Accounts (`qr/upi.py`, `qr/renderer.py`, `QRStudioPage.tsx`, `stores.py`):**
   - Preserve exact receiving account management, inline account editing, NPCI `upi://pay` URI builder/validator, and PNG / A4 poster / counter-stand rendering. Do **not** replace the QR or receiving account with a payment gateway or TMB integration.
2. **Honest Payment Verification & Evidence Model (`transaction_service.py`, `models/transaction.py`):**
   - Preserve the rule that QR intent links and unverified manual entries cannot mark a UPI payment `confirmed`/`settled` without `external_utr` or bank/CSV evidence. Never claim direct Google Pay, PhonePe, or bank API access.
3. **CSV Bank Statement Reconciliation (`csv_parser.py`, `reconciliation_service.py`, `ReconciliationPage.tsx`):**
   - Preserve header detection, column mapping, date disambiguation, balance consistency validation, SHA-256 file deduplication, and row review workflow.
4. **Demo Mode Isolation & Audit Trail (`Transaction.is_demo`, `AuditLog`, `TransactionEvidence`):**
   - Preserve `is_demo` separation so synthetic data never contaminates live financial metrics or triggers real notifications.
5. **Notification Outbox & Recovery (`notification_service.py`, `celery_app.py`):**
   - Preserve transactional outbox + Celery recovery sweeps and secret redaction/encryption.

---

## 11. Missing MicroBiz Capabilities

1. **Unified Financial Ledger (Inflows + Outflows):** Support for **cash sales**, **operating expenses** (rent, utilities, inventory/stock, staff), and **supplier payments**, alongside existing UPI collections.
2. **Cash Transaction & Daily Cashbook Workflow:** Quick cash-in / cash-out entry, cash-specific validation rules (distinct from bank-verified UPI confirmation), and daily cash reconciliation.
3. **Debit / Outgoing CSV Classification to Expenses:** Converting bank-statement `debit` rows (currently `ignored` when `outgoing`) into reviewable expense or supplier-payment records.
4. **Cross-Channel Duplicate & Anomaly Detection:** Detecting potential duplicate entries across manual cash/expense records and imported bank statements (e.g., same amount + date + description/party).
5. **Unified Daily, Weekly & Monthly P&L / Cashflow Summaries:** Revenue (UPI + Cash) minus Expenses = Net Cashflow, category breakdowns, and payment-method split.
6. **Explainable Business Insights Engine:** Deterministic, auditable Python analytics generating plain-language insights (e.g., week-over-week revenue/expense drivers, top expense categories, unreconciled cash/UPI gaps, peak business hours/days) with supporting numbers.
7. **MicroBiz UX & Onboarding:** Evolution of navigation, dashboard, and terminology from "PayTrack Direct UPI Ledger" to MicroBiz while keeping QR Studio and UPI Reconciliation intact.

---

## 12. Technical Debt and Architectural Concerns

1. **Dirty Git Working Tree:** 49 modified files and 33+ untracked files are uncommitted on `master`. This should be reviewed/committed cleanly before Stage 1 feature work.
2. **In-Memory Analytics Aggregation (`backend/app/analytics/engine.py#L93`):** `compute_analytics_overview` loads *all* non-deleted transactions for a store into Python memory (`db.scalars(stmt).all()`) and loops in Python. This will degrade as transaction volume grows across months/years.
3. **SQLite vs PostgreSQL Divergence:** Local dev falls back to SQLite (`create_all` in `main.py#L37-L38`), while production uses PostgreSQL + Alembic. Future migrations must be tested against PostgreSQL.
4. **Single-Owner Assumption (`get_owner_store`):** Current dependencies assume 1 owner = 1 store (`deps.py#L76-L86`). Multi-staff/cashier roles will require store-membership resolution rather than `Store.owner_id == current_user.id`.
5. **Production Config Guardrails:** Missing startup validation in `config.py` to reject default `SECRET_KEY`, empty `ENCRYPTION_KEY`, and default `SEED_OWNER_PASSWORD` when `app_env == "production"`.

---

## 13. Recommended Implementation Sequence

- **Pre-Stage 1 (Housekeeping):** Review and commit or stash the existing PayTrack dirty working tree; verify Docker Compose + `pytest` + `alembic upgrade head` in a clean container/venv baseline.
- **Stage 1 – Unified Financial Record Model & Cash/Expense Ledger:** Extend the data model (e.g., `payment_channel` / `direction` / `category` / `party` or dedicated `Expense` / `LedgerEntry` schema with Alembic migration) while keeping `Transaction` UPI invariants intact; add backend APIs and frontend recording workflows for Cash Sales and Expenses.
- **Stage 2 – Enhanced CSV Reconciliation (Credits + Outgoing Debits):** Allow bank-statement `debit` rows to be categorized and linked/imported as Expenses or Supplier Payments, plus cross-channel duplicate/unmatched detection.
- **Stage 3 – Daily/Weekly/Monthly Cashflow & P&L Summaries:** Upgrade `analytics/engine.py` (with SQL-level aggregations where appropriate) to compute Total Income (UPI + Cash), Total Expenses, Net Cashflow, and category breakdowns.
- **Stage 4 – Explainable Business Insights & MicroBiz Dashboard:** Build the deterministic Python insights engine (with clear evidence/math behind each insight) and surface MicroBiz executive summaries in the UI.
- **Stage 5 – Security Hardening & E2E Verification:** Enforce production secret checks (`SECRET_KEY`, `ENCRYPTION_KEY`), fix `UserSession` lookup & `uuid.UUID(sub)` handling, and run full backend + Playwright E2E verification.

---

## 14. Risks and Dependencies

- **Financial Integrity Risk:** Mixing unverified/pending UPI intents with confirmed cash sales or confirmed bank credits could corrupt revenue metrics. Strict separation of `verification_status` and `payment_channel` is mandatory.
- **Schema Migration Risk:** `PayTrack` has existing `backups/` and 6 Alembic migrations; all Stage 1+ schema changes must be additive, reversible Alembic migrations tested against PostgreSQL.
- **Environment Dependency:** Full test and migration verification depends on starting Docker Desktop (PostgreSQL + Redis + Celery + Nginx) or provisioning a Python 3.12 virtual environment with `backend/requirements.txt`.
- **Scope Creep Risk:** Avoid adding live bank APIs, payment gateway replacements, or TMB integration; keep CSV-first reconciliation and existing Google Pay QR workflows intact.

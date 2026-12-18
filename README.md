# MicroBiz — Financial Intelligence for Small Businesses

*Turning everyday business transactions into actionable financial insights.*

MicroBiz (evolved from the PayTrack UPI payment-management foundation) is a financial intelligence platform for small grocery shops, neighborhood retailers, and micro-enterprises. It unifies cash sales, digital UPI collections, expenses, CSV bank statement reconciliation, daily cash closings, and supplier payables into a single store-isolated workspace.

## Core Principles

- **Zero Custody / Non-Intermediary:** MicroBiz is **not** a payment aggregator, wallet, or payment gateway. It never holds customer funds or initiates bank transfers.
- **CSV-Only Bank Statement Ingestion:** No direct Google Pay, PhonePe, or live bank API integration is assumed or claimed. Bank statement reconciliation uses uploaded CSV statements with explicit owner review.
- **Financial Correctness First:** All monetary values use fixed-precision `Decimal` (`Numeric(14, 2)`), `Asia/Kolkata` (IST) calendar boundaries, and idempotency/unique constraints. Pending/detected records **never** count toward confirmed revenue; supplier bills create payables until paid; **Net Cash Movement** (`Recorded Income - Recorded Expenses`) is never labeled accounting profit.
- **Deterministic Insights:** Business insights are calculated deterministically from verified/recorded ledger and reconciliation data.

## Implemented Features (Through Stage 5.1.1)

- **Authentication, RBAC & Store Isolation:** `bcrypt` password hashing, short-lived JWT access + refresh tokens with `jti` session revocation, login lockout, and strict per-store isolation.
- **QR Studio & Receiving Account Management:** Static and fixed-amount UPI QR generation with receiving account verification.
- **Stage 1 — Unified Financial Ledger:** Cash and digital income/expense tracking, filtering, pagination, and auditable reversals.
- **Stage 2 — CSV Bank Statement Reconciliation & Ledger Linking:** Delimiter/BOM-tolerant CSV import, deterministic UTR/amount/date-window matching, duplicate/ambiguous protection, and explicit owner classification into the ledger.
- **Stage 3 — Financial Intelligence Dashboard:** Period comparisons (`Asia/Kolkata`), daily/weekly/monthly trends, payment-method and expense-category breakdowns, reconciliation status, and deterministic insights.
- **Stage 4–4.5 — Cash & Expense Management:** Reusable store-scoped expense categories (`can_delete` audit protection), daily cash closing (`Expected Closing Cash` & `Cash Variance`), supplier directory, supplier bills/payables, partial/full payments with idempotency replay (`409` on conflicting payloads), and payment reversals.
- **Stage 5.1–5.1.1 — Deployment Preparation:** Production fail-fast secret validation, Render `$PORT` support, Netlify SPA fallback (`_redirects` & `netlify.toml`), FCM HTTP v1 server-side push adapter, optional Celery (`CELERY_ENABLED=false`), and store-owner persisted WebSocket messaging (`POST /api/v1/ws/tickets` single-use ticket auth).

## Architecture

- **Frontend:** React 18 + TypeScript + Vite (`frontend/dist`)
- **Backend:** Python 3.12 + FastAPI + Uvicorn
- **Database:** PostgreSQL 16 + SQLAlchemy 2.0 + Alembic (`i4d5e6f7a8b9` head)
- **Background Workers (Optional / Local Docker):** Celery + Redis (for async SMS/WhatsApp/Push dispatch and 60s retries)

## Local Quick Start (Docker Compose)

PayTrack/MicroBiz uses isolated host port `3001` (Nginx serves the frontend and reverse-proxies `/api/v1` to the internal FastAPI backend) and isolated Docker volumes (`paytrack_postgres_data`, `paytrack_backend_uploads`):

```powershell
cp .env.example .env
# Edit .env with unique SECRET_KEY, ENCRYPTION_KEY, POSTGRES_PASSWORD, and SEED_OWNER_PASSWORD
docker compose up -d --build
```

- Frontend (via Nginx + `/api/v1` proxy): `http://localhost:3001`
- OpenAPI / Swagger (when `APP_ENV=development`): `http://localhost:3001/api/v1/docs`

## $0 Public Deployment Architecture (Preparation Only — Not Yet Deployed)

MicroBiz is prepared for a strict ₹0 / $0 public prototype deployment using:
- **Frontend:** Netlify Free (`netlify.toml` + `frontend/public/_redirects` SPA fallback, `VITE_API_BASE_URL`)
- **Backend:** Render Free Python Web Service (`render.yaml`, `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`, health check `/api/v1/health`)
- **Database:** Supabase Free PostgreSQL (Supavisor IPv4 pooler + `sslmode=require`, fresh synthetic demo database only)
- **Push & Messaging:** Firebase Cloud Messaging (HTTP v1, optional) and FastAPI WebSockets (single-use ticket auth)

### Required Production Environment Variables (Names Only)
- **Backend (Render):** `APP_ENV=production`, `DEMO_MODE_ENABLED=false`, `CELERY_ENABLED=false`, `TIMEZONE=Asia/Kolkata`, `DATABASE_URL`, `SECRET_KEY`, `ENCRYPTION_KEY`, `CORS_ORIGINS`, `SEED_OWNER_EMAIL`, `SEED_OWNER_PASSWORD`, and optionally `FCM_ENABLED`, `FCM_PROJECT_ID`, `FCM_SERVICE_ACCOUNT_JSON`, `FCM_VAPID_PUBLIC_KEY`.
- **Frontend (Netlify):** `VITE_API_BASE_URL`.

## Explicit Deployment & Prototype Limitations

- **No Celery Background Worker on $0 Tier:** Render Free does not include free background workers; with `CELERY_ENABLED=false`, outbound async notifications remain safely `queued` in PostgreSQL without auto-dispatch.
- **WhatsApp & SMS Disabled by Default:** Meta WhatsApp Cloud API and Indian DLT SMS gateways require paid/approved external credentials and are labeled `unavailable` unless configured.
- **No Customer-to-Owner Chat:** MicroBiz currently models store `owner`/`staff` users only (no `Customer` identity/authentication model), so website messaging is restricted to authenticated store owners.
- **Render Free Cold Starts & Ephemeral Disk:** Free Render web services sleep after 15 minutes of inactivity (~60s cold start), and local file uploads (`uploads/logos`) do not persist across container restarts/redeploys.
- **Supabase Free Inactivity Pause:** Free Supabase projects pause after 7 consecutive days of zero database queries.
- **Deployment Status:** Stage 5.1/5.2 prepares configuration and documentation only; public cloud deployment has **not** been executed yet.

## Documentation Index

- [Architecture](docs/ARCHITECTURE.md)
- [Database Schema](docs/DATABASE_SCHEMA.md)
- [CSV-First Statement Reconciliation Guide](docs/CSV_STATEMENT_RECONCILIATION.md)
- [Payment Integration & Receiving Account Onboarding](docs/PAYMENT_INTEGRATION.md)
- [QR Generation](docs/QR_GENERATION.md)
- [Notifications (SMS & WhatsApp)](docs/NOTIFICATIONS.md)
- [Analytics Methodology](docs/ANALYTICS_METHODOLOGY.md)
- [Security](docs/SECURITY.md)
- [Local Setup](docs/LOCAL_SETUP.md)
- [Deployment](docs/DEPLOYMENT.md)
- [Testing](docs/TESTING.md)
- [Stage 5.0 $0 Hosting Readiness](docs/MICROBIZ_STAGE_5_0_FREE_TIER_READINESS.md)
- [Stage 5.1 Deployment Preparation](docs/MICROBIZ_STAGE_5_1_DEPLOYMENT_PREPARATION.md)
- [Stage 5.1.1 Security Regression Report](docs/MICROBIZ_STAGE_5_1_1_SECURITY_REGRESSION_REPORT.md)
- [Stage 5.2 GitHub Publication Audit](docs/MICROBIZ_STAGE_5_2_GITHUB_PUBLICATION_AUDIT.md)
- [Known Limitations](docs/KNOWN_LIMITATIONS.md)

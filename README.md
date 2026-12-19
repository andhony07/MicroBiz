# MicroBiz — Financial Intelligence for Small Businesses

**Turning everyday business transactions into actionable financial insights.**

MicroBiz is a financial management and intelligence platform designed for small grocery shops, neighborhood retailers, and micro-enterprises.

It brings cash transactions, UPI collections, expenses, supplier payables, and CSV-based bank statement reconciliation into one unified workspace — helping business owners understand their financial position through accurate records and explainable insights.

**Built with React, TypeScript, FastAPI, PostgreSQL, and Python.**

> **Project preview:** [https://microbiz-ly9e.netlify.app](https://microbiz-ly9e.netlify.app)  
> The frontend is publicly hosted. Backend connectivity and owner sign-in are still being verified; this preview should not be treated as production-ready.

---

## Overview

Small businesses often manage their finances across multiple sources: cash registers, UPI applications, bank statements, notebooks, and spreadsheets.

MicroBiz addresses this fragmentation by providing a centralized financial workspace with:

- Unified income and expense tracking.
- Digital payment reconciliation through CSV statements.
- Daily cash closing and variance tracking.
- Supplier management and payable tracking.
- Financial dashboards and performance trends.
- Deterministic, data-grounded business insights.
- Store-scoped authentication and access control.

The objective is simple: make business financial information easier to record, reconcile, understand, and act upon.

## Core Features

### 1. Unified Financial Ledger

- Record cash and digital income and expenses.
- Filter and paginate financial transactions.
- Maintain auditable transaction reversals.
- Distinguish pending, recorded, matched, and verified records.

### 2. CSV-Based Payment Reconciliation

- Import bank statements through CSV files.
- Handle different delimiters and UTF-8 BOM.
- Match transactions using UTR, amount, and date-window rules.
- Detect duplicate and ambiguous matches.
- Require explicit owner review before ledger classification.

### 3. Financial Intelligence Dashboard

- Daily, weekly, and monthly financial summaries.
- Period-over-period comparisons.
- Income and expense trends.
- Payment-method breakdowns.
- Expense-category analysis.
- Reconciliation status and explainable insights.

### 4. Cash and Expense Management

- Daily cash closing.
- Expected closing cash and cash variance.
- Reusable expense categories.
- Store-scoped expense records.
- Auditable financial operations.

### 5. Supplier and Payable Management

- Supplier directory.
- Supplier bills and payable tracking.
- Partial and full supplier payments.
- Idempotent payment processing.
- Payment reversal support.

### 6. UPI QR Studio

- Static and fixed-amount UPI QR generation.
- Receiving-account management.
- QR configuration and account verification workflows.

### 7. Authentication and Security

- Password hashing using bcrypt.
- JWT-based access and refresh authentication.
- Session revocation using JWT identifiers (`jti`).
- Login lockout protection.
- Role-based access control.
- Store-level data isolation.
- Production configuration validation.

### 8. Notifications and Website Messaging

- Firebase Cloud Messaging HTTP v1 integration adapter.
- Optional notification processing through Celery.
- Persistent store-owner messaging.
- Single-use, short-lived WebSocket authentication tickets.
- Message persistence before acknowledgement.

Customer-to-owner messaging is not currently available because customer identity and authentication have not yet been implemented.

---

## Financial Integrity Principles

MicroBiz prioritizes financial correctness over superficial automation.

| Principle            | Implementation                                   |
| -------------------- | ------------------------------------------------ |
| Monetary precision   | Python `Decimal` and PostgreSQL `Numeric(14, 2)` |
| Business timezone    | `Asia/Kolkata`                                   |
| Payment verification | Explicit classification and reconciliation       |
| Duplicate protection | Idempotency and database constraints             |
| Financial reversals  | Auditable records                                |
| Supplier bills       | Create payables, not immediate cash expenses     |
| Cash closing         | Reconciliation values, not new ledger entries    |
| Financial reporting  | Recorded income minus recorded expenses          |

**Important:** Net Cash Movement is not accounting profit.

Imported bank statement rows are not automatically treated as confirmed payments. Financial insights are calculated from recorded and appropriately classified application data. AI-generated explanations, if introduced, must not replace deterministic financial calculations.

## Technology Stack

| Layer              | Technology                    |
| ------------------ | ----------------------------- |
| Frontend           | React 18, TypeScript, Vite    |
| Backend            | Python 3.12, FastAPI, Uvicorn |
| Database           | PostgreSQL 16                 |
| ORM                | SQLAlchemy 2.0                |
| Migrations         | Alembic                       |
| Background jobs    | Celery                        |
| Message broker     | Redis                         |
| Authentication     | JWT, bcrypt                   |
| Push notifications | Firebase Cloud Messaging      |
| Containerization   | Docker, Docker Compose        |
| Frontend server    | Nginx                         |

### Architecture

```text
                 MicroBiz
                    |
          +---------+---------+
          |                   |
       Frontend             Backend
     React + Vite          FastAPI
          |                   |
          |              SQLAlchemy
          |                   |
          +-------------------+
                              |
                         PostgreSQL
                              |
                       Alembic Migrations

                 Optional Services
                   /           \
                Redis         Celery
```

## Local Development

### Prerequisites

- Git
- Docker Desktop
- Docker Compose
- Node.js (for standalone frontend development)
- Python 3.12 (for standalone backend development)

### 1. Clone the repository

```bash
git clone https://github.com/andhony07/MicroBiz.git
cd MicroBiz
```

### 2. Configure environment variables

```powershell
Copy-Item .env.example .env
```

Generate unique secrets and configure the local database credentials in `.env`.

Never commit `.env` or real credentials.

### 3. Start the application

```bash
docker compose up -d --build
```

### 4. Access MicroBiz

| Service           | URL                               |
| ----------------- | --------------------------------- |
| Frontend          | http://localhost:3001             |
| Backend API       | http://localhost:3001/api/v1      |
| API documentation | http://localhost:3001/api/v1/docs |

The API documentation endpoint is available in development mode.

---

## Free-Tier Deployment Architecture

MicroBiz includes preparation for a public prototype deployment using free hosting tiers.

| Component          | Provider           | Purpose                       |
| ------------------ | ------------------ | ----------------------------- |
| Frontend           | Netlify Free       | React static hosting          |
| Backend            | Render Free        | FastAPI web service           |
| Database           | Supabase Free      | Hosted PostgreSQL             |
| Push notifications | Firebase           | Optional browser push         |
| Website messaging  | FastAPI WebSockets | Authenticated owner messaging |

**Deployment status: Public preview deployed; end-to-end production verification is still pending.**

- **Frontend:** Published on Netlify at [microbiz-ly9e.netlify.app](https://microbiz-ly9e.netlify.app).
- **Backend/API:** Deployment and routing require further verification. The current public preview has shown an owner sign-in API 404, so authentication should not be considered operational until that is resolved.
- **Production readiness:** Not claimed. Verify API health, authentication, database connectivity, and critical workflows before using real business data.

The application source code is published on GitHub. Public cloud deployment and production verification are separate remaining steps.

### Deployment Configuration

- `render.yaml` — Render backend configuration.
- `netlify.toml` — Netlify frontend configuration.
- `frontend/public/_redirects` — SPA fallback routing.
- `.env.example` — Environment variable reference.

### Backend Environment Variables

The production backend requires appropriately configured values for:

```text
APP_ENV
DEMO_MODE_ENABLED
CELERY_ENABLED
TIMEZONE
DATABASE_URL
SECRET_KEY
ENCRYPTION_KEY
CORS_ORIGINS
SEED_OWNER_EMAIL
SEED_OWNER_PASSWORD
```

Optional notification configuration:

```text
FCM_ENABLED
FCM_PROJECT_ID
FCM_SERVICE_ACCOUNT_JSON
FCM_VAPID_PUBLIC_KEY
VAPID_SUBJECT
```

Use provider-generated credentials and configure them through the hosting provider's secret/environment-variable settings. Never publish secrets in GitHub.

### Frontend Environment Variable

```text
VITE_API_BASE_URL
```

This must point to the deployed FastAPI API base URL.

---

## Known Limitations

MicroBiz is being developed as a cost-conscious prototype. The following limitations are intentional and should be understood before deployment.

**Payment integrations**

- No direct Google Pay, PhonePe, or bank API integration.
- No payment gateway or payment aggregation.
- Bank statement ingestion is CSV-based and requires owner review.

**Background processing**

- The strict $0 hosting configuration does not include a Render background worker.
- Celery is disabled using `CELERY_ENABLED=false`.
- Asynchronous notification jobs may remain queued without a worker.

**Messaging**

- Customer-to-owner messaging is unavailable.
- Website messaging is restricted to authenticated store owners.
- WhatsApp and SMS delivery are disabled unless supported external credentials are configured.

**Hosting**

- Render Free services may sleep after inactivity and experience cold starts.
- Render's local filesystem is ephemeral; uploaded files are not guaranteed to persist.
- Supabase Free projects have inactivity-related pause limitations.
- Free-tier limits and provider policies can change.

**Deployment**

- Public cloud deployment has not yet been completed or verified.
- Production readiness must be established through deployment and end-to-end testing.

---

## Project Documentation

Additional technical documentation is available in the `docs/` directory.

| Document                                                     | Description                              |
| ------------------------------------------------------------ | ---------------------------------------- |
| [Architecture](docs/ARCHITECTURE.md)                         | Application architecture                 |
| [Database Schema](docs/DATABASE_SCHEMA.md)                   | Database structure                       |
| [Reconciliation Guide](docs/CSV_STATEMENT_RECONCILIATION.md) | CSV reconciliation                       |
| [Payment Integration](docs/PAYMENT_INTEGRATION.md)           | Receiving accounts and payment workflows |
| [QR Generation](docs/QR_GENERATION.md)                       | UPI QR implementation                    |
| [Notifications](docs/NOTIFICATIONS.md)                       | Notification architecture                |
| [Analytics Methodology](docs/ANALYTICS_METHODOLOGY.md)       | Financial calculation methodology        |
| [Security](docs/SECURITY.md)                                 | Security practices                       |
| [Local Setup](docs/LOCAL_SETUP.md)                           | Development setup                        |
| [Deployment](docs/DEPLOYMENT.md)                             | Deployment instructions                  |
| [Testing](docs/TESTING.md)                                   | Testing guidance                         |
| [Known Limitations](docs/KNOWN_LIMITATIONS.md)               | Current limitations                      |

Additional implementation and readiness reports are also available in `docs/`.

---

## Development Status

| Stage             | Scope                             | Status           |
| ----------------- | --------------------------------- | ---------------- |
| Stage 1           | Unified financial ledger          | Completed        |
| Stage 2           | CSV reconciliation                | Completed        |
| Stage 3           | Financial intelligence            | Completed        |
| Stage 4           | Cash and expense management       | Completed        |
| Stage 4.5         | Controlled local deployment       | Completed        |
| Stage 5.0         | Free hosting readiness            | Completed        |
| Stage 5.1         | Cloud deployment preparation      | Completed        |
| Stage 5.1.1       | Security and regression hardening | Conditional Pass |
| Stage 5.2         | GitHub publication                | Completed        |
| Stage 5.2.1–5.2.2 | Publication hardening and review  | Passed           |
| Stage 5.3         | Public cloud deployment           | Pending          |

## Repository

**GitHub:** https://github.com/andhony07/MicroBiz

## Project Vision

MicroBiz aims to make reliable financial intelligence accessible to small businesses without requiring expensive enterprise software or complicated financial workflows.

The long-term direction is to build a practical, secure, and explainable financial management platform that helps small business owners make better decisions using their own business data.

---

_MicroBiz — Built for small businesses. Designed around financial clarity._

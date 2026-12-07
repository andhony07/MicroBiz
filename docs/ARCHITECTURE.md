# PayTrack Architecture

## Modular Monolith Design

PayTrack uses a clean modular monolith architecture:

- **Backend (`backend/app/`):** FastAPI + Pydantic v2 + SQLAlchemy 2 + Alembic + Celery + Redis.
  - `api/v1/`: Versioned REST endpoints (`/api/v1/*`) with dependency-injected auth, RBAC, and DB sessions.
  - `core/`: Settings (`pydantic-settings`), `structlog` with automatic secret redaction, JWT/bcrypt/Fernet security, centralized exception handlers.
  - `models/` & `schemas/`: Normalized ORM models and strict Pydantic v2 contracts.
  - `services/`: Business logic for Auth, Store/Receiving Accounts, Transactions, Reconciliation, Notifications, and Audit Logging.
  - `integrations/`: Explicit abstract interfaces for `payments`, `bank_statements`, and `notifications`.
  - `qr/`, `analytics/`, `reports/`: Independent domain engines for UPI QR rendering, IST Decimal analytics, and CSV/PDF report generation.
  - `workers/`: Celery worker & beat scheduler for asynchronous notification delivery and exponential-backoff retries.
- **Frontend (`frontend/src/`):** React 18 + TypeScript + Vite + Tailwind CSS + Recharts + TanStack Query + React Hook Form + Zod.

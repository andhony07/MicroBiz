# PayTrack Independent Verification Matrix

**Audit Date:** 2026-12-07

| Component / Capability | Classification | Evidence / Command | Notes |
| :--- | :--- | :--- | :--- |
| **Database Schema & Alembic Migrations** | Verified Working | `alembic upgrade head` (18 tables) | PostgreSQL driver (`psycopg`) included; runtime tested on SQLite |
| **Auth, JWT, RBAC, Session Revocation** | Verified Working | `pytest` (`test_auth_and_security.py`, `test_tenant_isolation_and_uploads.py`) | Lockout, refresh rotation, logout, staff 403, cross-tenant isolation verified |
| **Store & Receiving Account Onboarding** | Verified Working | `pytest` + Playwright E2E | UPI VPA, IFSC, PIL logo verification, input validation (`422`) |
| **UPI QR Studio (Static & Fixed-Amount)** | Verified Working | `pytest` (`test_qr_and_upi.py`) + Playwright E2E | PNG, A4 Poster, Counter Stand exports; never fabricates VPA/MCC |
| **Transaction Ledger & Demo Isolation** | Verified Working | `pytest` (`test_transactions_and_reconciliation.py`) | Decimal precision, duplicate UTR/idempotency rejection, `is_demo` separation |
| **CSV Bank Statement Reconciliation** | Verified Working | `pytest` (`test_financial_edge_cases.py`, `test_transactions_and_reconciliation.py`) | Negative single-column debit detection, SHA-256 deduplication, 1-to-1 matching |
| **Financial Analytics & Reports (CSV/PDF)** | Verified Working | `pytest` (`test_analytics_and_decimal.py`, `test_notifications_and_reports.py`) | IST boundaries, pending/refund exclusion, ReportLab PDF & CSV |
| **Frontend 12 Pages & Responsive UI** | Verified Working | `npm run build` + Playwright E2E (desktop & mobile) | Zero TS errors; login, store profile, QR generation, pending txn, analytics verified |
| **Official Bank API & Webhooks** | Requires External Credentials | `pytest` (`test_webhook_signature_verification_and_idempotency`) | HMAC-SHA256 webhook ingestion verified locally; live bank polling needs credentials |
| **Indian DLT SMS & WhatsApp Cloud API** | Requires External Credentials | `pytest` (`test_notifications_and_reports.py`) | Formatting, opt-in, failure & retry tracking verified; live send needs gateway keys |
| **Android Companion & Telegram Adapters** | Placeholder (Future Extension) | Code inspection (`bank_api.py`, `telegram.py`) | Explicitly documented and returning `unconfigured` / `NotImplementedError` |
| **XLSX / PDF Statement Parsers** | Partially Implemented (Interface Only) | Code inspection (`bank_statements/base.py`) | `StatementParser` ABC ready; `CSVStatementParser` implemented |
| **Docker Compose Multi-Container Stack** | Blocked (Host Daemon Off) | `docker info` failed on Windows named pipe | Dockerfiles & `docker-compose.yml` authored; runtime container startup not yet verified |

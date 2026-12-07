# PayTrack Independent Engineering Audit Report

**Audit Date:** 2026-12-07
**Scope:** Independent code, database, API, frontend, integration, and deployment audit of commit `eed7625` and subsequent remediations.

---

## 1. Discrepancy Report (Prior Claims vs. Independent Verification)

| Item | Prior Claim | Independent Finding | Status |
| :--- | :--- | :--- | :--- |
| **Database Table Count** | Claimed 17 tables | Actual Alembic migration `925a55abc619_initial_schema.py` creates **18 tables** (`roles`, `users`, `user_sessions`, `stores`, `receiving_accounts`, `payment_providers`, `provider_credentials`, `transactions`, `transaction_evidence`, `reconciliation_batches`, `reconciliation_records`, `notification_preferences`, `notification_recipients`, `notification_jobs`, `notification_delivery_logs`, `qr_configurations`, `reports`, `audit_logs`). | Corrected in docs |
| **Pydantic Validation Error Handling** | Claimed centralized error handling | `validation_exception_handler` in `backend/app/core/exceptions.py` passed raw `exc.errors()` containing `ValueError` objects to `JSONResponse`, causing a `500 TypeError` on `@field_validator` failures (e.g., invalid UPI ID or E.164 phone). | **Fixed** (`jsonable_encoder`) |
| **Audit Log Tenant Scoping** | Claimed store-scoped audit logs | `GET /api/v1/audit/logs` previously matched `AuditLog.store_id.is_(None)`, leaking `store_id=None` auth events (failed logins) across tenants. | **Fixed** |
| **Single-Column Negative CSV Amounts** | Claimed accurate CSV debit/credit parsing | `_clean_decimal` called `abs()`, causing negative amounts (`-450.00` or `(450.00)`) in single-Amount-column CSVs to be misclassified as incoming `credit`. | **Fixed** |
| **One-to-One Reconciliation Suggestions** | Claimed safe reconciliation matching | Two identical-amount rows in one CSV could both suggest-match the same single unreconciled pending transaction. | **Fixed** |
| **Webhook Notification Dispatch** | Claimed dual notification system | `POST /api/v1/providers/webhooks/{store_id}/bank-api` persisted verified transactions without calling `dispatch_transaction_notifications`. | **Fixed** |
| **Upload & Header Hardening** | Claimed file upload validation | `preview-headers` lacked size/extension checks, `save_store_logo` only checked extension (not `PIL.Image.verify()`), and malformed `Content-Length` headers raised `ValueError`. | **Fixed** |
| **Docker Compose Stack** | Authored `docker-compose.yml` & Dockerfiles | Docker Desktop daemon is **not running** on this Windows host (`npipe:////./pipe/dockerDesktopLinuxEngine` unavailable). | **Blocked** (Not runtime-verified) |

---

## 2. Classification of Integrations & Modules

- **Verified Working (Locally):**
  - JWT Auth, bcrypt password hashing, lockout, refresh rotation, session revocation, RBAC (`owner` vs `staff`), store tenant isolation.
  - Store & Receiving Account management (UPI VPA, IFSC, last-4 validation, PIL-verified logo upload).
  - NPCI UPI QR Studio (static & fixed-amount URI generation, validation, PNG / A4 Poster / Counter Stand export).
  - Transaction Ledger (Decimal precision, duplicate UTR & idempotency constraints, state transitions, CSV export, Demo Mode isolation).
  - Bank Statement CSV Reconciliation (SHA-256 deduplication, UTR extraction, negative-amount debit detection, one-to-one matching, manual review).
  - Financial Analytics Engine (IST calendar boundaries, Decimal arithmetic, pending/detected/refunded/reversed exclusion).
  - CSV & PDF Report generation (`reportlab`).
- **Requires External Credentials (Adapter & Config Verified, Live API Not Tested):**
  - `OfficialBankAPIAdapter` (`bank_api`): HMAC-SHA256 webhook signature verification and payload parsing verified; live outbound bank polling requires bank API onboarding & credentials.
  - `DLTSMSAdapter` (`sms`): Payload builder, DLT config check, and failure/retry tracking verified; live SMS requires registered DLT Entity/Template IDs and gateway API key.
  - `WhatsAppCloudAdapter` (`whatsapp`): Opt-in enforcement, template payload builder, and failure/retry tracking verified; live delivery requires Meta Phone Number ID, Access Token, and approved templates.
- **Documented Future Extensions (Placeholders):**
  - `AndroidCompanionAdapter` (`android_companion`): Explicitly raises `NotImplementedError` on webhook parsing; documented as future extension.
  - `TelegramBotAdapter` (`telegram`): Returns `unconfigured`; documented as future extension.
  - `XLSX` / `PDF` bank statement parsers: Interface (`StatementParser`) ready; only `CSVStatementParser` is implemented.
- **Blocked:**
  - Full Docker Compose multi-container runtime verification (PostgreSQL, Redis, Celery Worker/Beat, Nginx) — blocked because Docker Desktop daemon is not running on host.

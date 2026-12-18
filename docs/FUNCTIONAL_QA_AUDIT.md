# PayTrack — Stage 1: Comprehensive Functional QA Audit

**Audit Date:** 2026-12-08 (Updated post-Stage 2 Remediation)
**Scope:** Independent end-to-end functional, financial, security, browser, and Docker runtime QA audit of `E:\Projects\PayTrack` (Stage 2 remediations applied; no commits made).

---

## 1. Test Execution Summary

| Verification Layer | Executed | Passed | Failed | Blocked / Not Tested | Evidence |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Backend `pytest` Suite** (`backend/tests`) | 24 | 24 | 0 | 0 | `24 passed, 1 warning in 54.11s` (isolated SQLite) |
| **Isolated QA API & Edge-Case Probe** (`qa_probe` + `run_qa_suite`) | 11 | 10 | 1 | 0 | `[FAIL]` Duplicate notification dispatch (`j2` created duplicate job) |
| **Playwright Repo E2E** (`frontend/e2e/paytrack.spec.ts`) | 2 | 2 | 0 | 0 | Desktop & Mobile passed (`38.3s`, isolated `uvicorn` + `vite`) |
| **Extended 12-Page Browser QA** (`qa_browser_audit.mjs`) | 18 | 18 | 0 | 0 | 9 desktop + 9 mobile checks (`pageErrors=0`, `failed5xx=0`) |
| **Frontend Build & Dependency Checks** (`npm run build`, `npm audit`, `pip check`) | 3 | 2 | 1 | 0 | `vite build` & `pip check` passed; `npm audit` reported 5 advisories (2 moderate, 3 high) |
| **Live Docker Stack Checks** (`compose config`, `ps`, logs, Nginx `:3001 -> :8000`, Postgres persistence) | 6 | 6 | 0 | 0 | All 6 services `Up (healthy)`; `Selvaraj Grocery Store` + 25 txns persisted |
| **External Provider & Real QR Scan Verification** | 4 | 0 | 0 | 4 (`NOT TESTED` / `BLOCKED`) | Real UPI app QR scan, live Bank API, DLT SMS, Meta WhatsApp (no live credentials / QR decoder binary) |
| **TOTAL** | **68** | **62** | **2** | **4** | See [END_TO_END_TEST_MATRIX.md](END_TO_END_TEST_MATRIX.md) |

> **Stage 2 Update (2026-12-08):** All P2 defects #1–#7 listed below have been **remediated and verified** via 29 passing `pytest` tests, `npm audit` (`0` vulnerabilities), `vite build`, and Playwright E2E tests. See [STAGE_2_REMEDIATION_REPORT.md](STAGE_2_REMEDIATION_REPORT.md). Real bank webhook/API callbacks, live SMS/WhatsApp delivery, Docker image rebuild (blocked by host `auth.docker.io` TLS proxy), and physical UPI app QR scanning remain unverified.

---

## 2. Prioritized Findings & Defects

### P0 — Critical Security or Financial Integrity Issues
- **None found** during this QA audit. Confirmed revenue strictly excludes `pending`, `detected`, `failed`, `reversed`, `refunded`, and `other_incoming` transactions; Decimal arithmetic (`Numeric(14, 2)`) and `Asia/Kolkata` boundaries are intact; cross-tenant isolation and RBAC (`owner` vs `staff`) hold.

### P1 — Major Business Workflow Failures
- **None found** in core local workflows. Note: in the live Docker stack, `owner@paytrack.in` failed login with the default `.env.example` password because the user had customized their store (`Selvaraj Grocery Store`) and password in the persistent PostgreSQL volume — expected credential behavior, not a code defect.

### P2 — Significant Functional, Security, & Architectural Issues

1. **Duplicate Notification Dispatch Not Prevented (`P2` — Functional / Reliability)**
   - **Location:** `backend/app/services/notification_service.py` (`dispatch_transaction_notifications`)
   - **Finding:** Calling `dispatch_transaction_notifications` twice for the same `transaction` creates duplicate `NotificationJob` rows (`j1=1, j2=1` observed in QA probe) because there is no uniqueness constraint or pre-insert check on `(transaction_id, recipient_id, channel, event_type)`.
   - **Recommended Correction:** Add a DB unique/idempotency check (or filter existing jobs for `(transaction_id, recipient_id, channel, event_type)`) before queuing new jobs.

2. **Notification Dispatch Runs Synchronously Instead of via Celery Queue (`P2` — Architecture / Reliability)**
   - **Location:** `backend/app/services/notification_service.py:269` vs `backend/app/workers/celery_app.py`
   - **Finding:** `dispatch_transaction_notifications()` calls `execute_notification_job()` synchronously in the FastAPI HTTP request instead of queuing `dispatch_notification_job_task.delay(str(job.id))`. Slow external SMS/WhatsApp HTTP gateways will block API responses.
   - **Recommended Correction:** Enqueue `dispatch_notification_job_task.delay(str(job.id))` when Celery broker is enabled (with synchronous fallback only in test/non-Celery mode).

3. **Manual Retry Endpoint Does Not Guard Against Re-Sending Already-Sent Jobs (`P2` — Functional)**
   - **Location:** `backend/app/api/v1/notifications.py:141-162` (`retry_job`)
   - **Finding:** `POST /api/v1/notifications/jobs/{job_id}/retry` executes `execute_notification_job` without checking `job.status in {"retrying", "failed"}`, allowing an already-`sent` job to be re-sent via API call. Also, `notify_on_failed_reversal` preference is stored in `NotificationPreference` but not wired in `dispatch_transaction_notifications`.
   - **Recommended Correction:** Reject `retry_job` with `422` if `job.status not in {"retrying", "failed"}`, and wire `notify_on_failed_reversal`.

4. **Old Saved QR Configurations Break with `422` After Receiving Account UPI Edit (`P2` — Functional / UX)**
   - **Location:** `backend/app/api/v1/qr.py:117`, `frontend/src/features/qr-studio/QRStudioPage.tsx`
   - **Finding:** When a receiving account's `upi_id` is edited, `download_qr_image` correctly blocks downloading stale saved `QRConfiguration` cards (`422: QR UPI ID does not match configured receiving account`), but old saved cards remain active in the "Saved QR Configurations" list and fail when clicked.
   - **Recommended Correction:** Mark stale `QRConfiguration` rows `is_active = False` for that `receiving_account_id` when `upi_id` or `account_holder_name` changes, and filter inactive configs in `/qr/configs`.

5. **CSV Formula Injection Not Neutralized in Exports (`P2` — Security)**
   - **Location:** `backend/app/services/transaction_service.py` (`export_transactions_csv`), `backend/app/reports/generator.py`
   - **Finding:** User-supplied text (`notes`, `description`) starting with `=`, `+`, `-`, `@` is written verbatim to exported CSV files, exposing spreadsheet users to CSV formula injection (CWE-1236).
   - **Recommended Correction:** Prefix leading `=`, `+`, `-`, `@`, `\t`, `\r` characters with a single quote (`'`) on CSV export.

6. **Frontend Dependency Advisories in `npm audit` (`P2` — Security)**
   - **Location:** `frontend/package.json` / `package-lock.json`
   - **Finding:** `npm audit --audit-level=high` reported **5 vulnerabilities (2 moderate, 3 high)**: `esbuild <=0.24.2` (dev server CORS/request issue), `react-router` / `react-router-dom 6.x` (open redirect / ReDoS advisories), and `zod <4.6.6` (DoS on oversized collections).
   - **Recommended Correction:** Upgrade `react-router-dom`, `zod`, and `vite`/`esbuild` in a dedicated dependency-upgrade milestone and re-run Playwright E2E.

7. **Standalone `frontend.Dockerfile` Healthcheck Inconsistency (`P2` — DevOps)**
   - **Location:** `infrastructure/docker/frontend.Dockerfile:14-15`
   - **Finding:** Confirmed real inconsistency: `frontend.Dockerfile` still uses `http://localhost/`, which resolves to IPv6 `::1` inside Alpine where Nginx is not listening, whereas `docker-compose.yml` overrides it with `http://127.0.0.1/`.
   - **Recommended Correction:** Change `http://localhost/` to `http://127.0.0.1/` in `infrastructure/docker/frontend.Dockerfile`.

### P3 — Minor Issues & Coverage Gaps
- **`QR` Image Pixel Decoding Not Tested (`P3`):** No third-party QR decoder (`pyzbar`/`cv2`/`zxingcpp`) is installed in `.venv` to decode rendered PNG/A4/Stand images back into strings; only PNG structure, image dimensions, and URI encoding were verified.
- **`rate_buckets` In-Memory Limiter (`P3`):** Single-process dictionary in `main.py` does not share state across multiple Uvicorn workers; migrate to Redis for multi-worker production scaling.
- **Direct Manual `confirmed` Transaction Creation (`P3`):** `POST /api/v1/transactions` allows an authenticated owner to create a `confirmed` transaction without `external_utr`; UI defaults to `pending`. Consider requiring `external_utr` or `manual_reconciliation` evidence note when creating `confirmed` directly.

---

## 3. Financial Correctness & Security Findings Summary
- **Financial Correctness:** `Decimal` arithmetic (`Numeric(14, 2)`), IST (`Asia/Kolkata`) day boundaries, negative/parenthesized CSV debit detection, one-to-one reconciliation suggestions, SHA-256 duplicate batch rejection, duplicate UTR/idempotency `409` enforcement, and exclusion of `pending`/`detected`/`failed`/`reversed`/`refunded`/`other_incoming` from confirmed revenue all passed verification.
- **Security:** `bcrypt` hashing, JWT expiration (`401`), refresh rotation & reuse block (`401`), session revocation (`logout` & `revoke-all`), 5-attempt lockout, RBAC (`staff` `403`), cross-tenant isolation (`404` & scoped `audit_logs`), Fernet secret encryption at rest, PIL logo binary verification, rate limiting (`429`), and zero secrets in Docker logs all passed verification.

---

## 4. Recommended Next Milestone
**Milestone: Notification Deduplication, Async Celery Dispatch & Hardening**
1. Add `(transaction_id, recipient_id, channel, event_type)` deduplication + `retry_job` status guard + `notify_on_failed_reversal` wiring + async Celery `.delay()` dispatch.
2. Deactivate stale `QRConfiguration` rows upon `ReceivingAccount` UPI/holder edit.
3. Add CSV formula-injection escaping (`CWE-1236`) in exports.
4. Fix `http://127.0.0.1/` in `infrastructure/docker/frontend.Dockerfile`.
5. Upgrade `react-router-dom`, `zod`, and `vite` to resolve `npm audit` advisories.

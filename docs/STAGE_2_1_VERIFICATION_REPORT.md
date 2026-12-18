# PayTrack — Stage 2.1: Independent Remediation Verification Report

**Verification Date:** 2026-12-08  
**Branch:** `master`  
**Scope:** Independent verification of Stage 2 code, migrations, dependencies, Docker runtime consistency, and functional regression.

---

## 1. Git & Change Integrity

- **Branch:** `master`
- **Working Tree State:** **Dirty (uncommitted)** — **14 modified tracked files** (`689 insertions(+), 255 deletions(-)`) and **9 untracked files** across 8 untracked paths (`backend/app/utils/__init__.py`, `backend/app/utils/csv_safety.py`, `backend/migrations/versions/a83f9c2e1b04_add_notification_job_idempotency_constraint.py`, `backend/tests/integration/test_stage2_remediations.py`, `backend/tests/unit/test_docker_healthchecks.py`, `docs/DOCKER_HEALTHCHECK_REPORT.md`, `docs/END_TO_END_TEST_MATRIX.md`, `docs/FUNCTIONAL_QA_AUDIT.md`, `docs/STAGE_2_REMEDIATION_REPORT.md`).
- **Inconsistency Resolution:** Stage 2 report correctly noted uncommitted changes; the working tree is **not** clean because Stage 1/2/Docker-healthcheck changes remain intentionally uncommitted.
- **`git diff --check`:** **PASS** (exit `0`, zero whitespace/conflict marker errors).

---

## 2. Verification Summary Matrix

| Area | Check | Status | Evidence / Notes |
| :--- | :--- | :---: | :--- |
| **Git Integrity** | `git status --short`, `git diff --stat`, `git diff --check` | **PASS** | 14 modified, 9 untracked, 0 diff errors |
| **Notification Idempotency & Concurrency** | DB `UniqueConstraint` + savepoints + atomic `sending` claim + retry guard | **PASS** (with 2 recovery caveats) | 3 regression tests passed; crash/broker recovery gaps noted in §3 |
| **QR Config Invalidation** | Deactivates old `QRConfiguration` on UPI/holder/MCC edit; preserves `account_label` edits & history | **PASS** | `test_qr_configuration_invalidation_preserves_history` passed |
| **CSV Formula Injection** | `sanitize_csv_cell` across transaction & report CSV exports; numeric amounts preserved | **PASS** | `verify_csv.py` + `test_csv_formula_injection_protection_preserves_numbers` passed |
| **Dependency Upgrades** | React Router 7.18, Zod 4.6, RHF 7.55, Resolvers 5.2, Vite 7.3 | **PASS** | `npm audit` = `0` vulnerabilities; `tsc -b && vite build` + Playwright passed |
| **Alembic Migration (Isolated)** | `925a55abc619 -> a83f9c2e1b04 -> 925a55abc619 -> a83f9c2e1b04` | **PASS** | Verified upgrade, downgrade, and re-upgrade on isolated SQLite DB |
| **Alembic Migration (Live Postgres)** | `SELECT version_num FROM alembic_version;` & duplicate scan | **NOT APPLIED** (Safe to apply) | Live Postgres is at `925a55abc619`; `notification_jobs` has 3 rows, `0` duplicates |
| **Docker Runtime Consistency** | Compare running containers vs local Stage 2 source | **FAIL (Stale Images)** | Running containers built `2026-12-07 21:21–21:22 IST` lack Stage 2 code (`sanitize_csv_cell` absent) |
| **Docker Image Rebuild** | Rebuild images with Stage 2 changes | **BLOCKED** | `auth.docker.io` TLS proxy (`x509: certificate signed by unknown authority`) blocks `node:22-alpine` / `python:3.12-slim` metadata |
| **Backend Regression (`pytest`)** | Full 29-test suite | **PASS** | `29 passed, 0 failed` (`88.12s`, isolated SQLite, mocked SMS/Celery) |
| **Playwright & Browser QA** | `paytrack.spec.ts` + 12-page `qa_browser_audit.mjs` (desktop & mobile) | **PASS** | `2/2` Playwright E2E + `18/18` browser checks (`pageErrors=0`, `failed5xx=0`) |
| **External SMS / WhatsApp / Bank API** | Live external provider delivery | **NOT TESTED** | No authorized live credentials configured |

---

## 3. Notification Implementation Review & Delivery Guarantees

1. **Concurrent Job Creation:** Prevented by `uq_notif_job_txn_recipient_channel_event` on `(store_id, transaction_id, recipient_id, channel, event_type)` + nested savepoint `IntegrityError` handling (verified across 4 concurrent threads).
2. **Transaction Commit Ordering:** `dispatch_transaction_notifications()` verifies the `Transaction` row exists in DB, commits `NotificationJob` rows (`status="queued"`), and only *then* calls `dispatch_notification_job_task.delay(str(job.id))`. Tasks cannot observe an uncommitted job.
3. **Nullable Field Behavior:** `transaction_id` is the only nullable column in `uq_notif_job_txn_recipient_channel_event`. Both PostgreSQL and SQLite treat `NULL` values as distinct, allowing multiple `event_type="test"` jobs (`transaction_id IS NULL`) while deduplicating all transaction-linked alerts.
4. **Already-Sent Retry Protection:** All API and task paths (`POST /notifications/jobs/{id}/retry`, `process_notification_job_id`, `execute_notification_job`) reject or skip `sent` / `delivered` / `cancelled` jobs.
5. **Actual Delivery Guarantees & Remaining Failure Windows (Not Exactly-Once):**
   - PayTrack enforces **at-most-once execution per atomic claim** (`UPDATE ... WHERE status IN ('queued','retrying') -> 'sending'`), **not** true exactly-once external delivery.
   - **Remaining Defect 1 (`P2` — Stuck `queued` on broker failure):** If `_enqueue_celery_job()` fails (e.g., Redis momentarily unavailable), the job remains `status="queued"`. `retry_failed_notifications()` only polls `status == "retrying"`, and the manual retry API rejects `"queued"`, leaving the job stranded.
   - **Remaining Defect 2 (`P2` — Stuck `sending` on worker crash):** If a Celery worker crashes (`SIGKILL`/OOM) after committing `status="sending"` and before committing the post-HTTP result, the job remains stuck in `"sending"` with no stale-lock reaper.
   - **Remaining Defect 3 (`P3` — Mid-retry preference/recipient changes & unimplemented daily summary):** `retry_failed_notifications()` does not re-check `recipient.is_active` or `pref.sms_enabled` before retrying; `daily_summary_enabled` has no Celery Beat task yet.
   - **Duplicate External Send Window:** If the SMS/WhatsApp provider succeeds externally and the DB commit immediately after fails, recovering the job would re-send externally unless the gateway supports an idempotency key. An outbox + stale-`queued`/`sending` reaper (recovering jobs older than e.g. 5 minutes) is recommended before production.

---

## 4. QR Configuration, CSV Security & Dependency Compatibility

- **QR Configuration Review (`PASS`):** Changing `upi_id`, `account_holder_name`, or `merchant_category_code` deactivates active `QRConfiguration` rows (`is_active=False`), while editing `account_label` alone preserves `is_active=True`. Historical records stay in DB (`?include_inactive=true`), inactive QRs return `422` on `/download`, and `QRStudioPage.tsx` invalidates `["qr-configs"]`.
- **CSV Security Review (`PASS`):** `sanitize_csv_cell()` neutralizes `=`, `+`, `-`, `@`, `\t`, `\r` and leading whitespace across both `export_transactions_csv()` and `generate_report()` (`transactions`, `reconciliation`, `notification`, `store.name`), preserving `-450.50` numeric fields and embedded commas/quotes.
- **Dependency Compatibility (`PASS`):** Inspected `frontend/src/`—zero deprecated React Router v5 APIs (`Switch`, `Redirect`, `useHistory`), Zod 4 schemas (`z.string().email()`, `.trim()`, `.regex()`, `.transform()`, `.refine()`) validated cleanly in Node and browser forms, and `tsc -b && vite build` (`7.3.8`) + Playwright (`desktop` & `mobile`) passed with `0` runtime errors.

---

## 5. Live Database Migration & Safe Upgrade Procedure

- **Current Live Postgres Revision:** `925a55abc619` (`notification_jobs` has `3` rows and **`0`** non-null duplicate groups).
- **Model Consistency:** `a83f9c2e1b04` matches `NotificationJob.__table_args__` (`uq_notif_job_txn_recipient_channel_event`).
- **Safe Procedure Before Applying `a83f9c2e1b04` to Live Postgres:**
  1. Back up the live database first: `docker compose exec postgres pg_dump -U paytrack_user paytrack > paytrack_pre_a83f9c2e1b04.sql`.
  2. Re-verify zero duplicates exist (`SELECT store_id, transaction_id, recipient_id, channel, event_type, count(*) FROM notification_jobs WHERE transaction_id IS NOT NULL GROUP BY 1,2,3,4,5 HAVING count(*) > 1;`).
  3. Apply migration without touching volumes: `docker compose exec backend alembic upgrade head`.
  4. Confirm `docker compose exec backend alembic current` reports `a83f9c2e1b04 (head)`.

---

## 6. Stage 3 Readiness Verdict

- **Can Stage 3 (Payment Integration) safely begin?** **YES — conditionally**, provided:
  1. Stage 2 code changes are committed and deployed into the running Docker containers (after resolving the host's Docker Hub TLS CA trust) and migration `a83f9c2e1b04` is applied to PostgreSQL.
  2. Before live production traffic, add a Celery Beat recovery sweep for stale `queued` (broker failure) and stale `sending` (worker crash) notification jobs.

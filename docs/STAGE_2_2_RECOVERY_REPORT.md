# PayTrack — Stage 2.2 Notification Recovery & Runtime Synchronization Report

**Date:** 2026-12-08  
**Scope:** Stage 2.2 remediation of Stage 2.1 notification reliability defects, database backup & Alembic migration (`b41c7d9e2f10`), and Docker runtime synchronization.

---

## 1. Root Causes Resolved

1. **Queued Notification Jobs Stranded After Broker Failure:**
   - **Previous behavior:** If Redis/Celery was unavailable during `_enqueue_celery_job()`, exceptions were logged and the `NotificationJob` row remained in `queued` with no periodic sweep to re-enqueue it.
   - **Fix:** Added `dispatch_attempts` and reused `next_retry_at` (`_compute_dispatch_backoff`, bounded exponential `min(3600, 30 * 2**(attempt-1))` seconds) with optimistic conditional `UPDATE` reservation in `_enqueue_celery_job()`, bounded by `notification_max_dispatch_attempts` (`5` by default). `recover_queued_notifications()` sweeps due `queued` jobs (plus stale unscheduled `queued` rows older than `notification_stale_queued_seconds`, default `120`s), re-checks preference/recipient eligibility before dispatch, preserves the original row (no duplicate jobs), transitions exhausted attempts to `failed`, and stops the current sweep cleanly if the broker remains down so Redis is not flooded.

2. **Stale `sending` Jobs After Worker Crash:**
   - **Previous behavior:** An atomic transition to `sending` protected against concurrent claims, but a worker crash mid-delivery left the row stuck in `sending` indefinitely.
   - **Fix:** Added `claimed_at` (`DateTime(timezone=True)`) stamped upon atomic `sending` claim and created `recover_stale_sending_notifications()` (threshold `notification_stale_sending_seconds`, default `300`s). Expired `sending` claims transition via conditional atomic `UPDATE` to `delivery_uncertain` (with a `paytrack_recovery` / `WORKER_CLAIM_EXPIRED` log entry in `notification_delivery_logs`) rather than blindly re-sending externally.

3. **Scheduler & Explicit Operator Resolution:**
   - `celery_beat` schedules `retry_failed_notifications` every 60 seconds, invoking `run_recovery_and_retry_sweep(db)` which sequentially runs stale-sending recovery, queued-broker recovery, and due `retrying` delivery attempts.
   - Added `POST /api/v1/notifications/jobs/{job_id}/resolve?resolution=(sent|cancelled)` backed by `resolve_uncertain_notification()` (recording audit action `notifications.uncertain_resolved`).
   - Added `confirm_uncertain=true` explicit guard to `POST /api/v1/notifications/jobs/{job_id}/retry` so ambiguous deliveries are never silently retried without owner confirmation.

---

## 2. Explicit Notification State Machine

Defined in [notification_service.py](file:///e:/Projects/PayTrack/backend/app/services/notification_service.py) via `ALLOWED_NOTIFICATION_TRANSITIONS` and enforced by `validate_notification_transition()`:

- `queued` -> `sending`, `failed`, `cancelled`
- `sending` -> `sent`, `retrying`, `failed`, `delivery_uncertain`
- `retrying` -> `sending`, `cancelled`
- `failed` -> `sending`, `cancelled`
- `delivery_uncertain` -> `sending` (explicit `confirm_uncertain=true` retry), `sent`, `cancelled`
- `sent`, `delivered`, `cancelled` -> terminal (no further transitions)

### Delivery Guarantees & Limitations
- PayTrack enforces **at-most-once automatic external dispatch** per known provider outcome, never duplicating `NotificationJob` rows (`uq_notif_job_txn_recipient_channel_event`).
- If a worker terminates unexpectedly after claiming `sending` and before persisting the provider response, external delivery is inherently ambiguous; PayTrack guarantees no silent automatic duplicate send by moving expired claims to `delivery_uncertain` for manual owner resolution.

---

## 3. Database Backup & Migration Execution

1. **Pre-Migration Backup:**
   - Created `E:\Projects\PayTrack\backups\paytrack_pre_stage2_2.sql` (`130952` bytes) using `pg_dump` before modifying the live schema.
   - Added `backups/` to `.gitignore`.
   - Restore procedure (if rollback is ever needed):  
     `Get-Content E:\Projects\PayTrack\backups\paytrack_pre_stage2_2.sql -Raw | docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'`

2. **Pre-Migration Duplicate Check:**
   - Inspected live `notification_jobs`: 3 historical `test` rows in `failed` status (`transaction_id` `NULL`); 0 duplicate tuples.

3. **Migration History & Verification:**
   - Added Alembic revision `b41c7d9e2f10` (`add_notification_recovery_fields`, parent `a83f9c2e1b04`), adding `dispatch_attempts` (`Integer`, default `0`, `NOT NULL`) and `claimed_at` (`DateTime(timezone=True)`, nullable) via `batch_alter_table`.
   - Verified isolated SQLite `upgrade head` -> `downgrade 925a55abc619` -> `upgrade head` (all exited `0`).
   - Applied live migration via `docker compose run --rm --no-deps backend alembic upgrade head` (`925a55abc619 -> a83f9c2e1b04 -> b41c7d9e2f10`, exit `0`).
   - Verified in live PostgreSQL via `psql`: `dispatch_attempts`, `claimed_at`, `uq_notif_job_txn_recipient_channel_event`, and `alembic_version = b41c7d9e2f10`.

---

## 4. Docker Runtime Synchronization & Project Isolation

- **Build Finding:** Default BuildKit (`DOCKER_BUILDKIT=1`) encountered host proxy TLS interception against `auth.docker.io` (`x509: certificate signed by unknown authority`). Running the build with `DOCKER_BUILDKIT=0` and `COMPOSE_DOCKER_CLI_BUILD=0` (without weakening Docker TLS or modifying system certificates) successfully rebuilt `paytrack-backend`, `paytrack-celery_worker`, `paytrack-celery_beat`, and `paytrack-frontend`.
- **Safe Container Rollout:** Recreated only the four application containers (`docker compose up -d --no-deps backend celery_worker celery_beat frontend`) while preserving `paytrack-postgres-1` and `paytrack-redis-1` and all persistent volumes.
- **Isolation Confirmed:** Unrelated Docker Compose projects (`cloudpulse`, `cloudpulse-staging`, `fixvox`) were untouched; no `down -v`, `volume prune`, or `system prune` commands were executed.
- **Live Health & Smoke Checks:**
  - All 6 `paytrack` containers report `(healthy)` via `docker compose ps`.
  - `http://localhost:8002/api/v1/health` returned `{"status":"ok","service":"paytrack-backend"}`.
  - `http://localhost:3001/` returned HTTP `200`.
  - Live `run_recovery_and_retry_sweep(db)` inside `paytrack-backend-1` returned `{'stale_sending_uncertain': 0, 'queued_re_enqueued': 0, 'queued_failed': 0, 'queued_cancelled': 0, 'retrying_processed': 0}`.
  - `celery_worker` and `celery_beat` logs confirm Redis connection on `redis:6379/1`, registered `dispatch_notification_job_task` and `retry_failed_notifications`, and scheduler startup.

---

## 5. Verification Summary

- **Backend tests (`backend/.venv/Scripts/python.exe -m pytest backend/tests -v --tb=short`):** Passed (`34 passed, 1 warning`).
- **Python dependencies (`pip check`):** `No broken requirements found.`
- **Frontend build (`npm run build`):** Exited `0`.
- **Frontend audit (`npm audit`):** `0` vulnerabilities.
- **Playwright E2E (`npx playwright test e2e/paytrack.spec.ts` against isolated seeded SQLite DB + Vite):** Passed (`2 passed` across `desktop` and `mobile`).
- **Docker Compose config (`docker compose config --quiet`):** Exited `0`.

Git working tree remains **uncommitted** as required.

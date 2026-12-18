# PayTrack — Stage 6: Verified Payment Event Notifications Report

**Project:** `E:\Projects\PayTrack`  
**Milestone:** Stage 6 — Verified Payment Event Notifications (Owner Push + WhatsApp + SMS | CSV-First | Security-First)  
**Database Revision:** `e7a2b4d8f901` (upgraded cleanly from `d6f1a9c3e2b0`)  
**Scope:** Deterministic owner notifications emitted only after explicit payment verification (`payment.confirmed`), preserving the existing Google Pay / UPI QR workflow and Bank Statement CSV Reconciliation as the primary evidence mechanism.

---

## 1. Phase Zero Audit Findings

1. **Outbox Atomicity Gap:** Prior to Stage 6, `NotificationJob` rows were created *after* `db.commit()` in `reconciliation_service.py`, `transaction_service.py`, and `providers.py`, meaning a mid-flight failure between committing a confirmed payment and dispatching notifications could lose the notification event.
2. **Notification Schema Constraints:** `NotificationJob.recipient_id` was `NOT NULL` pointing solely to `notification_recipients`, preventing browser Push subscriptions from sharing the job queue & retry/delivery-log machinery without a dedicated target column and unified database-enforced `dedupe_key`.
3. **Channel & UI Coverage:** Official `WhatsAppCloudAdapter` and `DLTSMSAdapter` existed and defaulted to disabled/unconfigured, whereas browser Web Push (VAPID), `frontend/public/sw.js`, in-app verified payment inbox, `sent` vs `delivered` webhook promotion, and `ReconciliationPage` -> `NotificationsPage` React Query invalidation were missing.
4. **Log Redaction Extension:** `backend/app/core/logging.py` redacted `secret`/`token`/`api_key`, but needed `private_key`, `vapid_private_key`, `p256dh`, and `auth_secret` added explicitly.

---

## 2. Canonical `payment.confirmed` Event Lifecycle

1. **Non-Triggering Operations:** CSV preview, raw CSV import/auto-matching (`matched` row status), ambiguous matches, rejected matches (`action: "reject"`), duplicate CSV re-imports, refunds/reversals/failures, re-confirming an already confirmed/settled transaction, and `is_demo=true` records **never** emit `payment.confirmed`.
2. **Atomic Transactional Outbox:** When a live transaction newly transitions into `confirmed` or `settled` (`review_reconciliation_record`, `update_transaction_status`, or `create_transaction`), `record_payment_confirmed_outbox_event` writes one `NotificationOutboxEvent` (`event_key = "payment.confirmed:<transaction_id>"`, guarded by `uq_outbox_txn_event_type` and `uq_outbox_event_key`) inside the **same database transaction**.
3. **Timing Honesty:** Because CSV statement reconciliation is the primary verification workflow for GPay QR collections, **`payment.confirmed` notification timing depends on when the store owner imports and confirms the bank statement**. Alert copy explicitly states verification source (`Verified from bank statement reconciliation`), store name, INR amount, IST timestamp, masked reference (`****1234`), masked receiving account (`Label (****4321)`), and PayTrack route (`/transactions/<id>`), never claiming real-time payment receipt.
4. **Channel Fan-Out & Recovery:** After `db.commit()`, `dispatch_transaction_notifications` materializes idempotent `NotificationJob` records (`dedupe_key`) for enabled channels (`push`, `whatsapp`, `sms`) and enqueues Celery tasks. Periodic Celery Beat `retry_failed_notifications` runs `recover_pending_outbox_events`, `recover_stale_sending_notifications`, and `recover_queued_notifications`.
5. **Failure Isolation:** Gateway failures (`retrying` / `failed` / `delivery_uncertain`) record delivery logs and sanitized errors and **never** alter `Transaction.status`.

---

## 3. Implementation Status by Channel

| Channel | Implementation Status | Real External Testing Status | Requirements & Cost Notes |
| :--- | :--- | :--- | :--- |
| **In-App Owner Inbox (`NotificationOutboxEvent`)** | **Verified working** | N/A (local PostgreSQL/UI) | Always active when `notify_on_confirmed=true`; requires zero external credentials; distinguishes verification time vs dispatch time. |
| **Browser Web Push (`WebPushAdapter` + `/sw.js`)** | **Implemented & unit/API mocked** | **NOT TESTED** against live FCM/Mozilla/Apple push endpoints | Uses pure-Python RFC 8291 (`aes128gcm`) + RFC 8292 (`VAPID` ES256 via `cryptography`/`PyJWT`). Requires `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT` in `.env` and HTTPS in production (`localhost` permitted in dev). Never prompts on page load; auto-deactivates `404`/`410` expired endpoints. |
| **WhatsApp (`WhatsAppCloudAdapter` + Webhook)** | **Implemented & API mocked** | **BLOCKED / NOT TESTED** live (no Meta credentials) | Default disabled. Requires Meta Business Cloud `WHATSAPP_ENABLED=true`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_APP_SECRET`, `WHATSAPP_WEBHOOK_VERIFY_TOKEN`, Meta-approved templates (`paytrack_payment_confirmed`), and recipient `whatsapp_opted_in=true`. Signed `/webhooks/whatsapp` (`X-Hub-Signature-256`) promotes `sent -> delivered`. |
| **SMS (`DLTSMSAdapter`)** | **Implemented & API mocked** | **BLOCKED / NOT TESTED** live (no DLT gateway creds) | Default `SMS_PROVIDER=disabled`. Requires Indian SMS gateway URL/key, TRAI DLT `SMS_SENDER_ID`, `SMS_DLT_ENTITY_ID`, and approved template IDs (`SMS_DLT_TEMPLATE_CONFIRMED_ID`). Live delivery incurs gateway and DLT per-message charges. |

---

## 4. Files Changed & Database Migration

- **Schema & Migration:**
  - `backend/app/models/notification.py`: Added `NotificationPreference.push_enabled` (`default=False`), `PushSubscription`, `NotificationOutboxEvent`, nullable `NotificationJob.recipient_id`, `NotificationJob.push_subscription_id`, `NotificationJob.outbox_event_id`, `NotificationJob.dedupe_key` (`unique`), and `NotificationJob.delivered_at`.
  - `backend/migrations/versions/e7a2b4d8f901_add_stage6_outbox_push_and_delivery.py`: Upgrade & downgrade verified on isolated SQLite; applied cleanly to live PostgreSQL (`d6f1a9c3e2b0 -> e7a2b4d8f901`).
- **Backend Application:**
  - `backend/app/core/config.py`, `backend/app/core/logging.py`, `.env.example`
  - `backend/app/integrations/notifications/webpush.py`, `whatsapp.py`, `sms.py`
  - `backend/app/schemas/analytics.py`, `backend/app/api/v1/notifications.py`, `backend/app/workers/celery_app.py`
  - `backend/app/services/notification_service.py`, `backend/app/services/reconciliation_service.py`, `backend/app/services/transaction_service.py`
- **Frontend Application:**
  - `frontend/public/sw.js`, `frontend/src/types/api.ts`, `frontend/src/utils/format.ts`
  - `frontend/src/features/notifications/NotificationsPage.tsx`, `frontend/src/features/reconciliation/ReconciliationPage.tsx`
- **Tests & Docs:**
  - `backend/tests/integration/test_stage6_verified_notifications.py`
  - `frontend/e2e/stage6_notifications.spec.ts`
  - Updated `README.md`, `docs/PAYMENT_INTEGRATION.md`, `docs/SECURITY.md`, `docs/LOCAL_SETUP.md`, `docs/NOTIFICATIONS.md`, `docs/KNOWN_LIMITATIONS.md`.

---

## 5. Verification Results (Latest Runs After Final Edit)

| Check | Outcome | Observed Result |
| :--- | :--- | :--- |
| Isolated Alembic `upgrade -> downgrade -> upgrade` | **PASS** | `e7a2b4d8f901 (head)` cleanly applied and downgraded on SQLite. |
| Full Backend `pytest` Suite (`backend/tests`) | **PASS** | **47 passed, 0 failed** (including 3 comprehensive Stage 6 integration & security tests using mocked HTTP gateways & synthetic P-256 keys). |
| `pip check` | **PASS** | `No broken requirements found.` |
| Frontend `tsc -b && vite build` (`npm run build`) | **PASS** | Built cleanly (`dist/index.html`, `dist/assets/*.js`, `dist/assets/*.css`). |
| `npm audit` | **PASS** | `found 0 vulnerabilities`. |
| Playwright E2E (`stage4_operations` + `stage5_pilot` + `stage6_notifications`, `desktop` & `mobile`) | **PASS** | **6 passed** (`47.3s`), zero console/page/HTTP 5xx errors against isolated SQLite/Vite stack. |
| Pre-Stage-6 PostgreSQL Backup | **PASS** | `E:\Projects\PayTrack\backups\paytrack_pre_stage6_20261210.dump` (`63,660` bytes, `142` entries verified via `pg_restore --list`). |
| Live Docker Compose Sync & Health (`DOCKER_BUILDKIT=0`) | **PASS** | All 6 containers (`paytrack-backend-1`, `paytrack-celery_worker-1`, `paytrack-celery_beat-1`, `paytrack-frontend-1`, `paytrack-postgres-1`, `paytrack-redis-1`) `healthy`. `cloudpulse`, `cloudpulse-staging`, `fixvox` untouched. |
| Live DB Revision & Data Preservation | **PASS** | `e7a2b4d8f901 (head)`; preserved counts verified: `stores=1`, `accounts=2`, `qrs=7`, `txns=25`, `notifs=3`, `batches=0`, `push_subs=0`, `outbox_events=0`. |
| Live Endpoints (`http://127.0.0.1:3001`) | **PASS** | `/` -> `200`, `/sw.js` -> `200`, `/api/v1/health` -> `200 {"status":"ok","service":"paytrack-backend"}`, `127.0.0.1:8002/api/v1/health` -> `200`. |
| Playwright Live Docker Smoke Test (`desktop` & `mobile`) | **PASS** | **2 passed** (`33.7s`), zero console/page/HTTP 5xx errors. |

---

## 6. Required Environment Variables & Manual Pilot Setup

- **Browser Web Push:** `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT` (serve frontend over HTTPS in production).
- **WhatsApp Business Cloud API:** `WHATSAPP_ENABLED`, `WHATSAPP_API_VERSION`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_BUSINESS_ACCOUNT_ID`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_WEBHOOK_VERIFY_TOKEN`, `WHATSAPP_APP_SECRET`, `WHATSAPP_TEMPLATE_CONFIRMED`.
- **Indian DLT SMS:** `SMS_PROVIDER`, `SMS_API_URL`, `SMS_API_KEY`, `SMS_SENDER_ID`, `SMS_DLT_ENTITY_ID`, `SMS_DLT_TEMPLATE_CONFIRMED_ID`, `SMS_DLT_TEMPLATE_DETECTED_ID`.
- **Uncommitted Changes:** Working tree changes remain intentionally uncommitted (`git status --short` preserved without commits or resets).

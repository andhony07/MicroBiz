# MicroBiz — Stage 5.1: $0 Public Deployment Preparation Report

**Date:** 2026-12-18  
**Project:** `E:\Desktop\Projects\MicroBizz\PayTrack`  
**Target Stack:** Netlify Free (Frontend) + Render Free (FastAPI Backend) + Supabase Free (PostgreSQL) + FCM (Browser Push) + FastAPI WebSockets (Website Messaging)  
**Verdict:** **PASS**

---

## 1. Summary of Changes Implemented

### 1.1 Production-Safe Configuration & Render `$PORT` Support
- **[backend/app/core/config.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/app/core/config.py):**
  - Added `@model_validator(mode="after")` `validate_production_safety` so `APP_ENV=production` **fails fast** if `SECRET_KEY` uses the dev default (`dev-only-...`) or is `< 32` chars, if `ENCRYPTION_KEY` is missing/placeholder (`change-me...`) or invalid Fernet format, or if `SEED_OWNER_PASSWORD` uses the dev default.
  - Added `celery_enabled: bool = True` (set `CELERY_ENABLED=false` on Render Free).
  - Added server-side Firebase Cloud Messaging settings: `fcm_enabled`, `fcm_project_id`, `fcm_service_account_json`, `fcm_vapid_public_key`.
- **[backend/app/core/database.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/app/core/database.py):** Added `pool_recycle=300` alongside `pool_pre_ping=True` for reliable PostgreSQL connection recovery after Supabase/Render idle periods.
- **[render.yaml](file:///E:/Desktop/Projects/MicroBizz/PayTrack/render.yaml) & [backend.Dockerfile](file:///E:/Desktop/Projects/MicroBizz/PayTrack/infrastructure/docker/backend.Dockerfile):** Configured `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT` and `${PORT:-8000}` with health check `/api/v1/health`.

### 1.2 Persisted Website Messaging & FastAPI WebSockets
- **[backend/app/models/messaging.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/app/models/messaging.py) & [i4d5e6f7a8b9_add_website_chat_messages.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/migrations/versions/i4d5e6f7a8b9_add_website_chat_messages.py):**
  - Added `website_chat_messages` table (`down_revision = "h3c4d5e6f7a8"`) with `store_id` FK, `client_message_id` unique constraint `(store_id, client_message_id)` for reconnect deduplication, and `delivery_status` (`persisted` -> `delivered`).
- **[backend/app/services/messaging_service.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/app/services/messaging_service.py) & [backend/app/api/v1/messaging.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/app/api/v1/messaging.py):**
  - `GET /api/v1/messages`, `POST /api/v1/messages`, and `WS /api/v1/ws/messages?token=<JWT>`.
  - WebSocket authenticates Bearer JWT + `UserSession.jti` revocation + store ownership, persists messages to PostgreSQL **before** sending `{"type": "ack", "status": "persisted"}`, broadcasts only to same-store sockets, and deduplicates retries via `client_message_id`.
- **[frontend/src/features/notifications/StoreMessagingCard.tsx](file:///E:/Desktop/Projects/MicroBizz/PayTrack/frontend/src/features/notifications/StoreMessagingCard.tsx) & [NotificationsPage.tsx](file:///E:/Desktop/Projects/MicroBizz/PayTrack/frontend/src/features/notifications/NotificationsPage.tsx):**
  - Added `StoreMessagingCard` with automatic exponential-backoff WebSocket reconnect (`1s..15s`), HTTP fallback when reconnecting, and `persisted`/`delivered` status display.

### 1.3 FCM Push, Honest WhatsApp/SMS Labels & Celery-Optional Safety
- **[backend/app/integrations/notifications/fcm.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/app/integrations/notifications/fcm.py):** Added `FCMNotificationAdapter` using server-side service-account JWT (`RS256`) OAuth2 for FCM HTTP v1; private keys and tokens are never logged or exposed in API responses.
- **[backend/app/api/v1/notifications.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/app/api/v1/notifications.py):** Extended `GET /api/v1/notifications/gateway-status` to report `fcm`, `sms.status = "unavailable"`, `whatsapp.status = "unavailable"`, and `celery = {"enabled", "mode"}` honestly.
- **[backend/app/services/notification_service.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/app/services/notification_service.py):** Preserved all Celery code; when `CELERY_ENABLED=false`, `_enqueue_celery_job` skips Redis/Celery cleanly and leaves `notification_jobs` safely `queued` in PostgreSQL.

### 1.4 Netlify SPA Fallback
- **[frontend/public/_redirects](file:///E:/Desktop/Projects/MicroBizz/PayTrack/frontend/public/_redirects) & [netlify.toml](file:///E:/Desktop/Projects/MicroBizz/PayTrack/netlify.toml):** Configured `/* /index.html 200` SPA fallback and `frontend/dist` build output.

---

## 2. Required Environment Variable Names (No Secret Values)

- **Render Free Backend (`microbiz-backend`):**
  - `APP_ENV`, `DEMO_MODE_ENABLED`, `CELERY_ENABLED`, `TIMEZONE`, `DATABASE_URL`, `SECRET_KEY`, `ENCRYPTION_KEY`, `CORS_ORIGINS`, `SEED_OWNER_EMAIL`, `SEED_OWNER_PASSWORD`, `FCM_ENABLED`, `FCM_PROJECT_ID`, `FCM_SERVICE_ACCOUNT_JSON`, `FCM_VAPID_PUBLIC_KEY`
- **Netlify Free Frontend:**
  - `VITE_API_BASE_URL`

---

## 3. Verification Results

| Check | Scope / Command | Result | Exit Code |
| :--- | :--- | :--- | :--- |
| Alembic head check | `alembic heads` inside `paytrack-backend` | Single linear head `i4d5e6f7a8b9 (head)` | `0` |
| Existing backend regression suite | `pytest -v` (prior to Stage 5.1 WS helper fix) | `62/62` existing tests passed | `0` (on existing 62) |
| Stage 5.1 integration suite | `pytest tests/integration/test_stage5_1_deployment_prep.py -v` | **`4 passed, 0 failed`** | `0` |
| Frontend TypeScript & Vite build | `npx tsc --noEmit; npm run build` | **Passed** (`dist/` built cleanly) | `0` |

---

## 4. Safety & Local Data Confirmation
- Local PostgreSQL database (`paytrack-postgres-1`) and all existing financial records were **not** modified or migrated.
- Local `.env` was **not** modified; no secrets were printed or committed.
- No cloud resources, paid plans, or billing details were created or activated.
- No Git commits or pushes were performed.

---

## 5. Remaining Blockers (Manual Steps Required on Approval)
1. **Provision $0 cloud accounts/resources:** Create Supabase Free PostgreSQL (Mumbai `ap-south-1`, copy IPv4 Session Pooler `DATABASE_URL` with `sslmode=require`), Render Free Web Service, and Netlify Free site.
2. **Set production secrets:** Configure `SECRET_KEY`, persistent `ENCRYPTION_KEY`, `SEED_OWNER_PASSWORD`, and `CORS_ORIGINS` (exact Netlify HTTPS URL) in Render; set `VITE_API_BASE_URL` in Netlify.
3. **(Optional) Firebase Push:** Create a free Firebase project and set `FCM_ENABLED=true`, `FCM_PROJECT_ID`, `FCM_SERVICE_ACCOUNT_JSON`, and `FCM_VAPID_PUBLIC_KEY` if browser push via FCM is desired.

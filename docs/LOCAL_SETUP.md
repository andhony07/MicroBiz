# Local Setup Guide (Windows 11)

## Option A: Isolated Docker Compose
PayTrack is configured with isolated host ports and dedicated Docker resources so it never conflicts with other local projects (`cloudpulse` on 5173/8000/5432/6380, `cloudpulse-staging` on 5174/8001/5433/6381, `fixvox` on 3000):

- **Frontend (Nginx + `/api/v1` reverse proxy):** `http://localhost:3001` (`3001:80`)
- **Backend (FastAPI):** `http://127.0.0.1:8002` (`127.0.0.1:8002:8000`; note on Windows hosts with WinNAT excluded port ranges overlapping 8002, use the Nginx proxy `http://localhost:3001/api/v1`)
- **PostgreSQL & Redis:** Internal to `paytrack_default` network only (no host ports published)
- **Volumes:** `paytrack_postgres_data`, `paytrack_backend_uploads`

1. Ensure `.env` exists (copied from `.env.example` with unique development `SECRET_KEY`, `ENCRYPTION_KEY`, and `POSTGRES_PASSWORD`).
2. Start PayTrack:
   ```powershell
   docker compose up -d --build
   ```
3. Seed initial owner, store, and demo data:
   ```powershell
   docker compose exec backend python -m app.seed
   ```
4. Open `http://localhost:3001` and sign in with the seeded owner credentials (`owner@paytrack.in` / `ChangeMe!PayTrack2026`).

## Optional: Verified Payment Notifications (Push, WhatsApp, SMS)

PayTrack defaults all external notification channels (`push_enabled`, `whatsapp_enabled`, `sms_enabled`) to disabled and records `payment.confirmed` events in the in-app **Notifications** inbox out of the box.

- **Browser Web Push (VAPID):** Set `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, and `VAPID_SUBJECT` in `.env` (never commit private keys). Browsers permit Web Push on `http://localhost` during local development; production deployments **must** serve the frontend over HTTPS.
- **WhatsApp Business Cloud API:** Configure `WHATSAPP_ENABLED=true`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_APP_SECRET`, `WHATSAPP_WEBHOOK_VERIFY_TOKEN`, and Meta-approved template names (`paytrack_payment_confirmed`).
- **Indian DLT SMS Gateway:** Configure `SMS_PROVIDER`, `SMS_API_URL`, `SMS_API_KEY`, `SMS_SENDER_ID`, `SMS_DLT_ENTITY_ID`, and `SMS_DLT_TEMPLATE_CONFIRMED_ID`. Sending live SMS incurs provider and TRAI DLT per-message charges.
- **Timing Note:** Because CSV reconciliation is the primary verification mechanism for GPay QR collections, `payment.confirmed` notification timing depends on when the owner imports and confirms the bank statement.

## Option B: Standalone Local Development (Without Docker)
1. **Backend (port 8002):**
   ```powershell
   cd backend
   .\.venv\Scripts\python.exe -m alembic upgrade head
   .\.venv\Scripts\python.exe -m app.seed
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8002
   ```
2. **Frontend (port 5175, proxies `/api` to `localhost:8002`):**
   ```powershell
   cd frontend
   npm run dev
   ```
3. Open `http://localhost:5175`.

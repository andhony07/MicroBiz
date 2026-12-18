# MicroBiz Stage 5.3 & 5.3.1 — Production Deployment Preflight & Configuration Hardening

**Date:** 2026-12-18  
**Project:** `E:\Desktop\Projects\MicroBizz\PayTrack`  
**Base Published Commit:** `e92a4a7`  
**Verdict:** **PASS** (Ready for controlled ₹0 provisioning/deployment upon approval)

---

## 1. Configuration Hardening Changes (Stage 5.3.1)

1. **Python 3.12.8 Pinned for Render without Docker Conflict:**
   - Added `PYTHON_VERSION: "3.12.8"` to [render.yaml](file:///E:/Desktop/Projects/MicroBizz/PayTrack/render.yaml#L11-L12) and created [backend/.python-version](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/.python-version) (`3.12.8`).
   - Compatible with [backend.Dockerfile](file:///E:/Desktop/Projects/MicroBizz/PayTrack/infrastructure/docker/backend.Dockerfile#L1) (`python:3.12-slim`).

2. **CORS Configuration Hardened:**
   - Updated [config.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/app/core/config.py#L99-L120):
     - Added `parse_cors_origins` validator so empty/missing `CORS_ORIGINS=""` safely resolves to `[]` (no startup crash, denies cross-origin browser requests) and supports JSON arrays (e.g., `["https://<your-site>.netlify.app"]`) or comma-separated strings.
     - Added production check rejecting wildcard `"*"` in `CORS_ORIGINS` when `APP_ENV=production`.
   - Updated [render.yaml](file:///E:/Desktop/Projects/MicroBizz/PayTrack/render.yaml#L27-L29) with a comment documenting the exact JSON array format while keeping `CORS_ORIGINS` `sync: false` (no invented Netlify domain).

3. **Logo Upload Ephemeral Storage Documented:**
   - [store_service.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/app/services/store_service.py#L286-L291) writes uploaded store logos to local `uploads/logos/`.
   - **Operational limitation:** On Render Free, local disk is ephemeral; uploaded logos do not persist across container sleep/restart/redeploy. Core financial records in Supabase PostgreSQL are unaffected. Paid object storage was intentionally not added.

4. **Deployment Validation:**
   - `render.yaml` verified: `rootDir: backend`, `buildCommand: pip install -r requirements.txt`, `startCommand: alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`, `healthCheckPath: /api/v1/health`, `CELERY_ENABLED: "false"`, `APP_ENV: production`, `DEMO_MODE_ENABLED: "false"`, zero embedded local DB URLs or `.env` secrets.

---

## 2. Modified & Added Files
- [render.yaml](file:///E:/Desktop/Projects/MicroBizz/PayTrack/render.yaml) — pinned `PYTHON_VERSION: "3.12.8"` and documented `CORS_ORIGINS` JSON array format.
- [backend/.python-version](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/.python-version) — added `3.12.8` for Render Python runtime parity.
- [backend/app/core/config.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/app/core/config.py) — added `parse_cors_origins` safe parser and production wildcard `"*"` rejection.
- [backend/tests/integration/test_stage5_1_deployment_prep.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/tests/integration/test_stage5_1_deployment_prep.py) — added tests for JSON `CORS_ORIGINS`, empty `CORS_ORIGINS=""`, and wildcard `["*"]` rejection in production.

---

## 3. Verification Results

| Check | Command | Result | Exit Code |
| :--- | :--- | :--- | :--- |
| Python syntax + Stage 5.1/5.3.1 & Security tests | `python -m py_compile app/core/config.py tests/integration/test_stage5_1_deployment_prep.py && pytest tests/integration/test_stage5_1_deployment_prep.py tests/security/test_auth_and_security.py -v` (inside `paytrack-backend`) | **8 passed, 0 failed** | `0` |

---

## 4. Remaining Free-Tier Limitations & Safety Confirmation
- Render Free sleeps after 15 minutes idle (~60s cold start) and has an ephemeral filesystem (`uploads/logos/`).
- Supabase Free pauses after 7 consecutive days of zero DB queries; requires Supavisor IPv4 Session Pooler `DATABASE_URL` with `?sslmode=require` and synthetic demo data only.
- Celery/Redis background workers, WhatsApp/SMS, and customer-to-owner chat remain disabled on the ₹0 tier.
- No cloud connections, deployments, migrations, local DB edits, commits, or pushes were performed.

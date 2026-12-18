# MicroBiz — Stage 5.0: $0 Hosting Compatibility & Deployment Readiness Audit

**Date:** 2026-12-18  
**Project:** `E:\Desktop\Projects\MicroBizz\PayTrack`  
**Budget Constraint:** ₹0 / $0 (Zero paid plans, zero billing cards where avoidable, zero auto-upgrades)  
**Audit Type:** Audit-Only (Zero cloud resources created, zero code/env/DB/Git modifications)

---

## 1. Executive Verdict

**Verdict: `CONDITIONAL GO`**

MicroBiz's **core financial platform** (Auth, Store Management, QR Studio, Unified Ledger, CSV Bank Statement Reconciliation, Financial Intelligence Dashboard, Expense Categories, Daily Cash Closing, Suppliers & Idempotent Payments, CSV/PDF Reports) **can run at ₹0 / $0** on **Netlify Free + Render Free Web Service + Supabase Free PostgreSQL** using a fresh, isolated synthetic demo database.

However, it is a **CONDITIONAL GO** because:
1. **Background Workers (Celery + Beat) are NOT supported at $0:** Render Free does not include free Background Workers ($7/month minimum), and Celery Beat polling would exhaust Upstash Free Redis quotas. Therefore, **async outbound notifications (SMS, WhatsApp, Web Push) and automatic 60-second retries will be deferred/unavailable in a $0 deployment** (though `notification_jobs` remain safely queued in PostgreSQL without crashing FastAPI).
2. **Pre-deployment code/config prerequisites exist:** Before exposing the app publicly, the repository needs (a) a production fail-fast validator for `SECRET_KEY` and persistent `ENCRYPTION_KEY`, (b) a Netlify/Vercel SPA fallback rule (`_redirects` or `vercel.json`) for client-side routes, and (c) `APP_ENV=production` + `DEMO_MODE_ENABLED=false` for real accounts.

---

## 2. Phase A — Application Architecture & Runtime Audit

| Component | Current Implementation | Runtime / Persistence Dependencies |
| :--- | :--- | :--- |
| **Frontend** | React 18 + TypeScript + Vite 7 ([package.json](file:///E:/Desktop/Projects/MicroBizz/PayTrack/frontend/package.json#L6-L36))<br>Build: `npm run build` (`tsc -b && vite build`) -> `frontend/dist/` | Pure static SPA. Reads `VITE_API_BASE_URL` ([api.ts](file:///E:/Desktop/Projects/MicroBizz/PayTrack/frontend/src/services/api.ts#L1)); stores Bearer JWTs in `localStorage` (no cross-site cookies). Currently relies on Nginx `try_files` in Docker; needs `_redirects` for Netlify SPA routing. |
| **Backend API** | Python 3.12 + FastAPI + Uvicorn ([main.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/app/main.py#L52-L140), [requirements.txt](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/requirements.txt#L1-L24))<br>Health: `GET /api/v1/health` ([main.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/app/main.py#L118-L120)) | Stateless HTTP API; no WebSockets. Startup `lifespan` does **not** require Redis or Celery ([main.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/app/main.py#L35-L49)). Uses in-memory per-process rate limiting (`rate_buckets`). |
| **Database** | PostgreSQL 16 + SQLAlchemy 2.0 + `psycopg[binary]` + Alembic ([database.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/app/core/database.py#L16-L37)) | Uses `pool_pre_ping=True`. Single linear Alembic head `h3c4d5e6f7a8`. Standard SQL/indexes only (no custom PG extensions required). |
| **Redis & Celery** | `celery>=5.4.0` + `redis>=5.2.0` ([celery_app.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/app/workers/celery_app.py#L22-L39)) | Used **only** for `dispatch_notification_job_task` and 60s Beat schedule `retry_failed_notifications`. `_enqueue_celery_job` catches broker errors gracefully ([notification_service.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/app/services/notification_service.py#L732-L785)). |
| **Local Filesystem** | Store logo uploads saved to `Path("uploads") / "logos"` ([store_service.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/app/services/store_service.py#L286-L291)) | **Ephemeral on Render Free** — uploaded logos are lost on container restart/redeploy unless moved to object storage. Core financial records are in PostgreSQL. |

---

## 3. Phase B & F — Provider-by-Provider Compatibility & Billing Audit

| Layer | Candidate | $0 Price / Card? | Key Free-Tier Limits | Compatibility & Risks | Verdict |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Frontend** | **Netlify Free** *(Recommended)* | **$0/mo**, no card required | **300 credits/mo** (15/prod deploy, 20/GB bandwidth, 2/10k requests); pauses on depletion (no surprise bills). **Commercial/MVP use allowed.** | Fully compatible with React/Vite static output (`frontend/dist`). Needs `frontend/public/_redirects` (`/* /index.html 200`) for deep links. | **COMPATIBLE (Recommended)** |
| **Frontend** | Vercel Hobby | **$0/mo**, no card required | 100 GB bandwidth, 1M CDN requests/mo; pauses on cap. **Strictly non-commercial** (Pro is $20/seat/mo). | Technically compatible (`vercel.json` needed), but Terms of Service prohibit business/commercial use. Suitable only for non-commercial student/hackathon demos. | **RESTRICTED (Non-commercial only)** |
| **Backend** | **Render Free Web Service** | **$0/mo** (Hobby workspace) | **750 instance hrs/mo**, 512 MB RAM, ~0.1 CPU, 5 GB bandwidth/mo; **sleeps after 15 min idle** (~60s cold start); ephemeral disk; **no free Background Workers** ($7/mo+). | Compatible with FastAPI (`uvicorn app.main:app --host 0.0.0.0 --port $PORT`). Local logo uploads are lost on sleep/redeploy. Cannot run Celery Worker/Beat at $0. | **COMPATIBLE (API only, cold starts)** |
| **Database** | **Supabase Free PostgreSQL** | **$0/mo**, no card required | **500 MB DB**, 500 MB RAM, 5 GB egress, 2 active projects, Supavisor pooler; **pauses after 7 days of zero DB activity** (data preserved). | Compatible with SQLAlchemy + `psycopg` + Alembic (`sslmode=require`). Use **Supavisor IPv4 pooler** (`port 5432` session mode) so Render IPv4 connects reliably. | **COMPATIBLE (Use IPv4 pooler + SSL)** |
| **Redis** | Upstash Free Redis | **$0/mo**, no card required | **250 MB storage**, **500,000 commands/mo**, 10 GB bandwidth, **TLS (`rediss://`) enabled**. | Compatible with `redis-py` / Celery TLS, **but unnecessary at $0** because Render Free has no free Celery worker, and Beat polling would burn >500k commands/mo. | **DEFER / OMIT at $0** |

---

## 4. Phase C — Celery & Background Processing Decision

| Task / Schedule | File & Line | Classification | Behavior Without Celery Worker/Beat |
| :--- | :--- | :--- | :--- |
| `dispatch_notification_job_task` | [celery_app.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/app/workers/celery_app.py#L118-L122) | **Optional Notifications** (deferrable) | FastAPI catches broker unavailability and keeps jobs in `notification_jobs` (`queued`). Core payments, ledger, reconciliation, cash closing, and suppliers are **unaffected**. |
| `retry_failed_notifications` (60s Beat) | [celery_app.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/app/workers/celery_app.py#L33-L38), [#L125-L129](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/app/workers/celery_app.py#L125-L129) | **Scheduled Maintenance / Retry** (deferrable) | Automatic background retries do not run. Safe $0 alternative (future, not implemented): expose an owner-authenticated on-demand sweep endpoint or external scheduled HTTP trigger calling `run_recovery_and_retry_sweep(db)`. |

**Conclusion:** MicroBiz operates **correctly and safely** for all core financial workflows without a permanently running Celery Worker/Beat, with async SMS/WhatsApp/Push dispatch documented as deferred on the $0 tier.

---

## 5. Phase D — Security & Financial-Data Blockers

### Security Blockers Before Public Deployment
1. **Production `SECRET_KEY` fail-fast missing** ([config.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/app/core/config.py#L26-L29)): Must reject the dev fallback `secret_key` when `APP_ENV=production`.
2. **Ephemeral `ENCRYPTION_KEY` in `ensure_encryption_key`** ([config.py](file:///E:/Desktop/Projects/MicroBizz/PayTrack/backend/app/core/config.py#L97-L103)): Must require a persistent, explicitly set Fernet key in `production` rather than generating a random one per boot.
3. **Production flags & CORS:** Must set `APP_ENV=production`, `DEMO_MODE_ENABLED=false`, and `CORS_ORIGINS` strictly to the exact Netlify HTTPS origin (never `*`).
4. **No secrets in frontend:** Verified `frontend/` uses only `VITE_API_BASE_URL`; no backend secrets or DB URLs exist in frontend code.

### Financial Principles Preserved
- CSV statement imports never auto-confirm payments; no live Google Pay, PhonePe, or bank APIs are assumed; all monetary math uses `Decimal` / `Numeric(14, 2)`; net cash movement is never labeled accounting profit; supplier bills create payables until paid; idempotency + reversals prevent double-counting.

---

## 6. Phase E — Data Strategy (Strict Isolation)

- **Default deployment:** Must provision a **brand-new, empty Supabase Free PostgreSQL database**, run `alembic upgrade head` (`h3c4d5e6f7a8`), and use **synthetic demo data only**.
- **Do NOT migrate** local `stores`, `transactions` (`25` rows), `receiving_accounts`, `qr_configurations`, or any real owner/supplier/customer records to external free hosting.
- **Future safe migration path (when upgrading to paid/controlled hosting):** Create an encrypted `pg_dump -Fc` backup, verify checksum, provision dedicated private PostgreSQL with persistent encryption key matching local `ENCRYPTION_KEY`, restore into staging, and verify row counts + `alembic current` before cutover.

---

## 7. Phase G — Deployment Blueprint (For Future Approval Only)

1. **Recommended $0 Architecture:**
   - **Frontend:** Netlify Free (`https://<app>.netlify.app`)
   - **Backend API:** Render Free Web Service (`https://<api>.onrender.com`, `$PORT`-bound, `GET /api/v1/health`)
   - **Database:** Supabase Free PostgreSQL (Supavisor IPv4 pooler + `sslmode=require`)
   - **Redis / Celery:** Omitted in $0 tier (async notifications deferred)
2. **Features Working at $0:** Auth/RBAC/store isolation, QR Studio (without persistent custom logo across Render restarts), Unified Financial Ledger, CSV Reconciliation, MicroBiz Dashboard (`Asia/Kolkata`), Expense Categories, Daily Cash Closing, Suppliers/Bills/Idempotent Payments, CSV/PDF Reports.
3. **Features Limited/Unavailable at $0:** Background SMS/WhatsApp/Push dispatch & 60s Beat retries; persistent uploaded store logos on Render ephemeral disk; ~60s Render cold start after 15m idle; Supabase 7-day inactivity pause.
4. **Manual Account Setup Steps (User):**
   1. Create free accounts (no card) on **Supabase**, **Render**, and **Netlify**.
   2. In **Supabase**: Create a new project (`ap-south-1` / Mumbai), copy the **Session Pooler (IPv4)** connection string (`sslmode=require`).
   3. In **Render**: Create a **Web Service** connected to the repo (`rootDir: backend`), build `pip install -r requirements.txt`, start `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`, health check `/api/v1/health`.
   4. In **Netlify**: Create a site (`base: frontend`, build `npm run build`, publish `frontend/dist`), set `VITE_API_BASE_URL` to the Render HTTPS URL + `/api/v1`.
5. **Required Environment Variable Names (No Values):**
   - **Render (Backend):** `APP_ENV`, `DEMO_MODE_ENABLED`, `DATABASE_URL`, `SECRET_KEY`, `ENCRYPTION_KEY`, `CORS_ORIGINS`, `TIMEZONE`, `SEED_OWNER_EMAIL`, `SEED_OWNER_PASSWORD`, `SEED_OWNER_NAME`, `RATE_LIMIT_PER_MINUTE`
   - **Netlify (Frontend):** `VITE_API_BASE_URL`
6. **Recommended Deployment Order:** (1) Apply pre-deploy code fixes (`config.py` fail-fast + `frontend/public/_redirects`) -> (2) Create Supabase DB -> (3) Deploy Render Web Service & verify `/api/v1/health` + `alembic current` -> (4) Deploy Netlify Frontend & verify CORS/login.

---

## 8. Final Verification Checklist
- No cloud resources created.
- No billing enabled and no payment details entered.
- No local financial records changed and no local database migrations executed.
- No source code, `.env`, Docker Compose, or Git commits/pushes performed (only this report was created).

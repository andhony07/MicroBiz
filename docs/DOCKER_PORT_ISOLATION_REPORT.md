# PayTrack Docker Port Isolation & Deployment Preparation Report

**Date:** 2026-12-07
**Project:** PayTrack (`E:\Projects\PayTrack`)

---

## 1. Existing Docker Environment (Preserved Untouched)

Active Compose projects inspected via `docker compose ls` and `docker ps`:
- `cloudpulse`: Frontend `5173`, Backend `8000`, Postgres `5432`, Redis `6380`
- `cloudpulse-staging`: Frontend `5174`, Backend `8001`, Postgres `5433`, Redis `6381`
- `fixvox`: Frontend `3000`, Backend internal `8000`

Zero containers, networks, or volumes belonging to these projects were modified, stopped, or removed.

---

## 2. Configuration Changes Applied

| File | Change | Purpose |
| :--- | :--- | :--- |
| `docker-compose.yml` | Set `name: paytrack`; changed backend port to `8002:8000` and frontend port to `3001:80`; kept `postgres` and `redis` internal only; loaded `.env.example` + optional `.env`; set `CORS_ORIGINS` for `localhost:3001` and `localhost:5175`; passed `VITE_API_BASE_URL=/api/v1` build arg | Complete port, network, and volume isolation (`paytrack_default`, `paytrack_postgres_data`, `paytrack_backend_uploads`) |
| `infrastructure/docker/frontend.Dockerfile` | Added `ARG VITE_API_BASE_URL=/api/v1` and `ENV VITE_API_BASE_URL=$VITE_API_BASE_URL` | Guarantees relative `/api/v1` in production bundle |
| `infrastructure/docker/nginx.conf` | Added `resolver 127.0.0.11 valid=30s;` and `set $backend_upstream http://backend:8000; proxy_pass $backend_upstream;` | Dynamic Docker DNS resolution and clean `nginx -t` validation |
| `.env.example` & `backend/app/core/config.py` | Updated `CORS_ORIGINS` to `["http://localhost:3001","http://localhost:5175"]` and `VITE_API_BASE_URL=/api/v1` | Prevents accidental requests to CloudPulse on `8000` or FixVox on `3000` |
| `frontend/vite.config.ts` & `frontend/playwright.config.ts` | Updated dev server port to `5175` and `/api` proxy target to `http://localhost:8002` | Isolates standalone local dev from CloudPulse (`5173`/`8000`) |
| `.env` (gitignored) | Generated local dev-only `SECRET_KEY`, `ENCRYPTION_KEY` (Fernet), and `POSTGRES_PASSWORD`; kept live bank, SMS, and WhatsApp integrations disabled | Validated crypto keys without exposing secrets in Git |

---

## 3. Validation Results

| Check | Command | Result |
| :--- | :--- | :--- |
| **Compose Syntax & Port Isolation** | `docker compose config` | **Passed (exit 0)**: Only `3001` and `8002` published; volumes `paytrack_postgres_data` & `paytrack_backend_uploads`; network `paytrack_default`. |
| **Host Port Availability** | `netstat -ano \| Select-String ":3001\s\|:8002\s"` | **Passed**: Neither `3001` nor `8002` is bound on the host. |
| **Nginx Configuration Syntax** | `docker run --rm -v "...nginx.conf:/etc/nginx/conf.d/default.conf:ro" nginx:1.27-alpine nginx -t` | **Passed**: `nginx.conf syntax is ok`, `test is successful`. |
| **Production Frontend Bundle** | `npm run build` + grep `frontend/dist/assets/*.js` for `localhost:8000` | **Passed**: `0` occurrences of `localhost:8000`; bundle uses `/api/v1`. |
| **Runtime Container Startup** | `docker compose up -d --build` | **Not Executed Yet**: Configuration validated and ready for isolated startup. |

---

## 4. Readiness Verdict

**PayTrack is ready to start** in isolated Docker Compose mode (`docker compose up -d --build`) without risking any port, network, or volume conflict with `cloudpulse`, `cloudpulse-staging`, or `fixvox`.

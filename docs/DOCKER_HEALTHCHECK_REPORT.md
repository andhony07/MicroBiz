# PayTrack Docker Celery Health Check Report

**Date:** 2026-12-07

---

## 1. Root Cause
- `celery_worker` and `celery_beat` in `docker-compose.yml` build from `infrastructure/docker/backend.Dockerfile`.
- `backend.Dockerfile` defines a default `HEALTHCHECK` calling `http://localhost:8000/api/v1/health`, which is served only by FastAPI/Uvicorn.
- Because `docker-compose.yml` did not override `healthcheck:` for `celery_worker` or `celery_beat`, both Celery containers inherited the FastAPI HTTP health check and failed with `ConnectionRefusedError` even while Celery worker and beat were functioning normally.

---

## 2. Changes Made

| Service | File | Health Check Strategy |
| :--- | :--- | :--- |
| `celery_worker` | `docker-compose.yml` | `celery -A app.workers.celery_app:celery_app inspect ping --timeout=5 \| grep -q 'OK'` (`interval: 30s`, `timeout: 10s`, `start_period: 20s`, `retries: 3`). Verifies the worker is alive and responding via the Redis broker. |
| `celery_beat` | `docker-compose.yml` | Python `/proc` process-liveness check excluding `os.getpid()` (`any('celery' in c and 'beat' in c for c in cmds)`), since `ps` (`procps`) is not installed in `python:3.12-slim`. |
| `frontend` | `docker-compose.yml` | `wget -q -O /dev/null http://127.0.0.1/ \|\| exit 1` (`interval: 30s`, `timeout: 5s`, `retries: 3`). Uses IPv4 loopback `127.0.0.1` instead of `localhost` (which resolved to IPv6 `::1` where Nginx was not listening). |
| `backend` | Unchanged | `backend` keeps `http://localhost:8000/api/v1/health`. |
| Tests | `backend/tests/unit/test_docker_healthchecks.py` | Added unit tests verifying Celery healthchecks do not reference `localhost:8000` and `frontend` healthcheck uses `http://127.0.0.1/` rather than `http://localhost/`. |

---

## 3. Verification Commands & Results

1. **Compose Validation:** `docker compose config --quiet` -> exit `0`.
2. **Isolated Recreation:** `docker compose up -d --no-deps --force-recreate celery_worker celery_beat` -> recreated only `paytrack-celery_worker-1` and `paytrack-celery_beat-1` without restarting `postgres`, `redis`, `backend`, `frontend`, or unrelated projects.
3. **Container Status (`docker compose ps`):**
   - `paytrack-backend-1`: `Up (healthy)`
   - `paytrack-celery_worker-1`: `Up (healthy)`
   - `paytrack-celery_beat-1`: `Up (healthy)`
   - `paytrack-postgres-1`: `Up (healthy)`
   - `paytrack-redis-1`: `Up (healthy)`
   - `paytrack-frontend-1`: `Up (healthy)` (`{"Status":"healthy","FailingStreak":0,"ExitCode":0}` after recreating `frontend` only with `http://127.0.0.1/`)
4. **Worker Ping:** `docker compose exec celery_worker celery -A app.workers.celery_app:celery_app inspect ping --timeout=5` -> `-> celery@117a11d54ade: OK / pong (1 node online)`.
5. **Beat Logs:** Confirmed `beat: Starting...` and `Scheduler: Sending due task retry-pending-notifications-every-minute (app.workers.celery_app.retry_failed_notifications)`.
6. **HTTP Checks:**
   - `http://localhost:8002/api/v1/health` -> `200 {"status":"ok","service":"paytrack-backend"}`
   - `http://localhost:3001/` -> `200 OK`

---

## 4. Remaining Limitations
- `celery_beat` health check verifies process liveness via `/proc` rather than scheduler tick freshness, because Celery Beat does not expose a native remote inspection ping like Celery Worker.

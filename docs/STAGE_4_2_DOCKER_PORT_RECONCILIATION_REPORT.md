# PayTrack — Stage 4.2: Backend Port Mapping Reconciliation & Runtime Verification Report

**Date:** 2026-12-08  
**Project:** `E:\Projects\PayTrack` (`master`, uncommitted working tree)

---

## 1. Confirmed Root Cause

1. **Container Metadata vs. Active Host Binding:**
   - `docker inspect paytrack-backend-1` shows `HostConfig.PortBindings = {"8000/tcp":[{"HostIp":"","HostPort":"8002"}]}`, `NetworkSettings.Ports = {"8000/tcp":[]}`, and `docker compose port backend 8000` returns `invalid IP:0`.
   - `paytrack-backend-1` (`5da64e162d9a`) was created at `2026-12-08T10:40:44Z`. After the host/Docker Desktop restart around `15:09 UTC`, Windows Hyper-V / WinNAT dynamically reserved TCP port exclusion range `7928 - 8027`.
2. **Host TCP Exclusion Verified (`netsh interface ipv4 show excludedportrange protocol=tcp`):**
   - Port `8002` falls directly inside the active Windows TCP exclusion range `7928 - 8027` (`8028-8127`, `8128-8227`, `8320-8419` are also excluded).
   - Non-destructive local socket bind checks confirmed both `127.0.0.1:8002` and `0.0.0.0:8002` fail on Windows with `[WinError 10013] An attempt was made to access a socket in a way forbidden by its access permissions`, and `netstat -ano` shows no host listener on `:8002`.
   - As a result, when Docker Desktop restarted `paytrack-backend-1`, host port forwarding for `8002` could not bind, leaving `NetworkSettings.Ports["8000/tcp"] = []`.
3. **Why Frontend & APIs Still Work via Nginx (`:3001`):**
   - Port `3001` is outside all Windows TCP exclusion ranges and listens cleanly.
   - Inside `paytrack_default`, [nginx.conf](file:///e:/Projects/PayTrack/infrastructure/docker/nginx.conf) proxies `/api/` directly to `http://backend:8000` via Docker DNS (`127.0.0.11`), bypassing the host loopback exclusion.

---

## 2. Minimal Configuration Change & Preserved Services

- **Files Changed:** [docker-compose.yml](file:///e:/Projects/PayTrack/docker-compose.yml#L50-L51) (`ports: - "8002:8000"` changed to `"127.0.0.1:8002:8000"` so the backend port publishes on loopback-only `localhost:8002` rather than `0.0.0.0` LAN once `8002` is outside WinNAT exclusions). `docker compose config --quiet` exited `0`.
- **Exact Services Recreated:** **None.** Recreating `paytrack-backend-1` on `127.0.0.1:8002:8000` while Windows WinNAT holds `7928 - 8027` would stop the healthy running `paytrack-backend-1` (`5da64e162d9a`) and fail to bind host port `8002` (`WinError 10013`), disrupting `http://localhost:3001/`. Per operational safety instructions, the healthy backend container was preserved running cleanly.
- **Services & Volumes Preserved:** `paytrack-backend-1`, `paytrack-frontend-1`, `paytrack-celery_worker-1`, `paytrack-celery_beat-1`, `paytrack-postgres-1`, `paytrack-redis-1`, volumes `postgres_data` and `backend_uploads`, and unrelated projects (`cloudpulse`, `cloudpulse-staging`, `fixvox`).

---

## 3. Before / After Port Mapping

| Check | Before | After |
| :--- | :--- | :--- |
| **`docker-compose.yml` backend `ports`** | `"8002:8000"` (all interfaces) | `"127.0.0.1:8002:8000"` (localhost-only) |
| **`paytrack-backend-1` `HostConfig.PortBindings`** | `{"8000/tcp":[{"HostIp":"","HostPort":"8002"}]}` | Preserved untouched (`5da64e162d9a` healthy) |
| **`paytrack-backend-1` `NetworkSettings.Ports`** | `{"8000/tcp":[]}` (`invalid IP:0`) | `{"8000/tcp":[]}` (**BLOCKED** on host by WinNAT `7928-8027`) |
| **`paytrack-frontend-1` `:3001`** | `0.0.0.0:3001->80/tcp` (`200`) | `0.0.0.0:3001->80/tcp` (`200`) |

---

## 4. Verification Results

- **All 6 PayTrack Containers Healthy (`docker compose ps`):** **PASS** (`backend`, `frontend`, `celery_worker`, `celery_beat`, `postgres`, `redis` all `(healthy)`).
- **In-Container Backend Health (`http://127.0.0.1:8000/api/v1/health`):** **PASS** (`{"status":"ok","service":"paytrack-backend"}`).
- **Host Access on Port `8002` (`http://127.0.0.1:8002/api/v1/health`):** **BLOCKED** (timed out / `WinError 10013` because Windows WinNAT reserves `7928-8027`).
- **Frontend & Reverse Proxy (`http://127.0.0.1:3001/`):** **PASS**
  - `GET /` -> HTTP `200`
  - `GET /api/v1/health` -> HTTP `200` (`{"status":"ok","service":"paytrack-backend"}`)
  - Unauthenticated `GET /api/v1/auth/me` & `GET /api/v1/qr/configs` -> `401` JSON auth error via Nginx
  - `frontend-1` logs confirm live browser `/api/v1/providers` `200` responses; zero 5xx or application errors across `backend`, `frontend`, `celery_worker`, and `celery_beat`.
- **Database, Store & QR Integrity (`psql`):** **PASS** — `alembic_version = c5d8e1a2b3f4`, `stores = 1`, `receiving_accounts = 2`, `qr_configurations = 5`, `transactions = 25`, `notification_jobs = 3` (all unchanged).
- **Compose Regression (`docker compose config --quiet` & `test_docker_healthchecks.py`):** **PASS**.

---

## 5. Remaining Limitations & Confirmation

- **Direct Host Access on `127.0.0.1:8002`:** Remains blocked on this Windows host until Windows releases TCP exclusion range `7928 - 8027` (e.g., via elevated `net stop winnat` / `net start winnat` + host reboot or mapping an unexcluded host port above `10000` if direct host API access is needed without Nginx on `:3001`).
- **Data & Payment Safety Confirmation:** No real payment was made, no financial data or QR configurations were altered, and no Git commits or volume deletions were performed.

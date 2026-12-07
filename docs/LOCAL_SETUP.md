# Local Setup Guide (Windows 11)

## Option A: Isolated Docker Compose
PayTrack is configured with isolated host ports and dedicated Docker resources so it never conflicts with other local projects (`cloudpulse` on 5173/8000/5432/6380, `cloudpulse-staging` on 5174/8001/5433/6381, `fixvox` on 3000):

- **Frontend (Nginx):** `http://localhost:3001` (`3001:80`)
- **Backend (FastAPI):** `http://localhost:8002` (`8002:8000`)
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

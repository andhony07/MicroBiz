# Local Setup Guide (Windows 11)

## Option A: Docker Compose (Recommended)
1. Ensure Docker Desktop is running.
2. Copy `.env.example` to `.env` and update secrets.
3. Run:
   ```powershell
   docker compose up --build
   ```
4. Seed initial owner, store, and demo data:
   ```powershell
   docker compose exec backend python -m app.seed
   ```

## Option B: Standalone Local Development (Without Docker)
1. **Backend:**
   ```powershell
   cd backend
   .\.venv\Scripts\python.exe -m alembic upgrade head
   .\.venv\Scripts\python.exe -m app.seed
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
   ```
2. **Frontend:**
   ```powershell
   cd frontend
   npm run dev
   ```
3. Open `http://localhost:5173` and sign in with the seeded owner credentials from `.env.example` (`owner@paytrack.in` / `ChangeMe!PayTrack2026`).

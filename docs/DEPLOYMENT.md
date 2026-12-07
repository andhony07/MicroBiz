# Cloud & Docker Deployment Guide

## Isolated Container Architecture
- Compose project name: `paytrack`
- Network: `paytrack_default` (isolated bridge network)
- Volumes: `paytrack_postgres_data`, `paytrack_backend_uploads`
- Host ports: `3001` (Frontend Nginx) and `8002` (Backend FastAPI). PostgreSQL (`postgres:5432`) and Redis (`redis:6379`) remain internal to `paytrack_default`.
- Frontend API routing: Built with `VITE_API_BASE_URL=/api/v1` (same-origin relative path), proxied by Nginx (`infrastructure/docker/nginx.conf`) to `http://backend:8000` using Docker DNS resolver `127.0.0.11`.

## Production Deployment Checklist
- Deploy behind an HTTPS-terminating reverse proxy (Caddy, Nginx + Certbot, or Cloud Load Balancer).
- Set `APP_ENV=production`, `DEBUG=false`, a unique 64-char `SECRET_KEY`, a dedicated Fernet `ENCRYPTION_KEY`, and production `CORS_ORIGINS`.
- Never use default `.env.example` credentials in production.
- Run `alembic upgrade head` before starting `uvicorn`, `celery worker`, and `celery beat`.

## PostgreSQL Backup & Restore
```bash
# Backup
docker compose exec postgres pg_dump -U paytrack_user paytrack > paytrack_backup.sql

# Restore
cat paytrack_backup.sql | docker compose exec -T postgres psql -U paytrack_user -d paytrack
```

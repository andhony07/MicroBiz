# Cloud Deployment & Backup Guide

## Production Deployment
- Deploy behind an HTTPS-terminating reverse proxy (Caddy, Nginx + Certbot, or Cloud Load Balancer).
- Set `APP_ENV=production`, `DEBUG=false`, a 64-char random `SECRET_KEY`, a dedicated Fernet `ENCRYPTION_KEY`, and production `CORS_ORIGINS`.
- Run `alembic upgrade head` before starting `uvicorn`, `celery worker`, and `celery beat`.

## PostgreSQL Backup & Restore
```bash
# Backup
docker compose exec postgres pg_dump -U paytrack_user paytrack > paytrack_backup.sql

# Restore
cat paytrack_backup.sql | docker compose exec -T postgres psql -U paytrack_user -d paytrack
```

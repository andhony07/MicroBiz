"""PayTrack FastAPI application entrypoint with security middleware and v1 routes."""

import time
from collections import defaultdict
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1 import (
    analytics,
    audit,
    auth,
    ledger,
    messaging,
    notifications,
    operations,
    providers,
    qr,
    reconciliation,
    reports,
    stores,
    transactions,
)
from app.core.config import get_settings
from app.core.database import Base, SessionLocal, engine
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.services.auth_service import ensure_owner_role_and_user

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(debug=settings.debug)
    # Ensure schema exists in local dev/test SQLite mode; in Postgres Alembic runs migrations.
    if settings.database_url.startswith("sqlite"):
        Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        ensure_owner_role_and_user(
            db,
            email=settings.seed_owner_email,
            password=settings.seed_owner_password,
            full_name=settings.seed_owner_name,
        )
    logger.info("paytrack_startup_complete", env=settings.app_env, demo_mode=settings.demo_mode_enabled)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="PayTrack API",
        version="1.0.0",
        description="Production-grade UPI Payment Management & Business Intelligence Platform",
        lifespan=lifespan,
    )

    register_exception_handlers(app)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-PayTrack-Signature"],
    )

    rate_buckets: dict[str, list[float]] = defaultdict(list)

    @app.middleware("http")
    async def security_and_rate_limit_middleware(request: Request, call_next) -> Response:
        # Request size limit check
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                parsed_len = int(content_length)
            except ValueError:
                return JSONResponse(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    content={"error": {"code": "invalid_content_length", "message": "Invalid Content-Length header"}},
                )
            if parsed_len > settings.max_upload_bytes + (1024 * 1024):
                return JSONResponse(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    content={"error": {"code": "payload_too_large", "message": "Request payload exceeds limit"}},
                )

        # Basic per-IP rate limiting with stale bucket cleanup
        client_ip = request.client.host if request.client else "unknown"
        now = time.monotonic()
        window_start = now - 60.0
        timestamps = [t for t in rate_buckets.get(client_ip, []) if t > window_start]
        if len(timestamps) >= settings.rate_limit_per_minute:
            rate_buckets[client_ip] = timestamps
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={"error": {"code": "rate_limit_exceeded", "message": "Rate limit exceeded"}},
            )
        timestamps.append(now)
        rate_buckets[client_ip] = timestamps
        if len(rate_buckets) > 1000:
            for ip_key in [k for k, v in rate_buckets.items() if not v or v[-1] <= window_start]:
                del rate_buckets[ip_key]

        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        response.headers["Cache-Control"] = "no-store"
        return response

    api_prefix = "/api/v1"

    @app.get(f"{api_prefix}/health", tags=["Health"])
    def health_check() -> dict[str, str]:
        return {"status": "ok", "service": "paytrack-backend"}

    app.include_router(auth.router, prefix=api_prefix)
    app.include_router(stores.router, prefix=api_prefix)
    app.include_router(qr.router, prefix=api_prefix)
    app.include_router(transactions.router, prefix=api_prefix)
    app.include_router(ledger.router, prefix=api_prefix)
    app.include_router(operations.categories_router, prefix=api_prefix)
    app.include_router(operations.cash_closings_router, prefix=api_prefix)
    app.include_router(operations.suppliers_router, prefix=api_prefix)
    app.include_router(providers.router, prefix=api_prefix)
    app.include_router(reconciliation.router, prefix=api_prefix)
    app.include_router(notifications.router, prefix=api_prefix)
    app.include_router(messaging.router, prefix=api_prefix)
    app.include_router(analytics.router, prefix=api_prefix)
    app.include_router(reports.router, prefix=api_prefix)
    app.include_router(audit.router, prefix=api_prefix)

    return app


app = create_app()

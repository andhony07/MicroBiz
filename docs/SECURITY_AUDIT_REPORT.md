# PayTrack Security Audit Report

**Audit Date:** 2026-12-07

## 1. Security Controls Inspected & Verified
- **Authentication & Password Hashing:** `bcrypt` (12 rounds), account lockout after 5 failed attempts for 15 minutes.
- **JWT & Session Management:** `HS256` access tokens (30m) + rotating refresh tokens (7d) with `jti` persisted in `user_sessions`. `/auth/logout` and `/auth/revoke-all` immediately invalidate active tokens.
- **RBAC:** `require_role("owner")` blocks `staff` role with `403 Forbidden` on owner endpoints.
- **Secret Encryption & Redaction:** Provider secrets encrypted at rest with Fernet (`ENCRYPTION_KEY` in environment, never in DB). `structlog` redacts sensitive keys; API responses return masked hints (`****1234`) only.
- **HTTP Security Headers:** `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`, `Cache-Control: no-store`.
- **XSS & SQLi:** All ORM queries use SQLAlchemy parameterized queries; frontend uses React JSX escaping with zero `dangerouslySetInnerHTML`.

## 2. Vulnerabilities Found & Remediated

| Severity | Finding | Location | Remediation |
| :--- | :--- | :--- | :--- |
| **High** | Cross-tenant audit log leak (`AuditLog.store_id.is_(None)` exposed global failed login events across tenants) | `backend/app/api/v1/audit.py` | Scoped `store_id.is_(None)` to `AuditLog.user_id == current_user.id`. Verified with cross-tenant test. |
| **High** | `RequestValidationError` handler crashed with `500 TypeError` on Pydantic `ValueError` validators | `backend/app/core/exceptions.py` | Wrapped `exc.errors()` with `jsonable_encoder(...)` so invalid inputs cleanly return `422`. |
| **Medium** | Store logo upload checked extension only, not image binary content | `backend/app/services/store_service.py` | Added `PIL.Image.open(...).verify()` check; fake `.png` files now return `422`. |
| **Medium** | `preview-headers` endpoint lacked extension and upload size limits | `backend/app/api/v1/reconciliation.py` | Enforced `.csv` extension and `max_upload_bytes` check. |
| **Medium** | Malformed `Content-Length` header caused unhandled `ValueError`; rate limiter buckets grew unboundedly | `backend/app/main.py` | Added `400` response for non-integer `Content-Length` and stale IP bucket pruning. |

## 3. Remaining Security Considerations
- Rate limiting uses an in-memory per-process dictionary (`rate_buckets`); for multi-worker production deployments, back this with Redis.
- Ensure `.env` in production replaces all `.env.example` placeholder `SECRET_KEY`, `ENCRYPTION_KEY`, and `SEED_OWNER_PASSWORD` values.

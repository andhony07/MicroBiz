# Security Architecture

- **Password Hashing:** `bcrypt` (12 rounds).
- **JWT & Session Revocation:** Short-lived access tokens (30m) and rotating refresh tokens (7d) tracked by `jti` in `user_sessions` for immediate logout and `/auth/revoke-all`.
- **Brute-Force Lockout:** Configurable `AUTH_MAX_FAILED_ATTEMPTS` (default 5) locks the account for `AUTH_LOCKOUT_MINUTES` (default 15).
- **RBAC:** `require_role("owner")` enforces least privilege on administrative and financial mutation endpoints.
- **Encryption at Rest:** Provider secrets are encrypted with Fernet (`ENCRYPTION_KEY` stored outside the database).
- **Secret Redaction:** `structlog` processor redacts sensitive keys (`password`, `token`, `secret`, `api_key`, `pin`, `otp`, etc.) from all logs; API responses return masked hints only.
- **HTTP Hardening:** `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Cache-Control: no-store`, strict CORS, rate limiting, and upload size/extension validation.

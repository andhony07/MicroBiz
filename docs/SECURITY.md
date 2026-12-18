# Security Architecture

- **Password Hashing:** `bcrypt` (12 rounds).
- **JWT & Session Revocation:** Short-lived access tokens (30m) and rotating refresh tokens (7d) tracked by `jti` in `user_sessions` for immediate logout and `/auth/revoke-all`.
- **Brute-Force Lockout:** Configurable `AUTH_MAX_FAILED_ATTEMPTS` (default 5) locks the account for `AUTH_LOCKOUT_MINUTES` (default 15).
- **RBAC:** `require_role("owner")` enforces least privilege on administrative and financial mutation endpoints.
- **Encryption at Rest:** Provider secrets are encrypted with Fernet (`ENCRYPTION_KEY` stored outside the database).
- **Secret Redaction & Audit Privacy:** `structlog` processor redacts sensitive keys (`password`, `token`, `secret`, `api_key`, `pin`, `otp`, `private_key`, `vapid_private_key`, `p256dh`, `auth_secret`, etc.) from all logs; API responses return masked hints only; reconciliation batch audit events log aggregate counts without raw statement narration PII.
- **Notification, Web Push & Webhook Security:** Owner-only `require_role("owner")` and store-ownership guards protect all notification preferences, phone destinations, push subscriptions, and retry endpoints; Push endpoints require HTTPS and reject loopback/private/link-local hosts (SSRF protection); private VAPID keys stay server-side only; Meta WhatsApp delivery webhooks verify `X-Hub-Signature-256` (`WHATSAPP_APP_SECRET`) using constant-time HMAC-SHA256; template parameters strip control characters and newlines.
- **CSV Upload & Export Protection:** Strict `.csv` extension check, byte-size cap (`MAX_UPLOAD_SIZE_MB`), row-count cap (`MAX_CSV_ROWS=5000`), receiving-account store ownership validation (`_resolve_store_receiving_account`), and spreadsheet formula-injection escaping (`csv_safe_cell`) on textual CSV exports while preserving numeric `Decimal` precision.
- **HTTP Hardening:** `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Cache-Control: no-store`, strict CORS, rate limiting, and upload size/extension validation.

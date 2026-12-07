# Database Schema

PayTrack uses 18 normalized tables managed via Alembic (`backend/migrations/versions/`):

1. `roles` & `users` & `user_sessions` — RBAC roles (`owner`, `staff`), bcrypt password hashes, lockout counters, and JTI-based session revocation.
2. `stores` & `receiving_accounts` — Store metadata, `demo_mode_enabled` flag, and owner-configured receiving UPI/bank accounts (never storing raw PINs/passwords).
3. `payment_providers` & `provider_credentials` — Integration status and Fernet-encrypted secrets (encryption key kept outside the DB in `ENCRYPTION_KEY`).
4. `transactions` & `transaction_evidence` — Fixed-precision `Numeric(14, 2)` amounts, composite unique constraint `(store_id, external_utr, is_demo)`, unique `(store_id, idempotency_key)`, and immutable evidence records.
5. `reconciliation_batches` & `reconciliation_records` — SHA-256 deduplicated statement imports and row-by-row matching/classification records.
6. `notification_recipients`, `notification_preferences`, `notification_jobs`, `notification_delivery_logs` — Multi-recipient phone numbers, opt-in state, retry queue, and immutable delivery logs.
7. `qr_configurations`, `reports`, `audit_logs` — Saved UPI QR configurations, generated report metadata, and immutable security/financial audit logs.

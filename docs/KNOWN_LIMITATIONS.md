# PayTrack — Known Limitations & External Boundaries

**Last Updated:** 2026-12-10 (Post-Stage 6 Verified Payment Event Notifications)

---

## 1. External Credential & Payment Network Limitations
1. **Personal UPI QR vs. Merchant API:** A direct personal UPI QR (e.g., pointing to a family savings account) does **not** emit real-time bank transaction webhooks. Without an officially onboarded bank/aggregator merchant API (`OfficialBankAPIAdapter`), payment confirmation relies on **Bank Statement CSV Import** or **Manual Reconciliation**.
2. **SMS & WhatsApp Live Delivery:** `DLTSMSAdapter` and `WhatsAppCloudAdapter` require authorized external credentials (registered Indian DLT Entity ID, Template IDs, Sender ID, SMS Gateway API key, and Meta WhatsApp Business Cloud Phone Number ID + Access Token). Without these, `/api/v1/notifications/gateway-status` honestly reports `configured: false` and live delivery is **BLOCKED**.
3. **Browser Web Push Live Delivery:** `WebPushAdapter` implements full RFC 8291 (`aes128gcm`) and RFC 8292 (`VAPID` ES256) with `frontend/public/sw.js`, but requires `VAPID_PUBLIC_KEY` and `VAPID_PRIVATE_KEY` configured in `.env` plus an HTTPS origin in production (browsers permit `http://localhost` for local testing). Without VAPID keys, `/api/v1/notifications/gateway-status` reports `push.configured: false` and verified `payment.confirmed` alerts stay in the owner's in-app inbox.
3. **Real UPI App Compatibility:** Standard NPCI `upi://pay` URIs are generated and URI-validated, and exported PNG/A4/Stand dimensions are verified, but end-to-end scanning with live Google Pay / PhonePe / Paytm apps and ₹1 settlement must be performed by the store owner before printing physical counter signage.

---

## 2. Environment & Remaining Software Limitations
5. **Docker Hub BuildKit TLS Proxy on Host:** Default Docker BuildKit (`DOCKER_BUILDKIT=1`) hits `x509: certificate signed by unknown authority` against `auth.docker.io` on this host. Rebuilding PayTrack images using the legacy builder (`DOCKER_BUILDKIT=0`, `COMPOSE_DOCKER_CLI_BUILD=0`) succeeded without disabling TLS or installing custom certificates, and all six PayTrack containers + Alembic migration `e7a2b4d8f901` are synchronized and healthy.
5. **Notification Delivery Uncertainty Boundary:** External SMS/WhatsApp providers do not guarantee idempotency keys across unknown mid-request worker crashes. When a worker claim in `sending` exceeds `notification_stale_sending_seconds` (300s), PayTrack moves the job to `delivery_uncertain` rather than blindly auto-resending externally; an owner must explicitly resolve it via `/api/v1/notifications/jobs/{id}/resolve` or resend via `/api/v1/notifications/jobs/{id}/retry?confirm_uncertain=true`.
6. **Real-Device Physical UPI Camera Scan:** Automated `zxing-cpp` QR decoding verifies that exported PNG, centered-logo PNG, A4 Poster, and Counter Stand images decode back to exact NPCI `upi://pay` URIs, but live scanning via Google Pay / PhonePe / Paytm hardware apps and ₹1 settlement verification remain manual pre-print checks for the store owner.
7. **In-Memory Rate Limiter (`P3`):** `rate_buckets` in `backend/app/main.py` is process-local; multi-worker production deployments should back rate limiting with Redis.
8. **Future Extension Placeholders:** `AndroidCompanionAdapter`, `TelegramBotAdapter`, and `XLSX`/`PDF` statement parsers are architectural stubs only.
9. **Windows Application Control Note:** On Windows hosts with strict App Control blocking unsigned `.pyd` extensions in `.venv`, `requirements.txt` pins `sqlalchemy>=2.0.35,<2.1` for pure-Python execution, and `pytest` uses isolated SQLite instead of `psycopg_binary`. Live PostgreSQL migrations run inside the Docker `backend` container.
10. **Family / Mother's Receiving Account Operational Prerequisite:** If collections are routed to a family member's bank account (such as the owner's mother's account), PayTrack cannot verify account-holder consent or commercial terms-of-service compliance programmatically. The owner must obtain explicit consent, verify bank terms permit retail collections, and perform a live ₹1 test transfer before daily pilot use.

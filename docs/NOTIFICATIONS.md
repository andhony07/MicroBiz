# Notifications (SMS & WhatsApp)

## Architecture
- **SMS (`DLTSMSAdapter`):** Supports Indian DLT-registered gateways (`SMS_API_URL`, `SMS_API_KEY`, `SMS_SENDER_ID`, `SMS_DLT_ENTITY_ID`, confirmed/detected template IDs).
- **WhatsApp (`WhatsAppCloudAdapter`):** Uses the official Meta WhatsApp Business Cloud API (`WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_ACCESS_TOKEN`, approved template names) and enforces recipient `whatsapp_opted_in`.
- **Celery Workers & Retries:** Failed deliveries enter `retrying` state with exponential backoff (`60 * 2^(attempt-1)` seconds) and record every attempt in `notification_delivery_logs`.

## Safety Rules
- **Demo Mode Isolation:** Transactions with `is_demo=true` **never** trigger real SMS or WhatsApp messages.
- **Confirmed vs Detected Copy:** Unverified detections explicitly state *"Verification pending. Do not treat this as confirmed revenue."*
- **Secret Protection:** API keys and tokens are read from environment variables and never returned to the frontend or written to logs.

# Verified Payment Notifications (Browser Push, WhatsApp & SMS)

## Event Architecture (`payment.confirmed`)
- **Transactional Outbox:** Whenever a live transaction transitions into `confirmed` or `settled` via explicit confirmation (`review_reconciliation_record`, `update_transaction_status`, or signed `bank_api` webhook), `record_payment_confirmed_outbox_event` writes a `NotificationOutboxEvent` (`event_key = payment.confirmed:<transaction_id>`) inside the **same database transaction**.
- **Strict Gating:** CSV preview, raw CSV upload/auto-matching without owner confirmation, rejected matches, ambiguous matches, duplicate CSV re-imports, re-confirmations, refunds/reversals, and demo records never emit `payment.confirmed`.
- **Safe Payloads:** Alerts include store name, verified INR amount, IST confirmation timestamp, masked UTR (`****1234`), masked receiving account label (`****4321`), verification source (`bank statement reconciliation`), and PayTrack route (`/transactions/<id>`), never bank logins or full account numbers.

## Channels
- **Browser Web Push (`WebPushAdapter`):** Uses pure-Python RFC 8291 (`aes128gcm`) encryption + RFC 8292 (`VAPID` ES256) with `frontend/public/sw.js`. Permission is requested only when the owner clicks **Request Push Permission & Register Device**. Expired endpoints (`404`/`410`) are automatically deactivated.
- **WhatsApp (`WhatsAppCloudAdapter`):** Official Meta WhatsApp Business Cloud API (`WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_ACCESS_TOKEN`, Meta-approved templates, explicit `whatsapp_opted_in`), plus `X-Hub-Signature-256` delivery status webhook (`/api/v1/notifications/webhooks/whatsapp`) to distinguish `sent` from `delivered`.
- **SMS (`DLTSMSAdapter`):** Provider-abstracted Indian TRAI DLT-compliant SMS adapter (`SMS_PROVIDER`, `SMS_API_URL`, `SMS_API_KEY`, `SMS_SENDER_ID`, `SMS_DLT_ENTITY_ID`, `SMS_DLT_TEMPLATE_CONFIRMED_ID`). Live SMS incurs third-party gateway and DLT charges.

## Delivery Reliability & Isolation
- **Idempotency:** Unique `dedupe_key` on `notification_jobs` + `uq_outbox_txn_event_type` on `notification_outbox_events` prevent duplicate notifications across concurrent workers or duplicate Celery deliveries.
- **Failure Isolation:** Notification delivery failures enter `retrying` (bounded exponential backoff) or `failed` or `delivery_uncertain`, and **never** modify financial transaction status.
- **Demo Mode Isolation:** Transactions with `is_demo=true` never create outbox events or send external alerts.

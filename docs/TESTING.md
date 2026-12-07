# Testing Guide

## Backend (`pytest`)
```powershell
backend\.venv\Scripts\python.exe -m pytest backend/tests -v --tb=short
```
Covers:
- Unit: UPI QR URI validation & rendering, IST timezone boundaries, Decimal precision, pending exclusion.
- Integration: Duplicate UTR & idempotency rejection, status transitions, CSV bank statement reconciliation, HMAC webhook verification, notification formatting, simulated SMS/WhatsApp failure & retry, CSV/PDF reports.
- Security: Lockout after 5 failed logins, JWT refresh rotation, session revocation, RBAC, secret redaction, malicious file upload rejection.

## Frontend (`npm run build` & Playwright E2E)
```powershell
cd frontend
npm run build
npx playwright test
```

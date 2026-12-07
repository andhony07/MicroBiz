# QR Studio Inline Receiving Account Editing — Engineering Report

**Date:** 2026-12-07

---

## 1. Root Cause of Original Limitation
1. **Frontend (`frontend/src/features/qr-studio/QRStudioPage.tsx`):** QR Studio rendered a read-only Receiving Account `<Select>` dropdown with no **Edit Account** action or inline form. Users could only create new accounts on `StoreProfilePage` and could not edit existing accounts anywhere in the UI.
2. **Backend Schema (`backend/app/schemas/store.py`):** `ReceivingAccountUpdate` lacked `@field_validator` checks for `upi_id`, `ifsc_code`, `account_number_last4`, and `merchant_category_code`, and permitted `is_verified` to be sent alongside account edits.
3. **Backend Service (`backend/app/services/store_service.py`):** `update_receiving_account()` did not invalidate `is_verified` when beneficiary/UPI identity fields changed.

---

## 2. Files Changed
- `backend/app/schemas/store.py`: Extracted shared UPI VPA, IFSC, last-4, and MCC validators and applied them to both `ReceivingAccountCreate` and `ReceivingAccountUpdate`, plus whitespace trimming.
- `backend/app/services/store_service.py`: Updated `update_receiving_account()` to reject `is_verified=True` when identity fields are edited, automatically reset `is_verified=False` whenever `upi_id`, `account_holder_name`, `bank_name`, `account_number_last4`, `ifsc_code`, or `merchant_category_code` changes, and record `updated_fields` + `verification_invalidated` in `AuditLog`.
- `frontend/src/features/qr-studio/QRStudioPage.tsx`: Added **Edit Account** button beside the Receiving Account selector, verification status badge, unverified warning banner, inline React Hook Form + Zod edit panel (prefilled, Cancel discards changes, Save disabled when `!isDirty` or `isPending`, beneficiary preview before saving), and automatic QR preview/payload refresh on save.
- `frontend/vite.config.ts`: Added `VITE_API_PROXY_TARGET` override (defaulting to `http://localhost:8002`) for isolated E2E testing.
- `backend/tests/conftest.py`: Pinned `DATABASE_URL` to isolated SQLite for `pytest` on Windows.
- `backend/tests/integration/test_receiving_account_edit.py`: Added integration & security tests for editing, validation, verification invalidation, forgery rejection, cross-tenant/staff blocks, audit logging, and QR payload refresh.
- `frontend/e2e/paytrack.spec.ts`: Expanded Playwright E2E test to cover inline Edit Account, Cancel, validation errors, Save, and refreshed QR URI on desktop and mobile.

---

## 3. API & Security Behavior
- **Endpoint Reused:** `PATCH /api/v1/stores/current/accounts/{account_id}`
- **Authorization & Tenant Isolation:** Enforces `require_role("owner")` and `ReceivingAccount.store_id == store.id`. Staff (`403`) and other store owners (`404`) are rejected.
- **Verification Invalidation:** Changing `upi_id`, `account_holder_name`, `bank_name`, `account_number_last4`, `ifsc_code`, or `merchant_category_code` automatically revokes `is_verified = False`. Attempting to pass `is_verified=True` in the same edit payload returns `422`.
- **Audit Logging:** Records `receiving_account.updated` with authenticated `user_id`, `store_id`, `resource_id`, `updated_fields`, and `verification_invalidated` (no PINs/passwords/OTPs).

---

## 4. Verification Results & Remaining Limitations
- **Backend `pytest`:** `22 passed, 0 failed` (run against isolated SQLite in-test DB).
- **Frontend Production Build (`npm run build`):** `tsc -b && vite build` passed with 0 errors.
- **Docker PostgreSQL & Health:** `docker compose exec backend alembic current` confirmed `925a55abc619 (head)` on PostgreSQL and `{"status":"ok","service":"paytrack-backend"}`; `cloudpulse`, `cloudpulse-staging`, and `fixvox` remain running and untouched.
- **Remaining Limitation:** `docker compose build` could not pull base image metadata from `auth.docker.io` due to a host TLS certificate proxy (`x509: certificate signed by unknown authority`), so the running Docker containers still hold the pre-edit image until rebuilt in an environment with Docker Hub TLS trust. All new code was verified via `pytest`, `npm run build`, and Playwright against live local `uvicorn` + `vite`.

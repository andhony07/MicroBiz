# PayTrack — Stage 5: CSV-First Payment Verification & Store Pilot Readiness Report

**Project:** `E:\Projects\PayTrack`  
**Milestone:** Stage 5 — CSV-First Payment Verification & Store Pilot Readiness  
**Database Revision:** `d6f1a9c3e2b0` (upgraded cleanly from `c5d8e1a2b3f4`)  
**Scope:** Existing Google Pay / UPI QR workflow preserved; **Bank Statement CSV Import & Reconciliation** hardened as the primary payment verification mechanism with zero payment gateway or unofficial scraping.

---

## 1. Independent Gap Audit Summary

| Severity | Finding | Resolution in Stage 5 |
| :--- | :--- | :--- |
| **P0** | None found | Core Decimal INR, IST boundaries, atomic reconciliation, RBAC, and CSV formula escaping from Stages 2–4 remained intact. |
| **P1** | Statement batches were not scoped to a specific `receiving_account_id`; UTRs belonging to another account or wrong account could match without account verification. | Added `receiving_account_id` FK on `reconciliation_batches`, store-scoped account validation, cross-account UTR flagging (`suggested_match` / `45.00` confidence), and `confirm_match` cross-account guard. |
| **P1** | CSV importer lacked delimiter auto-detection (`;`, `\t`, `\|`), explicit date-format selection with ambiguous `DD/MM` vs `MM/DD` flagging, opening/closing balance consistency validation, max-row bounds (`max_csv_rows`), and raised silent skips for zero/missing amounts. | Extended `CSVStatementParser` (`date_format`, multi-delimiter sniffing, ambiguous date counter, `max_csv_rows=5000`, explicit `StatementParseError` on missing/zero amounts, and `balance_consistent` / `balance_discrepancy` math). |
| **P2** | Records lacked an explicit human-readable `match_reason` and a dedicated `"reject"` review action; Integration Settings did not emphasize CSV-first mode; QR Studio / Store Profile lacked family/mother receiving-account consent notice. | Added `match_reason` column & explanations, `action: "reject"` (`match_status = "rejected"`), `IntegrationsPage` CSV-first primary banner + confirmation checkbox for optional Bank API, and consent prerequisite banners in `StoreProfilePage` and `QRStudioPage`. |

---

## 2. Database & Migration Verification

- **Pre-Stage-5 PostgreSQL Backup:** `E:\Projects\PayTrack\backups\paytrack_pre_stage5_20261209.dump` (`62,053` bytes, `140` archive entries verified with `pg_restore --list`).
- **Alembic Cycle (Isolated SQLite):** Verified `upgrade head` -> `downgrade c5d8e1a2b3f4` -> `upgrade head` (`d6f1a9c3e2b0 (head)`).
- **Live PostgreSQL Migration:** `c5d8e1a2b3f4 -> d6f1a9c3e2b0` (`add receiving_account_id to reconciliation_batches and match_reason to reconciliation_records`) applied cleanly before container sync.
- **Preserved Live Records:**
  - `stores`: `1`
  - `receiving_accounts`: `2`
  - `qr_configurations`: `5`
  - `transactions`: `25`
  - `notification_jobs`: `3`
  - `reconciliation_batches`: `0`
  - Existing GPay UPI QR configurations and receiving UPI ID details remained untouched.

---

## 3. Code Changes Implemented

### Backend
- `backend/app/core/config.py`: Added `max_csv_rows: int = 5000` and `reconciliation_window_hours: int = 24`.
- `backend/app/integrations/bank_statements/base.py`: Extended `StatementParseResult` with `delimiter`, `ambiguous_date_rows`, `balance_consistent`, `balance_discrepancy`, `total_credits`, `total_debits`.
- `backend/app/integrations/bank_statements/csv_parser.py`: Implemented delimiter sniffing (`,`, `;`, `\t`, `|`), `date_format` (`auto_dmy`, `dmy`, `mdy`, `ymd`) with ambiguous `DD/MM` vs `MM/DD` counter, UTF-8/BOM handling, quoted narration support, non-silent row error reporting, `max_csv_rows` enforcement, and opening/closing balance consistency validation.
- `backend/app/models/reconciliation.py` & `backend/migrations/versions/d6f1a9c3e2b0_add_recon_account_and_match_reason.py`: Added `receiving_account_id` on `reconciliation_batches` and `match_reason` on `reconciliation_records`.
- `backend/app/schemas/reconciliation.py`: Updated `CSVPreviewOut`, `ReconciliationBatchOut`, `ReconciliationRecordOut` (`match_reason`), and `ReconciliationReviewAction.action` (`"reject"`).
- `backend/app/services/reconciliation_service.py`: Added `_validate_date_format`, `_resolve_store_receiving_account`, account-scoped matching, configurable window (`reconciliation_window_hours`), descriptive `match_reason` values, `action == "reject"` state handling (`match_status = "rejected"` without altering unconfirmed transactions), aggregate-only audit metadata, and batch summary credit/debit/balance consistency totals.
- `backend/app/api/v1/reconciliation.py`: Added `receiving_account_id` and `date_format` form parameters on `/preview` and `/import`.

### Frontend
- `frontend/src/types/api.ts`: Extended `CSVPreviewResult`, `ReconciliationBatch`, and `ReconciliationRecord` (`delimiter`, `balance_consistent`, `balance_discrepancy`, `total_credits`, `total_debits`, `ambiguous_date_rows`, `receiving_account_id`, `match_reason`).
- `frontend/src/utils/format.ts`: Styled `"rejected"` status badge cleanly under rose variant.
- `frontend/src/features/reconciliation/ReconciliationPage.tsx`: Added Receiving Bank Account selector, Statement Date Format selector, ambiguous date alert banner, delimiter & credit/debit/balance consistency indicators in preview and batch summary, `match_reason` explanations, linked transaction links, and `Reject` button.
- `frontend/src/features/settings/IntegrationsPage.tsx`: Added active CSV-first primary workflow banner, marked unconfigured adapters as optional future extensions, and gated the optional Official Bank API credential form behind an explicit onboarding confirmation checkbox.
- `frontend/src/features/settings/StoreProfilePage.tsx` & `frontend/src/features/qr-studio/QRStudioPage.tsx`: Added operational prerequisite notice regarding family/mother receiving account consent, bank terms compliance, and strict distinction between QR display and CSV-verified payment confirmation.

### Tests & Documentation
- `backend/tests/integration/test_stage5_csv_first_pilot.py`: Verified multi-delimiter/BOM/quoted CSV parsing, Indian comma numbers, `auto_dmy` vs `mdy` disambiguation, balance consistency & mismatch math, explicit missing/zero amount row errors, `max_csv_rows` enforcement, receiving-account scoping, wrong-account UTR warning & `confirm_match` guard, `reject` review action, non-sale exclusion from confirmed revenue, cross-store 404 isolation, and PII-free audit logs.
- `frontend/e2e/stage5_pilot.spec.ts`: Exercised Stage 5 controls across `desktop` and `mobile`.
- Updated `README.md`, `docs/PAYMENT_INTEGRATION.md`, `docs/SECURITY.md`, `docs/LOCAL_SETUP.md`, `docs/KNOWN_LIMITATIONS.md`, and created `docs/CSV_STATEMENT_RECONCILIATION.md`.

---

## 4. Verification Results

| Check | Outcome | Observed Result |
| :--- | :--- | :--- |
| Isolated Alembic `upgrade -> downgrade -> upgrade` | **PASS** | `c5d8e1a2b3f4 -> d6f1a9c3e2b0 (head)` on sync SQLite. |
| Full Backend `pytest` Suite (`backend/tests`) | **PASS** | **44 passed, 0 failed** (with `--basetemp` on `E:`). |
| `pip check` | **PASS** | `No broken requirements found.` |
| Frontend TypeScript + Vite Production Build (`npm run build`) | **PASS** | Built cleanly (`dist/index.html`, `dist/assets/*.js`, `dist/assets/*.css`). |
| `npm audit` | **PASS** | `found 0 vulnerabilities`. |
| Playwright E2E (`stage4_operations` + `stage5_pilot` on isolated local stack, `desktop` & `mobile`) | **PASS** | **4 passed** (`34.8s`), zero console/page/5xx errors. |
| Docker Compose Config (`docker compose config --quiet`) | **PASS** | Validated cleanly. |
| Docker Image Builds (`DOCKER_BUILDKIT=0`, `COMPOSE_DOCKER_CLI_BUILD=0`) | **PASS** | Rebuilt `backend`, `celery_worker`, `celery_beat`, `frontend`. |
| Live Container Recreation (`--no-deps --force-recreate`) | **PASS** | All 6 PayTrack containers (`backend`, `celery_worker`, `celery_beat`, `frontend`, `postgres`, `redis`) **healthy**. `postgres` & `redis` volumes untouched; `cloudpulse`, `cloudpulse-staging`, and `fixvox` untouched. |
| Live Runtime Endpoints | **PASS** | `http://127.0.0.1:3001/` -> HTTP 200; `http://127.0.0.1:3001/api/v1/health` -> HTTP 200; `http://127.0.0.1:8002/api/v1/health` -> HTTP 200. |
| Playwright Live Docker Smoke Test (`http://127.0.0.1:3001/login`, `desktop` & `mobile`) | **PASS** | **2 passed**, zero console/page/5xx errors. |

---

## 5. Manual Operational Checklist Before Real Store Pilot (Mother's Account)

1. Confirm explicit consent from the owner's mother as account holder and verify her bank's terms permit retail store collections on that savings/current account.
2. Perform an actual ₹1 test scan using Google Pay / PhonePe / Paytm against the saved Store QR to confirm beneficiary name rendering in customer UPI apps and counter stand legibility.
3. Export a real bank statement CSV from her netbanking portal, preview it in **Bank Reconciliation** using the correct **Receiving Bank Account** and **Statement Date Format**, and confirm exact bank header column detection or saved column mapping.
4. Keep Official Bank API, DLT SMS, and Meta WhatsApp integrations unconfigured until formal merchant/DLT onboarding credentials are obtained.
5. Commit working tree changes (`43` modified files + `27` untracked paths) only when ready after your manual review; changes are intentionally left uncommitted per Stage 5 instructions.

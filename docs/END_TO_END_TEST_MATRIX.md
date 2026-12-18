# PayTrack — End-to-End Test Matrix

**Audit Date:** 2026-12-08

| # | Area | Test Case | Expected Result | Actual Result | Status | Evidence | Severity | Recommended Correction |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | Auth | Owner login & JWT issuance | `200` with access & refresh tokens | `200` on isolated `pytest` & Playwright | **PASS** | `pytest` + Playwright | - | - |
| 2 | Auth | Invalid credentials handling | `401` + inline alert in UI | `401` on Docker `:8002` & isolated UI alert | **PASS** | Live Docker probe + `qa_browser_audit` | - | - |
| 3 | Auth | Expired access token rejected | `401 Unauthorized` | `401` returned | **PASS** | `run_qa_suite` (`test_exp`) | - | - |
| 4 | Auth | Refresh token rotation & reuse protection | New pair `200`; old refresh `401` | `200` then `401` | **PASS** | `test_session_revocation_and_refresh_rotation` | - | - |
| 5 | Auth | Session revocation (`logout` / `revoke-all`) | Subsequent `/auth/me` `401` | `204` logout, `401` after | **PASS** | `pytest` + `qa_browser_audit` | - | - |
| 6 | Auth | Unauthorized API access | `401` on `/stores/current` | `401` on live Docker `:8002` | **PASS** | Live Docker probe | - | - |
| 7 | Auth | Staff RBAC restriction | `403` on owner routes & account edit | `403` returned | **PASS** | `test_rbac_blocks_staff_from_owner_routes` | - | - |
| 8 | Security | Cross-tenant store & audit isolation | `404` on Store A resources; auth logs scoped | `404` & scoped logs | **PASS** | `test_cross_tenant_store_and_audit_isolation` | - | - |
| 9 | Security | Account lockout & rate limiting | Lockout after 5 fails; `429` burst | Lockout `401` + `429` triggered | **PASS** | `pytest` + `run_qa_suite` | - | Migrate rate limiter to Redis for multi-worker |
| 10 | Store | Store create/edit & Postgres persistence | Persisted across restarts | `Selvaraj Grocery Store` + 25 txns persisted | **PASS** | `docker compose exec backend` | - | - |
| 11 | Store | Inline Receiving Account edit & re-verification | Persisted, `is_verified` reset to `False` | `is_verified=False`, forgery `422` | **PASS** | `test_receiving_account_edit.py` + Playwright | - | - |
| 12 | Store | PNG logo binary verification | Valid PNG `200`; fake `.png` `422` | `200` valid, `422` fake | **PASS** | `run_qa_suite` + `test_fake_png_logo` | - | - |
| 13 | QR Studio | Static & fixed-amount UPI QR + special chars | Encoded `upi://pay` URI with `am` & `tn` | `am=450.50`, `Milk%2C+Rice+%26+Dal+%231` | **PASS** | `run_qa_suite` + `test_qr_and_upi.py` | - | - |
| 14 | QR Studio | PNG / A4 Poster / Counter Stand exports | Valid PNG sizes (`732x732`, `1240x1754`, `900x1200`) | Exact sizes verified via Pillow | **PASS** | `run_qa_suite` | - | - |
| 15 | QR Studio | QR pixel decoding back to UPI URI | Decoded URI matches generated URI | No QR decoder library installed in `.venv` | **NOT TESTED** | `cv2`/`pyzbar`/`zxingcpp` absent | **P3** | Add `zxing-cpp` dev test dependency in future QA pass |
| 16 | QR Studio | Real UPI app scan compatibility | Verified across GPay/PhonePe/Paytm | External real-world device scan not performed | **NOT TESTED** | No real bank/UPI transaction test allowed | - | Owner performs ₹1 test scan before printing |
| 17 | QR Studio | Stale saved QR download after UPI edit | Old saved configs deactivated or updated | `422` returned on click; card remains listed | **PASS (Safe) / P2 UX** | `run_qa_suite` | **P2** | Deactivate old `QRConfiguration` rows on UPI edit |
| 18 | Transactions | Duplicate UTR & idempotency rejection | `409 Conflict` | `409` returned | **PASS** | `test_duplicate_utr_and_idempotency_rejected` | - | - |
| 19 | Transactions | State machine, refunds, reversals, audit trail | Invalid transitions `422`; audit logged | `422` & `AuditLog` verified | **PASS** | `test_transactions_and_reconciliation.py` | - | - |
| 20 | Transactions | CSV export formula injection neutralization | Leading `=,+,-,@` escaped | Written raw by `csv.writer` | **NOT TESTED (Code Inspection)** | Code inspection of `transaction_service.py` | **P2** | Escape formula prefixes (`'`) in CSV exports |
| 21 | CSV Recon | Valid, negative, parenthesized, 500-row CSV | Debits classified `debit`; 500 rows `201` | 500 rows in `0.22s`; `-450`/`(1200)`=`debit` | **PASS** | `run_qa_suite` + `test_financial_edge_cases.py` | - | - |
| 22 | CSV Recon | Missing cols, duplicate file, >10MB, `.exe` | `422` / `409` / `413` | `422`, `409`, `413` verified | **PASS** | `run_qa_suite` + `qa_browser_audit` | - | - |
| 23 | Analytics | IST boundaries, Decimal, pending/failed/other exclusion | Only confirmed/settled `customer_payment` counted | `100.10+200.20=300.30`; `other_incoming` excluded | **PASS** | `test_analytics_and_decimal.py` + `run_qa_suite` | - | - |
| 24 | Reports | CSV & PDF report generation | Valid CSV & `%PDF` output | Both verified | **PASS** | `test_csv_and_pdf_report_generation` | - | - |
| 25 | Notifications | Duplicate notification dispatch prevention | Re-dispatch creates 0 duplicate jobs | Second call created duplicate `NotificationJob` | **FAIL** | `run_qa_suite` (`j1=1, j2=1`) | **P2** | Add uniqueness/deduplication guard on `(transaction_id, recipient_id, channel, event_type)` |
| 26 | Notifications | Live SMS / WhatsApp delivery | Live message delivered | Unconfigured (`disabled` / `false`) | **BLOCKED** | External DLT & Meta Cloud credentials absent | - | Configure authorized credentials when ready |
| 27 | Docker | All 6 services healthy + Nginx `:3001 -> :8000` | `Up (healthy)` + `200` proxy | All 6 `healthy`; `:3001/api/v1/health` `200` | **PASS** | `docker compose ps` + live probe | - | - |
| 28 | Docker | Standalone `frontend.Dockerfile` healthcheck | Should use `127.0.0.1` | Still uses `http://localhost/` | **FAIL (Code Inspection)** | Inspected `infrastructure/docker/frontend.Dockerfile:15` | **P2** | Change `http://localhost/` to `http://127.0.0.1/` |
| 29 | Dependencies | `pip check` & `npm audit` | Zero high advisories | `pip check` clean; `npm audit` 5 advisories (3 high, 2 mod) | **FAIL** | `npm audit --audit-level=high` | **P2** | Upgrade `react-router-dom`, `zod`, `vite` |
| 30 | Frontend E2E | Desktop & Mobile 12-page workflows + zero 5xx | All pages functional, responsive, 0 `5xx` | 2/2 Playwright E2E + 18/18 browser QA checks passed | **PASS** | `paytrack.spec.ts` + `qa_browser_audit.mjs` | - | - |

# PayTrack — CSV-First Bank Statement Verification & Reconciliation Guide

## Overview

PayTrack treats **bank statement CSV import and reconciliation** as the primary payment verification mechanism for small retail stores using an existing Google Pay / UPI QR. Generating a QR displays payment instructions only; **confirmed revenue** is recorded only after matching or verifying an incoming bank credit against an imported statement (or an officially onboarded bank API).

---

## Operational Workflow (Owner)

1. **Confirm Receiving Account Prerequisite**
   - In **Store Profile**, verify that the selected receiving bank account belongs to the store owner or an explicitly consenting family member (for example, the owner's mother) and complies with the bank's terms for business collections.
   - Never enter UPI PINs, internet banking passwords, OTPs, or Google account credentials anywhere in PayTrack.

2. **Collect Customer Payments via Existing QR**
   - Print or display the QR generated in **QR Studio** for the verified receiving account.
   - Optionally log expected/pending counter sales in **Transactions** (`Pending` status) for high-value bills. Pending transactions do **not** count toward confirmed revenue.

3. **Export Bank Statement CSV**
   - Download the CSV statement from official netbanking for the receiving account.
   - Supported formatting:
     - Delimiters auto-detected: `,` (comma), `;` (semicolon), `\t` (tab), `|` (pipe)
     - Encodings: UTF-8 and UTF-8 with BOM (`\ufeff`)
     - Quoted fields with commas inside narration
     - Indian comma formatting (`1,250.50`, `₹`, `INR`, `Rs.`, `CR`/`DR`, parenthesized debits `(500.00)`)
     - Explicit **Statement Date Format** selector: `auto_dmy` (Indian standard DD/MM/YYYY), `dmy`, `mdy`, `ymd`

4. **Preview & Map Columns**
   - Open **Bank Reconciliation**, choose the **Receiving Bank Account** and **Statement Date Format**, select the `.csv` file, and click **Preview CSV**.
   - Inspect:
     - Auto-detected headers & custom column mapping dropdowns (`Txn Date`, `Value Date`, `Description`, `Credit`, `Debit`, `Single Amount`, `Dr/Cr Type`, `UTR / Ref`, `Balance`)
     - Ambiguous date warning (when dates have both day and month ≤ 12 under `auto_dmy`)
     - `total_credits`, `total_debits`, `opening_balance`, `closing_balance`, and **Balance Consistent** check
     - Explicit row-level parse errors (invalid rows are never silently skipped)

5. **Upload, Reconcile & Review**
   - Click **Upload & Reconcile CSV**. Maximum rows per file is bounded by `MAX_CSV_ROWS` (default `5000`) and size by `MAX_UPLOAD_SIZE_MB` (default `10 MB`).
   - Each row receives an explicit `match_status` and human-readable `match_reason`:
     - **UTR Matched (`matched`):** Exact UTR/RRN match + exact credit amount + matching receiving account (auto-links and confirms `customer_payment`).
     - **Suggested Match (`suggested_match`):** Pending transaction matched by amount + configurable window (`RECONCILIATION_WINDOW_HOURS`, default `24h`), amount mismatch on UTR, reversal keywords with UTR, or UTR belonging to a *different* receiving account — requires explicit **Confirm Match** or **Reject**.
     - **Ambiguous (`ambiguous`):** Multiple pending candidates share the same amount in the matching window — owner picks exact `Txn` ID and clicks **Link Selected**, or **Reject** / **Ignore**.
     - **Unmatched Credit (`unmatched`):** Incoming bank credit with no PayTrack record. **Not** counted in confirmed revenue automatically; owner explicitly chooses **Confirm Sale**, **Non-Sale** (`other_incoming`), or **Ignore**.
     - **Duplicate (`duplicate`):** Duplicate UTR within the same CSV or already confirmed in a prior batch — automatically skipped.
     - **Outgoing Debit (`ignored` / `unmatched` debit):** Debits cannot be confirmed as customer sales; reversals/refunds must be reviewed explicitly.

6. **Verify Exports Safely**
   - Exported CSV reports escape user-controlled textual fields starting with `=`, `+`, `-`, `@`, tab, or carriage return to prevent spreadsheet formula injection while preserving raw numeric monetary values (`Decimal(14, 2)`).

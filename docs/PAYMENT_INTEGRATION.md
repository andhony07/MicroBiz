# Payment Integration & Onboarding the Receiving Account

## Onboarding the Owner's / Mother's Receiving Account Safely

1. Sign in as the store `owner` and open **Store Profile**.
2. Confirm the **Operational Prerequisite**: if the receiving bank account belongs to another family member (e.g., the owner's mother), obtain explicit account-holder consent and verify that the bank's account terms permit retail collections.
3. Add a **Receiving Account** with:
   - Account Label (e.g., `Mother's Primary Bank Account`)
   - Exact **Beneficiary Name** as registered with the bank
   - Verified **UPI ID** (e.g., `name@okaxis`, `name@sbi`)
   - Bank Name, Last 4 digits of account number, and IFSC code
4. **Never** enter UPI PINs, internet banking passwords, OTPs, or Google account credentials anywhere in PayTrack.
5. Perform a ₹1 test transfer to confirm the beneficiary name displayed in customer UPI apps matches, then click **Mark Verified**.

## Integration Modes

| Mode | Active by Default? | Notes |
| :--- | :--- | :--- |
| **Bank Statement CSV Import (Primary)** | Yes | Primary verification workflow for existing GPay / UPI QR collections. Scoped per receiving account with delimiter auto-detection, explicit date disambiguation, balance consistency validation, duplicate UTR rejection, and `match_reason` auditability. Explicitly confirming a match or incoming credit atomically emits a single `payment.confirmed` outbox event for owner notifications. |
| **Manual Reconciliation** | Yes | Record pending intents or confirm/reject ambiguous rows against bank statements (`action: "reject"` leaves pending transactions unconfirmed and triggers zero notifications). |
| **Official Bank / Aggregator API** | No (unconfigured) | Uses `OfficialBankAPIAdapter` with HMAC-SHA256 webhook verification (`X-PayTrack-Signature`); requires formal merchant onboarding and confirmation in Integration Settings. |
| **Android Notification Companion** | No (stub only) | Future extension only; would only emit unverified `detected` hints, never confirmed revenue. |

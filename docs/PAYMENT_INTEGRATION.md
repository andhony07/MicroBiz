# Payment Integration & Onboarding the Receiving Account

## Onboarding the Owner's / Mother's Receiving Account Safely

1. Sign in as the store `owner` and open **Store Profile**.
2. Add a **Receiving Account** with:
   - Account Label (e.g., `Mother's Primary Bank Account`)
   - Exact **Beneficiary Name** as registered with the bank
   - Verified **UPI ID** (e.g., `name@okaxis`, `name@sbi`)
   - Bank Name, Last 4 digits of account number, and IFSC code
3. **Never** enter UPI PINs, internet banking passwords, or OTPs anywhere in PayTrack.
4. Perform a ₹1 test transfer to confirm the beneficiary name displayed in customer UPI apps matches, then click **Mark Verified**.

## Integration Modes

| Mode | Works Without External Credentials? | Notes |
| :--- | :--- | :--- |
| **Bank Statement CSV Import** | Yes | Upload downloaded bank statement CSVs to match UTRs and confirm verified revenue. |
| **Manual Reconciliation** | Yes | Record pending intents and confirm against bank passbook/statement. |
| **Official Bank / Aggregator API** | No (requires onboarding) | Uses `OfficialBankAPIAdapter` with HMAC-SHA256 webhook verification (`X-PayTrack-Signature`). |
| **Android Notification Companion** | Documented future extension | Would only emit unverified `detected` hints, never confirmed revenue. |

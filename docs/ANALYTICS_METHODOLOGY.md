# Analytics Methodology

All analytics are computed in `backend/app/analytics/engine.py` independently of frontend charts.

## Rules & Definitions
1. **Timezone:** All calendar boundaries (`today`, `yesterday`, `this_week`, `this_month`, hourly `00:00..23:00`, day-of-week) are evaluated in `Asia/Kolkata` (IST).
2. **Arithmetic:** Pure `Decimal` (`Numeric(14, 2)`), rounded to `0.01`. Zero floating-point math.
3. **Confirmed Revenue:** Includes **only** transactions where `status IN ('confirmed', 'settled')` AND `payment_type = 'customer_payment'`.
4. **Pending / Detected Exclusion:** Transactions with `status IN ('pending', 'detected')` are summed in `pending_verification_amount` and **never** added to confirmed revenue.
5. **Reversals & Refunds:** Tracked separately in `reversed_amount` and `refunded_amount`.
6. **Demo Isolation:** Transactions with `is_demo = true` are excluded by default (`include_demo=false`).

# QR Generation

PayTrack generates standard NPCI UPI payment intent URIs (`upi://pay?pa=...&pn=...&cu=INR...`) using `qrcode` and `Pillow`:

- **Static QR:** Customer enters the amount in their UPI app.
- **Fixed-Amount QR:** Pre-fills `am=<amount>` in INR (validated `0.01` to `1,00,000.00`).
- **Branded Outputs:** Downloadable as plain PNG, printable **A4 Poster**, or **Counter Stand**.
- **Logo Embedding:** Uses High (`H`) error correction with a white backing pad so the QR remains scannable.

## Important Disclosures
- PayTrack never fabricates UPI IDs, beneficiary names, or Merchant Category Codes (`mc` is omitted unless explicitly configured from a bank-issued merchant account).
- Adding a store name or logo to the printed QR image does **not** change the beneficiary name shown inside Google Pay, PhonePe, or Paytm—that name is controlled by the bank/NPCI.

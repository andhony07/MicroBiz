# Known Limitations & Credential Requirements

1. **Personal UPI QR vs Merchant API:** A direct personal UPI QR (e.g., to the mother's savings account) does **not** provide real-time bank webhook callbacks. Without a bank-issued merchant API, payment verification relies on **Bank Statement CSV Import** or **Manual Reconciliation**.
2. **SMS & WhatsApp Live Delivery:** Requires paid/registered Indian DLT Entity + Template IDs + SMS Gateway API key, and an approved Meta WhatsApp Business Cloud API account. Unconfigured gateways report `unconfigured` honestly and never fake delivery.
3. **Statement Formats:** CSV import is implemented; XLSX and PDF statement parsers are designed via the `StatementParser` interface for future addition.
4. **Windows Application Control Note:** On Windows hosts with strict Application Control policies blocking unsigned `.pyd` Cython extensions in `.venv`, `requirements.txt` pins `sqlalchemy>=2.0.35,<2.1` so pure-Python SQLAlchemy runs without blocked DLLs.

# PayTrack — Production-Grade UPI Payment Management & Business Intelligence Platform

PayTrack is an independent, self-hosted payment-management and financial intelligence platform designed for small Indian retail businesses (initially a grocery store) exploring direct UPI acceptance to reduce intermediary fees and gain full transaction visibility.

## Core Principles

- **Zero Custody / Non-Intermediary:** PayTrack is **not** a payment aggregator, wallet, or payment gateway. It never holds customer funds or initiates bank transfers.
- **Strict Operational Separation:** QR generation, payment initiation, unverified detection, payment verification, and settlement confirmation are strictly separated.
- **Financial Correctness First:** All monetary values use fixed-precision `Decimal` (`Numeric(14, 2)`), `Asia/Kolkata` (IST) calendar boundaries, and unique UTR/idempotency constraints. Pending/detected payments **never** count toward confirmed revenue.
- **Honest Integrations:** Official Bank APIs, Indian DLT SMS gateways, and Meta WhatsApp Business Cloud APIs require authorized credentials. Without external credentials, PayTrack operates in **Bank Statement CSV Reconciliation** mode and **Demonstration Mode** without faking live integrations.

## Quick Start (Docker Compose)

```bash
cp .env.example .env
docker compose up --build
```

- Frontend: `http://localhost:3000`
- Backend API & OpenAPI Docs: `http://localhost:8000/docs`

## Documentation Index

- [Architecture](docs/ARCHITECTURE.md)
- [Database Schema](docs/DATABASE_SCHEMA.md)
- [Payment Integration & Mother's Account Onboarding](docs/PAYMENT_INTEGRATION.md)
- [QR Generation](docs/QR_GENERATION.md)
- [Notifications (SMS & WhatsApp)](docs/NOTIFICATIONS.md)
- [Analytics Methodology](docs/ANALYTICS_METHODOLOGY.md)
- [Security](docs/SECURITY.md)
- [Local Setup](docs/LOCAL_SETUP.md)
- [Deployment](docs/DEPLOYMENT.md)
- [Testing](docs/TESTING.md)
- [Known Limitations](docs/KNOWN_LIMITATIONS.md)
- [Implementation Tracker](docs/IMPLEMENTATION_TRACKER.md)

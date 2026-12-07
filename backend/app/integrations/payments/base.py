"""Abstract payment provider interface and normalized webhook event."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, Optional


@dataclass(frozen=True)
class NormalizedPaymentEvent:
    """Normalized payment event produced by an official provider or statement."""

    external_utr: Optional[str]
    provider_reference: Optional[str]
    idempotency_key: str
    amount: Decimal
    currency: str
    status: str  # detected | confirmed | settled | failed | reversed | refunded
    payment_type: str  # customer_payment | refund | reversal | other_incoming
    evidence_source: str
    event_timestamp: datetime
    customer_reference: Optional[str]
    raw_payload: dict[str, Any]
    signature_verified: bool


class PaymentProviderAdapter(ABC):
    """Explicit contract all payment integration adapters must implement."""

    provider_code: str

    @abstractmethod
    def is_configured(self, config_metadata: dict[str, Any], secrets: dict[str, str]) -> bool:
        """Return True only when required official credentials are present."""

    @abstractmethod
    def verify_webhook_signature(
        self, raw_body: bytes, signature_header: str, webhook_secret: str
    ) -> bool:
        """Verify cryptographic webhook signature."""

    @abstractmethod
    def parse_webhook(
        self, payload: dict[str, Any], signature_verified: bool
    ) -> NormalizedPaymentEvent:
        """Convert provider webhook payload into a NormalizedPaymentEvent."""

    @abstractmethod
    def fetch_transaction_status(
        self, reference: str, config_metadata: dict[str, Any], secrets: dict[str, str]
    ) -> Optional[str]:
        """Query official provider API for transaction status."""

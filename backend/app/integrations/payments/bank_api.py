"""Official Bank / Payment-Provider API adapter and future Android companion interface."""

import hashlib
import hmac
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Optional

from app.core.exceptions import ValidationError
from app.integrations.payments.base import NormalizedPaymentEvent, PaymentProviderAdapter


class OfficialBankAPIAdapter(PaymentProviderAdapter):
    """Adapter for official bank/aggregator APIs with HMAC-SHA256 webhook verification."""

    provider_code = "bank_api"

    def is_configured(self, config_metadata: dict[str, Any], secrets: dict[str, str]) -> bool:
        return bool(
            config_metadata.get("api_base_url")
            and secrets.get("client_id")
            and secrets.get("client_secret")
            and secrets.get("webhook_secret")
        )

    def verify_webhook_signature(
        self, raw_body: bytes, signature_header: str, webhook_secret: str
    ) -> bool:
        if not webhook_secret or not signature_header:
            return False
        expected = hmac.new(
            webhook_secret.encode("utf-8"),
            raw_body,
            hashlib.sha256,
        ).hexdigest()
        provided = signature_header.replace("sha256=", "").strip()
        return hmac.compare_digest(expected, provided)

    def parse_webhook(
        self, payload: dict[str, Any], signature_verified: bool
    ) -> NormalizedPaymentEvent:
        if not signature_verified:
            raise ValidationError("Webhook signature verification failed")

        try:
            amount = Decimal(str(payload["amount"])).quantize(Decimal("0.01"))
        except Exception as exc:
            raise ValidationError("Invalid webhook amount") from exc

        if amount <= Decimal("0.00"):
            raise ValidationError("Webhook amount must be positive")

        raw_status = str(payload.get("status", "detected")).lower()
        allowed = {"pending", "detected", "confirmed", "settled", "failed", "reversed", "refunded"}
        status = raw_status if raw_status in allowed else "detected"

        payment_type = "customer_payment"
        if status == "reversed":
            payment_type = "reversal"
        elif status == "refunded":
            payment_type = "refund"

        ts_raw = payload.get("timestamp")
        event_ts = (
            datetime.fromisoformat(str(ts_raw).replace("Z", "+00:00"))
            if ts_raw
            else datetime.now(timezone.utc)
        )

        utr = payload.get("utr") or payload.get("rrn")
        provider_ref = payload.get("provider_reference") or payload.get("event_id")
        idem_key = str(
            payload.get("idempotency_key")
            or provider_ref
            or utr
            or hashlib.sha256(str(payload).encode("utf-8")).hexdigest()
        )

        return NormalizedPaymentEvent(
            external_utr=str(utr) if utr else None,
            provider_reference=str(provider_ref) if provider_ref else None,
            idempotency_key=idem_key,
            amount=amount,
            currency=str(payload.get("currency", "INR")).upper(),
            status=status,
            payment_type=payment_type,
            evidence_source="webhook",
            event_timestamp=event_ts,
            customer_reference=payload.get("customer_vpa"),
            raw_payload=payload,
            signature_verified=signature_verified,
        )

    def fetch_transaction_status(
        self, reference: str, config_metadata: dict[str, Any], secrets: dict[str, str]
    ) -> Optional[str]:
        if not self.is_configured(config_metadata, secrets):
            return None
        # Real HTTP call to config_metadata["api_base_url"] would execute here
        # when bank API credentials and onboarding are active.
        return None


class AndroidCompanionAdapter(PaymentProviderAdapter):
    """Documented future-extension interface for an authorized Android companion app.

    Note: An Android notification listener only provides unverified *detected* hints
    and must NEVER mark a transaction as confirmed revenue without bank statement
    or official API verification.
    """

    provider_code = "android_companion"

    def is_configured(self, config_metadata: dict[str, Any], secrets: dict[str, str]) -> bool:
        return False

    def verify_webhook_signature(
        self, raw_body: bytes, signature_header: str, webhook_secret: str
    ) -> bool:
        return False

    def parse_webhook(
        self, payload: dict[str, Any], signature_verified: bool
    ) -> NormalizedPaymentEvent:
        raise NotImplementedError(
            "Android companion integration is a documented future extension and is not active."
        )

    def fetch_transaction_status(
        self, reference: str, config_metadata: dict[str, Any], secrets: dict[str, str]
    ) -> Optional[str]:
        return None

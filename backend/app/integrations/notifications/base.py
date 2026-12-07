"""Abstract notification provider interface."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass(frozen=True)
class DeliveryResult:
    """Normalized result from an SMS or WhatsApp delivery attempt."""

    success: bool
    provider_name: str
    status: str  # sent | delivered | failed | unconfigured
    provider_message_id: Optional[str] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    response_payload: dict[str, Any] = field(default_factory=dict)


class NotificationAdapter(ABC):
    """Contract for SMS, WhatsApp, and future notification channels."""

    channel: str

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True only when required gateway credentials are present."""

    @abstractmethod
    def send(
        self,
        *,
        recipient_phone: str,
        message_body: str,
        template_name: Optional[str] = None,
        template_params: Optional[list[str]] = None,
    ) -> DeliveryResult:
        """Send a notification message via the provider."""

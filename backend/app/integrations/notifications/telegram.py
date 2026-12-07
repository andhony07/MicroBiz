"""Optional low-cost Telegram Bot adapter (future extension)."""

from typing import Optional

from app.integrations.notifications.base import DeliveryResult, NotificationAdapter


class TelegramBotAdapter(NotificationAdapter):
    """Documented future extension for low-cost Telegram owner alerts."""

    channel = "telegram"

    def is_configured(self) -> bool:
        return False

    def send(
        self,
        *,
        recipient_phone: str,
        message_body: str,
        template_name: Optional[str] = None,
        template_params: Optional[list[str]] = None,
    ) -> DeliveryResult:
        return DeliveryResult(
            success=False,
            provider_name="telegram_bot",
            status="unconfigured",
            error_code="TELEGRAM_NOT_ENABLED",
            error_message="Telegram adapter is a documented future extension.",
        )

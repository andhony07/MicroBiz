"""Official Meta WhatsApp Business Cloud API adapter."""

from typing import Optional

import httpx

from app.core.config import get_settings
from app.integrations.notifications.base import DeliveryResult, NotificationAdapter


class WhatsAppCloudAdapter(NotificationAdapter):
    """Official Meta WhatsApp Business Cloud API adapter (template-based)."""

    channel = "whatsapp"

    def is_configured(self) -> bool:
        s = get_settings()
        return bool(
            s.whatsapp_enabled
            and s.whatsapp_phone_number_id
            and s.whatsapp_access_token
        )

    def send(
        self,
        *,
        recipient_phone: str,
        message_body: str,
        template_name: Optional[str] = None,
        template_params: Optional[list[str]] = None,
    ) -> DeliveryResult:
        s = get_settings()
        if not self.is_configured():
            return DeliveryResult(
                success=False,
                provider_name="whatsapp_cloud_api",
                status="unconfigured",
                error_code="WHATSAPP_NOT_CONFIGURED",
                error_message="WhatsApp Business Cloud API Phone Number ID or Access Token is not configured.",
            )

        url = (
            f"https://graph.facebook.com/{s.whatsapp_api_version}/"
            f"{s.whatsapp_phone_number_id}/messages"
        )
        tpl = template_name or s.whatsapp_template_confirmed
        components = []
        if template_params:
            components.append({
                "type": "body",
                "parameters": [{"type": "text", "text": p} for p in template_params],
            })

        payload = {
            "messaging_product": "whatsapp",
            "to": recipient_phone.lstrip("+"),
            "type": "template",
            "template": {
                "name": tpl,
                "language": {"code": "en"},
                "components": components,
            },
        }
        headers = {
            "Authorization": f"Bearer {s.whatsapp_access_token}",
            "Content-Type": "application/json",
        }
        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.post(url, json=payload, headers=headers)
                if 200 <= resp.status_code < 300:
                    data = resp.json() if resp.content else {}
                    msgs = data.get("messages") or [{}]
                    return DeliveryResult(
                        success=True,
                        provider_name="whatsapp_cloud_api",
                        status="sent",
                        provider_message_id=msgs[0].get("id"),
                        response_payload={"http_status": resp.status_code},
                    )
                return DeliveryResult(
                    success=False,
                    provider_name="whatsapp_cloud_api",
                    status="failed",
                    error_code=f"HTTP_{resp.status_code}",
                    error_message=resp.text[:300],
                    response_payload={"http_status": resp.status_code},
                )
        except httpx.HTTPError as exc:
            return DeliveryResult(
                success=False,
                provider_name="whatsapp_cloud_api",
                status="failed",
                error_code="HTTP_CLIENT_ERROR",
                error_message=str(exc)[:300],
            )

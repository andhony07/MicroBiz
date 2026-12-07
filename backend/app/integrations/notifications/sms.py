"""Indian DLT-compliant SMS Gateway adapter."""

from typing import Optional

import httpx

from app.core.config import get_settings
from app.integrations.notifications.base import DeliveryResult, NotificationAdapter


class DLTSMSAdapter(NotificationAdapter):
    """Adapter for DLT-registered Indian SMS gateways."""

    channel = "sms"

    def is_configured(self) -> bool:
        s = get_settings()
        return bool(
            s.sms_provider != "disabled"
            and s.sms_api_url
            and s.sms_api_key
            and s.sms_sender_id
            and s.sms_dlt_entity_id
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
                provider_name="indian_dlt_sms",
                status="unconfigured",
                error_code="SMS_NOT_CONFIGURED",
                error_message="SMS gateway credentials or DLT Entity ID are not configured.",
            )

        template_id = (
            s.sms_dlt_template_confirmed_id
            if template_name == "confirmed"
            else s.sms_dlt_template_detected_id
        )
        payload = {
            "sender": s.sms_sender_id,
            "entity_id": s.sms_dlt_entity_id,
            "template_id": template_id,
            "to": recipient_phone,
            "message": message_body,
        }
        headers = {
            "Authorization": f"Bearer {s.sms_api_key}",
            "Content-Type": "application/json",
        }
        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.post(s.sms_api_url, json=payload, headers=headers)
                if 200 <= resp.status_code < 300:
                    data = resp.json() if resp.content else {}
                    return DeliveryResult(
                        success=True,
                        provider_name=s.sms_provider,
                        status="sent",
                        provider_message_id=str(data.get("message_id") or data.get("request_id") or ""),
                        response_payload={"http_status": resp.status_code},
                    )
                return DeliveryResult(
                    success=False,
                    provider_name=s.sms_provider,
                    status="failed",
                    error_code=f"HTTP_{resp.status_code}",
                    error_message=resp.text[:300],
                    response_payload={"http_status": resp.status_code},
                )
        except httpx.HTTPError as exc:
            return DeliveryResult(
                success=False,
                provider_name=s.sms_provider,
                status="failed",
                error_code="HTTP_CLIENT_ERROR",
                error_message=str(exc)[:300],
            )

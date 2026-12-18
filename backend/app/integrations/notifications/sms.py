"""Indian DLT-compliant SMS Gateway adapter."""

import re
from typing import Optional

import httpx

from app.core.config import get_settings
from app.integrations.notifications.base import DeliveryResult, NotificationAdapter


def _sanitize_sms_text(text: str, max_len: int = 480) -> str:
    """Strip unsafe control characters from SMS payloads while preserving readable formatting."""
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", str(text or ""))
    return cleaned.strip()[:max_len]


class DLTSMSAdapter(NotificationAdapter):
    """Provider-abstracted adapter for DLT-registered Indian SMS gateways."""

    channel = "sms"

    def is_configured(self) -> bool:
        s = get_settings()
        return bool(
            s.sms_provider != "disabled"
            and s.sms_api_url.strip()
            and s.sms_api_key.strip()
            and s.sms_sender_id.strip()
            and s.sms_dlt_entity_id.strip()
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
            if template_name in {"confirmed", "payment_confirmed", None}
            else s.sms_dlt_template_detected_id
        )
        payload = {
            "provider": s.sms_provider,
            "sender": s.sms_sender_id,
            "entity_id": s.sms_dlt_entity_id,
            "template_id": template_id,
            "to": recipient_phone.strip(),
            "message": _sanitize_sms_text(message_body),
        }
        if template_params:
            payload["params"] = [_sanitize_sms_text(p, max_len=120) for p in template_params]

        headers = {
            "Authorization": f"Bearer {s.sms_api_key}",
            "Content-Type": "application/json",
        }
        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.post(s.sms_api_url, json=payload, headers=headers)
                if 200 <= resp.status_code < 300:
                    data = resp.json() if resp.content else {}
                    msg_id = data.get("message_id") or data.get("request_id") or data.get("id")
                    if not msg_id:
                        return DeliveryResult(
                            success=False,
                            provider_name=s.sms_provider,
                            status="failed",
                            error_code="SMS_INVALID_RESPONSE",
                            error_message="SMS gateway accepted request without returning message_id.",
                            response_payload={"http_status": resp.status_code},
                        )
                    return DeliveryResult(
                        success=True,
                        provider_name=s.sms_provider,
                        status="sent",
                        provider_message_id=str(msg_id),
                        response_payload={"http_status": resp.status_code},
                    )
                if resp.status_code == 429:
                    return DeliveryResult(
                        success=False,
                        provider_name=s.sms_provider,
                        status="failed",
                        error_code="SMS_RATE_LIMITED",
                        error_message="SMS provider rate limit exceeded; queued for retry.",
                        response_payload={"http_status": resp.status_code},
                    )
                return DeliveryResult(
                    success=False,
                    provider_name=s.sms_provider,
                    status="failed",
                    error_code=f"HTTP_{resp.status_code}",
                    error_message=resp.text[:240],
                    response_payload={"http_status": resp.status_code},
                )
        except httpx.HTTPError as exc:
            return DeliveryResult(
                success=False,
                provider_name=s.sms_provider,
                status="failed",
                error_code="HTTP_CLIENT_ERROR",
                error_message=str(exc)[:240],
            )

"""Official Meta WhatsApp Business Cloud API adapter."""

import hashlib
import hmac
import re
from typing import Optional

import httpx

from app.core.config import get_settings
from app.integrations.notifications.base import DeliveryResult, NotificationAdapter


def sanitize_template_param(val: str, max_len: int = 120) -> str:
    """Strip newlines, tabs, and excess whitespace to satisfy Meta template rules safely."""
    cleaned = re.sub(r"[\r\n\t]+", " ", str(val or ""))
    cleaned = re.sub(r" {2,}", " ", cleaned).strip()
    return cleaned[:max_len]


def verify_meta_webhook_signature(raw_body: bytes, signature_header: str, app_secret: str) -> bool:
    """Verify Meta X-Hub-Signature-256 HMAC-SHA256 header using constant-time comparison."""
    if not signature_header or not app_secret or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(
        app_secret.encode("utf-8"), raw_body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip())


class WhatsAppCloudAdapter(NotificationAdapter):
    """Official Meta WhatsApp Business Cloud API adapter (template-based)."""

    channel = "whatsapp"

    def is_configured(self) -> bool:
        s = get_settings()
        return bool(
            s.whatsapp_enabled
            and s.whatsapp_phone_number_id.strip()
            and s.whatsapp_access_token.strip()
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
        tpl = (
            s.whatsapp_template_confirmed
            if template_name in {None, "confirmed", "payment_confirmed"}
            else template_name
        )
        safe_params = (
            [sanitize_template_param(p) for p in template_params]
            if template_params
            else [sanitize_template_param(message_body, max_len=240)]
        )
        components = [
            {
                "type": "body",
                "parameters": [{"type": "text", "text": p} for p in safe_params if p],
            }
        ]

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
                    msgs = data.get("messages") or []
                    msg_id = msgs[0].get("id") if msgs and isinstance(msgs[0], dict) else None
                    if not msg_id:
                        return DeliveryResult(
                            success=False,
                            provider_name="whatsapp_cloud_api",
                            status="failed",
                            error_code="WHATSAPP_INVALID_RESPONSE",
                            error_message="WhatsApp API response omitted message ID.",
                            response_payload={"http_status": resp.status_code},
                        )
                    return DeliveryResult(
                        success=True,
                        provider_name="whatsapp_cloud_api",
                        status="sent",
                        provider_message_id=str(msg_id),
                        response_payload={"http_status": resp.status_code},
                    )
                err_code = f"HTTP_{resp.status_code}"
                err_detail = resp.text[:240]
                try:
                    err_json = resp.json().get("error", {})
                    if isinstance(err_json, dict) and err_json.get("code") == 190:
                        err_code = "WHATSAPP_TOKEN_EXPIRED"
                        err_detail = "Meta WhatsApp access token expired or invalid (code 190)."
                    elif resp.status_code == 429 or (isinstance(err_json, dict) and err_json.get("code") in {80007, 130429}):
                        err_code = "WHATSAPP_RATE_LIMITED"
                        err_detail = "Meta WhatsApp API rate limit reached; queued for retry."
                except Exception:
                    pass
                return DeliveryResult(
                    success=False,
                    provider_name="whatsapp_cloud_api",
                    status="failed",
                    error_code=err_code,
                    error_message=err_detail,
                    response_payload={"http_status": resp.status_code},
                )
        except httpx.HTTPError as exc:
            return DeliveryResult(
                success=False,
                provider_name="whatsapp_cloud_api",
                status="failed",
                error_code="HTTP_CLIENT_ERROR",
                error_message=str(exc)[:240],
            )

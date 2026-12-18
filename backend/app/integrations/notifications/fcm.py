"""Firebase Cloud Messaging (FCM HTTP v1) server-side browser push adapter."""

import json
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
import jwt

from app.core.config import get_settings
from app.integrations.notifications.base import DeliveryResult


class FCMNotificationAdapter:
    """Server-side FCM HTTP v1 sender using service account JWT OAuth2 (never exposes secrets)."""

    SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
    TOKEN_URL = "https://oauth2.googleapis.com/token"

    def _parse_service_account(self) -> dict[str, Any] | None:
        settings = get_settings()
        raw = settings.fcm_service_account_json.strip()
        if not raw:
            return None
        try:
            data = json.loads(raw)
        except ValueError:
            return None
        if (
            not isinstance(data, dict)
            or not str(data.get("client_email") or "").strip()
            or not str(data.get("private_key") or "").strip()
        ):
            return None
        return data

    def is_configured(self) -> bool:
        settings = get_settings()
        return bool(
            settings.fcm_enabled
            and settings.fcm_project_id.strip()
            and self._parse_service_account() is not None
        )

    def _fetch_access_token(self, sa: dict[str, Any]) -> str:
        now = datetime.now(timezone.utc)
        assertion = jwt.encode(
            {
                "iss": sa["client_email"],
                "scope": self.SCOPE,
                "aud": self.TOKEN_URL,
                "iat": int(now.timestamp()),
                "exp": int((now + timedelta(minutes=55)).timestamp()),
            },
            sa["private_key"],
            algorithm="RS256",
        )
        with httpx.Client(timeout=10.0) as client:
            res = client.post(
                self.TOKEN_URL,
                data={
                    "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                    "assertion": assertion,
                },
            )
            res.raise_for_status()
            token = res.json().get("access_token")
            if not token:
                raise RuntimeError("FCM OAuth2 token response missing access_token")
            return str(token)

    def send_to_token(
        self,
        *,
        device_token: str,
        title: str,
        body: str,
        data: dict[str, str] | None = None,
    ) -> DeliveryResult:
        if not self.is_configured():
            return DeliveryResult(
                success=False,
                provider="fcm_http_v1",
                status="failed",
                error="FCM is not configured on this server",
            )
        sa = self._parse_service_account()
        assert sa is not None
        settings = get_settings()
        project_id = settings.fcm_project_id.strip()

        try:
            access_token = self._fetch_access_token(sa)
            url = f"https://fcm.googleapis.com/v1/projects/{project_id}/messages:send"
            payload: dict[str, Any] = {
                "message": {
                    "token": device_token,
                    "notification": {"title": title, "body": body},
                    "data": data or {},
                }
            }
            with httpx.Client(timeout=10.0) as client:
                resp = client.post(
                    url,
                    headers={"Authorization": f"Bearer {access_token}"},
                    json=payload,
                )
            if 200 <= resp.status_code < 300:
                msg_name = resp.json().get("name", "")
                return DeliveryResult(
                    success=True,
                    provider="fcm_http_v1",
                    status="sent",
                    provider_message_id=msg_name,
                )
            return DeliveryResult(
                success=False,
                provider="fcm_http_v1",
                status="failed",
                error=f"FCM HTTP {resp.status_code}",
            )
        except Exception as exc:
            return DeliveryResult(
                success=False,
                provider="fcm_http_v1",
                status="failed",
                error=f"FCM delivery error: {type(exc).__name__}",
            )

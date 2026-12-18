"""Browser Web Push (RFC 8291 aes128gcm + RFC 8292 VAPID ES256) notification adapter."""

import base64
import json
import os
import struct
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.parse import urlparse

import httpx
import jwt
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import get_settings
from app.integrations.notifications.base import DeliveryResult, NotificationAdapter


def _b64url_decode(val: str) -> bytes:
    pad = "=" * (-len(val) % 4)
    return base64.urlsafe_b64decode(val + pad)


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _load_vapid_private_key(raw_key: str) -> ec.EllipticCurvePrivateKey:
    """Load VAPID P-256 private key from PEM or base64url raw 32-byte scalar."""
    cleaned = raw_key.strip()
    if "BEGIN " in cleaned:
        key = serialization.load_pem_private_key(cleaned.encode("utf-8"), password=None)
        if not isinstance(key, ec.EllipticCurvePrivateKey):
            raise ValueError("VAPID private key must be an EC P-256 key")
        return key
    scalar_bytes = _b64url_decode(cleaned)
    if len(scalar_bytes) != 32:
        raise ValueError("Raw VAPID private key must decode to 32 bytes")
    return ec.derive_private_key(int.from_bytes(scalar_bytes, "big"), ec.SECP256R1())


def _encrypt_webpush_aes128gcm(
    *,
    plaintext: bytes,
    p256dh_b64: str,
    auth_b64: str,
) -> bytes:
    """Encrypt Web Push payload per RFC 8291 (aes128gcm)."""
    ua_pub_bytes = _b64url_decode(p256dh_b64)
    auth_secret = _b64url_decode(auth_b64)
    if len(auth_secret) < 16:
        raise ValueError("Invalid push subscription auth secret")

    ua_public_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_pub_bytes)

    as_private_key = ec.generate_private_key(ec.SECP256R1())
    as_pub_bytes = as_private_key.public_key().public_bytes(
        serialization.Encoding.X962,
        serialization.PublicFormat.UncompressedPoint,
    )
    shared_secret = as_private_key.exchange(ec.ECDH(), ua_public_key)

    key_info = b"WebPush: info\x00" + ua_pub_bytes + as_pub_bytes
    ikm = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=auth_secret,
        info=key_info,
    ).derive(shared_secret)

    salt = os.urandom(16)
    cek = HKDF(
        algorithm=hashes.SHA256(),
        length=16,
        salt=salt,
        info=b"Content-Encoding: aes128gcm\x00",
    ).derive(ikm)
    nonce = HKDF(
        algorithm=hashes.SHA256(),
        length=12,
        salt=salt,
        info=b"Content-Encoding: nonce\x00",
    ).derive(ikm)

    # RFC 8291 record delimiter (0x02 for final record)
    padded_record = plaintext + b"\x02"
    ciphertext = AESGCM(cek).encrypt(nonce, padded_record, None)
    header = salt + struct.pack(">I", 4096) + struct.pack("B", len(as_pub_bytes)) + as_pub_bytes
    return header + ciphertext


def _build_vapid_headers(endpoint: str, public_key_b64: str, private_key_raw: str, subject: str) -> dict[str, str]:
    parsed = urlparse(endpoint)
    audience = f"{parsed.scheme}://{parsed.netloc}"
    priv_key = _load_vapid_private_key(private_key_raw)
    exp = int((datetime.now(timezone.utc) + timedelta(hours=12)).timestamp())
    token = jwt.encode(
        {"aud": audience, "exp": exp, "sub": subject},
        priv_key,
        algorithm="ES256",
    )
    pub_clean = _b64url_encode(_b64url_decode(public_key_b64.strip()))
    return {
        "Authorization": f"vapid t={token}, k={pub_clean}",
        "TTL": "3600",
        "Urgency": "normal",
        "Content-Encoding": "aes128gcm",
        "Content-Type": "application/octet-stream",
    }


class WebPushAdapter(NotificationAdapter):
    """Official W3C Web Push adapter using VAPID ES256 and RFC 8291 encryption."""

    channel = "push"

    def is_configured(self) -> bool:
        s = get_settings()
        return bool(
            s.vapid_public_key.strip()
            and s.vapid_private_key.strip()
            and s.vapid_subject.strip()
        )

    def send(
        self,
        *,
        recipient_phone: str = "",
        message_body: str,
        template_name: Optional[str] = None,
        template_params: Optional[list[str]] = None,
        endpoint: Optional[str] = None,
        p256dh_key: Optional[str] = None,
        auth_secret: Optional[str] = None,
        payload_data: Optional[dict[str, object]] = None,
    ) -> DeliveryResult:
        s = get_settings()
        if not self.is_configured():
            return DeliveryResult(
                success=False,
                provider_name="web_push_vapid",
                status="unconfigured",
                error_code="VAPID_NOT_CONFIGURED",
                error_message="VAPID public/private keys are not configured on the server.",
            )
        if not endpoint or not p256dh_key or not auth_secret:
            return DeliveryResult(
                success=False,
                provider_name="web_push_vapid",
                status="failed",
                error_code="INVALID_PUSH_SUBSCRIPTION",
                error_message="Push subscription endpoint or encryption keys missing.",
            )

        push_payload = json.dumps(
            payload_data
            or {
                "title": "PayTrack: Payment Verified",
                "body": message_body,
                "url": "/notifications",
            }
        ).encode("utf-8")

        try:
            encrypted_body = _encrypt_webpush_aes128gcm(
                plaintext=push_payload,
                p256dh_b64=p256dh_key,
                auth_b64=auth_secret,
            )
            headers = _build_vapid_headers(
                endpoint=endpoint,
                public_key_b64=s.vapid_public_key,
                private_key_raw=s.vapid_private_key,
                subject=s.vapid_subject,
            )
        except Exception as exc:
            return DeliveryResult(
                success=False,
                provider_name="web_push_vapid",
                status="failed",
                error_code="PUSH_ENCRYPTION_ERROR",
                error_message=f"Web Push payload/VAPID encoding failed: {str(exc)[:200]}",
            )

        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.post(endpoint, content=encrypted_body, headers=headers)
                if 200 <= resp.status_code < 300:
                    return DeliveryResult(
                        success=True,
                        provider_name="web_push_vapid",
                        status="sent",
                        provider_message_id=resp.headers.get("Location") or f"webpush:{resp.status_code}",
                        response_payload={"http_status": resp.status_code},
                    )
                if resp.status_code in {404, 410}:
                    return DeliveryResult(
                        success=False,
                        provider_name="web_push_vapid",
                        status="failed",
                        error_code="PUSH_SUBSCRIPTION_EXPIRED",
                        error_message="Browser push subscription expired or unsubscribed by device.",
                        response_payload={"http_status": resp.status_code, "deactivate_subscription": True},
                    )
                return DeliveryResult(
                    success=False,
                    provider_name="web_push_vapid",
                    status="failed",
                    error_code=f"HTTP_{resp.status_code}",
                    error_message=resp.text[:240] or f"Push endpoint returned HTTP {resp.status_code}",
                    response_payload={"http_status": resp.status_code},
                )
        except httpx.HTTPError as exc:
            return DeliveryResult(
                success=False,
                provider_name="web_push_vapid",
                status="failed",
                error_code="HTTP_CLIENT_ERROR",
                error_message=str(exc)[:240],
            )

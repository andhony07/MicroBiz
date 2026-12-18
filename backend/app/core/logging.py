"""Structured logging with automatic secret redaction."""

import logging
import sys
from typing import Any, MutableMapping

import structlog

SENSITIVE_KEYS = frozenset({
    "password",
    "password_hash",
    "secret",
    "secret_key",
    "encryption_key",
    "api_key",
    "access_token",
    "refresh_token",
    "token",
    "authorization",
    "cookie",
    "pin",
    "otp",
    "cvv",
    "client_secret",
    "webhook_secret",
    "app_secret",
    "whatsapp_access_token",
    "sms_api_key",
    "private_key",
    "vapid_private_key",
    "p256dh",
    "auth_secret",
})


def redact_sensitive_fields(
    logger: Any, method_name: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    """Redact any sensitive keys from structured log events."""
    for key in list(event_dict.keys()):
        lowered = key.lower()
        if any(sensitive in lowered for sensitive in SENSITIVE_KEYS):
            event_dict[key] = "[REDACTED]"
        elif isinstance(event_dict[key], dict):
            event_dict[key] = {
                k: "[REDACTED]" if any(s in k.lower() for s in SENSITIVE_KEYS) else v
                for k, v in event_dict[key].items()
            }
    return event_dict


def configure_logging(debug: bool = False) -> None:
    """Configure structlog and standard logging."""
    log_level = logging.DEBUG if debug else logging.INFO
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=log_level,
    )

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.stdlib.add_log_level,
            structlog.stdlib.add_logger_name,
            structlog.processors.TimeStamper(fmt="iso", utc=False),
            redact_sensitive_fields,
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.stdlib.BoundLogger,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str = "paytrack") -> structlog.stdlib.BoundLogger:
    """Get a structured logger bound with module name."""
    return structlog.get_logger(name)

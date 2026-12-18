"""Application settings loaded from environment variables."""

import json
from functools import lru_cache
from typing import Any, List
from zoneinfo import ZoneInfo

from cryptography.fernet import Fernet
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized configuration for PayTrack."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "PayTrack"
    app_env: str = "development"
    debug: bool = False
    secret_key: str = Field(
        default="dev-only-insecure-secret-key-change-in-production-64chars",
        min_length=32,
    )
    encryption_key: str = Field(default="")
    timezone: str = "Asia/Kolkata"
    cors_origins: List[str] = Field(
        default_factory=lambda: ["http://localhost:3001", "http://localhost:5175"]
    )
    max_upload_size_mb: int = 10
    max_csv_rows: int = 5000
    reconciliation_window_hours: int = 24
    demo_mode_enabled: bool = True

    # Database
    database_url: str = "sqlite+pysqlite:///./paytrack_dev.db"

    # Redis & Celery
    celery_enabled: bool = True
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"

    # JWT & Auth
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    rate_limit_per_minute: int = 120
    auth_max_failed_attempts: int = 5
    auth_lockout_minutes: int = 15

    # Seed Owner
    seed_owner_email: str = "owner@paytrack.in"
    seed_owner_password: str = "ChangeMe!PayTrack2026"
    seed_owner_name: str = "Store Owner"

    # Payment Provider Integration
    payment_provider_mode: str = "statement_import"
    bank_api_base_url: str = ""
    bank_api_client_id: str = ""
    bank_api_client_secret: str = ""
    bank_webhook_secret: str = ""

    # SMS Gateway (Indian DLT)
    sms_provider: str = "disabled"
    sms_api_url: str = ""
    sms_api_key: str = ""
    sms_sender_id: str = "PYTRCK"
    sms_dlt_entity_id: str = ""
    sms_dlt_template_confirmed_id: str = ""
    sms_dlt_template_detected_id: str = ""
    sms_rate_limit_per_minute: int = 30

    # WhatsApp Business Cloud API
    whatsapp_enabled: bool = False
    whatsapp_api_version: str = "v20.0"
    whatsapp_phone_number_id: str = ""
    whatsapp_business_account_id: str = ""
    whatsapp_access_token: str = ""
    whatsapp_webhook_verify_token: str = ""
    whatsapp_app_secret: str = ""
    whatsapp_template_confirmed: str = "paytrack_payment_confirmed"
    whatsapp_template_detected: str = "paytrack_payment_detected"

    # Notification Recovery, Web Push (VAPID) & Firebase Cloud Messaging (FCM)
    notification_stale_sending_seconds: int = 300
    notification_stale_queued_seconds: int = 120
    notification_max_dispatch_attempts: int = 5
    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = "mailto:owner@paytrack.in"
    fcm_enabled: bool = False
    fcm_project_id: str = ""
    fcm_service_account_json: str = ""
    fcm_vapid_public_key: str = ""

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, v: Any) -> List[str]:
        """Safely parse CORS_ORIGINS JSON array or handle empty string without crashing."""
        if v is None:
            return []
        if isinstance(v, str):
            cleaned = v.strip()
            if not cleaned:
                return []
            if cleaned.startswith("["):
                parsed = json.loads(cleaned)
                if not isinstance(parsed, list):
                    raise ValueError("CORS_ORIGINS JSON must be a list of origin strings")
                return [str(item).strip() for item in parsed if str(item).strip()]
            return [part.strip() for part in cleaned.split(",") if part.strip()]
        if isinstance(v, list):
            return [str(item).strip() for item in v if str(item).strip()]
        raise ValueError("Invalid CORS_ORIGINS format")

    @field_validator("encryption_key", mode="before")
    @classmethod
    def normalize_encryption_key(cls, v: str) -> str:
        """Preserve explicit encryption_key; defer dev fallback to model_validator."""
        return (v or "").strip()

    @model_validator(mode="after")
    def validate_production_safety(self) -> "Settings":
        """Fail fast in production if insecure dev defaults or ephemeral keys are used."""
        is_prod = self.app_env.strip().lower() == "production"
        if is_prod:
            if (
                not self.secret_key
                or self.secret_key.startswith("dev-only-")
                or len(self.secret_key) < 32
            ):
                raise ValueError(
                    "SECRET_KEY must be set to a strong >=32-char secret when APP_ENV=production"
                )
            if not self.encryption_key or self.encryption_key.startswith("change-me"):
                raise ValueError(
                    "ENCRYPTION_KEY must be set to a persistent Fernet key when APP_ENV=production"
                )
            # Validate Fernet key format
            Fernet(self.encryption_key.encode("utf-8"))
            if any(origin == "*" for origin in self.cors_origins):
                raise ValueError("Wildcard '*' is not allowed in CORS_ORIGINS when APP_ENV=production")
            if self.seed_owner_password == "ChangeMe!PayTrack2026":
                raise ValueError(
                    "SEED_OWNER_PASSWORD must be overridden from the dev default in production"
                )
        else:
            if not self.encryption_key or self.encryption_key.startswith("change-me"):
                self.encryption_key = Fernet.generate_key().decode("utf-8")
        return self

    @property
    def tz(self) -> ZoneInfo:
        """Return ZoneInfo for configured timezone (default Asia/Kolkata)."""
        return ZoneInfo(self.timezone)

    @property
    def max_upload_bytes(self) -> int:
        """Return max upload size in bytes."""
        return self.max_upload_size_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()

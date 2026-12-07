"""Notification, analytics, report, and audit schemas."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator
import re

E164_REGEX = re.compile(r"^\+[1-9]\d{7,14}$")


class RecipientCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    phone_e164: str = Field(min_length=8, max_length=20)
    channel_sms_enabled: bool = True
    channel_whatsapp_enabled: bool = True
    whatsapp_opted_in: bool = False

    @field_validator("phone_e164")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        v = v.strip()
        if not E164_REGEX.match(v):
            raise ValueError("Phone number must be in E.164 format, e.g. +919876543210")
        return v


class RecipientOut(BaseModel):
    id: UUID
    store_id: UUID
    name: str
    phone_e164: str
    channel_sms_enabled: bool
    channel_whatsapp_enabled: bool
    whatsapp_opted_in: bool
    whatsapp_opt_in_at: Optional[datetime]
    is_active: bool

    model_config = {"from_attributes": True}


class NotificationPreferenceUpdate(BaseModel):
    notify_on_confirmed: Optional[bool] = None
    notify_on_detected: Optional[bool] = None
    notify_on_failed_reversal: Optional[bool] = None
    daily_summary_enabled: Optional[bool] = None
    daily_summary_hour_ist: Optional[int] = Field(default=None, ge=0, le=23)
    sms_enabled: Optional[bool] = None
    whatsapp_enabled: Optional[bool] = None
    max_retries: Optional[int] = Field(default=None, ge=0, le=10)


class NotificationPreferenceOut(BaseModel):
    id: UUID
    store_id: UUID
    notify_on_confirmed: bool
    notify_on_detected: bool
    notify_on_failed_reversal: bool
    daily_summary_enabled: bool
    daily_summary_hour_ist: int
    sms_enabled: bool
    whatsapp_enabled: bool
    max_retries: int

    model_config = {"from_attributes": True}


class NotificationTestRequest(BaseModel):
    recipient_id: UUID
    channel: Literal["sms", "whatsapp"]
    simulate_failure: bool = False


class NotificationJobOut(BaseModel):
    id: UUID
    store_id: UUID
    transaction_id: Optional[UUID]
    recipient_id: UUID
    channel: str
    event_type: str
    template_name: Optional[str]
    message_body: str
    status: str
    attempt_count: int
    max_attempts: int
    provider_message_id: Optional[str]
    last_error: Optional[str]
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class AnalyticsKPIs(BaseModel):
    today_confirmed_revenue: Decimal
    yesterday_confirmed_revenue: Decimal
    this_week_revenue: Decimal
    this_month_revenue: Decimal
    total_confirmed_transactions: int
    average_transaction_value: Decimal
    highest_transaction: Decimal
    lowest_transaction: Decimal
    pending_verification_amount: Decimal
    reversed_amount: Decimal
    refunded_amount: Decimal
    currency: str = "INR"
    timezone: str = "Asia/Kolkata"
    include_demo: bool = False


class TimeSeriesPoint(BaseModel):
    label: str
    revenue: Decimal
    transaction_count: int
    average_value: Decimal = Decimal("0.00")


class StatusDistributionPoint(BaseModel):
    status: str
    count: int
    amount: Decimal


class HourlyPoint(BaseModel):
    hour: int
    label: str
    revenue: Decimal
    count: int


class AnalyticsOverviewOut(BaseModel):
    kpis: AnalyticsKPIs
    daily_series: list[TimeSeriesPoint]
    weekly_series: list[TimeSeriesPoint]
    monthly_series: list[TimeSeriesPoint]
    hourly_distribution: list[HourlyPoint]
    status_distribution: list[StatusDistributionPoint]
    day_of_week_activity: list[TimeSeriesPoint]
    previous_period_revenue: Decimal
    current_period_revenue: Decimal
    period_growth_pct: Decimal


class ReportGenerateRequest(BaseModel):
    report_type: Literal[
        "daily",
        "weekly",
        "monthly",
        "custom",
        "transaction",
        "reconciliation",
        "notification",
        "refund_reversal",
    ]
    export_format: Literal["csv", "pdf", "json"] = "csv"
    date_from: Optional[date] = None
    date_to: Optional[date] = None
    include_demo: bool = False


class ReportOut(BaseModel):
    id: UUID
    store_id: UUID
    report_type: str
    export_format: str
    date_from: datetime
    date_to: datetime
    summary_totals: dict[str, Any]
    created_at: datetime

    model_config = {"from_attributes": True}


class AuditLogOut(BaseModel):
    id: UUID
    store_id: Optional[UUID]
    user_id: Optional[UUID]
    action: str
    resource_type: str
    resource_id: Optional[str]
    ip_address: Optional[str]
    details: dict[str, Any]
    created_at: datetime

    model_config = {"from_attributes": True}

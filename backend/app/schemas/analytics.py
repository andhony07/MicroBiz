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
    push_enabled: Optional[bool] = None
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
    push_enabled: bool = False
    sms_enabled: bool
    whatsapp_enabled: bool
    max_retries: int

    model_config = {"from_attributes": True}


class PushSubscriptionCreate(BaseModel):
    endpoint: str = Field(min_length=16, max_length=2048)
    p256dh_key: str = Field(min_length=16, max_length=255)
    auth_secret: str = Field(min_length=8, max_length=255)
    device_label: str = Field(default="Owner Browser", min_length=2, max_length=120)
    user_agent: Optional[str] = Field(default=None, max_length=255)


class PushSubscriptionOut(BaseModel):
    id: UUID
    store_id: UUID
    user_id: UUID
    endpoint_preview: str
    device_label: str
    is_active: bool
    last_used_at: Optional[datetime] = None
    last_error: Optional[str] = None
    created_at: datetime


class NotificationOutboxEventOut(BaseModel):
    id: UUID
    store_id: UUID
    transaction_id: UUID
    event_type: str
    event_key: str
    payload_json: dict[str, Any]
    status: str
    dispatch_attempts: int = 0
    processed_at: Optional[datetime] = None
    acknowledged_at: Optional[datetime] = None
    last_error: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class NotificationTestRequest(BaseModel):
    recipient_id: Optional[UUID] = None
    push_subscription_id: Optional[UUID] = None
    channel: Literal["sms", "whatsapp", "push"]
    simulate_failure: bool = False


class NotificationJobOut(BaseModel):
    id: UUID
    store_id: UUID
    transaction_id: Optional[UUID]
    outbox_event_id: Optional[UUID] = None
    recipient_id: Optional[UUID] = None
    push_subscription_id: Optional[UUID] = None
    channel: str
    event_type: str
    template_name: Optional[str]
    message_body: str
    status: str
    attempt_count: int
    max_attempts: int
    dispatch_attempts: int = 0
    claimed_at: Optional[datetime] = None
    next_retry_at: Optional[datetime] = None
    delivered_at: Optional[datetime] = None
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
    reversed_count: int = 0
    refunded_count: int = 0
    unmatched_credits_count: int = 0
    unmatched_credits_amount: Decimal = Decimal("0.00")
    reconciliation_rate_pct: Decimal = Decimal("0.00")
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


class PaymentMethodBreakdownPoint(BaseModel):
    method: str
    count: int
    amount: Decimal


class AnalyticsOverviewOut(BaseModel):
    kpis: AnalyticsKPIs
    daily_series: list[TimeSeriesPoint]
    weekly_series: list[TimeSeriesPoint]
    monthly_series: list[TimeSeriesPoint]
    hourly_distribution: list[HourlyPoint]
    status_distribution: list[StatusDistributionPoint]
    method_breakdown: list[PaymentMethodBreakdownPoint] = Field(default_factory=list)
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


class MicroBizTrendPoint(BaseModel):
    label: str
    income: Decimal
    expenses: Decimal
    net_cash_movement: Decimal
    income_count: int
    expense_count: int


class MicroBizExpenseCategoryPoint(BaseModel):
    category: str
    amount: Decimal
    count: int
    share_pct: Decimal


class MicroBizPaymentMethodSummary(BaseModel):
    cash_income: Decimal
    digital_income: Decimal
    cash_expenses: Decimal
    digital_expenses: Decimal


class MicroBizReconciliationSummary(BaseModel):
    matched: int
    unmatched: int
    awaiting_review: int
    excluded: int
    classified_into_ledger: int
    duplicate_skipped: int


class MicroBizInsight(BaseModel):
    id: str
    severity: Literal["positive", "warning", "info"]
    title: str
    message: str
    metric_label: Optional[str] = None
    metric_value: Optional[str] = None


class MicroBizSummaryKPIs(BaseModel):
    total_recorded_income: Decimal
    total_recorded_expenses: Decimal
    net_cash_movement: Decimal
    cash_income: Decimal
    digital_income: Decimal
    cash_expenses: Decimal
    digital_expenses: Decimal
    previous_income: Decimal
    previous_expenses: Decimal
    previous_net_cash_movement: Decimal
    income_change_pct: Optional[Decimal] = None
    expense_change_pct: Optional[Decimal] = None
    awaiting_review_count: int


class MicroBizCashClosingSummary(BaseModel):
    latest_business_date: Optional[date] = None
    opening_cash: Optional[Decimal] = None
    expected_closing_cash: Optional[Decimal] = None
    actual_counted_cash: Optional[Decimal] = None
    cash_variance: Optional[Decimal] = None
    status: Optional[str] = None


class MicroBizSupplierDuesSummary(BaseModel):
    total_outstanding_dues: Decimal = Decimal("0.00")
    unpaid_bills_count: int = 0
    suppliers_with_dues_count: int = 0


class MicroBizDashboardOut(BaseModel):
    range_start: date
    range_end: date
    kpis: MicroBizSummaryKPIs
    daily_series: list[MicroBizTrendPoint]
    weekly_series: list[MicroBizTrendPoint]
    monthly_series: list[MicroBizTrendPoint]
    expense_by_category: list[MicroBizExpenseCategoryPoint]
    payment_method_breakdown: MicroBizPaymentMethodSummary
    reconciliation: MicroBizReconciliationSummary
    insights: list[MicroBizInsight]
    cash_closing: Optional[MicroBizCashClosingSummary] = None
    supplier_dues: MicroBizSupplierDuesSummary = MicroBizSupplierDuesSummary()
